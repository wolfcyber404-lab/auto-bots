#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bux4btc_auto.py — bot auto-all bux4btc.com (tanpa browser, stdlib murni).

Situs ini murni HTTP + CSRF (Laravel) + Turnstile di halaman login, jadi
login MEMAKAI cookie sesi (isi di .env, tidak pernah di-commit). Begitu
cookie mati, bot memberi tahu via Telegram dan berhenti (tidak nebak).

Yang dikerjakan tiap siklus:
  1. reward code  — pantau channel t.me/bux4btc, masukkan kode yang masih
                    hidup (berlaku 30 menit, hadiah 50 PEPE + undian $0.05)
  2. faucet       — klaim tiap 60 menit; captcha "rotate" dari mein-ppc
                    diselesaikan lewat analisis geometri gambar (pngutil),
                    tanpa jasa solve berbayar
  3. PTC ads      — buka tiap iklan, tunggu waktunya, konfirmasi
  4. Paid4Mail   — buka tiap mail, tunggu 30 dtk, konfirmasi
  5. Video ads    — tonton tiap video, konfirmasi
  6. auto-payout  — sekali set: kirim saldo ke FaucetPay otomatis
                    (maks $0.50/hari, situs yang menagih, tanpa WD manual)
  7. auto WD      — kalau saldo >= WD_MIN, WD manual ke FaucetPay
  8. notifikasi   — event-driven (anti-flood) + heartbeat harian

Dipakai bersama notify.py (Telegram anti-flood).

MODE LENGKAP HEMAT: sakelar fitur di dict MODE (claim/ptc/youtube(video ads)/
mail/reward AKTIF; daily/game/upgrade butuh probe endpoint; shortlink &
offerwall OFF karena tidak ada di kode). Interval siklus tidak ditambah.
"""
import json
import logging
import logging.handlers
import os
import random
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                               # noqa: BLE001
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE_DIR, ".env")
STATE_FILE = os.path.join(BASE_DIR, "bot_state.json")
LOG_FILE = os.path.join(BASE_DIR, "bot.log")

SITE = "https://bux4btc.com"
TG_CHANNEL = "https://t.me/s/bux4btc"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# Model lama (2.5/2.0/1.5-flash) sudah DICABUT untuk user baru -> HTTP 404.
GEMINI_MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-flash-latest"]

# delay "manusiawi" antar aksi (detik)
GAP_MIN, GAP_MAX = 2.0, 6.0
REWARD_POLL_SEC = 300.0    # MODE HEMAT: poll reward channel tiap ~5 menit

# --------------------------------------------------------------------------
# MODE LENGKAP HEMAT — sakelar fitur global (True = aktif, False = mati).
# Digabung dengan env ENABLE_* (keduanya harus True agar jalan), jadi bisa
# dimatikan dari sini tanpa menyentuh .env. Tidak menambah thread, polling
# cepat, atau browser.
#   claim     : faucet klaim (do_faucet)              -> AKTIF
#   ptc       : PTC ads (do_ptc)                      -> AKTIF
#   youtube   : video ads / watch video (do_videos)   -> AKTIF
#   mail      : Paid4Mail (do_paidmail)               -> AKTIF
#   reward    : reward code channel t.me              -> AKTIF
#   daily     : bonus harian / login bonus
#   game      : game (dice/limbo/towers/spin) — HANYA gratis/berhadiah XP,
#               JANGAN PERNAH mempertaruhkan saldo
#   upgrade   : auto-beli upgrade miner/level termurah dari saldo yang ada
#   shortlink : shortlink (default OFF = hemat)
#   offerwall : offerwall (default OFF = hemat)
#   wd / auto_payout : pencairan saldo (tetap ON)
# --------------------------------------------------------------------------
MODE = {
    "claim": True,
    "ptc": True,
    "youtube": True,
    "mail": True,
    "reward": True,
    "daily": True,
    "game": True,
    "upgrade": True,
    "shortlink": False,
    "offerwall": False,
    "wd": True,
    "auto_payout": True,
}

# Fitur yang TIDAK ADA di kode saat ini (endpoint belum pernah di-probe):
# TODO(daily): butuh probe endpoint — tidak ada kode bonus harian/login bonus
# TODO(game): butuh probe endpoint — tidak ada kode game sama sekali; kalau
#             nanti ada, hanya boleh yang TANPA taruhan saldo
# TODO(upgrade): butuh probe endpoint — tidak ada kode upgrade miner/level
# TODO(shortlink): tidak ada di kode — tetap OFF
# TODO(offerwall): tidak ada di kode — tetap OFF
# (youtube = do_videos & PTC = do_ptc SUDAH ada -> tetap AKTIF)

# --------------------------------------------------------------------------
# config & logging
# --------------------------------------------------------------------------


def load_env_file(path):
    env = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return env


ENV = load_env_file(ENV_FILE)


def cfg(key, default=""):
    return ENV.get(key, os.environ.get(key, default))


CYCLE_SEC = int(cfg("CYCLE_SEC", "600"))
WD_MIN = float(cfg("WD_MIN", "2.0"))
GATEWAY_ID = cfg("GATEWAY_ID", "2")            # 2 = FaucetPay (USDT)
FAUCETPAY_EMAIL = cfg("FAUCETPAY_EMAIL", "dodykurniaw4n@gmail.com")
ENABLE_FAUCET = cfg("ENABLE_FAUCET", "1") == "1" and MODE.get("claim", True)
ENABLE_PTC = cfg("ENABLE_PTC", "1") == "1" and MODE.get("ptc", True)
ENABLE_MAIL = cfg("ENABLE_MAIL", "1") == "1" and MODE.get("mail", True)
ENABLE_VIDEO = cfg("ENABLE_VIDEO", "1") == "1" and MODE.get("youtube", True)
ENABLE_REWARD = cfg("ENABLE_REWARD", "1") == "1" and MODE.get("reward", True)
ENABLE_WD = cfg("ENABLE_WD", "1") == "1" and MODE.get("wd", True)
ENABLE_AUTO_PAYOUT = (cfg("ENABLE_AUTO_PAYOUT", "1") == "1"
                      and MODE.get("auto_payout", True))

# PARALEL (13/12/2026): stat dari thread side (ptc/mail/video) menunggu
# digabung ke ringkasan siklus utama.
SIDESTATS = {}
_SLOCK = threading.Lock()
HB_HOUR_UTC = int(cfg("HB_HOUR_UTC", "14"))    # 14 UTC = 21:00 WIB
GEMINI_API_KEY = cfg("GEMINI_API_KEY", "")
# batas aksi per siklus supaya pola kelihatan wajar
MAX_PTC = int(cfg("MAX_PTC", "25"))
MAX_MAIL = int(cfg("MAX_MAIL", "25"))
MAX_VIDEO = int(cfg("MAX_VIDEO", "10"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=2,
            encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("b4c")

sys.path.insert(0, BASE_DIR)
import pngutil                                        # noqa: E402
import notify                                          # noqa: E402

# --------------------------------------------------------------------------
# state
# --------------------------------------------------------------------------


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(st):
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=1)
    except OSError as e:
        log.warning("state gagal disimpan: %s", e)


STATE = load_state()
STATE.setdefault("codes_seen", [])
STATE.setdefault("codes_used", [])
STATE.setdefault("autopayout", False)
STATE.setdefault("total_earned", 0.0)
STATE.setdefault("last_hb_day", "")
STATE.setdefault("reward_locked_at", 0.0)   # epoch saat akun < 24 jam

# akumulasi hasil reward yang masuk selama tidur (dilaporkan siklus berikut)
EXTRA = {}

# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------


class SiteError(Exception):
    pass


class SessionExpired(SiteError):
    pass


class Site:
    def __init__(self, cookie_str):
        self.cookies = {}
        for part in cookie_str.split(";"):
            part = part.strip()
            if "=" in part:
                k, v = part.split("=", 1)
                self.cookies[k.strip()] = v.strip()
        self.csrf = ""

    # -- internals --------------------------------------------------------
    def _cookie_header(self):
        return "; ".join("%s=%s" % (k, v)
                         for k, v in self.cookies.items())

    def _absorb(self, resp):
        for sc in resp.headers.get_all("Set-Cookie") or []:
            kv = sc.split(";", 1)[0]
            if "=" in kv:
                k, v = kv.split("=", 1)
                self.cookies[k.strip()] = v.strip()

    def _open(self, url, data=None, referer=None, timeout=30, extra=None):
        headers = {"User-Agent": UA,
                   "Accept": "text/html,application/json,*/*",
                   "Accept-Language": "en-US,en;q=0.9",
                   "Cookie": self._cookie_header()}
        if referer:
            headers["Referer"] = referer
        if extra:
            headers.update(extra)
        body = None
        if data is not None:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(url, data=body, headers=headers,
                                     method="POST" if data is not None
                                     else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                self._absorb(r)
                return r.geturl(), r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            self._absorb(e)
            return e.geturl(), e.read(), dict(e.headers)

    # -- public -----------------------------------------------------------
    def get(self, url, referer=None, timeout=30):
        final, raw, _ = self._open(url, referer=referer, timeout=timeout)
        return final, raw.decode("utf-8", "replace")

    def post(self, url, data, referer=None, timeout=30):
        final, raw, _ = self._open(url, data=data, referer=referer,
                                   timeout=timeout)
        return final, raw.decode("utf-8", "replace")

    def get_json(self, url, referer=None, timeout=30):
        final, raw, _ = self._open(url, referer=referer, timeout=timeout)
        try:
            return json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            return {"error": "bukan JSON", "raw": raw[:200].decode(
                "utf-8", "replace")}

    def post_form_json(self, url, data, referer=None, extra=None,
                       timeout=30):
        """POST form-urlencoded (pola fetch() situs) -> dict JSON."""
        final, raw, _ = self._open(url, data=data, referer=referer,
                                   timeout=timeout, extra=extra)
        try:
            return json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            return {"error": "bukan JSON",
                    "raw": raw[:200].decode("utf-8", "replace")}

    def post_json(self, url, payload, referer=None, timeout=30):
        headers = {"User-Agent": UA, "Content-Type": "application/json",
                   "Referer": referer or SITE,
                   "Cookie": self._cookie_header()}
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode(), headers=headers,
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                self._absorb(r)
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            self._absorb(e)
            try:
                return json.loads(e.read().decode("utf-8", "replace"))
            except ValueError:
                return {"ok": False, "error": "http %s" % e.code}

    # -- session ----------------------------------------------------------
    def ensure_login(self):
        final, html = self.get(SITE + "/dashboard")
        if "/login" in final or "Sign Out" not in html:
            raise SessionExpired(
                "cookie sesi hangus — minta cookie PHPSESSID baru ke user")
        m = re.search(r'name="_token" value="([^"]+)"', html)
        if m:
            self.csrf = m.group(1)
        if not self.csrf:
            raise SiteError("CSRF token tidak ditemukan")
        return html

    def page(self, path, need_csrf=True):
        final, html = self.get(SITE + path, referer=SITE + "/dashboard")
        if "/login" in final:
            raise SessionExpired("dialihkan ke /login saat buka " + path)
        if need_csrf:
            m = re.search(r'name="_token" value="([^"]+)"', html)
            if m:
                self.csrf = m.group(1)
        return html


def strip_tags(html):
    html = re.sub(r"(?s)<(script|style).*?</\1>", " ", html)
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    html = (html.replace("&nbsp;", " ").replace("&amp;", "&")
                .replace("&#036;", "$").replace("&quot;", '"'))
    return re.sub(r"\s+", " ", html).strip()


def pause(a=GAP_MIN, b=GAP_MAX):
    time.sleep(random.uniform(a, b))


def flash_of(html):
    """Ambil pesan flash/sukses/error dari halaman (untuk log & diagnosis)."""
    out = []
    for m in re.finditer(
            r'(?s)<div[^>]*class="[^"]*'
            r'(alert|flash|success|error|message|toast)[^"]*"[^>]*>'
            r'(.*?)</div>', html):
        txt = strip_tags(m.group(2)).strip()
        if txt:
            out.append(txt[:200])
    return out


def fnum(s, default=None):
    """float() tahan-format: situs suka menutup nominal dengan titik kalimat
    ('Claimed $0.00003383. Sent to...') sehingga capture mengandung '.' di
    akhir -> float() ValueError dan mematikan satu siklus. Bersihkan dulu."""
    try:
        return float(str(s).strip().rstrip("."))
    except (TypeError, ValueError):
        return default


def parse_earned(text, patterns=()):
    """Cari nominal 'Earned $x' — utamakan pola flash yang presisi."""
    for p in patterns:
        m = re.search(p, text)
        if m:
            try:
                return float(m.group(1)), m.group(0)
            except (TypeError, ValueError):
                pass
    m = re.search(r"Earned \$([0-9.eE+-]+)", text)
    if m:
        try:
            return float(m.group(1)), m.group(0)
        except (TypeError, ValueError):
            return None, None
    return None, None


COOLDOWN_RE = re.compile(r"(?i)cooldown|duplicate|too many|rate limit")


# --------------------------------------------------------------------------
# captcha mein-ppc
# --------------------------------------------------------------------------


def _download_banners(sess, challenge, outdir):
    paths = []
    for i, b in enumerate(challenge.get("banners") or []):
        final, raw, _ = sess._open(b["img"],
                                   referer=SITE + "/dashboard/faucet")
        p = os.path.join(outdir, "b%d.png" % i)
        with open(p, "wb") as f:
            f.write(raw)
        paths.append(p)
    return paths


def _gemini_pick(question, paths):
    if not GEMINI_API_KEY:
        return None
    import base64
    parts = [{"text": question +
              "\nGambar ditampilkan sebagai grid 4 banner bernomor 0,1,2,3 "
              "dari kiri-ke-kanan, baris demi baris. Balas HANYA satu angka "
              "(0-3) untuk banner yang dimaksud."}]
    for i, p in enumerate(paths):
        with open(p, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        parts.append({"inline_data": {"mime_type": "image/png", "data": b64}})
        parts.append({"text": "gambar indeks %d" % i})
    body = json.dumps({"contents": [{"parts": parts}]}).encode()
    for m in GEMINI_MODELS:
        url = ("https://generativelanguage.googleapis.com/v1beta/models/"
               "%s:generateContent?key=%s" % (m, GEMINI_API_KEY))
        try:
            req = urllib.request.Request(
                url, data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read())
            txt = d["candidates"][0]["content"]["parts"][0]["text"]
            n = re.search(r"[0-3]", txt)
            if n:
                log.info("captcha dijawab Gemini(%s): idx=%s", m, n.group(0))
                return int(n.group(0))
        except Exception as e:                       # noqa: BLE001
            log.info("gemini %s gagal: %s", m, str(e)[:120])
    return None


def solve_captcha(sess):
    """-> token mpc_token, atau None."""
    tmp = tempfile.mkdtemp(prefix="b4c_cap_")
    try:
        for code_try in range(3):
            d = sess.post_form_json(
                SITE + "/captcha/meinppc/code", {"_token": sess.csrf},
                referer=SITE + "/dashboard/faucet",
                extra={"X-CSRF-Token": sess.csrf})
            code = (d or {}).get("code")
            if not code:
                log.warning("minta kode captcha gagal: %s",
                            str(d)[:160])
                return None
            w = sess.get_json(
                "https://mein-ppc.com/api/captcha-widget.php?code=" +
                urllib.parse.quote(code),
                referer=SITE + "/dashboard/faucet")
            ch = (w or {}).get("challenge") or {}
            q = ch.get("question", "")
            typ = ch.get("type", "")
            banners = ch.get("banners") or []
            log.info("captcha#%d code=%s type=%s q=%r banners=%d",
                     code_try + 1, code, typ, q[:60], len(banners))

            if len(banners) >= 2:
                paths = _download_banners(sess, ch, tmp)
                ranked = pngutil.rank(paths)
                log.info("ranking: %s",
                         [(i, round(s, 2)) for s, i in ranked])
                for s, idx in ranked[:2]:        # attempts = 2 per kode
                    res = sess.post_json(
                        "https://mein-ppc.com/api/captcha-solve.php",
                        {"code": code, "answer": idx},
                        referer=SITE + "/dashboard/faucet")
                    if (res or {}).get("ok"):
                        log.info("captcha SOLVE idx=%d", idx)
                        return res.get("token")
                    log.info("idx=%d ditolak: %s", idx,
                             str(res)[:140])
                    if (res or {}).get("error") in ("failed", "expired"):
                        break
            else:
                idx = _gemini_pick(q, [])
                if idx is None:
                    log.warning("tipe captcha %r tanpa banner & tanpa "
                                "Gemini — dilewati", typ)
                    return None
                res = sess.post_json(
                    "https://mein-ppc.com/api/captcha-solve.php",
                    {"code": code, "answer": idx},
                    referer=SITE + "/dashboard/faucet")
                if (res or {}).get("ok"):
                    return res.get("token")
            time.sleep(1.5)
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------
# aksi earn
# --------------------------------------------------------------------------


def get_balance(sess):
    html = sess.page("/dashboard")
    t = strip_tags(html)
    m = re.search(r"Current Balance\s*([0-9.]+)\s*USD", t)
    bal = fnum(m.group(1)) if m else None
    m2 = re.search(r"Total Earned\s*([0-9.]+)\s*USD", t)
    total = fnum(m2.group(1)) if m2 else None
    return bal, total, html


def do_reward_codes(sess, stats, refresh_page=True):
    """Ambil kode dari channel Telegram, masukkan yang masih hidup.

    Polling dipanggil juga dari jeda tidur (tiap ~2 menit) karena kode
    hanya berlaku 30 menit dan diumumkan tanpa pemberitahuan.
    """
    if refresh_page:
        try:
            sess.page("/dashboard/reward-code")   # segarkan CSRF
        except SiteError:
            raise
        except Exception as e:                       # noqa: BLE001
            log.warning("halaman reward-code gagal: %s", e)
            return
    # akun < 24 jam -> fitur terkunci; jangan buang request tiap 2 menit
    locked = float(STATE.get("reward_locked_at") or 0)
    if locked and (time.time() - locked) < 26 * 3600:
        return
    try:
        final, html = sess.get(TG_CHANNEL, referer=SITE)
    except Exception as e:                           # noqa: BLE001
        log.warning("baca channel gagal: %s", e)
        return
    now = datetime.now(timezone.utc)
    blocks = re.split(r'(?=<div class="tgme_widget_message_wrap)', html)
    seen = set(STATE["codes_seen"])
    for b in blocks[1:]:
        dt = re.search(r'datetime="([^"]+)"', b)
        m = re.search(r"\bCode\s+([A-Z]{5})\b", strip_tags(b))
        if not m:
            continue
        code = m.group(1)
        if "is closed" in strip_tags(b).lower():
            continue
        if code in seen or code in STATE["codes_used"]:
            continue
        if dt:
            try:
                ts = datetime.fromisoformat(dt.group(1))
                age = (now - ts).total_seconds()
            except ValueError:
                age = 0
            if age > 45 * 60:          # lewat 30 menit = kedaluwarsa
                continue
        STATE["codes_seen"].append(code)
        STATE["codes_seen"] = STATE["codes_seen"][-300:]
        seen.add(code)
        log.info("kode kandidat %s (umur %.1f menit)", code,
                 age / 60.0 if dt else -1)
        r = sess.post(SITE + "/dashboard/reward-code",
                      {"_token": sess.csrf, "code": code},
                      referer=SITE + "/dashboard/reward-code")
        t = strip_tags(r[1])
        fl = flash_of(r[1])
        msg = fl[0] if fl else t
        STATE["codes_used"].append(code)
        STATE["codes_used"] = STATE["codes_used"][-300:]
        save_state(STATE)
        if re.search(r"(?i)older than 24 hours", msg):
            STATE["reward_locked_at"] = time.time()
            save_state(STATE)
            log.info("reward code terkunci: akun < 24 jam "
                     "(berhenti polling 26 jam)")
            notify.send("Bux4BTC: reward code terkunci — akun masih "
                        "< 24 jam. Fitur otomatis terbuka besok.",
                        force=True)
        elif re.search(r"(?i)invalid|expired|not valid|already|closed",
                       msg):
            log.info("kode %s ditolak situs: %s", code, msg[:120])
        else:
            stats["reward"] = stats.get("reward", 0) + 1
            log.info("kode %s DITERIMA: %s", code, msg[:160])
            notify.send("Bux4BTC: reward code %s masuk! 🎁" % code,
                        force=True)
        pause(1.0, 2.0)


def do_faucet(sess, stats):
    html = sess.page("/dashboard/faucet")
    t = strip_tags(html)
    if "Faucet Ready" not in t:
        m = re.search(r"Next claim available in\s*(\d+)\s*:\s*(\d+)", t)
        if m:
            wait = int(m.group(1)) * 60 + int(m.group(2))
            log.info("faucet masih cooldown %d dtk", wait)
            return wait
        log.info("faucet: status tak dikenal")
        return None

    token = solve_captcha(sess)
    if not token:
        log.warning("faucet: captcha gagal diselesaikan")
        stats["cap_fail"] = stats.get("cap_fail", 0) + 1
        return None
    final, html2 = sess.post(SITE + "/dashboard/faucet/claim",
                             {"_token": sess.csrf, "mpc_token": token},
                             referer=SITE + "/dashboard/faucet")
    t2 = strip_tags(html2)
    # format bisa "Claimed $x!" atau "Claimed $x. Sent to your FaucetPay..."
    m = re.search(r"Claimed \$([0-9.eE+-]+)", t2)
    if m:
        got = fnum(m.group(1), 0.0)
        stats["faucet"] = stats.get("faucet", 0) + 1
        stats["usd"] = stats.get("usd", 0.0) + got
        STATE["total_earned"] += got
        log.info("faucet klaim +%.8f USD", got)
        save_state(STATE)
    else:
        fl = flash_of(html2)
        log.warning("faucet klaim tanpa hasil: %s",
                    (fl or [t2[:240]])[0])
    m2 = re.search(r"Sent to your FaucetPay account:\s*([0-9.eE+-]+)\s*(\w+)", t2)
    if m2:
        log.info("faucet auto-payout: %s %s -> FaucetPay",
                 m2.group(1), m2.group(2))
    m = re.search(r"Next claim available in\s*(\d+)\s*:\s*(\d+)", t2)
    return (int(m.group(1)) * 60 + int(m.group(2))) if m else 3600


def do_ptc(sess, stats):
    html = sess.page("/dashboard/ptc")
    ads = []
    for a in re.findall(r'href="(/dashboard/ptc/view/[^"]+)"', html):
        if a not in ads:
            ads.append(a)
    log.info("PTC: %d iklan tersedia", len(ads))
    for i, ad in enumerate(ads[:MAX_PTC]):
        try:
            v = sess.get(SITE + ad, referer=SITE + "/dashboard/ptc")
            m = re.search(r'name="token" value="([^"]+)"', v[1])
            d = re.search(r"var total = (\d+)", v[1])
            if not m:
                log.info("PTC %s tanpa token — dilewati", ad)
                continue
            # nilai persis iklan ada di halaman view-nya ("+$0.000018");
            # flash konfirmasi membulatkan 4 desimal sehingga sering $0.0000
            pre = re.search(r"\+\$([0-9.eE+-]+)", v[1])
            exact = None
            try:
                exact = float(pre.group(1)) if pre else None
            except (TypeError, ValueError):
                exact = None
            wait = int(d.group(1)) if d else 20
            log.info("PTC %s: tunggu %ds (nilai %s)",
                     ad.rsplit("/", 1)[-1], wait,
                     ("$%.8f" % exact) if exact is not None else "?")
            time.sleep(wait + random.uniform(1.0, 3.0))
            r = sess.post(SITE + "/dashboard/ptc/confirm",
                          {"_token": sess.csrf, "token": m.group(1)},
                          referer=v[0])
            t = strip_tags(r[1])
            got, hit = parse_earned(
                t, (r"Earned \$([0-9.eE+-]+)!",))
            if got is not None:
                if exact is not None:
                    got = exact
                stats["ptc"] = stats.get("ptc", 0) + 1
                stats["usd"] = stats.get("usd", 0.0) + got
                STATE["total_earned"] += got
                log.info("PTC OK +%.8f USD", got)
            else:
                fl = flash_of(r[1])
                log.info("PTC tanpa kredit: %s",
                         (fl or [t[:160]])[0])
                if fl and COOLDOWN_RE.search(fl[0]):
                    log.info("PTC kena cooldown event — jeda 60 dtk")
                    time.sleep(60)
            save_state(STATE)
        except SiteError:
            raise
        except Exception as e:                       # noqa: BLE001
            log.warning("PTC %s gagal: %s", ad, str(e)[:160])
        pause()


def do_paidmail(sess, stats):
    ids = []
    pages = 1
    for p in range(1, 4):
        html = sess.page("/dashboard/paidmail?page=%d" % p)
        for i in re.findall(r"removeMail\('([^']+)'\)", html):
            if i not in ids:
                ids.append(i)
        m = re.search(r"Page \d+ of (\d+)", strip_tags(html))
        if m:
            pages = max(pages, int(m.group(1)))
        if p >= pages:
            break
    log.info("Paid4Mail: %d mail tersedia", len(ids))
    for mid in ids[:MAX_MAIL]:
        try:
            v = sess.get(SITE + "/dashboard/paidmail/click/" + mid,
                         referer=SITE + "/dashboard/paidmail")
            m = re.search(r'name="token" value="([^"]+)"', v[1])
            d = re.search(r"var total = (\d+)", v[1])
            if not m:
                continue
            pre = re.search(r"\+\$([0-9.eE+-]+)", v[1])
            exact = None
            try:
                exact = float(pre.group(1)) if pre else None
            except (TypeError, ValueError):
                exact = None
            wait = int(d.group(1)) if d else 30
            time.sleep(wait + random.uniform(1.0, 3.0))
            r = sess.post(SITE + "/dashboard/paidmail/confirm",
                          {"_token": sess.csrf, "token": m.group(1)},
                          referer=v[0])
            t = strip_tags(r[1])
            got, hit = parse_earned(
                t, (r"Earned \$([0-9.eE+-]+)!",))
            if got is not None:
                if exact is not None:
                    got = exact
                stats["mail"] = stats.get("mail", 0) + 1
                stats["usd"] = stats.get("usd", 0.0) + got
                STATE["total_earned"] += got
                log.info("mail OK +%.8f USD", got)
            else:
                fl = flash_of(r[1])
                log.info("mail %s tanpa kredit: %s", mid,
                         (fl or [t[:160]])[0])
                if fl and COOLDOWN_RE.search(fl[0]):
                    # event iklan baru saja terjadi dari IP ini — jeda dulu
                    log.info("mail kena cooldown event — jeda 75 dtk")
                    time.sleep(75)
            save_state(STATE)
        except SiteError:
            raise
        except Exception as e:                       # noqa: BLE001
            log.warning("mail %s gagal: %s", mid, str(e)[:160])
        pause()


def do_videos(sess, stats):
    html = sess.page("/dashboard/video-ads")
    links = []
    for a in re.findall(r'href="(/dashboard/video-ads/watch/\d+)"', html):
        if a not in links:
            links.append(a)
    log.info("Video: %d tersedia", len(links))
    for ln in links[:MAX_VIDEO]:
        try:
            v = sess.get(SITE + ln, referer=SITE + "/dashboard/video-ads")
            m = re.search(r'name="token" value="([^"]+)"', v[1])
            d = re.search(r"var requiredDuration = (\d+)", v[1])
            if not m:
                continue
            pre = re.search(r"\+\$([0-9.eE+-]+)", v[1])
            exact = None
            try:
                exact = float(pre.group(1)) if pre else None
            except (TypeError, ValueError):
                exact = None
            wait = int(d.group(1)) if d else 15
            time.sleep(wait + random.uniform(1.0, 3.0))
            r = sess.post(SITE + "/dashboard/video-ads/confirm",
                          {"_token": sess.csrf, "token": m.group(1),
                           "watch_seconds": str(wait + 3)},
                          referer=v[0])
            t = strip_tags(r[1])
            got, hit = parse_earned(
                t, (r"Earned \$([0-9.eE+-]+) for",))
            if got is not None:
                if exact is not None:
                    got = exact
                stats["video"] = stats.get("video", 0) + 1
                stats["usd"] = stats.get("usd", 0.0) + got
                STATE["total_earned"] += got
                log.info("video OK +%.8f USD", got)
            else:
                fl = flash_of(r[1])
                log.info("video tanpa kredit: %s",
                         (fl or [t[:160]])[0])
                if fl and COOLDOWN_RE.search(fl[0]):
                    time.sleep(60)
            save_state(STATE)
        except SiteError:
            raise
        except Exception as e:                       # noqa: BLE001
            log.warning("video %s gagal: %s", ln, str(e)[:160])
        pause()


# --------------------------------------------------------------------------
# payout / withdraw
# --------------------------------------------------------------------------


def ensure_autopayout(sess):
    if STATE.get("autopayout"):
        return
    try:
        html = sess.page("/dashboard/auto-payout")
        t = strip_tags(html)
        if FAUCETPAY_EMAIL and FAUCETPAY_EMAIL in t:
            STATE["autopayout"] = True
            save_state(STATE)
            log.info("auto-payout sudah aktif untuk %s", FAUCETPAY_EMAIL)
            return
        r = sess.post(SITE + "/dashboard/auto-payout",
                      {"_token": sess.csrf, "address": FAUCETPAY_EMAIL,
                       "enabled": "1"},
                      referer=SITE + "/dashboard/auto-payout")
        t2 = strip_tags(r[1])
        if "Saved" in t2:
            STATE["autopayout"] = True
            save_state(STATE)
            log.info("auto-payout DISET -> %s", FAUCETPAY_EMAIL)
            notify.send("Bux4BTC: auto-payout FaucetPay diaktifkan "
                        "(kirim saldo otomatis, maks $0.50/hari)",
                        force=True)
        else:
            log.warning("auto-payout gagal: %s", t2[:220])
    except SiteError:
        raise
    except Exception as e:                           # noqa: BLE001
        log.warning("auto-payout error: %s", e)


def do_withdraw(sess, stats, bal):
    if bal is None or bal < WD_MIN:
        return
    try:
        html = sess.page("/dashboard/withdraw")
        opts = re.findall(
            r'<option value="(\d+)"[^>]*data-min="([0-9.]+)"[^>]*'
            r'data-cur="([^"]*)"[^>]*>(.*?)</option>', html, re.S)
        gw, gmin, gcur = None, WD_MIN, "USDT"
        for val, mn, cur, label in opts:
            if val == GATEWAY_ID or "FaucetPay" in label:
                gw, gmin, gcur = val, fnum(mn, WD_MIN), cur.strip() or "USDT"
                break
        if gw is None:
            log.warning("WD: gateway FaucetPay tidak ditemukan")
            return
        if bal < gmin:
            log.info("WD: saldo %.8f < min %.2f %s", bal, gmin, gcur)
            return
        amount = ("%.8f" % bal).rstrip("0").rstrip(".")
        r = sess.post(SITE + "/dashboard/withdraw",
                      {"_token": sess.csrf, "gateway_id": gw,
                       "amount": amount, "details": FAUCETPAY_EMAIL},
                      referer=SITE + "/dashboard/withdraw")
        t = strip_tags(r[1])
        log.info("WD response: %s", t[:400])
        if re.search(r"(?i)success|sent|requested|pending|created", t):
            stats["wd"] = amount
            STATE["last_wd"] = {"at": datetime.now(timezone.utc).isoformat(),
                                "amount": amount, "currency": gcur}
            save_state(STATE)
            notify.send("Bux4BTC: 💸 WD %s %s dikirim ke FaucetPay (%s)"
                        % (amount, gcur, FAUCETPAY_EMAIL), force=True)
        else:
            notify.send("Bux4BTC: WD %s gagal — %s" % (amount, t[:200]),
                        force=True)
    except SiteError:
        raise
    except Exception as e:                           # noqa: BLE001
        log.warning("WD error: %s", e)


# --------------------------------------------------------------------------
# siklus
# --------------------------------------------------------------------------


def heartbeat_if_due():
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if STATE.get("last_hb_day") == day:
        return
    if datetime.now(timezone.utc).hour < HB_HOUR_UTC:
        return
    bal, total, _ = get_balance(SESS)
    STATE["last_hb_day"] = day
    save_state(STATE)
    notify.send(
        "📊 Bux4BTC status harian\n"
        "💰 Saldo: $%s\n"
        "📈 Total earned: $%s\n"
        "🪙 Kumpulan sejak bot jalan: $%.8f\n"
        "🏦 FaucetPay: %s\n"
        "⚡ Auto-payout: %s"
        % (("%.8f" % bal) if bal is not None else "?",
           ("%.8f" % total) if total is not None else "?",
           STATE.get("total_earned", 0.0), FAUCETPAY_EMAIL,
           "aktif" if STATE.get("autopayout") else "belum"),
        force=True)


def cycle():
    stats = {}
    # reward yang masuk selama tidur -> ikut dilaporkan di siklus ini
    if EXTRA:
        for k, v in EXTRA.items():
            if isinstance(v, float):
                stats[k] = stats.get(k, 0.0) + v
            else:
                stats[k] = stats.get(k, 0) + v
        EXTRA.clear()
    sess.ensure_login()
    bal, _total, _ = get_balance(sess)
    log.info("saldo $%s", ("%.8f" % bal) if bal is not None else "?")

    if ENABLE_REWARD:
        do_reward_codes(sess, stats)

    faucet_wait = None
    if ENABLE_FAUCET:
        faucet_wait = do_faucet(sess, stats)

    # PARALEL (13/12/2026): PTC/mail/video jalan di thread side (side_loop);
    # klaim faucet & WD di thread utama. Stat side digabung di sini supaya
    # ringkasan tetap lengkap.
    with _SLOCK:
        for k, v in SIDESTATS.items():
            if isinstance(v, float):
                stats[k] = stats.get(k, 0.0) + v
            else:
                stats[k] = stats.get(k, 0) + v
        SIDESTATS.clear()

    if ENABLE_AUTO_PAYOUT:
        ensure_autopayout(sess)

    bal2, _t2, _ = get_balance(sess)
    if ENABLE_WD and bal2 is not None:
        do_withdraw(sess, stats, bal2)

    # --- ringkasan event-driven ---
    parts = []
    if stats.get("faucet"):
        parts.append("faucet %dx" % stats["faucet"])
    if stats.get("ptc"):
        parts.append("PTC %d" % stats["ptc"])
    if stats.get("mail"):
        parts.append("mail %d" % stats["mail"])
    if stats.get("video"):
        parts.append("video %d" % stats["video"])
    if stats.get("reward"):
        parts.append("reward %d" % stats["reward"])
    if stats.get("cap_fail"):
        parts.append("captcha gagal %d" % stats["cap_fail"])
    if parts:
        msg = "Bux4BTC: " + ", ".join(parts)
        if stats.get("usd"):
            msg += "  \u2248$%.8f" % stats["usd"]
        if bal2 is not None:
            msg += "\n💰 Saldo: $%.8f" % bal2
        msg += "\n📈 Total sejak bot jalan: $%.8f" % STATE.get(
            "total_earned", 0.0)
        ok = notify.send(msg, force=bool(stats.get("cap_fail")))
        log.info("ringkasan %s: %s",
                 "terkirim" if ok else "tidak terkirim (anti-flood/gagal)",
                 msg.replace("\n", " | "))

    return faucet_wait


# ── PARALEL PER TUGAS (13/12/2026) ─────────────────────────────────────
def side_loop():
    """PTC + paidmail + video di thread sendiri.

    Klaim faucet & auto-WD tetap di thread utama (urutan wajib: faucet
    dulu, WD terakhir) — tugas iklan tidak boleh menahan klaim.
    """
    log.info("thread side: ptc=%s mail=%s video=%s (thread sendiri)",
             ENABLE_PTC, ENABLE_MAIL, ENABLE_VIDEO)
    while True:
        stats = {}
        try:
            sess.ensure_login()
            if ENABLE_PTC:
                do_ptc(sess, stats)
            # jeda antar-jenis aktivitas: jaringan iklan menolak event
            # beruntun dari IP sama ("Duplicate event (IP cooldown)")
            if ENABLE_MAIL:
                pause(45, 75)
                do_paidmail(sess, stats)
            if ENABLE_VIDEO:
                pause(45, 75)
                do_videos(sess, stats)
        except SessionExpired as e:
            log.error("side: %s — jeda 10 menit lalu coba lagi", e)
            time.sleep(600)
            continue
        except Exception as e:                       # noqa: BLE001
            log.warning("side gagal: %s", str(e)[:200])
        with _SLOCK:
            for k, v in stats.items():
                if isinstance(v, float):
                    SIDESTATS[k] = SIDESTATS.get(k, 0.0) + v
                else:
                    SIDESTATS[k] = SIDESTATS.get(k, 0) + v
        # jeda antar ronde side — jangan terlalu cepat (IP cooldown)
        time.sleep(random.randint(90, 180))


def main():
    global sess, SESS
    once = "--once" in sys.argv
    dry = "--dry" in sys.argv
    cookies = cfg("B4C_COOKIES", "")
    if not cookies:
        log.error("B4C_COOKIES kosong di .env — bot tidak jalan")
        return 2
    if dry:
        notify.send = lambda *a, **k: log.info("NOTIFY(dry): %s",
                                               a[0] if a else "")
    sess = Site(cookies)
    SESS = sess
    log.info("Bux4BTC bot mulai | cycle=%ds WD_MIN=%.2f faucet=%s ptc=%s "
             "mail=%s video=%s reward=%s wd=%s",
             CYCLE_SEC, WD_MIN, ENABLE_FAUCET, ENABLE_PTC, ENABLE_MAIL,
             ENABLE_VIDEO, ENABLE_REWARD, ENABLE_WD)
    log.info("MODE LENGKAP HEMAT: %s", json.dumps(MODE))
    # PARALEL: ptc/mail/video di thread sendiri — klaim & WD tak menunggu iklan
    threading.Thread(target=side_loop, name="b4c-side", daemon=True).start()

    fails = 0
    while True:
        started = time.time()
        try:
            wait = cycle()
            heartbeat_if_due()
            fails = 0
        except SessionExpired as e:
            log.error("SESI HANGUS: %s", e)
            notify.send("⚠️ Bux4BTC: sesi cookie hangus — bot berhenti. "
                        "Kirim cookie PHPSESSID baru agar bot jalan lagi.",
                        force=True)
            return 3
        except Exception as e:                       # noqa: BLE001
            fails += 1
            log.exception("siklus gagal (%d): %s", fails, e)
            if fails >= 5:
                notify.send("⚠️ Bux4BTC: %d siklus berturut gagal — %s"
                            % (fails, str(e)[:180]), force=True)
                fails = 0
            time.sleep(60)
            continue

        if once:
            return 0
        # tidur: kalau faucet mau cepat, tunggu faucet dulu;
        # selama tidur, poll channel reward tiap ~2 menit (kode cuma
        # berlaku 30 menit — polling 10 menit rentan kelewat)
        slept = time.time() - started
        target = CYCLE_SEC
        if wait and ENABLE_FAUCET:
            target = max(30, min(CYCLE_SEC, wait - int(slept)))
        target = max(20, target - int(slept))
        log.info("istirahat %ds (siklus %.0fs)", target, slept)
        end_at = time.time() + target
        while time.time() < end_at:
            # MODE HEMAT: poll reward tiap ~5 menit (dulu ~2 menit) — kode
            # berlaku 30 menit, jadi 5 menit masih aman & lebih sedikit
            # request. Klaim/faucet tetap pakai CYCLE_SEC seperti biasa.
            chunk = min(REWARD_POLL_SEC, end_at - time.time())
            if chunk <= 0:
                break
            time.sleep(chunk)
            if ENABLE_REWARD and time.time() < end_at:
                try:
                    do_reward_codes(sess, EXTRA, refresh_page=True)
                except SiteError as e:
                    log.error("SESI HANGUS saat poll reward: %s", e)
                    notify.send("⚠️ Bux4BTC: sesi cookie hangus — bot "
                                "berhenti. Kirim cookie PHPSESSID baru agar "
                                "bot jalan lagi.", force=True)
                    return 3
                except Exception as e:               # noqa: BLE001
                    log.warning("poll reward gagal: %s", str(e)[:160])


if __name__ == "__main__":
    sys.exit(main())
