#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
faucetjems_auto.py — auto-claim https://faucetjems.top/
=========================================================
Config-only (tanpa CLI flags). Jalankan lewat run.sh (Linux/Xvfb)
atau run_pc.bat (Windows):

    ./run.sh

Fakta situs (Des 2026):
  - Bayar 0.0002 USDT/klaim, langsung ke FaucetPay, cooldown 60 detik
  - Login = OAuth FaucetPay (sekali, sesi disimpan di cookies.json)
  - Captcha = Cloudflare Turnstile (widget di dalam #claim-form)
  - POST /claim -> JSON {success, amount, currency}
  - Rate limit situs: 0.5 USDT / 720 detik (global, bukan per user)

Alur klaim:
  1. cek /api/session -> kalau tidak login, jalankan OAuth otomatis
     (isi form FaucetPay + klik Authorize, seperti pf_oauth.py)
  2. baca countdown #countdown[data-next] -> kalau belum waktunya, tunggu
  3. solve Turnstile: TRAWL dulu (port 8191, token segar per klaim),
     fallback klik widget (bounding_box, resep cffaucet)
  4. submit #claim-form lewat fetch di dalam halaman (FormData apa adanya,
     jadi field csrf ikut terkirim) -> parse respons
  5. state disimpan di bot_state.json (klaim total + total USDT)

Turnstile: setiap klaim token baru (widget di-reset dulu). Token lama
tidak bisa dipakai 2x -> kalau input masih berisi token lama setelah
reset gagal, klaim berikutnya akan gagal validasi server.
"""

import json
import os
import re
import logging
import time
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

import notify  # Telegram event-driven (anti-flood: notify.MIN_GAP=60s)

# ============================ CONFIG ============================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(BASE_DIR, "cookies.json")   # Playwright storage_state
STATE_FILE = os.path.join(BASE_DIR, "bot_state.json")
LOG_FILE = os.path.join(BASE_DIR, "bot.log")
FAIL_SHOT = os.path.join(BASE_DIR, "login_fail.png")

BASE_URL = "https://faucetjems.top"

# Akun FaucetPay untuk login OAuth otomatis (sekali saja, lalu sesi awet)
FP_EMAIL = "wolfcyber404@gmail.com"
FP_PASS = "REDACTED"

# Chrome harus memetakan subdomain Turnstile yang AAAA-only (mesin ini
# tanpa IPv6) — aturan yang sama dengan cffaucet, terbukti di 2 mesin.
DNS_RULES = ("--host-resolver-rules="
             "MAP *.challenges.cloudflare.com 104.18.16.146, "
             "MAP *.dnstest.challenges.cloudflare.com 104.18.16.146, "
             "MAP *.cloudflarecaptcha.com 172.65.171.109, "
             "MAP *.dnstest.dev 104.18.6.197")
CHROME_ARGS = ["--no-sandbox", "--disable-blink-features=AutomationControlled",
               DNS_RULES]
VIEWPORT = {"width": 1366, "height": 900}

CLAIM_SLACK = 4        # detik tambahan setelah countdown habis
POLL_SEC = 5           # jeda antar pengecekan
LOGIN_WAIT = 240       # detik maksimum proses OAuth
NOTIFY_EVERY = 30      # notifikasi progress tiap N klaim (30 x 0.0002 = 0.006 USDT)
SOLVE_TIMEOUT = 90     # detik maksimum solve Turnstile
RUN_MINUTES = 0        # 0 = tanpa batas; >0 = berhenti setelah N menit (uji coba)
# ===============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()],
)
log = logging.info

APPROVE_HINTS = ("authorize", "approve", "allow", "continue", "confirm",
                 "grant", "accept")


# ----------------------------- state -----------------------------
def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    with open(STATE_FILE, "w") as f:
        json.dump(st, f, indent=1)


# ----------------------------- bot -------------------------------
class FaucetJemsBot:
    def __init__(self):
        self.state = load_state()
        self.state.setdefault("next_claim", 0)
        self.state.setdefault("claims_total", 0)
        self.state.setdefault("usdt_total", 0.0)
        self.state.setdefault("interval", 60)
        self.pw = None
        self.browser = None
        self.ctx = None
        self.page = None

    # ---------- lifecycle ----------
    def start(self):
        self.pw = sync_playwright().start()
        # Headless memicu Turnstile 600010 (bot behavior) -> wajib headed
        # (di bawah Xvfb di Linux / session tersembunyi di Windows).
        self.browser = self.pw.chromium.launch(headless=False,
                                               args=CHROME_ARGS)
        storage = COOKIE_FILE if os.path.isfile(COOKIE_FILE) else None
        self.ctx = self.browser.new_context(
            viewport=VIEWPORT, locale="en-US", storage_state=storage)
        self.page = self.ctx.new_page()
        log("browser siap (storage: %s)", "ada" if storage else "baru")

    def stop(self):
        try:
            if self.browser:
                self.browser.close()
            if self.pw:
                self.pw.stop()
        except Exception:
            pass

    def save_cookies(self):
        try:
            self.ctx.storage_state(path=COOKIE_FILE)
            log("cookies disimpan (%s)", COOKIE_FILE)
        except Exception as e:
            log("simpan cookies gagal: %s", str(e)[:100])

    def goto(self, path, tries=3):
        for i in range(tries):
            try:
                self.page.goto(BASE_URL + path, wait_until="domcontentloaded",
                               timeout=45000)
                self.page.wait_for_timeout(800)
                return True
            except Exception as e:
                log("goto %s gagal (%s) coba %d", path, str(e)[:80], i + 1)
                self.page.wait_for_timeout(2000)
        return False

    def api_session(self):
        try:
            r = self.ctx.request.get(BASE_URL + "/api/session")
            if r.ok:
                return r.json()
        except Exception as e:
            log("api/session gagal: %s", str(e)[:80])
        return {}

    # ---------- login OAuth FaucetPay ----------
    def login(self):
        """OAuth otomatis: isi form FaucetPay -> Authorize -> sesi tersimpan.

        Pola diambil dari pf_oauth.py (terbukti untuk pulsefaucet)."""
        log("mulai login OAuth FaucetPay...")
        if not self.goto("/auth/login?provider=faucetpay"):
            return False
        deadline = time.time() + LOGIN_WAIT
        submitted = approved = banner_done = False
        while time.time() < deadline:
            # cek sesi di tiap putaran — begitu callback selesai, langsung
            # ketahuan tanpa perlu nebak-nebak bentuk redirect-nya
            sess = self.api_session()
            if sess.get("logged_in"):
                self.save_cookies()
                log("login SUKSES (user: %s)", sess.get("user") or "?")
                return True

            url = self.page.url
            host = urlparse(url).netloc.lower()
            path = urlparse(url).path

            # 1b) tutup banner cookie FaucetPay (jangan ketuker approve)
            if "faucetpay.io" in host and not banner_done:
                for sel in ("button:has-text('Reject')",
                            "button:has-text('Accept analytics')"):
                    try:
                        el = self.page.locator(sel).first
                        if el.count() and el.is_visible():
                            el.click()
                            banner_done = True
                            log("banner cookie ditutup")
                            break
                    except Exception:
                        pass

            # 2) halaman login FaucetPay -> isi form
            if "faucetpay.io" in host and not submitted:
                try:
                    if (self.page.locator("#email").count()
                            and self.page.locator("#email").first.is_visible()):
                        self.page.fill("#email", FP_EMAIL)
                        self.page.fill("#password", FP_PASS)
                        self.page.click("button[type=submit]")
                        submitted = True
                        log("form FaucetPay diisi & disubmit")
                        self.page.wait_for_timeout(2500)
                        continue
                except Exception as e:
                    log("fill login gagal: %s", str(e)[:120])
                # halaman "Sign in to continue" -> klik Sign in dulu
                if "faucetpay.io" in host:
                    for sel in ("a:has-text('Sign in')",
                                "button:has-text('Sign in')"):
                        try:
                            btn = self.page.locator(sel).first
                            if btn.count() and btn.is_visible():
                                btn.click()
                                log("klik 'Sign in' via %s", sel)
                                self.page.wait_for_timeout(2500)
                                break
                        except Exception:
                            continue

            # 3) halaman OAuth authorize -> klik tombol approve via JS
            if "faucetpay.io" in host and ("oauth" in path
                                           or "authorize" in path
                                           or "oauth" in url):
                self.page.wait_for_timeout(1200)
                if not approved:
                    clicked = self.page.evaluate(
                        """(hints) => {
                          const b=[...document.querySelectorAll('button,a')]
                            .find(e=>hints.some(h=>
                              new RegExp('^\\\\s*'+h+'\\\\s*$','i')
                                .test(e.innerText.trim())));
                          if(b){ b.click(); return b.innerText.trim(); }
                          return '';
                        }""", list(APPROVE_HINTS))
                    if clicked:
                        approved = True
                        log("klik tombol OAuth: %r", clicked)
                        self.page.wait_for_timeout(3000)
                        continue

            # 4) pesan error login (captcha / salah password / 2FA)
            try:
                err = self.page.locator(
                    "[role=alert], .text-red, [class*=error]")
                for i in range(min(err.count(), 3)):
                    t = err.nth(i).inner_text().strip()
                    if t and len(t) < 200:
                        log("pesan halaman: %s", t)
                        break
            except Exception:
                pass

            self.page.wait_for_timeout(1500)

        log("login TIMEOUT (%ds) — url akhir=%s", LOGIN_WAIT, self.page.url[:120])
        try:
            self.page.screenshot(path=FAIL_SHOT)
            log("screenshot -> %s", FAIL_SHOT)
        except Exception:
            pass
        return False

    def ensure_login(self):
        sess = self.api_session()
        if sess.get("logged_in"):
            return True
        log("belum login / sesi habis -> OAuth")
        if self.login():
            return True
        notify.send("❌ FaucetJems: login FaucetPay GAGAL di bot — "
                    "cek bot.log / login_fail.png", force=True)
        return False

    # ---------- Turnstile ----------
    def _trawl_turnstile(self, sitekey, timeout=SOLVE_TIMEOUT):
        """Jalur GRATIS: token dibuat TRAWL (port 8191) lalu disuntik.

        Token terikat sitekey+hostname+IP (sama di mesin ini) -> sah."""
        here = os.path.dirname(os.path.abspath(__file__))
        for root in (os.path.dirname(here), r"C:\Users\sshuser"):
            if root and os.path.isfile(os.path.join(root, "trawl_captcha.py")):
                import sys
                if root not in sys.path:
                    sys.path.insert(0, root)
                break
        try:
            import trawl_captcha as tc
        except Exception as e:
            log("trawl_captcha tak bisa diimpor: %s", e)
            return None
        tok = tc.solve_turnstile(BASE_URL + "/", sitekey=sitekey,
                                 timeout=timeout, tag="fj")
        if not tok:
            log("TRAWL turnstile gagal: %s", tc.LAST_ERROR)
            return None
        if not self._inject_token(tok):
            return None
        log("token TRAWL terpasang (%d char)", len(tok))
        return tok

    def _inject_token(self, tok):
        try:
            self.page.evaluate(
                """(t) => {
                  const sel = [
                    '#claim-form [name="captcha_token"]',
                    '#claim-form [name="cf-turnstile-response"]',
                    '#claim-form [name="h-captcha-response"]',
                    '#claim-form .cf-turnstile input[type="hidden"]',
                    '[name="cf-turnstile-response"]'
                  ].join(',');
                  document.querySelectorAll(sel).forEach(e => {
                    e.value = t;
                    e.dispatchEvent(new Event('input', {bubbles: true}));
                    e.dispatchEvent(new Event('change', {bubbles: true}));
                  });
                  try {
                    if (window.turnstile && window.turnstile.getResponse)
                      window.turnstile.getResponse = () => t;
                  } catch (e) {}
                  return true;
                }""", tok)
            return True
        except Exception as e:
            log("suntik token gagal: %s", str(e)[:100])
            return False

    def _resp_inputs_js(self):
        """Selector input respons captcha di #claim-form.

        Nama field bisa berbeda antar situs: cffaucet memakai
        cf-turnstile-response, faucetjems memakai captcha_token
        (data-response-field-name). Pilih yang ada."""
        return """() => {
          const sel = [
            '#claim-form [name="captcha_token"]',
            '#claim-form [name="cf-turnstile-response"]',
            '#claim-form [name="h-captcha-response"]',
            '#claim-form .cf-turnstile input[type="hidden"]',
            '#claim-form .h-captcha textarea'
          ].join(',');
          return [...document.querySelectorAll(sel)];
        }"""

    def _form_token(self):
        return self.page.evaluate(
            """() => {
              const sel = [
                '#claim-form [name="captcha_token"]',
                '#claim-form [name="cf-turnstile-response"]',
                '#claim-form [name="h-captcha-response"]',
                '#claim-form .cf-turnstile input[type="hidden"]'
              ].join(',');
              const els = [...document.querySelectorAll(sel)];
              let best = '';
              for (const e of els)
                if ((e.value || '').length > best.length) best = e.value;
              return best;
            }""")

    def _get_sitekey(self):
        return self.page.evaluate(
            """() => {
              const el = document.querySelector(
                '#claim-form [data-sitekey], [data-sitekey]');
              if (el && el.dataset.sitekey) return el.dataset.sitekey;
              try {
                const w = document.querySelector('#claim-form iframe');
                if (w && w.src) {
                  const m = w.src.match(/[?&]sitekey=([^&]+)/);
                  if (m) return decodeURIComponent(m[1]);
                }
              } catch (e) {}
              return '';
            }""")

    def _reset_widget(self):
        """Token lama sekali pakai -> reset widget sebelum solve berikutnya."""
        try:
            self.page.evaluate(
                """() => { try {
                     if (window.turnstile && window.turnstile.reset)
                       window.turnstile.reset();
                   } catch (e) {} }""")
        except Exception:
            pass

    def solve_turnstile(self, timeout=SOLVE_TIMEOUT):
        """Kembalikan token baru di input form, atau None.

        Urutan: TRAWL (gratis & cepat) -> klik widget (fallback)."""
        self._reset_widget()
        self.page.wait_for_timeout(800)
        tok = self._form_token()
        if len(tok) > 30:
            # reset tadi ternyata tidak menghapus token lama -> paksa kosongi
            # supaya solve berikutnya benar-benar menghasilkan token baru
            try:
                self.page.evaluate(
                    """() => document.querySelectorAll(
                         '#claim-form input[type="hidden"]')
                         .forEach(e => { if (/token|response/i.test(e.name))
                           e.value = ''; })""")
            except Exception:
                pass
            tok = ""

        sitekey = self._get_sitekey()
        if sitekey:
            tok = self._trawl_turnstile(sitekey, timeout=timeout)
            if tok:
                return tok
        else:
            log("sitekey tidak terbaca, lewati TRAWL")

        # --- fallback: klik widget (resep terbukti cffaucet) ---
        log("fallback klik widget Turnstile...")
        t0 = time.time()
        clicked = set()
        last_reset = t0
        while time.time() - t0 < timeout:
            tok = self._form_token()
            if len(tok) > 30:
                log("token OK via klik (%d char, %.1fs)", len(tok),
                    time.time() - t0)
                return tok
            # widget bisa self-reset -> bersihkan riwayat klik tiap 15 detik
            if time.time() - last_reset > 15:
                clicked.clear()
                last_reset = time.time()
            for f in self.page.frames:
                if "challenges.cloudflare.com" not in (f.url or ""):
                    continue
                try:
                    bb = f.frame_element().bounding_box()
                except Exception:
                    bb = None
                if not bb or bb["width"] < 40 or bb["height"] < 20:
                    continue
                pts = [(bb["x"] + 28, bb["y"] + bb["height"] / 2),
                       (bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2)]
                for cx, cy in pts:
                    key = (round(cx), round(cy))
                    if key in clicked:
                        continue
                    try:
                        self.page.mouse.move(max(5, cx - 45), cy, steps=3)
                        self.page.mouse.move(cx, cy, steps=4)
                        self.page.mouse.down()
                        self.page.wait_for_timeout(60)
                        self.page.mouse.up()
                        clicked.add(key)
                        log("klik checkbox %.0f,%.0f", cx, cy)
                    except Exception as e:
                        log("klik gagal: %s", str(e)[:60])
            self.page.wait_for_timeout(1200)
        log("turnstim timeout %ds", timeout)
        return None

    # ---------- klaim ----------
    def claim(self):
        if not self.goto("/"):
            return False

        if not self.ensure_login():
            self.state["next_claim"] = time.time() + 300
            save_state(self.state)
            return False

        # console terkunci (HTML lama sebelum reload sesi)?
        if not self.page.locator("#claim-form").count():
            log("#claim-form tidak ada -> reload")
            if not self.goto("/"):
                return False

        # countdown: data-next = waktu klaim berikutnya (ISO)
        secs = self.page.evaluate(
            """() => {
              const c = document.getElementById('countdown');
              if (!c || !c.dataset.next) return 0;
              const t = Date.parse(c.dataset.next);
              return isNaN(t) ? 0
                    : Math.max(0, Math.ceil((t - Date.now()) / 1000));
            }""")
        if secs > 0:
            self.state["next_claim"] = time.time() + secs + CLAIM_SLACK
            save_state(self.state)
            log("belum waktunya, lagi %ds", secs)
            return False

        interval = self.page.evaluate(
            """() => {
              const f = document.getElementById('claim-form');
              const v = f && f.dataset.interval;
              return v ? parseInt(v, 10) || 60 : 60;
            }""")
        if interval:
            self.state["interval"] = interval

        tok = self.solve_turnstile()
        if not tok:
            self.state["next_claim"] = time.time() + 20
            save_state(self.state)
            return False

        # submit persis seperti JS halaman: FormData(#claim-form) apa adanya
        try:
            res = self.page.evaluate(
                """async () => {
                  const f = document.getElementById('claim-form');
                  if (!f) return JSON.stringify({err: 'no-form'});
                  try {
                    const r = await fetch('/claim', {
                      method: 'POST', credentials: 'same-origin',
                      headers: {'Content-Type':
                                'application/x-www-form-urlencoded'},
                      body: new URLSearchParams(new FormData(f))
                    });
                    const t = await r.text();
                    return JSON.stringify(
                      {ok: r.ok, status: r.status, body: t});
                  } catch (e) {
                    return JSON.stringify({err: String(e).slice(0, 200)});
                  }
                }""")
        except Exception as e:
            log("submit gagal: %s", str(e)[:120])
            self.state["next_claim"] = time.time() + 30
            save_state(self.state)
            return False

        d = json.loads(res) if res else {}
        if d.get("err"):
            log("submit error: %s", d["err"])
            self.state["next_claim"] = time.time() + 30
            save_state(self.state)
            return False

        body = (d.get("body") or "").strip()
        status = d.get("status", 0)
        data = None
        try:
            data = json.loads(body)
        except Exception:
            pass

        if d.get("ok") and data and data.get("success"):
            amount = float(data.get("amount") or 0)
            currency = data.get("currency") or "USDT"
            self.state["claims_total"] += 1
            self.state["usdt_total"] = round(
                self.state["usdt_total"] + amount, 8)
            self.state["next_claim"] = (
                time.time() + self.state["interval"] + CLAIM_SLACK)
            save_state(self.state)
            n = self.state["claims_total"]
            log("KLAIM SUKSES #%d: +%s %s | total %s %s | next %ds",
                n, amount, currency, round(self.state["usdt_total"], 6),
                currency, self.state["interval"])
            if n == 1 or n % NOTIFY_EVERY == 0:
                notify.send("💧 FaucetJems: klaim ke-%d | total %.4f USDT "
                            "(+%.4f/klaim, cooldown %ds)"
                            % (n, self.state["usdt_total"], amount,
                               self.state["interval"]),
                            force=(n == 1))
            return True

        # --- gagal: baca pesan server ---
        msg = ""
        if isinstance(data, dict):
            msg = str(data.get("error") or data.get("message")
                     or data.get("reason") or "")
        if not msg:
            msg = body[:200]
        log("klaim ditolak (http %s): %s", status, msg)

        if re.search(r"log\s?in|session|unauthor", msg, re.I):
            # sesi lepas di tengah jalan -> paksa login ulang berikutnya
            try:
                os.remove(COOKIE_FILE)
            except OSError:
                pass
            self.state["next_claim"] = time.time() + 10
        else:
            m = re.search(r"(\d+)\s*(?:second|sec|detik)", msg, re.I)
            if m:
                wait = int(m.group(1)) + CLAIM_SLACK
            elif re.search(r"captcha|turnstile|robot|verify", msg, re.I):
                wait = 20          # token ditolak -> solve ulang cepat
            else:
                wait = self.state["interval"] + CLAIM_SLACK
            self.state["next_claim"] = time.time() + wait
        save_state(self.state)
        return False

    # ---------- loop ----------
    def tick(self):
        now = time.time()
        if now >= self.state["next_claim"]:
            self.claim()

    def run(self):
        t0 = time.time()
        errs = 0
        if not self.ensure_login():
            log("login gagal total, keluar")
            return 1
        notify.send("🟢 FaucetJems bot MULAI | total klaim %d | "
                    "%.4f USDT terkumpul"
                    % (self.state["claims_total"], self.state["usdt_total"]),
                    force=True)
        while True:
            if RUN_MINUTES and time.time() - t0 > RUN_MINUTES * 60:
                log("RUN_MINUTES habis, berhenti")
                break
            try:
                self.tick()
                errs = 0
            except Exception as e:
                errs += 1
                log("tick error #%d: %s", errs, str(e)[:200])
                if errs >= 5:
                    notify.send("❌ FaucetJems bot error %dx berturut: %s"
                                % (errs, str(e)[:250]), force=True)
                    errs = 0
                self.state["next_claim"] = time.time() + 60
                save_state(self.state)
            time.sleep(POLL_SEC)
        return 0


def main():
    bot = FaucetJemsBot()
    bot.start()
    try:
        return bot.run()
    finally:
        bot.stop()


if __name__ == "__main__":
    raise SystemExit(main())
