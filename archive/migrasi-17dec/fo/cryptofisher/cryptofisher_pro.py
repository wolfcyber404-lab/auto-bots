#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
========================================================================
 CryptoFisher PRO  --  https://cryptofisher.online
 Fokus : NAIK LEVEL (EXP)  +  AUTO UPGRADE  +  AUTO WITHDRAW
 ------------------------------------------------------------------------
 TANPA FLAG.  Semua diatur di file:  cf_pro_config.json
   Jalankan :  python3 cryptofisher_pro.py
   Hentikan :  Ctrl+C   atau   pkill -f 'cryptofisher_pro\.py'
   Tampilan :  dashboard live ("dashboard": true di config). Kalau output
               diarahkan ke file (nohup) otomatis jadi log biasa.
 ------------------------------------------------------------------------
 CARA KERJA LEVEL
   * exp akun = jumlah Koin (crypto catch) yang berhasil ditangkap.
   * Mancing biasa / Coast Guard TIDAK memberi EXP (sudah diuji).
   * Maka mesin utama = memancing sebanyak mungkin tanpa berhenti:
       - basket penuh  -> langsung dikosongkan (deposit / jual / recycle)
       - Pro Rod (1 USDT) -> gigitan 4-13 dtk, bukan 10-35 dtk  = ~3x umpan/jam
       - Basket +8 (1 USDT) -> multiplier recycle sampai 51x
   * Semua kenaikan EXP / level dicatat di log.

 AUTO-WD
   * Situs ini TIDAK punya kolom nominal -> penarikan selalu SELURUH saldo.
   * Kebijakan "tabung dulu untuk upgrade":
       - selama ada upgrade yang belum dibeli, saldo ditahan
       - begitu tembus 1.00 USDT -> beli upgrade -> sisa di-WD
       - setelah semua upgrade beres -> WD otomatis tiap kali >= 0.001
   * Ubah "save_for_upgrade": false di config kalau mau WD terus.
========================================================================
"""

import json
import os
import random
import re
import shutil
import sys
import threading
import time
import unicodedata
from datetime import datetime

try:
    import requests
except ImportError:
    sys.exit("[!] Modul 'requests' belum ada. Jalankan:  pip install requests")

BASE = "https://cryptofisher.online"


def _mark_banned(reason):
    """Tulis /tmp/banned.txt -> langkah 'Cek banned & hapus bot' di
    workflow menjalankan .github/ban_off.py: notifikasi Telegram +
    penghapusan bot dari GitHub (workflow + folder + rantai). Sekali tulis."""
    try:
        if not os.path.exists("/tmp/banned.txt"):
            with open("/tmp/banned.txt", "w", encoding="utf-8") as f:
                f.write("cryptofisher.yml|" + str(reason)[:200])
    except OSError:
        pass
HERE = os.path.dirname(os.path.abspath(__file__))
CFG_FILE = os.path.join(HERE, "cf_pro_config.json")
LOG_FILE = os.path.join(HERE, "cryptofisher_pro.log")
PID_FILE = os.path.join(HERE, "cryptofisher_pro.pid")

# Cookie sesi diambil dari environment (GitHub Secrets) — tidak pernah
# ditulis di dalam kode supaya aman di repo public.
SAVED_COOKIE = os.environ.get("CRYPTOFISHER_COOKIE", "")

DEFAULT_CONFIG = {
    "cookie": SAVED_COOKIE,

    # ---------- fokus naik level ----------
    "currency": "USDT",          # umpan/koin target
    "min_cast_delay": 1.2,       # jeda manusiawi setelah satu kail (detik)
    "max_cast_delay": 4.0,
    "auto_recycle": True,
    "auto_deposit_crypto": True,
    "auto_market": True,         # jual ikan yang punya pembeli di P2P market

    # ---------- auto upgrade ----------
    "auto_upgrade": True,
    "max_slots": 48,             # batas maksimal kapasitas basket
    "upgrade_cost": 1.00,        # harga Pro Rod maupun +8 slot

    # ---------- auto withdraw ----------
    "wd_gateway": "faucetpay",
    "wd_email": os.environ.get("FAUCETPAY_EMAIL", ""),
    "wd_currency": "USDT",
    "wd_min": 0.001,             # minimum penarikan $0.001
    "save_for_upgrade": True,    # true = tabung dulu sampai cukup upgrade
    "wd_cooldown_min": 10,       # jarak minimal antar WD (detik = wd_cooldown_min*60)

    # ---------- pendapatan tambahan ----------
    "auto_ptc": True,
    "ptc_every_n": 3,            # cek iklan PTC setiap N ronde
    "auto_transfer_market": True,

    # ---------- teknis ----------
    "log_every_n": 10,
    "dashboard": True,           # tampilan live di terminal (otomatis mati utk file)
    "ptc_quiet": True,           # tidak mencetak "tidak ada iklan baru" tiap kali
    "user_agent": "Mozilla/5.0 (Linux; Android 13; SM-A536B) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
    "http_timeout": 30,
}


# ------------------------------------------------------------------ util
class C:
    G = "\033[92m"; Y = "\033[93m"; R = "\033[91m"
    B = "\033[94m"; C = "\033[96m"; D = "\033[90m"
    W = "\033[97m"; M = "\033[95m"; X = "\033[0m"
    BOLD = "\033[1m"; DIM = "\033[2m"


_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_ZERO_WIDTH = "\u200d\ufe0f\ufeff"
DASH = None          # diisi main() -> tampilan live


def vlen(s):
    """Lebar tampilan (emoji dihitung 2 kolom, ANSI diabaikan)."""
    total = 0
    for ch in _ANSI.sub("", s):
        if ch in _ZERO_WIDTH:
            continue
        total += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return total


def pad(s, width):
    return s + " " * max(0, width - vlen(s))


def bar(ratio, width=20, ok=C.G, mid=C.Y, bad=C.R):
    ratio = max(0.0, min(1.0, float(ratio)))
    filled = int(round(ratio * width))
    col = ok if ratio >= 0.7 else (mid if ratio >= 0.35 else bad)
    return (f"{col}{'█' * filled}{C.D}{'░' * (width - filled)}{C.X}")


def plain_of(s):
    return _ANSI.sub("", s)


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
    else:
        print(f"{C.D}[{ts}]{C.X} {getattr(C, color, '')}{tag}{C.X} {msg}", flush=True)


# ---------------------------------------------- notifikasi Telegram (WD)
def tg_send(text):
    """Kirim pesan Telegram PENTING (mis. WD sukses).

    Token/chat_id diambil dari secrets.env / secrets.txt di folder yang
    sama (file itu di-gitignore — token TIDAK boleh ditulis di file ini,
    repo publik).  Gagal kirim TIDAK PERNAH menjatuhkan bot.
    """
    token = chat = ""
    here = os.path.dirname(os.path.abspath(__file__))
    for fn in ("secrets.env", "secrets.txt"):
        try:
            with open(os.path.join(here, fn), encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("TELEGRAM_BOT_TOKEN="):
                        token = line.split("=", 1)[1].strip().strip('"').strip("'")
                    elif line.startswith("TELEGRAM_CHAT_ID="):
                        chat = line.split("=", 1)[1].strip().strip('"').strip("'")
        except OSError:
            continue
        if token and chat:
            break
    if not token or not chat:
        return False
    # anti-spam: jangan lebih dari 1 pesan / 5 menit
    global _TG_LAST
    if time.time() - _TG_LAST < 300:
        return False
    try:
        import urllib.parse
        import urllib.request
        data = urllib.parse.urlencode({"chat_id": chat,
                                       "text": text}).encode()
        urllib.request.urlopen(
            "https://api.telegram.org/bot%s/sendMessage" % token,
            data, timeout=15).read()
        _TG_LAST = time.time()
        return True
    except Exception as e:
        log("[TG]", f"gagal kirim: {e}", "Y")
        return False


_TG_LAST = 0.0


# ----------------------------------------------------------- dashboard
class Dash:
    """Panel live di terminal. Mati otomatis kalau bukan TTY (nohup/log)."""

    def __init__(self, bot):
        self.bot = bot
        self.events = []          # (warna, teks)
        self.started = time.time()
        self.active = bool(bot.cfg.get("dashboard", True)) and sys.stdout.isatty()
        self._lock = threading.Lock()
        self._beat = None
        if self.active:
            self._start_heartbeat()

    def _start_heartbeat(self):
        """Panel ikut 'hidup' walau tidak ada log baru (uptime berdetak)."""
        def tick():
            while self.active:
                time.sleep(1.0)
                if self.active:
                    self.draw()
        self._beat = threading.Thread(target=tick, daemon=True)
        self._beat.start()

    # ---------------------------------------------------------- data
    def _row(self, label, value, sub=""):
        return (f"{C.D}{label:<9}{C.X}{C.W}{value}{C.X}"
                + (f"  {C.D}·{C.X} {C.Y}{sub}{C.X}" if sub else ""))

    def _bar_row(self, label, ratio, text, width=22):
        return f"{C.D}{label:<9}{C.X}{bar(ratio, width)}  {C.W}{text}{C.X}"

    def _stats(self):
        s = self.bot.stats
        return [
            f"{C.C}🎣{C.X} {s['cast']:<5} {C.G}🪙{C.X} +{s['exp']:<4} "
            f"{C.M}🆙{C.X} {s['levelup']:<4} {C.Y}🛡️{C.X} {s['guard']:<5}",
            f"{C.C}📺{C.X} {s['ptc']:<5} {C.G}🔧{C.X} {s['upgrade']:<5} "
            f"{C.G}💸{C.X} {s['wd']:<5} {C.D}ronde {self.bot.rounds}{C.X}",
        ]

    def _frame(self):
        cols = shutil.get_terminal_size((86, 30)).columns
        w = max(64, min(cols, 96))
        inner = w - 2
        p = self.bot
        st = p.state or {}
        pr = p.profile or {}

        up = time.time() - self.started
        uptime = f"{int(up // 3600):02d}:{int(up % 3600 // 60):02d}:{int(up % 60):02d}"

        cap = int(st.get("capacity") or 0) or 1
        basket = len(st.get("backpack") or [])
        hp = float(st.get("hp") or 0)
        bal = p.balance()
        cost = float(p.cfg.get("upgrade_cost") or 1.0)
        pend = p.next_upgrade_name() if p.upgrades_pending() else "SEMUA UPGRADE BERES ✓"

        out = []

        def border(l, r):
            out.append(f"{C.C}{l}{'─' * inner}{r}{C.X}")

        def row(body, indent=2):
            line = " " * indent + body
            line = line if vlen(line) <= inner else line[:inner - 2] + "…"
            out.append(f"{C.C}│{C.X}{line}{' ' * max(0, inner - vlen(line))}{C.C}│{C.X}")

        def row_split(left, right, indent=2):
            gap = max(1, inner - indent - vlen(left) - vlen(right))
            row(left + " " * gap + right, indent)

        border("╭", "╮")
        row_split(f"{C.C}{C.BOLD}CRYPTO{C.X}{C.G}{C.BOLD}FISHER{C.X} "
                  f"{C.D}▸{C.X} {C.Y}AUTO PRO{C.X}",
                  f"{C.G}●{C.X}{C.D}online{C.X} {C.W}{uptime}{C.X}")
        row_split(f"{C.D}{pr.get('username') or 'tamu'}{C.X} {C.D}·{C.X} "
                  f"{C.W}Lv.{st.get('level')}{C.X} {C.D}·{C.X} {C.C}{p.coin}{C.X} "
                  f"{C.D}·{C.X} {C.D}rol.{p.rounds}{C.X}",
                  f"{C.D}USDT {float(p.balance()):.8f}{C.X}")

        border("├", "┤")
        row(self._row("LEVEL", f"{C.BOLD}{st.get('level')}{C.X}",
                      f"EXP {st.get('exp')} · +{p.stats['exp']} selama sesi"))
        row(self._bar_row("BASKET", basket / cap,
                          f"{basket}/{cap} slot" + (" 🈵 penuh" if basket >= cap else "")))
        row(self._bar_row("ENERGI", hp / 100.0, f"{hp:.0f}/100"))
        row(self._bar_row("TABUNGAN", (bal / cost) if cost else 0,
                          f"${bal:.8f} / ${cost:.2f}"))
        row(f"{C.D}target:{C.X} {C.W}{pend}{C.X}")

        border("├", "┤")
        for s in self._stats():
            row(s)

        border("├", "┤")
        row(f"{C.D}A K T I V I T A S{C.X}", indent=2)
        for txt, _col in self.events[-6:]:
            cut = txt if vlen(txt) <= inner - 4 else txt[:inner - 8] + "…"
            row(f"{C.D}›{C.X} {cut}")
        border("╰", "╯")
        return out, w

    # ---------------------------------------------------------- gambar
    def add(self, text, color="W"):
        self.events.append((text, color))
        del self.events[:-6]

    def draw(self, full=True):
        if not self.active:
            return
        try:
            lines, _ = self._frame()
            with self._lock:
                sys.stdout.write("\033[H\033[2J" + "\n".join(lines) + "\033[J")
                sys.stdout.flush()
        except Exception:
            self.active = False


def rnd(a, b):
    return random.uniform(a, b)


def shut(a, b=None):
    time.sleep(rnd(a, b if b is not None else a))


def load_config():
    """Config dibuat otomatis kalau belum ada -> tidak perlu input apa pun."""
    cfg = dict(DEFAULT_CONFIG)
    if os.path.exists(CFG_FILE):
        try:
            with open(CFG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if not (saved.get("cookie") or "").strip():
                saved["cookie"] = SAVED_COOKIE
            cfg.update(saved)
        except Exception as e:
            log("[!]", f"Config rusak, memakai default: {e}", "R")
    else:
        try:
            with open(CFG_FILE, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2, ensure_ascii=False)
            log("[OK]", f"Config baru dibuat: {CFG_FILE}", "G")
        except Exception:
            pass
    return cfg


# -------------------------------------------------------------- klien
class Pro:
    def __init__(self, cfg):
        self.cfg = cfg
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": cfg["user_agent"],
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "id-ID,id;q=0.9,en;q=0.8",
            "Referer": BASE + "/",
            "Origin": BASE,
            "X-Requested-With": "XMLHttpRequest",
        })
        ck = (cfg.get("cookie") or "").strip()
        if ck:
            if "=" in ck:
                n, _, v = ck.partition("=")
                self.s.cookies.set(n.strip(), v.strip(), domain="cryptofisher.online")
            else:
                self.s.cookies.set("PHPSESSID", ck, domain="cryptofisher.online")

        self.coin = cfg["currency"]
        self.state = {}
        self.profile = {}
        self.market = {}
        self.exp_seen = None
        self.level_seen = None
        self.last_wd = 0.0
        self.stats = {"cast": 0, "exp": 0, "levelup": 0, "ptc": 0,
                      "upgrade": 0, "wd": 0, "guard": 0}
        self._save_logged = 0.0
        self.rounds = 0            # jumlah umpan yang sudah dicoba (untuk panel)
        self._pending = None       # umpan yang belum ditarik: (token, deadline)
        self._guard_streak = 0     # berapa kali guard beruntun (untuk jeda)
        self._ptc_quiet_at = 0.0   # throttling pesan PTC kosong

    # ------------------------------------------------------- dasar
    def _u(self, p):
        return p if p.startswith("http") else BASE + "/" + p.lstrip("/")

    def get(self, p, **kw):
        kw.setdefault("timeout", self.cfg["http_timeout"])
        try:
            r = self.s.get(self._u(p), **kw)
            r.raise_for_status()
            return r
        except Exception as e:
            log("[!]", f"GET {p}: {e}", "R")
            return None

    def post(self, p, data=None, **kw):
        kw.setdefault("timeout", self.cfg["http_timeout"])
        try:
            r = self.s.post(self._u(p), data=data or {}, **kw)
            r.raise_for_status()
            return r
        except Exception as e:
            log("[!]", f"POST {p}: {e}", "R")
            return None

    @staticmethod
    def j(r):
        if r is None:
            return {}
        txt = (getattr(r, "text", "") or "")
        low = txt.lower()
        if "banned" in low or "suspended" in low:
            _mark_banned(f"respons server: {txt[:150]}")
            log("[!]", "AKUN BANNED terdeteksi di respons server", "R")
        try:
            return r.json()
        except Exception:
            return {"_raw": txt[:300]}

    def ajax(self, action, data=None):
        d = dict(data or {})
        d["action"] = action
        return self.j(self.post("ajax.php", d))

    def ajax_get(self, action):
        return self.j(self.get(f"ajax.php?action={action}"))

    # ---------------------------------------------------- sesi & status
    def refresh_state(self):
        d = self.ajax_get("get_state")
        if d.get("success"):
            self.state = d
        return d

    def load_profile(self):
        d = self.ajax_get("get_user_profile")
        if d.get("success"):
            self.profile = d.get("user") or {}
            self._track_progress()
        return d

    def _track_progress(self):
        """Deteksi kenaikan EXP / LEVEL."""
        exp = self.profile.get("exp")
        lvl = self.profile.get("level")
        if self.exp_seen is None:
            self.exp_seen, self.level_seen = exp, lvl
            return
        if exp is not None and exp != self.exp_seen:
            d = (exp or 0) - (self.exp_seen or 0)
            if d > 0:
                self.stats["exp"] += d
                log("[EXP]", f"+{d} EXP -> total {C.W}{exp}{C.X} "
                             f"(level {lvl})", "G")
            self.exp_seen = exp
        if lvl is not None and self.level_seen is not None and lvl > self.level_seen:
            self.stats["levelup"] += 1
            log("[LEVEL]", f"🎉 NAIK LEVEL! {self.level_seen} -> {C.G}{lvl}{C.X}",
                "G")
        if lvl is not None:
            self.level_seen = lvl

    def balance(self, coin=None):
        coin = coin or self.cfg["wd_currency"]
        try:
            return float((self.state.get("balances") or {}).get(coin) or 0)
        except Exception:
            return 0.0

    def ensure_login(self):
        st = {}
        for attempt in range(5):
            st = self.refresh_state()
            if st.get("success"):
                break
            if not st:
                # respons kosong = gagal jaringan (mis. SSL EOF sesaat),
                # BUKAN cookie mati -> retry, jangan langsung keluar
                log("[!]", f"get_state gagal jaringan (percobaan {attempt + 1}/5) - retry 8s", "Y")
                time.sleep(8)
                continue
            break  # respons server nyata (mis. Unauthorized) -> cookie mati
        if not st.get("success"):
            log("[!]", "Cookie sesi tidak valid / kedaluwarsa.", "R")
            log("[!]", "Login di browser -> F12 -> Application -> Cookies -> "
                      "salin PHPSESSID, lalu tempel di cf_pro_config.json", "Y")
            return False
        self.load_profile()
        log("[OK]", f"{C.W}{self.profile.get('username','?')}{C.X} | "
                    f"Lv.{st.get('level')} | EXP {st.get('exp')} | "
                    f"basket {len(st.get('backpack') or [])}/{st.get('capacity')} | "
                    f"USDT {self.balance():.8f}", "G")
        return True

    # --------------------------------------------------- Coast Guard
    def solve_guard(self):
        d = self.ajax_get("get_fishing_captcha")
        if not d.get("success"):
            log("[!]", f"Guard gagal dimuat: {d.get('error') or d}", "R")
            return False
        target = (d.get("target_name") or "").strip().lower()
        opts = d.get("options") or []
        pick = next((o for o in opts
                     if (o.get("name") or "").strip().lower() == target), None)
        if pick is None:
            pick = next((o for o in opts if target and
                         target in (o.get("name") or "").lower()), None)
        if pick is None:
            log("[!]", f"Guard: '{d.get('target_name')}' tak ada di pilihan.", "R")
            return False
        shut(0.7, 1.6)
        r = self.ajax("verify_fishing_captcha",
                      {"token": d["token"], "selected_key": pick["key"]})
        if r.get("kicked"):
            log("[!]", f"Guard GAGAL -> keluar sesi: {r.get('error')}", "R")
            return "kicked"
        if r.get("error"):
            log("[!]", f"Guard error: {r['error']}", "R")
            return False
        self.stats["guard"] += 1
        log("[GUARD]", f"Lolos -> {C.W}{pick['name']}{C.X} "
                       f"({r.get('msg','ok')})", "G")
        return True

    # ------------------------------------------------------ memancing
    def cast(self):
        d = self.ajax("cast_rod", {"currency": self.coin})
        if not d:
            return "net", None
        if d.get("error"):
            e = str(d["error"])
            low = e.lower()
            if e == "bot_check_required" or d.get("captcha_needed"):
                return "guard", e
            if e == "Unauthorized":
                return "unauth", e
            if "basket is full" in low:
                return "full", e
            if "already in the water" in low or "wait for bite" in low:
                return "busy", e
            if "energy" in low or "hp" in low or "exhaust" in low:
                return "energy", e
            return "err", e
        return "ok", d

    # ------------------------------------------------- tarik kail
    def _reel(self, token):
        return self.j(self.post("ajax.php?action=hook_catch",
                                {"currency": self.coin, "token": token}))

    def _finish_reel(self, r):
        """Klasifikasi hasil hook_catch -> dict event."""
        if r.get("success"):
            self._pending = None
            if r.get("type") == "trash":
                nm = r.get("name") or "Trash"
                log("[FISH]", f"Ikan {C.W}{nm}{C.X} -> basket", "Y")
                return {"event": "trash", "name": nm}
            log("[EXP]", f"🪙 Koin {C.G}{r.get('amount')} "
                         f"{r.get('name') or r.get('currency')}{C.X} "
                         f"= +1 EXP", "G")
            self.stats["exp"] += 1
            return {"event": "crypto"}
        if r.get("escaped"):
            self._pending = None
            log("[FISH]", f"Lepas: {r.get('error') or 'escaped'}", "R")
            return {"event": "escaped"}
        if r.get("error"):
            low = str(r["error"]).lower()
            if any(k in low for k in ("bot", "captcha", "inspect", "verification",
                                      "security token", "automated")):
                self._pending = None
                return {"event": "guard", "detail": r["error"]}
            if "basket is full" in low:
                self._pending = None
                return {"event": "full"}
            if "energy" in low or "hp" in low:
                self._pending = None
                return {"event": "energy", "detail": r["error"]}
            log("[!]", f"Reel: {r['error']}", "R")
            return {"event": "error"}
        return {"event": "unknown"}

    def fish_once(self):
        st, data = self.cast()

        # -- kail ternyata masih di air (mis. hook sebelumnya gagal jaringan)
        if st == "busy":
            if self._pending:
                token, deadline = self._pending
                if time.time() < deadline:
                    time.sleep(deadline - time.time())
                r = self._reel(token)
                if r.get("success") or r.get("escaped"):
                    log("[~]", "Menarik umpan yang tertinggal...", "Y")
                    return self._finish_reel(r)
                self._pending = None
            # tunggu server melepas kail lama sebelum melempar lagi
            wait = rnd(6.0, 12.0)
            log("[~]", f"Kail masih di air, menunggu {wait:.0f}s sebelum lempar ulang", "D")
            time.sleep(wait)
            return {"event": "wait"}

        if st in ("guard", "unauth", "full", "energy"):
            return {"event": st, "detail": data}
        if st != "ok":
            log("[!]", f"Cast gagal: {data}", "R")
            return {"event": "error"}

        token = data.get("token") or ""
        try:
            delay = float(data.get("delay") or 10)
        except Exception:
            delay = 10.0
        # simpan supaya bisa dipungut kembali kalau hook gagal
        self._pending = (token, time.time() + delay + 6.0)

        # gigitan buka setelah `delay`, jendela 5 detik -> jangan telat
        time.sleep(delay + min(rnd(0.4, 1.8), 4.0))
        return self._finish_reel(self._reel(token))

    # -------------------------------------------------------- basket
    def _buy_index(self):
        idx = {}
        try:
            m = self.j(self.get("market_engine.php?action=get_market_data"))
            if not m.get("success"):
                return idx
            self.market = m
            me = m.get("user_id")
            for o in m.get("buy_orders") or []:
                if o.get("status") == "active" and o.get("user_id") != me:
                    idx.setdefault(o.get("fish_name"), []).append(o)
        except Exception:
            pass
        return idx

    def process_basket(self):
        st = self.refresh_state()
        if not st.get("success"):
            return 0
        items = st.get("backpack") or []
        if not items:
            return 0

        log("[BASKET]", f"Kosongkan {len(items)}/{st.get('capacity')} slot...", "B")
        buy = self._buy_index() if self.cfg["auto_market"] else {}
        n = 0
        for it in list(items):
            iid = it.get("id")
            name = it.get("item_name") or "?"
            itype = (it.get("item_type") or "").lower()
            try:
                amt = float(it.get("amount") or 0)
            except Exception:
                amt = 0.0

            if itype == "crypto" and self.cfg["auto_deposit_crypto"]:
                r = self.ajax("deposit_crypto", {"item_id": iid})
                if r.get("error"):
                    log("[!]", f"Deposit {name}: {r['error']}", "R")
                else:
                    log("[DEPOSIT]", f"{C.G}{name} {amt:.8f}{C.X} -> balance", "G")
                    n += 1
            elif self.cfg["auto_market"] and name in buy and buy[name]:
                order = buy[name][0]
                r = self.j(self.post("market_engine.php", {
                    "action": "fulfill_buy_order",
                    "order_id": order["id"],
                    "item_id": iid,
                }))
                if r.get("error"):
                    log("[!]", f"Market {name}: {r['error']}", "R")
                else:
                    log("[MARKET]", f"{C.G}{name}{C.X} terjual @ "
                                    f"{order.get('price_usdt')} USDT", "G")
                    buy[name].pop(0)
                    n += 1
            elif self.cfg["auto_recycle"]:
                r = self.ajax("discard_item", {"item_id": iid})
                if r.get("error"):
                    log("[!]", f"Recycle {name}: {r['error']}", "R")
                elif amt > 0:
                    log("[RECYCLE]", f"{name} -> {C.G}+{amt:.8f} USDT{C.X}", "G")
                    n += 1
                else:
                    log("[TRASH]", f"{name} dibuang", "D")
                    n += 1
            shut(0.2, 0.6)

        if n:
            self.refresh_state()
        return n

    def basket_full(self):
        cap = int(self.state.get("capacity") or 0)
        n = len(self.state.get("backpack") or [])
        return bool(cap and n >= cap)

    # ---------------------------------------------------------- PTC
    def ptc_sweep(self):
        if not self.cfg.get("auto_ptc"):
            return 0
        d = self.j(self.get("ptc_engine.php?action=get_ptc_data"))
        if not d.get("success"):
            if d.get("error") == "Unauthorized":
                return -1
            return 0
        ads = [a for a in (d.get("available_ads") or [])
               if int(a.get("is_viewed") or 0) == 0
               and int(a.get("is_own") or 0) == 0]
        if not ads:
            if not self.cfg.get("ptc_quiet") or time.time() - self._ptc_quiet_at > 900:
                self._ptc_quiet_at = time.time()
                log("[PTC]", "Tidak ada iklan baru.", "D")
            return 0
        log("[PTC]", f"{len(ads)} iklan siap ditonton.", "C")
        got = 0
        for ad in ads:
            if self._ptc_one(ad) < 0:
                return -1
            got += 1
            shut(1.5, 3.5)
        self.stats["ptc"] += got
        return got

    def _ptc_one(self, ad):
        ad_id = ad.get("id")
        page = self.get(f"view_ad.php?id={ad_id}")
        if page is None:
            return 0
        html = page.text or ""
        if "Please log in to view advertisements" in html:
            log("[!]", "Sesi tidak valid untuk PTC.", "R")
            return -1
        dur = 10
        m = re.search(r"const\s+totalDuration\s*=\s*(\d+)", html)
        if m:
            dur = int(m.group(1))
        else:
            m = re.search(r"let\s+timeLeft\s*=\s*(\d+)", html)
            if m:
                dur = int(m.group(1))
        log("[PTC]", f"Menonton #{ad_id} '{(ad.get('title') or '')[:36]}' ({dur}s)",
            "C")
        time.sleep(dur + rnd(0.5, 1.5))

        cap = self.j(self.get("ptc_engine.php?action=get_captcha"))
        if not cap.get("success"):
            return 0
        tgt = cap.get("target_icon")
        opts = cap.get("options") or []
        pick = next((o for o in opts if o.get("icon") == tgt), None)
        if pick is None:
            tn = (cap.get("target_name") or "").strip().lower()
            pick = next((o for o in opts
                         if (o.get("name") or "").strip().lower() == tn), None)
        if pick is None:
            return 0
        shut(0.5, 1.4)
        r = self.j(self.post("ptc_engine.php", {
            "action": "verify_view", "ad_id": ad_id,
            "token": cap["token"], "selected_fish": pick["name"],
        }))
        if r.get("success"):
            log("[PTC]", f"#{ad_id} OK -> {C.G}+{r.get('reward')} USDT{C.X}", "G")
            return 1
        log("[PTC]", f"#{ad_id} gagal: {r.get('error')}", "R")
        return 0

    # ------------------------------------------------ market -> utama
    def market_to_main(self):
        if not self.cfg.get("auto_transfer_market"):
            return 0.0
        m = self.j(self.get("market_engine.php?action=get_market_data"))
        if not m.get("success"):
            return 0.0
        self.market = m
        try:
            bal = float(m.get("market_balance") or 0)
        except Exception:
            bal = 0.0
        if bal <= 0:
            return 0.0
        r = self.j(self.post("market_engine.php", {
            "action": "transfer_to_main_balance", "amount": f"{bal:.8f}"}))
        if r.get("error"):
            log("[MARKET]", f"Pindah saldo: {r['error']}", "Y")
            return 0.0
        log("[MARKET]", f"Market -> utama {C.G}{bal:.8f} USDT{C.X}", "G")
        self.refresh_state()
        return bal

    # -------------------------------------------------------- UPGRADE
    def upgrades_pending(self):
        if not self.cfg.get("auto_upgrade"):
            return False
        if not self.state.get("has_pro_rod"):
            return True
        cap = int(self.state.get("capacity") or 0)
        return cap < int(self.cfg.get("max_slots") or 48)

    def next_upgrade_name(self):
        if not self.state.get("has_pro_rod"):
            return "Carbon Pro Spinning Rod (umpan cepat 4-13 dtk)"
        cap = int(self.state.get("capacity") or 0)
        return f"Slot basket +8 ({cap} -> {min(cap + 8, self.cfg.get('max_slots', 48))})"

    def maybe_upgrade(self):
        """Beli Pro Rod / perluas basket memakai saldo. return True kalau beli."""
        if not self.upgrades_pending():
            return False
        cost = float(self.cfg.get("upgrade_cost") or 1.0)
        bal = self.balance()
        if bal < cost:
            if time.time() - self._save_logged > 180:   # log tiap 3 menit saja
                self._save_logged = time.time()
                log("[SAVE]", f"Tabungan upgrade {C.W}{bal:.4f}/{cost:.2f} USDT"
                              f"{C.X} -> butuh {self.next_upgrade_name()}", "B")
            return False

        if not self.state.get("has_pro_rod"):
            r = self.ajax("buy_rod_balance")
            if r.get("error"):
                log("[!]", f"Beli Pro Rod: {r['error']}", "R")
                return False
            log("[UPGRADE]", f"🎣 {C.G}PRO ROD TERBELI!{C.X} gigitan 4-13 dtk "
                             f"({r.get('msg') or '-'})", "G")
        else:
            r = self.ajax("upgrade_backpack")
            if r.get("error"):
                log("[!]", f"Perluas basket: {r['error']}", "R")
                return False
            cap = int(self.state.get("capacity") or 0) + 8
            log("[UPGRADE]", f"🧺 {C.G}SLOT BASKET +8 -> {cap}{C.X} "
                             f"({r.get('msg') or '-'})", "G")

        self.stats["upgrade"] += 1
        self.refresh_state()
        self.load_profile()
        shut(1.0, 2.0)
        return True

    # -------------------------------------------------------- WITHDRAW
    def maybe_withdraw(self):
        """Penarikan = SELURUH saldo (situs tidak punya kolom nominal)."""
        coin = self.cfg.get("wd_currency") or "USDT"
        email = (self.cfg.get("wd_email") or "").strip()
        if not email:
            return False
        bal = self.balance(coin)
        wmin = float(self.cfg.get("wd_min") or 0.001)
        cost = float(self.cfg.get("upgrade_cost") or 1.0)

        saving = bool(self.cfg.get("save_for_upgrade")) and self.upgrades_pending()

        if saving:
            # masih menabung -> hanya tarik kalau sisa setelah beli upgrade
            if bal < cost:
                return False
            if self.maybe_upgrade():
                bal = self.balance(coin)
            if bal < wmin:
                return False
        elif bal < wmin:
            return False

        gap = time.time() - self.last_wd
        cd = float(self.cfg.get("wd_cooldown_min") or 10) * 60
        if gap < cd:
            return False

        r = self.ajax("withdraw", {"currency": coin,
                                   "gateway": self.cfg.get("wd_gateway") or "faucetpay",
                                   "address": email})
        if r.get("error"):
            log("[WD]", f"{coin} {bal:.8f}: {r['error']}", "Y")
            return False
        self.last_wd = time.time()
        self.stats["wd"] += 1
        log("[WD]", f"💸 {C.G}{r.get('msg') or 'Withdraw terkirim'}{C.X} "
                   f"({coin} {bal:.8f} -> {email})", "G")
        # notifikasi Telegram (permintaan user 13/12: minta info WD)
        tg_send("💰 *CryptoFisher WD BERHASIL*\n"
                f"{coin} {bal:.8f} → `{email}`\n"
                f"{(r.get('msg') or 'terkirim ke FaucetPay')}")
        self.refresh_state()
        return True

    # ------------------------------------------------------- ringkasan
    def summary(self):
        st = self.refresh_state()
        if not st.get("success"):
            return
        try:
            self.load_profile()
        except Exception:
            pass
        bals = st.get("balances") or {}
        parts = [f"{k}={float(v):.8f}" for k, v in sorted(bals.items())
                 if float(v or 0) > 0]
        pend = self.next_upgrade_name() if self.upgrades_pending() else "SELESAI"
        log("===>", f"Lv.{st.get('level')} EXP {st.get('exp')} | "
                    f"basket {len(st.get('backpack') or [])}/{st.get('capacity')} | "
                    f"USDT {self.balance():.8f} | upgrade: {pend} | "
                    f"{' | '.join(parts) if parts else 'saldo 0'}", "C", panel=False)
        log("===>", f"stat: cast={self.stats['cast']} exp=+{self.stats['exp']} "
                    f"levelup={self.stats['levelup']} ptc={self.stats['ptc']} "
                    f"upgrade={self.stats['upgrade']} wd={self.stats['wd']} "
                    f"guard={self.stats['guard']}", "C", panel=False)


# ----------------------------------------------------------- loop utama
def run(cfg):
    global DASH
    p = Pro(cfg)
    DASH = Dash(p)
    if not p.ensure_login():
        return 1
    DASH.draw()

    log("[== ]", "MODE: NAIK LEVEL + AUTO UPGRADE + AUTO WD (tanpa flag)", "B")

    n = 0
    while True:
        n += 1

        # ---- 1. jaga sesi ----
        if not p.state:
            if not p.ensure_login():
                time.sleep(20)
                continue

        # ---- 2. basket penuh -> proses supaya memancing tak berhenti ----
        if p.basket_full():
            p.process_basket()
            shut(0.6, 1.4)

        # ---- 3. MESIN LEVEL: satu umpan ----
        res = p.fish_once()
        ev = res.get("event")

        if ev == "guard":
            ok = p.solve_guard()
            if ok == "kicked":
                shut(5.0, 15.0)
                if not p.ensure_login():
                    time.sleep(30)
                continue
            if ok:
                p._guard_streak += 1
                # makin sering diminta inspeksi, makin panjang jeda -> kelihatan manusiawi
                extra = min(10.0, p._guard_streak * 0.8)
                shut(1.2 + extra, 2.5 + extra * 1.5)
            else:
                shut(4.0, 8.0)
            continue
        if ev == "unauth":
            if not p.ensure_login():
                time.sleep(30)
            continue
        if ev == "full":
            p.process_basket()
            shut(0.8, 1.6)
            continue
        if ev == "wait":
            p.rounds = n
            continue
        if ev == "energy":
            log("[HP]", f"Energi: {res.get('detail') or 'habis'} -> tunggu regen",
                "Y")
            p.ajax("claim_hp_chest")
            time.sleep(60)
            continue
        if ev == "error":
            shut(3.0, 6.0)
            continue

        if ev in ("crypto", "trash"):
            p.stats["cast"] += 1
            p._guard_streak = 0
            p.rounds = n
            p.refresh_state()          # jaga status basket selalu akurat
        shut(cfg["min_cast_delay"], cfg["max_cast_delay"])

        # ---- 4. pendapatan tambahan + upgrade + WD ----
        if n % max(1, int(cfg.get("ptc_every_n") or 3)) == 0:
            got = p.ptc_sweep()
            if got == -1:
                if not p.ensure_login():
                    time.sleep(30)
                continue
            p.market_to_main()
            p.maybe_upgrade()
            p.maybe_withdraw()

        # ---- 5. sesekali coba chest energi + laporan ----
        if n % 40 == 0:
            p.ajax("claim_hp_chest")
        if n % int(cfg.get("log_every_n") or 10) == 0:
            p.summary()

    return 0


def _acquire_lock():
    """Satu instance saja - dua bot berebut kail = error 'already in the water'."""
    if os.path.exists(PID_FILE):
        try:
            old = int(open(PID_FILE).read().strip() or 0)
            if old:
                os.kill(old, 0)
                return old          # proses lama masih hidup
        except (ValueError, OSError):
            pass
    try:
        with open(PID_FILE, "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))
    except Exception:
        pass
    return None


def _release_lock():
    try:
        if os.path.exists(PID_FILE):
            if int(open(PID_FILE).read().strip() or 0) == os.getpid():
                os.remove(PID_FILE)
    except Exception:
        pass


def main():
    global DASH
    cfg = load_config()
    alive = _acquire_lock()
    if alive:
        print(f"[!] Bot sudah berjalan (PID {alive}). Hentikan dulu dengan:  "
              f"pkill -f 'cryptofisher_pro\\.py'")
        return 1
    log("[OK]", f"Config: {CFG_FILE} (tanpa flag, semua di sini)", "G")
    code = 0
    try:
        code = run(cfg)
    except KeyboardInterrupt:
        if DASH is not None:
            DASH.active = False
        log("[STOP]", "Dihentikan manual. Saldo & progres tersimpan di situs.", "Y")
        code = 0
    finally:
        if DASH is not None:
            DASH.active = False
        _release_lock()
    return code


if __name__ == "__main__":
    sys.exit(main())
