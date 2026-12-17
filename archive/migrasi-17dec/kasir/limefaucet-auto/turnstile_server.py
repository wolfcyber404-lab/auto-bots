#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""turnstile_server.py — server Turnstile LOKAL untuk limefaucet-auto.

Meniru protokol api.waryono.my.id (in.php / res.php / balance.php) supaya
bot tinggal menunjuk  SKB_BASE=http://127.0.0.1:8787  tanpa perubahan lain.

Token dibuat oleh Chromium (Playwright) DI HALAMAN limefaucet.com sehingga:
  * hostname & action cocok persis dengan konfigurasi widget situs, dan
  * IP pembuat token = IP bot (siteverify remoteip selalu cocok).

Pemakaian:
    python turnstile_server.py            # jalan terus (port 8787)
    python turnstile_server.py --test     # solve sekali lalu keluar

Catatan: import Playwright dibuat MALAS (di dalam fungsi) supaya file ini
bisa di-compile/diimpor mesin tanpa Playwright terpasang.
"""
import argparse
import json
import logging
import os
import queue
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# trawl_captcha.py tinggal di root deploy (mis. C:\Users\sshuser) supaya bisa
# diimpor dari folder bot mana pun tanpa salinan ganda.
_DEPLOY_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _DEPLOY_ROOT not in sys.path:
    sys.path.insert(0, _DEPLOY_ROOT)

# TS_HOST=0.0.0.0 -> terjangkau dari FO/APOTIK lewat LAN/Tailscale
# (bypass_chain.py: opsi GRATIS kedua setelah TRAWL). Default tetap loopback
# untuk kompatibilitas lama.
HOST = os.environ.get("TS_HOST", "127.0.0.1")
PORT = int(os.environ.get("TS_PORT", "8787"))
SITE = "https://limefaucet.com"
SITEKEY_FALLBACK = "0x4AAAAAAD_JMYUykdNqm47T"   # dari /api/config
# UA sengaja TIDAK didefinisikan/dipaksa: UA buatan (mis. Chrome/131 pada
# Chromium 159) membuat Sec-CH-UA tidak cocok → Turnstile error 600010.
SOLVE_TIMEOUT = 60.0      # detik menunggu token
TASK_TTL = 900.0          # detik simpan hasil sebelum dibuang
LAUNCH_ARGS = ["--disable-blink-features=AutomationControlled",
               "--no-first-run",
               "--no-default-browser-check"]

log = logging.getLogger("ts")

TASKS = {}                # id -> {state, token, err, at}
TASKS_LOCK = threading.Lock()
JOBS = queue.Queue()      # (tid, sitekey, pageurl, action)


# ---------------------------------------------------------------------------
# Status tugas
# ---------------------------------------------------------------------------

def _task_gc() -> None:
    dead = [k for k, v in TASKS.items() if time.time() - v["at"] > TASK_TTL]
    for k in dead:
        TASKS.pop(k, None)


def _task_new() -> str:
    tid = uuid.uuid4().hex[:20]
    with TASKS_LOCK:
        _task_gc()
        TASKS[tid] = {"state": "processing", "token": None,
                      "err": None, "at": time.time()}
    return tid


def _task_set(tid: str, **kw) -> None:
    with TASKS_LOCK:
        t = TASKS.get(tid)
        if t:
            t.update(kw)
            t["at"] = time.time()


# ---------------------------------------------------------------------------
# Solver Playwright (satu thread saja — browser dipakai bergantian)
# ---------------------------------------------------------------------------

def _same_site(url: str) -> bool:
    try:
        host = urlparse(url).netloc.lower()
    except Exception:  # noqa: BLE001
        return False
    return host == "limefaucet.com" or host.endswith(".limefaucet.com")


def _human_click(page, cx: float, cy: float) -> None:
    """Klik dengan gerakan mouse ala manusia (bukan lompatan langsung)."""
    page.mouse.move(cx - 180, cy + 120, steps=12)
    time.sleep(0.35)
    page.mouse.move(cx - 60, cy + 30, steps=14)
    time.sleep(0.25)
    page.mouse.move(cx, cy, steps=8)
    time.sleep(0.4)
    page.mouse.click(cx, cy)


def _click_widget(page) -> bool:
    """Klik kotak centang Turnstile (posisi kiri-tengah widget).

    Iframe Cloudflare ada di dalam shadow DOM sehingga querySelectorAll
    biasa tidak menemukannya; pakai locator Playwright (tembus shadow DOM),
    lalu jatuhkan ke koordinat elemen widget kita sebagai cadangan.
    """
    try:
        fr = page.frame_locator("iframe[src*='challenges.cloudflare.com']").first
        el = fr.locator("input[type=checkbox], body").first
        box = el.bounding_box(timeout=2500)
        if box and box.get("width"):
            _human_click(page, box["x"] + 20, box["y"] + box["height"] / 2)
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        box = page.locator("#__local_ts").bounding_box(timeout=2500)
        if box:
            _human_click(page, box["x"] + 20, box["y"] + 33)
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _solve(browser, sitekey: str, pageurl: str, action: str) -> str:
    # UA TIDAK dipaksa: UA buatan (mis. Chrome/131 di Chromium 159)
    # membuat Sec-CH-UA tidak cocok → Turnstile error 600010 (bot).
    ctx = browser.new_context(
        locale="en-US",
        viewport={"width": 1366, "height": 768},
        extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
    )
    ctx.add_init_script(
        "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
    page = ctx.new_page()
    try:
        target = pageurl or f"{SITE}/daily"
        page.goto(target, wait_until="domcontentloaded", timeout=40000)

        # API Turnstile dimuat oleh aplikasi saat widget dipasang; bila belum
        # ada (mis. halaman tidak menampilkan widget), suntik sendiri.
        page.evaluate("""() => new Promise((res, rej) => {
            if (window.turnstile) return res();
            const t = setTimeout(
                () => rej(new Error('api.js turnstile timeout')), 15000);
            const s = document.createElement('script');
            s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js'
                    + '?render=explicit';
            s.onload  = () => { clearTimeout(t); res(); };
            s.onerror = () => { clearTimeout(t);
                                rej(new Error('api.js turnstile gagal')); };
            document.head.appendChild(s);
        })""")

        # Pasang widget; token disimpan di window.__ts supaya bisa dipoll
        # sambil sesekali mengklik (Turnstile interaktif).
        page.evaluate("""(a) => {
            window.__ts = {token: null, err: null, nerr: 0};
            const el = document.createElement('div');
            el.id = '__local_ts';
            el.style.cssText = 'position:fixed;top:8px;left:8px;'
                + 'z-index:2147483647;width:300px;height:65px;'
                + 'background:#fff;';
            (document.body || document.documentElement).appendChild(el);
            const opt = {
                sitekey: a.sitekey,
                theme: 'auto',
                callback:     (t) => { window.__ts.token = t; },
                'error-callback': (e) => {
                    window.__ts.err = String(e);
                    window.__ts.nerr += 1;
                },
                'expired-callback': () => {}
            };
            if (a.action) opt.action = a.action;
            try { window.turnstile.render(el, opt); }
            catch (e) { window.__ts.err = String(e); }
        }""", {"sitekey": sitekey, "action": action or None})

        deadline = time.time() + SOLVE_TIMEOUT
        clicks = 0
        next_click = time.time() + 4
        last_err = None
        while time.time() < deadline:
            st = page.evaluate("() => window.__ts")
            if st and st.get("token"):
                return str(st["token"])
            if st and st.get("err") and str(st["err"]) != last_err:
                last_err = str(st["err"])
                # 600* / 300* = retryable (Turnstile sendiri yang retry);
                # jangan langsung menyerah — terus pantau sampai timeout.
                log.warning("error-callback turnstile: %s", last_err)
                next_click = time.time() + 3
            if clicks < 4 and time.time() >= next_click:
                if _click_widget(page):
                    clicks += 1
                next_click = time.time() + 6
            time.sleep(0.4)
        raise RuntimeError(
            f"timeout {int(SOLVE_TIMEOUT)}s menunggu token"
            + (f" (error terakhir: {last_err})" if last_err else ""))
    finally:
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass


def _solve_trawl(sitekey: str, pageurl: str, action: str) -> str:
    """Selesaikan Turnstile lewat TRAWL (port 8191) — jalur UTAMA.

    TRAWL membuka halaman pada hostname pageurl sehingga sitekey+hostname+
    IP cocok dengan kebutuhan siteverify. Bila TRAWL gagal, lempar exception
    agar solver_loop bisa jatuh ke cadangan Playwright.
    """
    import trawl_captcha

    # pageurl dari pemanggil dipercaya: sitekey ikut dibawa pemanggil,
    # jadi hostname harus mengikuti pageurl (bukan dipaksa ke SITE).
    url = pageurl or f"{SITE}/daily"
    tok = trawl_captcha.solve_turnstile(
        url, sitekey=sitekey or SITEKEY_FALLBACK,
        action=action or None, timeout=int(SOLVE_TIMEOUT), tag="lime")
    if not tok:
        raise RuntimeError("TRAWL gagal: "
                           + (trawl_captcha.LAST_ERROR or "tanpa token"))
    return tok

def _launch_configs():
    """Urutan konfigurasi browser: yang paling "manusiawi" dulu.

    Temuan nyata (2026-12-05): Chromium bawaan Playwright → Turnstile
    error 600010 (bot behavior detected), sedangkan Microsoft Edge asli
    headed + UA default → TOKEN DALAM BEBERAPA DETIK. Jadi Edge headed
    menjadi pilihan utama; sisanya hanya cadangan kalau Edge tidak ada.
    """
    ch = os.environ.get("TS_CHANNEL", "msedge")
    hl = os.environ.get("TS_HEADLESS", "0") == "1"
    first = {"channel": None if ch in ("", "-", "bawaan") else ch,
             "headless": hl}
    out = [first]
    for c in ({"channel": "msedge", "headless": False},
              {"channel": "chrome", "headless": False},
              {"channel": None, "headless": False},
              {"channel": None, "headless": True}):
        if c not in out:
            out.append(c)
    return out


def _launch(pw):
    last = None
    for cfg in _launch_configs():
        kw = {"headless": cfg["headless"], "args": LAUNCH_ARGS}
        if cfg["channel"]:
            kw["channel"] = cfg["channel"]
        try:
            b = pw.chromium.launch(**kw)
            log.info("browser siap: channel=%s headless=%s",
                     cfg["channel"] or "bawaan-playwright", cfg["headless"])
            return b
        except Exception as exc:  # noqa: BLE001
            last = exc
            log.warning("launch %s gagal: %s", cfg, str(exc)[:160])
    raise RuntimeError(f"semua konfigurasi browser gagal: {last}")


def solver_loop() -> None:
    """Antrian job -> token. TRAWL jadi jalur utama; Playwright cadangan.

    Browser Playwright TIDAK diluncurkan di awal: hanya bila TRAWL gagal,
    sehingga kasus normal tidak memakan RAM browser tambahan.
    """
    from playwright.sync_api import sync_playwright  # import malas

    pw = None
    browser = None

    def ensure_browser():
        nonlocal pw, browser
        if browser is not None and browser.is_connected():
            return browser
        if pw is None:
            pw = sync_playwright().start()
        browser = _launch(pw)
        log.info("browser cadangan siap: %s", browser.version)
        return browser

    while True:
        tid, sitekey, pageurl, action = JOBS.get()

        # ---- jalur UTAMA: TRAWL ----
        try:
            token = _solve_trawl(sitekey, pageurl, action)
            _task_set(tid, state="ready", token=token)
            log.info("solve OK via TRAWL action=%s len=%d",
                     action or "-", len(token))
            continue
        except Exception as exc:  # noqa: BLE001
            log.warning("TRAWL gagal action=%s: %s -> cadangan Playwright",
                        action or "-", str(exc)[:200])

        # ---- cadangan: Playwright ----
        err = None
        try:
            ensure_browser()
            token = _solve(browser, sitekey, pageurl, action)
            _task_set(tid, state="ready", token=token)
            log.info("solve OK via Playwright action=%s len=%d",
                     action or "-", len(token))
            continue
        except Exception as exc:  # noqa: BLE001
            err = str(exc)[:300]
            log.warning("cadangan Playwright gagal action=%s: %s",
                        action or "-", exc)

        if browser is not None and browser.is_connected():
            _task_set(tid, state="error", err=err)
            continue

        # Browser mati -> lahirkan ulang, coba sekali lagi.
        try:
            if browser is not None:
                browser.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            ensure_browser()
            token = _solve(browser, sitekey, pageurl, action)
            _task_set(tid, state="ready", token=token)
            log.info("solve OK setelah restart browser len=%d", len(token))
        except Exception as exc2:  # noqa: BLE001
            log.error("solve tetap gagal: %s", exc2)
            _task_set(tid, state="error", err=str(exc2)[:300])


# ---------------------------------------------------------------------------
# HTTP — protokol mirip api.waryono.my.id
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: A003
        log.debug("http " + fmt, *args)

    def _json(self, obj) -> None:
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        path = u.path.rstrip("/") or "/"

        if path.endswith("balance.php") or path == "/balance":
            # Solver lokal = gratis → saldo besar supaya anggaran tak menghalangi.
            self._json({"status": 1, "balance": 999999})

        elif path.endswith("res.php") or path == "/res":
            tid = q.get("id", "")
            with TASKS_LOCK:
                t = TASKS.get(tid)
            if not t:
                self._json({"status": 0, "request": "TASK_TIDAK_DIKENAL"})
            elif t["state"] == "ready":
                self._json({"status": 1, "request": t["token"]})
            elif t["state"] == "error":
                self._json({"status": 0, "request": t["err"] or "GAGAL"})
            else:
                self._json({"status": 0, "request": "CAPCHA_NOT_READY"})

        elif path in ("/", "/health"):
            with TASKS_LOCK:
                proses = sum(1 for v in TASKS.values()
                             if v["state"] == "processing")
            self._json({"status": 1, "service": "turnstile-lokal",
                        "antrian": JOBS.qsize(), "proses": proses})

        else:
            self._json({"status": 0, "request": "endpoint tak dikenal"})

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            data = json.loads(raw.decode("utf-8", "replace") or "{}")
        except Exception:  # noqa: BLE001
            data = {}
        if not isinstance(data, dict):
            data = {}
        # Kompatibilitas: isi query string juga boleh jadi sumber parameter.
        for k, v in parse_qs(urlparse(self.path).query).items():
            data.setdefault(k, v[0])

        path = urlparse(self.path).path.rstrip("/")
        if path.endswith("in.php") or path == "/in":
            methods = str(data.get("methods") or "turnstile")
            if methods != "turnstile":
                self._json({"status": 0,
                            "request": "UNSOLVABLE: server lokal hanya "
                                       "melayani method turnstile"})
                return
            sitekey = str(data.get("sitekey") or SITEKEY_FALLBACK)
            pageurl = str(data.get("pageurl") or data.get("domain") or "")
            action = str(data.get("action") or "")
            tid = _task_new()
            JOBS.put((tid, sitekey, pageurl, action))
            self._json({"status": 1, "request": tid})
        else:
            self._json({"status": 0, "request": "endpoint tak dikenal"})


# ---------------------------------------------------------------------------

def main() -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--test", action="store_true",
                    help="solve sekali (action=daily_bonus) lalu keluar")
    args = ap.parse_args()

    if args.test:
        # Uji jalur UTAMA (TRAWL) dulu; Playwright hanya bila TRAWL gagal.
        try:
            tok = _solve_trawl(SITEKEY_FALLBACK, f"{SITE}/daily", "daily_bonus")
            print(f"TOKEN(via TRAWL) len={len(tok)} head={tok[:60]}")
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"TRAWL gagal: {exc} -> uji Playwright")
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = _launch(pw)
            tok = _solve(browser, SITEKEY_FALLBACK, f"{SITE}/daily",
                         "daily_bonus")
            browser.close()
        print(f"TOKEN(via Playwright) len={len(tok)} head={tok[:60]}")
        return 0

    threading.Thread(target=solver_loop, daemon=True).start()
    srv = ThreadingHTTPServer((HOST, args.port), Handler)
    log.info("server turnstile lokal di http://%s:%d", HOST, args.port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
