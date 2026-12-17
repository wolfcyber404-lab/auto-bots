#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
============================================================================
 SCRAPPER AUTO  --  5 situs *Scrapper (TRX / DOGE / PEPE / BTC / LTC)
   https://tronscrapper.up.railway.app/
   https://dogescrapper.com/
   https://pepescrapper.com/
   https://satoshiscrapper.com/
   https://ltcscrapper.com/
 ---------------------------------------------------------------------------
 TANPA FLAG.  Semua pengaturan ada di:  scrapper_config.json
     Jalankan :  python3 scrapper_auto.py     (atau  ./start.sh)
     Hentikan :  Ctrl+C   /   pkill -f 'scrapper_auto\.py'
     Log live :  tail -f scrapper_auto.log
     Tampilan :  dashboard live ("dashboard": true) - kalau output diarahkan
                 ke file (nohup) otomatis jadi log biasa.
 ---------------------------------------------------------------------------
 FOKUS :  AUTO UPGRADE  +  AUTO WITHDRAW  (+ semua pekerjaan harian)
 ---------------------------------------------------------------------------
 LOGIN
   Kelima situs ini "passwordless": cukup POST /api/register dengan alamat
   FaucetPay  ->  sesi cookie otomatis (zg_session).  Tidak ada password,
   tidak ada cookie yang perlu Anda salin lagi.

 ANTI-BOT (sudah dipecahkan di sini)
   * Gerbang PoW  : GET /api/human/challenge -> sha256("prefix:nonce")
                    harus punya >= N bit nol di depan  -> POST /api/human
   * Captcha gambar: GET .../challenge -> {target, candidates[]}
                    -> pilih kandidat yang FILENYA IDENTIK dengan target
                    -> tunggu steps x adSeconds  -> POST .../claim
   * PTC & superbonus butuh hcaptcha / shortlink  -> TIDAK diotomatiskan.

 AUTO UPGRADE  (4 jalur, semuanya lewat API resmi)
   1. trait      : /api/game/upgrade {key}   strength / charm / looks
                   strength = +8 H/s (menambah pendapatan ZERO)
   2. unlock Rig : /api/game/donate {amount} sampai donated >= unlockCost
                   lalu /api/game/girl/challenge -> /api/game/girl/claim
                   (+10 H/s per Rig, biayanya cuma Screws)
   3. present    : /api/game/present {imageId, presentKey}
                   affection -> affHash (tambahan H/s)
   4. alokasi    : /api/game/alloc {zero:100}  (pastikan 100% ke ZERO)

 AUTO WITHDRAW  (FaucetPay, alamat = email akun)
   /api/game/claim/challenge  ->  captcha  ->  /api/game/claim
   Cooldown 6 jam (claimCooldownSec = 21600), minimum = minClaim.

 KEBIJAKAN UPGRADE vs WITHDRAW  (inti dari "fokus keduanya")
   Sebelum menarik, saldo disisakan sebesar BIAYA 1 level trait berikutnya
   ("wd_keep_for_upgrade").  Urutan tiap putaran:
       1) WITHDRAW lebih dulu  -> tarik saldo DI ATAS cadangan upgrade
       2) UPGRADE             -> pakai cadangan tadi untuk naik level
   Akibatnya pada tiap jendela cooldown WD keduanya jalan bergantian:
   menabung -> (WD surplus + beli 1 level) -> menabung lagi.
   Mau WD penuh tanpa nyicil upgrade?  set "wd_keep_for_upgrade": false.
   Mau upgrade saja, WD nanti?        set "auto_wd": false.
============================================================================
"""

import hashlib
import http.cookiejar
import json
import math
import os
import random
import re
import shutil
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime

# ------------------------------------------------------------------ konstanta
# Email FaucetPay untuk login & withdraw — dari environment (GitHub
# Secrets), tidak ditulis di kode supaya aman di repo public.
EMAIL = os.environ.get("FAUCETPAY_EMAIL", "")

SITES = [
    ("TRX", "https://tronscrapper.up.railway.app"),
    ("DOGE", "https://dogescrapper.com"),
    ("PEPE", "https://pepescrapper.com"),
    ("BTC", "https://satoshiscrapper.com"),
    ("LTC", "https://ltcscrapper.com"),
]

UA = ("Mozilla/5.0 (Linux; Android 13; SM-A536B) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")


def _mark_banned(reason):
    """Tulis /tmp/banned.txt -> .github/ban_off.py menghapus bot ini dari
    GitHub (notifikasi + workflow & folder dihapus + rantai dihentikan)."""
    try:
        if not os.path.exists("/tmp/banned.txt"):
            with open("/tmp/banned.txt", "w", encoding="utf-8") as f:
                f.write("scrapper.yml|" + str(reason)[:200])
    except OSError:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
CFG_FILE = os.path.join(HERE, "scrapper_config.json")
LOG_FILE = os.path.join(HERE, "scrapper_auto.log")
PID_FILE = os.path.join(HERE, "scrapper_auto.pid")

DEFAULT_CONFIG = {
    "_note": ("TANPA FLAG - semua di sini. auto_upgrade & auto_wd adalah fokus. "
              "wd_keep_for_upgrade=true -> sebelum WD, saldo disisakan sebesar "
              "biaya 1 level trait berikutnya; urutannya WD dulu lalu upgrade."),
    "email": EMAIL,
    "http_timeout": 30,
    "loop_seconds": 60,         # jeda antar putaran penuh (5 situs)
    "min_sleep": 1.5,           # jeda antar situs dalam satu putaran
    "max_sleep": 4.0,
    "log_every_n": 20,          # ringkasan tiap N putaran
    "dashboard": True,

    # ---------------- FOKUS 1 : AUTO UPGRADE ----------------
    "auto_upgrade": True,
    "upgrade_priority": ["strength", "charm", "looks"],
    "max_trait_level": 50,      # batas ikut maxLevel server juga
    "max_upgrades_per_day": 4,  # pengaman agar saldo tidak habis semua
    "auto_rig_unlock": True,    # donate Screws -> unlock Rig (+10 H/s)
    "auto_present": True,       # kirim present -> affection -> +H/s
    "screws_reserve": 20,       # Screws yang tidak dipakai belanja
    "auto_alloc": True,         # paksa 100% hashrate ke ZERO

    # ---------------- FOKUS 2 : AUTO WITHDRAW ----------------
    "auto_wd": True,
    "wd_keep_for_upgrade": True,
    "wd_reserve": 0.0,          # cadangan tambahan (di atas biaya upgrade)

    # ---------------- pekerjaan harian ----------------
    "auto_faucet": True,        # ~30 menit sekali : ZERO + Screws
    "auto_spin": True,          # ~4 jam sekali    : Screws
    "auto_streak": True,        # harian           : Screws + power
    "auto_gift": True,          # free-gift 12 jam : Screws
    "auto_quests": True,        # misi harian      : Screws
    "auto_ptc": False,          # PTC butuh hcaptcha -> mati
}


# =========================================================== util tampilan
class C:
    G = "\033[92m"; Y = "\033[93m"; R = "\033[91m"
    B = "\033[94m"; C = "\033[96m"; D = "\033[90m"
    W = "\033[97m"; M = "\033[95m"; X = "\033[0m"
    BOLD = "\033[1m"


_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_ZERO_WIDTH = "\u200d\ufe0f\ufeff"
DASH = None


def vlen(s):
    total = 0
    for ch in _ANSI.sub("", s):
        if ch in _ZERO_WIDTH:
            continue
        total += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return total


def plain_of(s):
    return _ANSI.sub("", s)


def bar(ratio, width=16, ok=C.G, mid=C.Y, bad=C.R):
    ratio = max(0.0, min(1.0, float(ratio)))
    filled = int(round(ratio * width))
    col = ok if ratio >= 0.7 else (mid if ratio >= 0.35 else bad)
    return f"{col}{'█' * filled}{C.D}{'░' * (width - filled)}{C.X}"


def num(v):
    """Angka ringkas untuk panel (0.0000000025 tetap terbaca)."""
    try:
        v = float(v or 0)
    except Exception:
        return str(v)
    if v == 0:
        return "0"
    a = abs(v)
    if a >= 1000:
        return f"{v:.2f}"
    if a >= 1:
        return f"{v:.4f}".rstrip("0").rstrip(".")
    if a >= 0.001:
        return f"{v:.8f}".rstrip("0").rstrip(".")
    return f"{v:.12f}".rstrip("0").rstrip(".")


def fmt_dur(sec):
    try:
        sec = int(sec)
    except Exception:
        return "?"
    if sec < 0:
        sec = 0
    if sec >= 3600:
        return f"{sec // 3600}j{(sec % 3600) // 60}m"
    if sec >= 60:
        return f"{sec // 60}m{sec % 60}s"
    return f"{sec}s"


def rnd(a, b):
    return random.uniform(a, b)


def log(tag, msg, color="W", panel=True):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {tag} {msg}"
    text = plain_of(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except Exception:
        pass
    if DASH is not None and DASH.active:
        if panel:
            DASH.add(text, color)
            DASH.draw()
    elif sys.stdout.isatty() or os.environ.get("CI"):
        # TTY: cetak seperti biasa. CI (GitHub Actions): stdout bukan TTY,
        # tapi tetap dicetak supaya log kelihatan di halaman Actions.
        print(f"{C.D}[{ts}]{C.X} {getattr(C, color, '')}{tag}{C.X} {msg}",
              flush=True)


# ====================================================== gerbang proof-of-work
def _leading_zero_bits(digest):
    n = 0
    for b in digest:
        if b == 0:
            n += 8
            continue
        n += 8 - b.bit_length()
        break
    return n


def solve_pow(prefix, bits, cap=80_000_000):
    """Cari nonce: sha256(f"{prefix}:{nonce}") >= `bits` bit nol di depan."""
    head = prefix + ":"
    for nonce in range(cap):
        if _leading_zero_bits(hashlib.sha256(
                (head + str(nonce)).encode()).digest()) >= bits:
            return str(nonce)
    return None


# =============================================================== dashboard
class Dash:
    """Panel live 5 situs. Mati otomatis kalau bukan TTY (nohup / log)."""

    def __init__(self, sites, cfg):
        self.sites = sites
        self.cfg = cfg
        self.events = []
        self.started = time.time()
        self.rounds = 0
        self.totals = {"wd": 0, "upgrade": 0, "rig": 0, "present": 0,
                       "faucet": 0, "spin": 0, "streak": 0, "gift": 0,
                       "quest": 0}
        self.active = bool(cfg.get("dashboard", True)) and sys.stdout.isatty()
        self._lock = threading.Lock()
        if self.active:
            t = threading.Thread(target=self._tick, daemon=True)
            t.start()

    def _tick(self):
        while self.active:
            time.sleep(1.0)
            if self.active:
                self.draw()

    def _site_line(self, s):
        st = s.state or {}
        site = st.get("site") or {}
        name = (site.get("name") or s.base.split("//")[1].split(".")[0])[:13]
        bal = float(st.get("balance") or 0)
        minc = float(st.get("minClaim") or 0)
        pct = (bal / minc * 100) if minc else 0.0
        traits = st.get("traits") or []
        lv = "/".join(str(t.get("level", 0)) for t in traits[:3]) or "-"
        hash_ = int(st.get("hashrate") or 0)
        ci = int(st.get("claimIn") or 0)
        if ci > 0:
            wd = f"{C.Y}⏳ {fmt_dur(ci)}{C.X}"
        elif bal >= minc > 0:
            wd = f"{C.G}✓ siap{C.X}"
        else:
            wd = f"{C.D}{pct:.0f}%{C.X}"
        if not s.alive:
            wd = f"{C.R}mati{C.X}"
        coin = f"{C.BOLD}{s.label:<4}{C.X}"
        return (f"{coin} {C.W}{name:<13}{C.X} {num(bal):>13}/{num(minc):<13} "
                f"{bar(pct / 100.0)} {C.W}{lv:<5}{C.X} {C.C}{hash_:>4}H{C.X} "
                f"{wd}")

    def _frame(self):
        cols = shutil.get_terminal_size((98, 34)).columns
        w = max(76, min(cols, 104))
        inner = w - 2
        up = time.time() - self.started
        uptime = f"{int(up // 3600):02d}:{int(up % 3600 // 60):02d}:{int(up % 60):02d}"
        out = []

        def border(l, r):
            out.append(f"{C.C}{l}{'─' * inner}{r}{C.X}")

        def row(body, indent=2):
            line = " " * indent + body
            if vlen(line) > inner:
                line = line[:max(1, inner - 2)] + "…"
            out.append(f"{C.C}│{C.X}{line}"
                       f"{' ' * max(0, inner - vlen(line))}{C.C}│{C.X}")

        def split(left, right, indent=2):
            gap = max(1, inner - indent - vlen(left) - vlen(right))
            row(left + " " * gap + right, indent)

        border("╭", "╮")
        split(f"{C.C}{C.BOLD}SCRAPPER{C.X}{C.G}{C.BOLD} AUTO{C.X} "
              f"{C.D}▸{C.X} {C.Y}UPGRADE + WITHDRAW{C.X}",
              f"{C.G}●{C.X}{C.D}online{C.X} {C.W}{uptime}{C.X}")
        split(f"{C.D}{self.cfg.get('email', EMAIL)}{C.X} "
              f"{C.D}·{C.X} {C.W}{len(self.sites)} situs{C.X} "
              f"{C.D}·{C.X} {C.D}loop {self.cfg.get('loop_seconds')}s{C.X}",
              f"{C.D}ronde {self.rounds}{C.X}")
        border("├", "┤")
        for s in self.sites:
            row(self._site_line(s))
        border("├", "┤")
        t = self.totals
        row(f"{C.G}💸 WD {t['wd']}{C.X} {C.M}⬆ upgrade {t['upgrade']}{C.X} "
            f"{C.C}🔧 rig {t['rig']}{C.X} {C.Y}🎁 present {t['present']}{C.X} "
            f"{C.G}🚰 faucet {t['faucet']}{C.X} {C.B}🎡 spin {t['spin']}{C.X} "
            f"{C.W}⚡ streak {t['streak']}{C.X} {C.D}gift {t['gift']} "
            f"quest {t['quest']}{C.X}")
        border("├", "┤")
        row(f"{C.D}A K T I V I T A S{C.X}")
        for txt, _col in self.events[-6:]:
            cut = txt if vlen(txt) <= inner - 4 else txt[:inner - 8] + "…"
            row(f"{C.D}›{C.X} {cut}")
        border("╰", "╯")
        return out

    def add(self, text, color="W"):
        self.events.append((text, color))
        del self.events[:-6]

    def draw(self):
        if not self.active:
            return
        try:
            with self._lock:
                sys.stdout.write("\033[H\033[2J" + "\n".join(self._frame())
                                 + "\033[J")
                sys.stdout.flush()
        except Exception:
            self.active = False


# ================================================================= klien
class Site:
    """Satu situs *Scrapper: login, state, semua aksi."""

    def __init__(self, label, base, cfg, logfn=log):
        self.label = label
        self.base = base.rstrip("/")
        self.cfg = cfg
        self.log = logfn
        self.timeout = int(cfg.get("http_timeout") or 30)
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))
        self.state = {}
        self.alive = True
        self._human = False
        self.stats = {"wd": 0, "upgrade": 0, "rig": 0, "present": 0,
                      "faucet": 0, "spin": 0, "streak": 0, "gift": 0,
                      "quest": 0}
        self.up_day = ""
        self.up_count = 0
        self._banned_logged = False

    # ------------------------------------------------------- http dasar
    def _raw(self, path, body=None):
        data = (json.dumps(body, separators=(",", ":"),
                           ensure_ascii=False).encode()
                if body is not None else None)
        headers = {
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Origin": self.base,
            "Referer": self.base + "/",
            "Accept-Language": "en-US,en;q=0.9",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data,
                                     method="POST" if data is not None else "GET",
                                     headers=headers)
        try:
            with self.op.open(req, timeout=self.timeout) as r:
                status, raw = r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read().decode("utf-8", "replace")
        except Exception as e:
            return 0, {"error": "NETWORK", "message": str(e)}
        if not raw.strip():
            return status, {}
        try:
            return status, json.loads(raw)
        except Exception:
            return status, {"error": "BAD_JSON", "message": raw[:160]}

    def req(self, path, body=None, allow_login=True, _depth=0):
        """Request + tangani gerbang PoW & sesi kedaluwarsa."""
        if _depth > 3:
            return 0, {"error": "LOOP", "message": "retry berlebihan"}
        st, res = self._raw(path, body)

        if st == 403 and isinstance(res, dict) and res.get("code") == "human":
            if self._ensure_human():
                return self.req(path, body, allow_login, _depth + 1)
            return st, res

        if st == 401 and allow_login:
            if self._login():
                return self.req(path, body, False, _depth + 1)
        return st, res

    def _ensure_human(self):
        """Pecahkan PoW SETIAP kali server menantang.

        Cookie gate (zg_hp) kedaluwarsa ±2 jam setelah dibuat.  Versi lama
        berhenti memecahkan begitu flag `_human` terpasang, sehingga setiap
        tantangan berikutnya berputar sampai "retry berlebihan" (LOOP) dan
        seluruh pekerjaan (faucet/spin/WD/upgrade) gagal diam-diam.
        Sekarang selalu disegarkan saat ditantang.
        """
        was_solved = self._human
        st, powc = self._raw("/api/human/challenge")
        if st != 200 or not isinstance(powc, dict) or not powc.get("prefix"):
            return False
        bits = int(powc.get("bits") or 0)
        t0 = time.time()
        nonce = solve_pow(powc["prefix"], bits)
        if nonce is None:
            self.log("[!]", f"{self.label} PoW gagal (bits={bits})", "R")
            return False
        st, _ = self._raw("/api/human",
                          {"prefix": powc["prefix"], "nonce": nonce})
        ok = st == 200
        if ok:
            self._human = True
            took = f"{time.time() - t0:.1f}s"
            if was_solved:
                # bukan masalah: artinya gate lama sudah kedaluwarsa
                self.log("[OK]", f"{self.label} gerbang human disegarkan "
                                 f"(bits={bits}, nonce={nonce}, {took})", "Y")
            else:
                self.log("[OK]", f"{self.label} gerbang human lolos "
                                 f"(bits={bits}, nonce={nonce}, {took})", "G")
        return ok

    def _login(self):
        st, res = self.req("/api/register",
                           {"address": self.cfg.get("email") or EMAIL,
                            "lang": "en"},
                           allow_login=False)
        if st == 200:
            self.log("[OK]", f"{self.label} login {self.cfg.get('email')}", "G")
            return True
        self.log("[!]", f"{self.label} login gagal: {st} "
                        f"{json.dumps(res)[:140]}", "R")
        return False

    def start(self):
        if not self._login():
            self.alive = False
            return False
        return self.refresh()

    # ------------------------------------------------------- state
    def refresh(self):
        st, res = self.req("/api/game/state")
        if not isinstance(res, dict) or "balance" not in res:
            self.log("[!]", f"{self.label} state gagal ({st}): "
                            f"{json.dumps(res)[:140]}", "R")
            if st in (401, 403):
                self.alive = False
            return False
        self.state = res
        if res.get("banned") and not self._banned_logged:
            self._banned_logged = True
            self.alive = False
            self.log("[!]", f"{self.label} AKUN BANNED: "
                            f"{res.get('banReason')}", "R")
            _mark_banned(f"{self.label} banned: {res.get('banReason')}")
        return True

    def _apply(self, res):
        if isinstance(res, dict) and "balance" in res:
            self.state = res

    # ------------------------------------------------- captcha gambar
    def _img(self, url):
        u = url if url.startswith("http") else self.base + url
        req = urllib.request.Request(u, headers={"User-Agent": UA,
                                                 "Referer": self.base + "/"})
        try:
            with self.op.open(req, timeout=30) as r:
                return r.read()
        except Exception:
            return None

    @staticmethod
    def _same_file(url):
        return (url or "").split("?")[0].rsplit("/", 1)[-1]

    def solve_choice(self, ch):
        """Kandidat yang sama persis dengan target (file identik)."""
        target = ch.get("target") or ""
        cands = ch.get("candidates") or []
        if not cands:
            return None
        for i, u in enumerate(cands):          # 1) URL identik
            if u == target:
                return i
        tname = self._same_file(target)        # 2) nama file identik
        if tname:
            for i, u in enumerate(cands):
                if self._same_file(u) == tname:
                    return i
        tb = self._img(target)                 # 3) isi byte identik
        if tb:
            th = hashlib.sha256(tb).hexdigest()
            for i, u in enumerate(cands):
                b = self._img(u)
                if b and hashlib.sha256(b).hexdigest() == th:
                    return i
        return None

    def gated(self, challenge_path, confirm_path, extra=None,
              label="", color="G"):
        """challenge -> captcha -> tunggu iklan -> confirm."""
        st, ch = self.req(challenge_path)
        if not isinstance(ch, dict) or "candidates" not in ch:
            msg = (ch.get("error") if isinstance(ch, dict) else str(ch)) or ""
            if msg:
                self.log("[~]", f"{self.label} {label}: {st} {msg}", "D")
            return None
        choice = self.solve_choice(ch)
        if choice is None:
            self.log("[!]", f"{self.label} {label}: captcha tak terbaca", "R")
            return None
        wait = int(ch.get("steps") or 1) * int(ch.get("adSeconds") or 0) + 4
        time.sleep(wait)
        body = {"challengeId": ch["challengeId"], "choiceIndex": choice}
        if extra:
            body.update(extra)
        st, res = self.req(confirm_path, body)
        if st == 200 and isinstance(res, dict) and not res.get("error"):
            self.log("[OK]", f"{self.label} {label} berhasil", color)
            self._apply(res)
            return res
        self.log("[!]", f"{self.label} {label} gagal: {st} "
                        f"{json.dumps(res, ensure_ascii=False)[:170]}", "Y")
        return None

    # ================================================== FOKUS 1: UPGRADE
    def _next_trait(self):
        traits = self.state.get("traits") or []
        if not traits:
            return None
        by_key = {t.get("key"): t for t in traits}
        prio = self.cfg.get("upgrade_priority") or []
        cap = int(self.cfg.get("max_trait_level") or 50)
        for key in list(prio) + [t.get("key") for t in traits]:
            t = by_key.get(key)
            if not t:
                continue
            if t.get("maxed") or int(t.get("level") or 0) >= \
                    min(cap, int(t.get("maxLevel") or cap)):
                continue
            return t
        return None

    def _upgrade_budget_ok(self):
        day = datetime.now().strftime("%Y-%m-%d")
        if self.up_day != day:
            self.up_day, self.up_count = day, 0
        return self.up_count < int(self.cfg.get("max_upgrades_per_day") or 4)

    def do_upgrade(self):
        """Naikkan trait (strength/charm/looks) - biaya dari saldo ZERO."""
        if not self.cfg.get("auto_upgrade"):
            return
        bal = float(self.state.get("balance") or 0)
        bought = 0
        while self._upgrade_budget_ok():
            t = self._next_trait()
            if not t:
                break
            cost = float(t.get("cost") or 0)
            if cost <= 0 or bal < cost:
                break
            key = t.get("key")
            st, res = self.req("/api/game/upgrade", {"key": key})
            if st == 200 and isinstance(res, dict) and not res.get("error"):
                bal -= cost
                bought += 1
                self.up_count += 1
                self.stats["upgrade"] += 1
                if DASH:
                    DASH.totals["upgrade"] += 1
                new_lv = (res.get("traits") or [{}])
                lv = next((x.get("level") for x in new_lv
                           if x.get("key") == key), "?")
                self.log("[UPGRADE]",
                         f"{self.label} {t.get('name') or key} -> Lv.{lv} "
                         f"(-{num(cost)} {self._ticker()})", "G")
                self.state = res if "traits" in res else self.state
                if not self.refresh():
                    break
                bal = float(self.state.get("balance") or 0)
                time.sleep(rnd(1.0, 2.5))
            else:
                self.log("[!]", f"{self.label} upgrade {key}: {st} "
                                f"{json.dumps(res, ensure_ascii=False)[:150]}",
                         "Y")
                break
        return bought

    def do_rig(self):
        """Unlock Rig: donate Screws -> girl/challenge -> girl/claim."""
        if not self.cfg.get("auto_rig_unlock"):
            return
        st = self.state
        reserve = int(self.cfg.get("screws_reserve") or 20)
        zems = int(st.get("zems") or 0)

        if st.get("girlReady"):
            res = self.gated("/api/game/girl/challenge",
                             "/api/game/girl/claim",
                             label="unlock Rig", color="C")
            if res:
                self.stats["rig"] += 1
                if DASH:
                    DASH.totals["rig"] += 1
                unlocked = (res.get("unlocked") or {}).get("title") or "?"
                self.log("[RIG]",
                         f"{self.label} {unlocked} terbuka "
                         f"(hashrate {st.get('hashrate')} -> "
                         f"{res.get('hashrate')})", "C")
                self.refresh()
            return

        need = int(st.get("unlockCost") or 0) - int(st.get("donated") or 0)
        if need <= 0:
            return
        if zems - need < reserve:
            return
        stt, res = self.req("/api/game/donate", {"amount": need})
        if stt == 200 and isinstance(res, dict) and not res.get("error"):
            self.log("[RIG]", f"{self.label} donate {need} Screws "
                              f"({res.get('donated')}/{st.get('unlockCost')})",
                     "C")
            self._apply(res)
            self.refresh()
        elif res.get("error") not in (None, ""):
            self.log("[~]", f"{self.label} donate: {stt} {res.get('error')}",
                     "D")

    def do_present(self):
        """Present (Screws) -> affection -> affHash (tambahan H/s)."""
        if not self.cfg.get("auto_present"):
            return
        st = self.state
        gallery = st.get("gallery") or []
        cur = (st.get("currentImage") or {}).get("id")
        target = next((g for g in gallery
                       if g.get("id") == cur and not g.get("locked")), None)
        if target is None:
            target = next((g for g in gallery if not g.get("locked")), None)
        if target is None or target.get("affMaxed"):
            return
        reserve = int(self.cfg.get("screws_reserve") or 20)
        zems = int(st.get("zems") or 0)
        presents = sorted(st.get("presents") or [], key=lambda p: p.get("cost", 0))
        for p in presents:
            cost = int(p.get("cost") or 0)
            if zems - cost < reserve:
                continue
            stt, res = self.req("/api/game/present",
                                {"imageId": target.get("id"),
                                 "presentKey": p.get("key")})
            if stt == 200 and isinstance(res, dict) and not res.get("error"):
                zems -= cost
                self.stats["present"] += 1
                if DASH:
                    DASH.totals["present"] += 1
                self.log("[GIFT]",
                         f"{self.label} {p.get('emoji') or ''} "
                         f"{p.get('name')} -> {target.get('title')} "
                         f"(-{cost} Screws)", "G")
                self._apply(res)
                self.refresh()
                time.sleep(rnd(0.8, 1.8))
                return
            if res.get("error"):
                self.log("[~]", f"{self.label} present: {res.get('error')}", "D")
                return

    def do_alloc(self):
        """Pastikan 100% hashrate ke ZERO (bukan ke Screws)."""
        if not self.cfg.get("auto_alloc"):
            return
        if int(self.state.get("allocZero") or 0) >= 100:
            return
        st, res = self.req("/api/game/alloc", {"zero": 100})
        if st == 200 and isinstance(res, dict) and not res.get("error"):
            self.log("[ALLOC]", f"{self.label} alokasi -> 100% ZERO", "C")
            self._apply(res)

    # ================================================== FOKUS 2: WITHDRAW
    def _reserve(self):
        """Saldo yang disisakan untuk cadangan upgrade."""
        if not self.cfg.get("auto_wd"):
            return 0.0
        keep = float(self.cfg.get("wd_reserve") or 0)
        if not self.cfg.get("wd_keep_for_upgrade") or \
                not self.cfg.get("auto_upgrade"):
            return keep
        t = self._next_trait()
        if t:
            keep += float(t.get("cost") or 0)
        return keep

    def do_withdraw(self):
        """Tarik saldo ZERO -> FaucetPay (alamat = email akun)."""
        if not self.cfg.get("auto_wd"):
            return
        st = self.state
        if not st.get("payoutsEnabled"):
            return
        if int(st.get("claimIn") or 0) > 0:
            return
        bal = float(st.get("balance") or 0)
        minc = float(st.get("minClaim") or 0)
        if minc <= 0 or bal < minc:
            return
        reserve = self._reserve()
        amount = bal - reserve
        # bulatkan ke bawah supaya cadangan upgrade selamat
        amount = math.floor(amount * 1e8) / 1e8
        if amount < minc:
            # jangan spam: catat menabung paling sering tiap 10 menit
            now = time.time()
            if now - getattr(self, "_save_log_at", 0) > 600:
                self._save_log_at = now
                log("[WD]", f"{self.label} menabung untuk upgrade: "
                            f"{num(bal)} / cadangan {num(reserve)} "
                            f"(min WD {num(minc)})", "D")
            return

        res = self.gated("/api/game/claim/challenge", "/api/game/claim",
                         extra={"amount": None if reserve <= 0 else amount},
                         label="WD", color="G")
        if not res:
            return
        got = res.get("amount")
        self.stats["wd"] += 1
        if DASH:
            DASH.totals["wd"] += 1
        self.log("[WD]",
                 f"💸 {self.label} {num(got)} {self._ticker()} -> FaucetPay "
                 f"({self.cfg.get('email')})", "G")
        self.refresh()

    def _ticker(self):
        return ((self.state.get("site") or {}).get("ticker")
                or self.label)

    # ============================================== pekerjaan harian lain
    def do_faucet(self):
        if not self.cfg.get("auto_faucet"):
            return
        s = self.state
        if not s.get("faucetEnabled") or not s.get("faucetReady"):
            return
        res = self.gated("/api/game/faucet/challenge",
                         "/api/game/faucet/claim",
                         label="faucet", color="G")
        if res:
            self.stats["faucet"] += 1
            if DASH:
                DASH.totals["faucet"] += 1
            self.log("[FAUCET]",
                     f"{self.label} +{num(res.get('zero'))} "
                     f"{self._ticker()} +{res.get('gotZems', 0)} Screws", "G")
            self.refresh()

    def do_spin(self):
        if not self.cfg.get("auto_spin"):
            return
        s = self.state
        if not s.get("spinPending") and not s.get("spinReady"):
            return
        if not s.get("spinPending"):
            st, res = self.req("/api/game/spin", {})
            if st != 200 or not isinstance(res, dict) or res.get("error"):
                if isinstance(res, dict) and res.get("error"):
                    self.log("[~]", f"{self.label} spin: {res.get('error')}", "D")
                return
            self._apply(res)
            if not res.get("spinPending"):
                return
            time.sleep(rnd(1.5, 3.0))
        res = self.gated("/api/game/spin/claim/challenge",
                         "/api/game/spin/claim",
                         label="spin", color="Y")
        if res:
            self.stats["spin"] += 1
            if DASH:
                DASH.totals["spin"] += 1
            self.log("[SPIN]", f"{self.label} +{res.get('prizeZems')} Screws",
                     "Y")
            self.refresh()

    def do_streak(self):
        if not self.cfg.get("auto_streak"):
            return
        if not self.state.get("streakReady"):
            return
        res = self.gated("/api/game/streak/challenge", "/api/game/streak",
                         label="streak", color="Y")
        if res:
            self.stats["streak"] += 1
            if DASH:
                DASH.totals["streak"] += 1
            self.log("[STREAK]",
                     f"{self.label} bonus hari ke-"
                     f"{res.get('streakCount', '?')} "
                     f"(+{res.get('streakNextReward', '?')} Screws)", "Y")
            self.refresh()

    def do_gift(self):
        if not self.cfg.get("auto_gift"):
            return
        if not self.state.get("freeGiftReady"):
            return
        st, res = self.req("/api/game/free-gift", {})
        if st == 200 and isinstance(res, dict) and not res.get("error"):
            self.stats["gift"] += 1
            if DASH:
                DASH.totals["gift"] += 1
            self.log("[GIFT]",
                     f"{self.label} free gift: {num(res.get('zero') or 0)} "
                     f"{self._ticker()} +{res.get('zems', res.get('gotZems', 0))} "
                     f"Screws", "G")
            self._apply(res)
            self.refresh()
        elif isinstance(res, dict) and res.get("error"):
            self.log("[~]", f"{self.label} gift: {res.get('error')}", "D")

    def do_quests(self):
        if not self.cfg.get("auto_quests"):
            return
        for q in list(self.state.get("quests") or []):
            if not (q.get("complete") and not q.get("claimed")):
                continue
            key = q.get("key")
            res = self.gated(f"/api/game/quests/challenge?key={key}",
                             f"/api/game/quests/claim?key={key}",
                             label=f"quest {key}", color="C")
            if res:
                self.stats["quest"] += 1
                if DASH:
                    DASH.totals["quest"] += 1
                self.log("[QUEST]",
                         f"{self.label} misi '{key}' klaim "
                         f"(+{q.get('reward')} Screws)", "C")
                self.refresh()
                time.sleep(rnd(0.8, 1.6))

    # ------------------------------------------------------------ siklus
    def cycle(self, n=0):
        self.cycle_daily(n)
        self.cycle_focus(n)

    # ── PARALEL PER TUGAS (13/12/2026) ─────────────────────────────────
    # Dulu semua tugas jalan berurutan dalam 1 siklus -> faucet menunggu
    # upgrade, spin menunggu quests, dst. Sekarang dipecah jadi 2 thread:
    #   daily : alloc, gift, FAUCET, spin, streak, quests
    #   focus : WD, rig, present, upgrade (urutan reserve tetap)
    def cycle_daily(self, n=0):
        if not self.alive:
            return
        if not self.refresh():
            return
        if not self.alive:
            return
        self.do_alloc()
        # ---- pekerjaan harian (menghasilkan saldo & Screws) ----
        self.do_gift()
        self.do_faucet()
        self.do_spin()
        self.do_streak()
        self.do_quests()

    def cycle_focus(self, n=0):
        if not self.alive:
            return
        # ---- FOKUS: WD + UPGRADE ----
        # Cadangan upgrade > 0 -> WD dulu (tarik surplus di atas cadangan),
        # baru upgrade (memakai cadangannya).  Kalau tidak ada cadangan,
        # kebalikannya: upgrade dulu, WD baru mengambil sisa.
        reserve = self._reserve()
        if reserve > 0:
            self.do_withdraw()
            self.do_rig()
            self.do_present()
            self.do_upgrade()
        else:
            self.do_rig()
            self.do_present()
            self.do_upgrade()
            self.do_withdraw()


# ============================================================ config & lock
def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CFG_FILE):
        try:
            with open(CFG_FILE, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception as e:
            log("[!]", f"config rusak, pakai default: {e}", "R")
    else:
        save_config(cfg)
    if not (cfg.get("email") or "").strip():
        cfg["email"] = EMAIL
    return cfg


def save_config(cfg):
    try:
        with open(CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def acquire_lock():
    if os.path.exists(PID_FILE):
        try:
            old = int(open(PID_FILE).read().strip() or 0)
            if old:
                os.kill(old, 0)
                return old
        except (ValueError, OSError):
            pass
    try:
        with open(PID_FILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    return None


def release_lock():
    try:
        if os.path.exists(PID_FILE):
            if int(open(PID_FILE).read().strip() or 0) == os.getpid():
                os.remove(PID_FILE)
    except Exception:
        pass


# ================================================================ loop
def summary(sites, cfg, panel=False):
    parts = []
    for s in sites:
        st = s.state or {}
        if not st:
            parts.append(f"{s.label}=mati")
            continue
        parts.append(f"{s.label} {num(st.get('balance'))}"
                     f"{'WD✓' if int(st.get('claimIn') or 0) <= 0 else 'WD⏳'}")
    log("===>", " | ".join(parts), "C", panel=panel)
    tot = {k: sum(s.stats[k] for s in sites) for k in sites[0].stats}
    log("===>", "stat: " + " ".join(f"{k}={v}" for k, v in tot.items()),
        "C", panel=panel)


def run(cfg):
    global DASH
    sites = [Site(label, base, cfg) for label, base in SITES]
    DASH = Dash(sites, cfg)

    log("[== ]", "MODE: AUTO-ALL  fokus = AUTO UPGRADE + AUTO WITHDRAW "
                 "(tanpa flag)", "B")
    for s in sites:
        s.start()
        time.sleep(rnd(1.0, 2.5))
    DASH.draw()

    n = 0
    # ── PARALEL (13/12/2026): harian & fokus jalan di thread terpisah ──
    def _bg(tag, fn):
        log("[thread]", f"{tag} mulai (thread sendiri)", "C")
        while True:
            for s in sites:
                if not s.alive:
                    continue
                try:
                    fn(s)
                except Exception as e:
                    log("[!]", f"{tag} {s.label}: {type(e).__name__}: {e}",
                        "R")
            time.sleep(rnd(float(cfg.get("min_sleep") or 1.5),
                           float(cfg.get("max_sleep") or 4.0)))

    threading.Thread(target=_bg, name="sc-daily",
                     args=("daily", lambda s: s.cycle_daily(0)),
                     daemon=True).start()
    threading.Thread(target=_bg, name="sc-focus",
                     args=("focus", lambda s: s.cycle_focus(0)),
                     daemon=True).start()

    while True:
        n += 1
        DASH.rounds = n
        if n % max(1, int(cfg.get("log_every_n") or 20)) == 0:
            # dashboard aktif -> ringkasan hanya masuk file (jangan timpa panel)
            summary(sites, cfg, panel=not (DASH is not None and DASH.active))
        time.sleep(max(5, int(cfg.get("loop_seconds") or 60)))


def main():
    global DASH
    cfg = load_config()
    alive = acquire_lock()
    if alive:
        print(f"[!] Script sudah berjalan (PID {alive}). Hentikan dulu:  "
              f"pkill -f 'scrapper_auto\\.py'")
        return 1
    log("[OK]", f"Config: {CFG_FILE} (tanpa flag, semua di sini)", "G")
    log("[OK]", f"Situs: {', '.join(l for l, _ in SITES)}", "G")
    code = 0
    try:
        run(cfg)
    except KeyboardInterrupt:
        if DASH is not None:
            DASH.active = False
        log("[STOP]", "Dihentikan manual. Saldo & progres tersimpan di server.",
            "Y")
        code = 0
    finally:
        if DASH is not None:
            DASH.active = False
        release_lock()
    return code


if __name__ == "__main__":
    sys.exit(main())
