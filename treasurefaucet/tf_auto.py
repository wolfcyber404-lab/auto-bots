#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Treasurefaucet autoclaim — roll PEPE tiap 120 detik di GitHub Actions.

Mekanisme situs (FAAS, seperti gingerfaucet tapi sesi & captcha berbeda):
  - login FaucetPay OAuth; sesi = cookie faas_session
  - captcha = Cloudflare Turnstile (sitekey 0x4AAAAAAGNvFtj1Ab-cJ4sc)
  - POST /claim body = hanya captcha_token (form tidak punya field lain;
    game "strike chest" murni di klien, server tidak menerimanya)
  - roll dihitung SERVER: base 50 PEPE, tier 100/120/140/150 (ekspektasi ~111)
  - interval 120 detik, dihitung di klien (API tak punya next_claim_at)
  - 429 = cooldown yang belum lewat ATAU limit harian

Strategi: satu browser headful (Xvfb) dipakai terus. Tiap siklus: buka `/`,
klik PLAY GAME (buka dialog captcha), tunggu token Turnstile (auto-pass dulu,
baru klik checkbox kalau perlu), POST /claim lewat fetch di page (cookie
ikut). Token dipakai sekali lalu halaman dimuat ulang untuk siklus berikut.
"""

import calendar
import glob
import json
import os
import random
import re
import signal
import subprocess
import sys
import threading
import time

import requests

BASE = "https://treasurefaucet.site"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36")
TOKEN_WAIT_AUTO = 18      # detik tunggu auto-pass tanpa klik
TOKEN_WAIT_TOTAL = 75     # detik total per upaya token
CLAIM_JITTER = (2.0, 9.0)

SESSION = ""
_stop = threading.Event()
_state = {"claims": 0, "balance": "?", "claim_errors": 0, "claim_rl": 0,
          "last_claim_at": 0.0, "last": "-"}


def log(msg):
    print(f"{time.strftime('%H:%M:%S')}  {msg}", flush=True)


# --------------------------------------------------------------------------
# Sesi & config
# --------------------------------------------------------------------------
def load_session():
    """faas_session dari config.env (diisi GitHub Secret, bukan dari git)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.env")
    sess = ""
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            m = re.match(r'^\s*FAAS_SESSION\s*=\s*"?([^"\n]+)"?\s*$', line)
            if m:
                sess = m.group(1).strip()
    return os.environ.get("TF_FAAS_SESSION", "").strip() or sess


def api(path, timeout=25):
    return requests.get(BASE + path,
                        cookies={"faas_session": SESSION},
                        headers={"User-Agent": UA}, timeout=timeout)


def refresh_status():
    """-> dict status | None. Pakai /api/faucet-status (ada ratelimit & roll)."""
    try:
        r = api("/api/faucet-status")
        if r.status_code != 200:
            log(f"faucet-status HTTP {r.status_code}")
            return None
        d = r.json()
        _state["balance"] = f"{d.get('balance', '?')} {d.get('currency', '')}".strip()
        return {
            "enabled": d.get("enabled", True),
            "interval": int(d.get("interval_seconds", 120) or 120),
            "ratelimit": d.get("ratelimit"),
        }
    except Exception as e:
        log(f"status error: {str(e)[:140]}")
        return None


def refresh_login():
    """Cek login lewat /api/session -> (ok, nama)."""
    try:
        r = api("/api/session")
        if r.status_code != 200:
            return False, f"HTTP {r.status_code}"
        d = r.json()
        return bool(d.get("logged_in")), d.get("name", "?")
    except Exception as e:
        return False, str(e)[:80]


# --------------------------------------------------------------------------
# Browser (pola terbukti gingerfaucet: headful + Xvfb + stealth)
# --------------------------------------------------------------------------
STEALTH = r"""
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
window.chrome = window.chrome || {runtime: {}, loadTimes: function(){}, csi: function(){}};
Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
// JANGAN override navigator.platform: UA Linux + platform Win32 = mismatch
// (sinyal bot). Biarkan apa adanya.
"""


def _chrome_version():
    """Versi Chrome aktual -> str, atau None."""
    import subprocess as _sp
    try:
        out = _sp.check_output([_find_chrome(), "--version"],
                               stderr=_sp.DEVNULL, text=True, timeout=30)
        m = re.search(r"(\d+)\.(\d+)\.(\d+)", out)
        return m.group(0) if m else None
    except Exception:
        return None


def _user_agent():
    """UA yang KONSISTEN dengan browser + OS sebenarnya.

    Sebelumnya UA Windows Chrome/133 dipaksa di Chromium Linux 159 ->
    mismatch 26 versi -> Turnstile error 600010 (bot behavior detected).
    """
    ver = _chrome_version()
    if ver:
        major = ver.split(".")[0]
        return (f"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                f"(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36")
    return ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36")


def _ensure_node_env():
    if os.environ.get("PLAYWRIGHT_NODEJS_PATH"):
        return
    import shutil
    for cand in ("/data/data/com.termux/files/usr/bin/node",
                 shutil.which("node")):
        if cand and os.path.exists(cand):
            os.environ["PLAYWRIGHT_NODEJS_PATH"] = cand
            return


def _find_chrome():
    hits = sorted(glob.glob(os.path.expanduser(
        "~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome")))
    if hits:
        return hits[-1]
    raise RuntimeError("chromium tidak ditemukan — jalankan "
                       "`python -m playwright install chromium`")


def _display_alive():
    return os.path.exists("/tmp/.X11-unix/X99")


def _ensure_display():
    if os.environ.get("DISPLAY") and _display_alive():
        return None
    if not _display_alive():
        try:
            os.unlink("/tmp/.X99-lock")
        except FileNotFoundError:
            pass
    xvfb = subprocess.Popen(
        ["Xvfb", ":99", "-screen", "0", "1366x768x24", "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.environ["DISPLAY"] = ":99"
    time.sleep(1.5)
    log(f"Xvfb :99 dipasang (pid {xvfb.pid})")
    return xvfb


class Claimer:
    """Satu browser Chromium untuk banyak siklus klaim."""

    def __init__(self):
        self._xvfb = None
        self._pw = None
        self._browser = None
        self._ctx = None
        self._page = None
        self.last_amount = None

    # ---- lifecycle ------------------------------------------------------
    def start(self):
        _ensure_node_env()
        self._xvfb = _ensure_display()
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._launch()

    def _launch(self):
        self._browser = self._pw.chromium.launch(
            executable_path=_find_chrome(),
            headless=False,
            args=[
                "--no-sandbox",
                "--disable-blink-features=AutomationControlled",
                # brunhild.challenges.cloudflare.com HANYA punya AAAA (IPv6).
                # Runner GitHub & mesin lokal tanpa IPv6 -> ERR_NAME_NOT_RESOLVED
                # -> challenge Turnstile gagal (error-callback). Paksa IPv4.
                # (2606:4700::6812:1092 -> 104.18.16.146, anycast Cloudflare)
                "--host-resolver-rules="
                "MAP brunhild.challenges.cloudflare.com 104.18.16.146",
                # Chrome 137+ memblokir SwiftShader utk WebGL -> Three.js gagal
                # -> chestReady=false -> dialog tak pernah terbuka.
                "--enable-unsafe-swiftshader",
                "--ignore-gpu-blocklist",
                "--enable-webgl",
            ],
            ignore_default_args=["--enable-automation"],
        )
        self._ctx = self._browser.new_context(
            viewport={"width": 1366, "height": 768},
            locale="en-US",
            # konsisten dgn IP runner (Azure/AS) -> jangan klaim Asia/Jakarta
            timezone_id="UTC",
            user_agent=_user_agent(),
        )
        self._ctx.add_init_script(STEALTH)
        self._ctx.add_cookies([{
            "name": "faas_session", "value": SESSION,
            "domain": "treasurefaucet.site", "path": "/",
        }])
        self._page = self._ctx.new_page()
        # diagnosis: permintaan gagal ke Cloudflare + error console
        self._page.on("requestfailed", lambda r: log(
            f"req gagal: {r.url[:110]} ({r.failure})")
            if "cloudflare" in r.url else None)
        self._page.on("console", lambda m: log(
            f"console: {m.text[:160]}")
            if m.type == "error" and "cloudflare" in m.text.lower() else None)
        log(f"browser siap ({os.path.basename(os.path.dirname(_find_chrome()))})")

    def stop(self):
        for obj in ("_browser", "_ctx"):
            try:
                if getattr(self, obj, None):
                    getattr(self, obj).close()
            except Exception:
                pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        try:
            if self._xvfb:
                self._xvfb.terminate()
                for _ in range(20):
                    if not _display_alive():
                        break
                    time.sleep(0.2)
        except Exception:
            pass
        self._xvfb = self._browser = self._ctx = self._page = None

    def relaunch(self):
        log("Relaunch browser...")
        try:
            self.stop()
        except Exception:
            pass
        time.sleep(2)
        self.start()

    # ---- token Turnstile ------------------------------------------------
    def _read_token(self):
        return self._page.evaluate("""() => {
            const a = document.querySelector('input[name="captcha_token"]');
            const b = document.querySelector('input[name="cf-turnstile-response"]');
            const c = document.querySelector('textarea[name="captcha_token"]');
            return (a && a.value) || (b && b.value) || (c && c.value) || '';
        }""") or ""

    def _click_checkbox(self):
        """Klik checkbox widget — pilih widget yang benar-benar terlihat."""
        try:
            for sel in ("#tf-manual", ".cf-turnstile"):
                for tw in self._page.query_selector_all(sel):
                    try:
                        bb = tw.bounding_box()
                    except Exception:
                        continue
                    if not bb or bb["width"] < 50 or bb["height"] < 30:
                        continue  # widget tersembunyi (di dalam dialog tertutup)
                    x, y = bb["x"] + 30, bb["y"] + bb["height"] / 2
                    self._page.mouse.move(x - 110, y - 55, steps=14)
                    time.sleep(0.3)
                    self._page.mouse.click(x, y)
                    log(f"klik checkbox Turnstile ({sel} @ {int(x)},{int(y)})")
                    return True
            return False
        except Exception as e:
            log(f"klik checkbox gagal: {str(e)[:100]}")
            return False

    def _quiet_page(self):
        """Matikan loop render game 3D + iklan supaya main thread lega.

        Three.js me-render terus-menerus di atas software WebGL (llvmpipe)
        -> CPU runner habis -> main thread tak responsif -> page.evaluate()
        dan mouse.click() Playwright menggantung berpuluh-puluh menit.
        Caranya: rekam semua id rAF sesudah patch, lalu cancel semuanya.
        """
        try:
            self._page.evaluate("""() => {
                if (window.__tf_quiet) return;
                window.__tf_quiet = true;
                const ids = new Set();
                const orig = window.requestAnimationFrame.bind(window);
                window.requestAnimationFrame = cb => {
                    const id = orig(cb); ids.add(id); return id;
                };
                setTimeout(() => {
                    ids.forEach(id => {
                        try { window.cancelAnimationFrame(id); } catch (e) {}
                    });
                    ids.clear();
                    document.querySelectorAll('canvas').forEach(c => {
                        try { c.remove(); } catch (e) {}
                    });
                    // iklan (bukan turnstile) — hemat CPU & memori
                    document.querySelectorAll(
                        'iframe:not([src*="challenges.cloudflare"])'
                    ).forEach(f => { try { f.remove(); } catch (e) {} });
                }, 400);
            }""")
            log("halaman dibisukan (loop 3D + iklan dimatikan)")
        except Exception as e:
            log(f"bisukan halaman gagal: {str(e)[:90]}")

    def _widget_info(self):
        """Diagnostik: apakah widget benar-benar ter-render & terlihat."""
        try:
            return self._page.evaluate("""() => {
                const e = document.getElementById('tf-manual');
                if (!e) return null;
                const r = e.getBoundingClientRect();
                return {w: Math.round(r.width), h: Math.round(r.height),
                        iframes: e.querySelectorAll('iframe').length,
                        html: e.innerHTML.length};
            }""")
        except Exception:
            return None

    def _token_manual(self):
        """Jalur utama: render Turnstile langsung di halaman (tanpa dialog).

        Dialog captcha hanya terbuka kalau vault 3D (Three.js) sudah siap
        (chestReady) — di CI sering gagal/lama. Game 3D murni di sisi klien;
        server hanya memvalidasi captcha_token, jadi render widget sendiri
        dengan sitekey yang sama di origin yang sama sah.
        """
        page = self._page
        try:
            page.wait_for_function("() => !!window.turnstile", timeout=20000)
        except Exception:
            log("window.turnstile tidak muncul")
            return ""
        try:
            page.evaluate("""() => {
                window.__tf_token = '';
                window.__tf_err = 0;
                if (document.getElementById('tf-manual')) return;
                const d = document.createElement('div');
                d.id = 'tf-manual';
                d.className = 'cf-turnstile';
                d.style.cssText = 'position:fixed;left:8px;bottom:8px;' +
                    'z-index:2147483647;background:#fff;padding:6px;' +
                    'border:1px solid #ccc;border-radius:6px;';
                document.body.appendChild(d);
                window.turnstile.render(d, {
                    sitekey: '0x4AAAAAAGNvFtj1Ab-cJ4sc',
                    callback: t => { window.__tf_token = t; },
                    'error-callback': c => {
                        window.__tf_err = 1;
                        window.__tf_errcode = String(c || '?');
                    },
                    'expired-callback': () => {},
                });
            }""")
        except Exception as e:
            log(f"render Turnstile manual gagal: {str(e)[:120]}")
            return ""
        time.sleep(1.5)
        info = self._widget_info()
        log(f"widget: {info}")

        t0 = time.time()
        clicked = False
        last_err = ""
        resets = 0
        last_ping = -999
        while time.time() - t0 < TOKEN_WAIT_TOTAL and not _stop.is_set():
            el = int(time.time() - t0)
            try:
                tok, err, ecode = page.evaluate(
                    "() => [window.__tf_token || '', window.__tf_err || 0,"
                    " window.__tf_errcode || '']")
            except Exception as e:
                log(f"evaluate gagal @{el}s: {str(e)[:110]}")
                return ""
            if tok:
                return tok
            if err and ecode != last_err:
                last_err = ecode
                log(f"Turnstile error-callback: kode={ecode} "
                    "(auto-retry, lanjut tunggu)")
            # progres tiap 15 dtk supaya terlihat di log
            if el - last_ping >= 15:
                last_ping = el
                st = self._widget_info()
                log(f"  [{el}s] token=0 err={err or '-'} widget={st}")
            # 600010 = bot behavior detected -> Turnstile auto-retry tiap 8 dtk.
            # Jangan menyerah di error pertama: reset widget secara eksplisit
            # tiap ~20 dtk supaya challenge dijalankan ulang dari awal.
            if err and time.time() - t0 > 20 * (resets + 1) and resets < 4:
                resets += 1
                try:
                    page.evaluate("""() => {
                        const el = document.getElementById('tf-manual');
                        if (!el || !window.turnstile) return;
                        window.__tf_err = 0;
                        window.__tf_errcode = '';
                        window.turnstile.reset(el);
                    }""")
                    log(f"turnstile.reset() ke-{resets}")
                except Exception:
                    pass
            if not clicked and time.time() - t0 > 15:
                clicked = self._click_checkbox()
            time.sleep(1)
        if last_err:
            log(f"token gagal setelah {TOKEN_WAIT_TOTAL}s "
                f"(error terakhir={last_err})")
        return ""

    def _open_dialog(self):
        """Buka dialog captcha. Cepat-gagal kalau vault belum siap (CI)."""
        page = self._page
        # Tombol cuma aktif kalau chestReady. Kalau label "Preparing Vault"
        # / disabled -> jangan buang waktu klik (pasti gagal).
        try:
            state = page.evaluate("""() => {
                const b = document.getElementById('play-game');
                if (!b) return {found: false};
                const s = b.querySelector('strong');
                return {found: true, disabled: !!b.disabled,
                        label: (s ? s.textContent : b.textContent || '').trim()};
            }""")
        except Exception as e:
            log(f"cek tombol PLAY gagal: {str(e)[:80]}")
            return False
        if not state.get("found"):
            log("tombol PLAY GAME tidak ada")
            return False
        if state.get("disabled") or "play" not in (state.get("label") or "").lower():
            log(f"vault belum siap (label={state.get('label')!r}, "
                f"disabled={state.get('disabled')}) -> lewati dialog")
            return False
        try:
            page.get_by_role("button", name=re.compile(r"play game", re.I)).click(
                timeout=6000)
        except Exception as e:
            log(f"klik PLAY GAME gagal: {str(e)[:90]}")
            return False
        # dialog = <dialog open>
        try:
            page.wait_for_function(
                "() => { const d = document.querySelector('#captcha-modal, dialog[open]');"
                " return !!d && (d.open === undefined || d.open); }", timeout=8000)
            return True
        except Exception:
            # dialog mungkin sudah terbuka sejak awal
            return bool(page.evaluate(
                "() => { const d = document.querySelector('dialog[open]');"
                " return !!d; }"))

    def _get_token(self):
        """Dapatkan token Turnstile segar. -> str ('' = gagal)."""
        # jalur utama: render langsung (tanpa butuh vault 3D / dialog)
        tok = self._token_manual()
        if tok:
            return tok

        page = self._page
        log("jalur manual gagal -> coba dialog resmi")
        t0 = time.time()
        clicked = False
        # fase 1: tunggu auto-pass tanpa klik
        while time.time() - t0 < TOKEN_WAIT_AUTO and not _stop.is_set():
            tok = self._read_token()
            if tok:
                return tok
            time.sleep(1)
        # fase 2: klik checkbox, lalu tunggu sampai total TOKEN_WAIT_TOTAL
        if not clicked:
            clicked = self._click_checkbox()
        while time.time() - t0 < TOKEN_WAIT_TOTAL and not _stop.is_set():
            tok = self._read_token()
            if tok:
                return tok
            time.sleep(1)
        # fase 3: satu percobaan segar via tombol reload widget
        try:
            btn = page.query_selector("#captcha-reload")
            if btn and btn.is_visible():
                btn.click()
                log("klik 'Try a fresh verification'")
                time.sleep(2)
                self._click_checkbox()
                while time.time() - t0 < TOKEN_WAIT_TOTAL + 40 and not _stop.is_set():
                    tok = self._read_token()
                    if tok:
                        return tok
                    time.sleep(1)
        except Exception:
            pass
        return ""

    # ---- submit ---------------------------------------------------------
    def attempt(self):
        """-> 'paid' | 'ratelimited' | 'cooldown' | 'notoken' | 'expired' | 'error'"""
        page = self._page
        try:
            page.goto(BASE + "/", wait_until="domcontentloaded", timeout=45000)
        except Exception as e:
            log(f"goto error: {str(e)[:140]}")
            return "error"

        # matikan loop 3D sebelum apa pun -> main thread lega (anti menggantung)
        self._quiet_page()

        # dialog opsional — jalur render langsung tidak membutuhkannya
        if not self._open_dialog():
            log("dialog captcha tidak terbuka (lanjut jalur render langsung)")

        token = self._get_token()
        if not token:
            log("token Turnstile tidak didapat")
            return "notoken"
        _state["last"] = f"token {len(token)}ch"
        log(f"TOKEN didapat ({len(token)} char)")

        js = """async (tok) => {
            const body = new URLSearchParams();
            body.set('captcha_token', tok);
            try {
                const r = await fetch('/claim', {method:'POST', credentials:'same-origin',
                    headers:{'Content-Type':'application/x-www-form-urlencoded'}, body});
                return {status: r.status, text: (await r.text()).slice(0,600)};
            } catch (e) { return {status: 0, text: String(e)}; }
        }"""
        try:
            res = page.evaluate(js, token)
        except Exception as e:
            log(f"submit error: {str(e)[:140]}")
            return "error"

        status, txt = res.get("status", 0), res.get("text", "")
        log(f"Claim HTTP {status}: {txt[:250]}")

        if status == 200:
            try:
                data = json.loads(txt)
            except Exception:
                data = None
            if data and data.get("success") is True and data.get("amount") is not None:
                self.last_amount = f"{data.get('amount')} {data.get('currency', '')}"
                return "paid"
            return "error"

        if status == 429:
            return "ratelimited"
        if status == 401:
            return "expired"
        if status == 400:
            log("token ditolak situs — coba token baru di siklus berikut")
            return "notoken"
        return "error"


# --------------------------------------------------------------------------
# Loop utama
# --------------------------------------------------------------------------
def main():
    global SESSION

    def on_sig(_s, _f):
        log("Signal diterima — berhenti dengan sopan...")
        _stop.set()

    signal.signal(signal.SIGTERM, on_sig)
    signal.signal(signal.SIGINT, on_sig)

    SESSION = load_session()
    if not SESSION:
        sys.exit("FAAS_SESSION kosong — isi config.env atau Secret TF_FAAS_SESSION")

    dur = int(os.environ.get("RUN_DURATION", "18600") or 18600)
    t_end = time.time() + dur

    log("=" * 56)
    log("Treasurefaucet auto mulai")
    log(f"  session: {SESSION[:16]}...")
    log(f"  durasi  : {dur}s")
    log("=" * 56)

    ok, name = refresh_login()
    st = refresh_status()
    if ok:
        log(f"Login OK: {name} | balance {_state['balance']}")
    else:
        log(f"PERINGATAN: login tidak terbaca ({name}) — token tetap dicoba")

    interval = (st or {}).get("interval", 120)

    claimer = Claimer()
    claimer.start()

    failures = 0
    while not _stop.is_set() and time.time() < t_end:
        cycle_t0 = time.time()

        # ---- status & cooldown lokal --------------------------------
        st = refresh_status()
        if st:
            interval = st["interval"]
            if not st.get("enabled", True):
                log("claim disabled oleh situs — tunggu 10 menit")
                _stop.wait(600)
                continue

        elapsed = time.time() - _state["last_claim_at"] if _state["last_claim_at"] else None
        wait = 0
        if elapsed is not None and elapsed < interval:
            wait = int(interval - elapsed + random.uniform(*CLAIM_JITTER))
        if wait > 0:
            log(f"Menunggu {wait}s (balance={_state['balance']}, "
                f"claims={_state['claims']})")
            _stop.wait(wait)
            if _stop.is_set() or time.time() >= t_end:
                break

        # ---- solve + submit ------------------------------------------
        try:
            result = claimer.attempt()
        except Exception as e:
            log(f"Attempt error: {str(e)[:200]}")
            result = "error"
            try:
                claimer.relaunch()
            except Exception as e2:
                log(f"Relaunch gagal: {e2}")
                _stop.wait(20)
                continue

        if result == "paid":
            _state["claims"] += 1
            _state["claim_rl"] = 0
            _state["last_claim_at"] = time.time()
            failures = 0
            amt = claimer.last_amount or ""
            log(f"SUDAH MASUK KE FAUCETPAY #{_state['claims']} +{amt}")
            _state["last"] = f"+{amt}"
        elif result == "ratelimited":
            # 429: masih cooldown biasa ATAU limit harian. Bedakan:
            sejak = (time.time() - _state["last_claim_at"]) if _state["last_claim_at"] else 10**9
            if sejak < interval + 60 and _state["last_claim_at"]:
                # baru klaim < interval+60 dtk lalu -> kemungkinan cooldown
                sisa = int(interval + 30 - sejak + random.uniform(*CLAIM_JITTER))
                log(f"429 saat masih cooldown -> tunggu {max(sisa, 15)}s")
                _stop.wait(max(sisa, 15))
                continue
            rl = _state["claim_rl"] + 1
            _state["claim_rl"] = rl
            if rl >= 8:
                now = time.time()
                next_mid = now - (now % 86400) + 86400
                sleep_s = min(max(next_mid - now + 60, 600), 6 * 3600)
                log(f"Klaim 429 x{rl} (limit harian) -> tidur "
                    f"{sleep_s/3600:.1f} jam (sampai pergantian hari UTC)")
            else:
                sleep_s = 1800
                log(f"Klaim 429 (ke-{rl}) -> jeda {sleep_s//60} menit, "
                    "tak menghitung sebagai error")
            _stop.wait(sleep_s)
            continue
        elif result == "notoken":
            failures += 1
            _state["claim_errors"] += 1
            log(f"token gagal ({failures} berturut)")
            if failures >= 3:
                log("3x gagal token -> relaunch browser")
                failures = 0
                try:
                    claimer.relaunch()
                except Exception as e2:
                    log(f"Relaunch gagal: {e2}")
            _stop.wait(30)
            continue
        elif result == "expired":
            log("SESI KEDALUWARSA — perbarui TF_FAAS_SESSION di Secret!")
            _stop.set()
            break
        else:  # error
            failures += 1
            _state["claim_errors"] += 1
            if failures >= 3:
                log(f"{failures} error berturut -> relaunch browser")
                failures = 0
                try:
                    claimer.relaunch()
                except Exception as e2:
                    log(f"Relaunch gagal: {e2}")
            _stop.wait(20)
            continue

        # ---- jeda ke siklus berikutnya -------------------------------
        used = time.time() - cycle_t0
        gap = max(interval - used, 15) + random.uniform(*CLAIM_JITTER)
        if gap > 5:
            log(f"Menunggu {int(gap)}s (balance={_state['balance']}, "
                f"claims={_state['claims']})")
            _stop.wait(gap)

    # ---- berhenti ------------------------------------------------------
    try:
        claimer.stop()
    except Exception:
        pass
    log("Claim loop berhenti.")
    log(f"ringkasan: claims={_state['claims']} errors={_state['claim_errors']} "
        f"balance={_state['balance']}")


if __name__ == "__main__":
    main()
