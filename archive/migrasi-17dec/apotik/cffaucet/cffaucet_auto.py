#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cffaucet_auto.py — auto-ALL bot untuk https://cffaucet.com/
============================================================
Config-only (tanpa CLI flags). Jalankan lewat run.sh:

    ./run.sh

Fitur:
  - Klaim faucet tiap 5 menit (max 60/hari) + Turnstile otomatis
  - Daily bonus + lucky spin (24 jam)
  - Mining collect saat storage penuh / pend besar (Turnstile)
  - Misi & achievement (tanpa captcha) — diklaim otomatis
  - Task Telegram (tgtask) saat sudah terbuka
  - Auto-withdraw ke FaucetPay saat balance >= WD_MIN
  - MODE LENGKAP HEMAT: sakelar `MODE` dekat CONFIG (claim/daily/ptc/
    game/upgrade hidup, shortlink/offerwall mati; tanpa thread/polling baru)
  - State disimpan di bot_state.json (aman dari restart)

Kunci Turnstile: iframe widget ada di shadow root sehingga tak terlihat
querySelectorAll, tapi bisa diakses via frame.frame_element().bounding_box()
lalu diklik dengan mouse (mode interaktif).
"""

import json
import os
import random
import re
import logging
import time
from playwright.sync_api import sync_playwright

import notify  # Telegram event-driven (anti-flood: notify.MIN_GAP=60s)

# ============================ CONFIG ============================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(BASE_DIR, "cookie.txt")
STATE_FILE = os.path.join(BASE_DIR, "bot_state.json")
LOG_FILE = os.path.join(BASE_DIR, "bot.log")

BASE_URL = "https://cffaucet.com"
MINE_API = BASE_URL + "/wp-json/cfv/v1/mine"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36")
VIEWPORT = {"width": 1366, "height": 900}

# Chrome harus memetakan subdomain Turnstile yang AAAA-only (tak ada IPv6 di mesin ini)
DNS_RULES = ("--host-resolver-rules="
             "MAP *.challenges.cloudflare.com 104.18.16.146, "
             "MAP *.dnstest.challenges.cloudflare.com 104.18.16.146, "
             "MAP *.cloudflarecaptcha.com 172.65.171.109, "
             "MAP *.dnstest.dev 104.18.6.197")
CHROME_ARGS = ["--no-sandbox", "--disable-blink-features=AutomationControlled", DNS_RULES]

CLAIM_EVERY = 300          # detik minimum antar klaim (5 menit)
CLAIMS_PER_DAY = 60        # batas harian situs
BONUS_EVERY = 86400        # daily bonus + spin
MINING_EVERY = 180         # cek storage mining
MISSION_EVERY = 120        # cek misi/achievement
TGTASK_EVERY = 3600        # coba task telegram
POLL_SEC = 10              # jeda antar siklus

AUTO_WD = True             # tarik otomatis ke FaucetPay
WD_MIN = 10000             # 10.000 CF = 0.001 USDT
WD_COOLDOWN = 600          # jeda minimal antar WD (detik)

RUN_MINUTES = 0            # 0 = tanpa batas; >0 = berhenti setelah N menit
# ===============================================================

# ==================== MODE LENGKAP HEMAT ========================
# Sakelar fitur per kategori (True = jalan, False = mati).
# Hemat resource: TIDAK menambah thread, TIDAK mempercepat polling,
# TIDAK menambah browser — interval siklus tetap seperti semula.
MODE = {
    "claim":     True,    # klaim faucet tiap 5 menit (fitur inti)
    "daily":     True,    # daily bonus + lucky spin (gratis, TANPA taruhan)
    "mining":    True,    # collect mining + mystery box + adboost
    "mission":   True,    # misi & achievement (klaim otomatis)
    "task":      True,    # task Telegram (bukan shortlink)
    "withdraw":  True,    # auto-WD ke FaucetPay
    "youtube":   True,    # tonton video -> aktif bila endpoint tersedia
    "ptc":       True,    # PTC -> aktif bila endpoint tersedia
    "game":      True,    # game/dice/limbo -> HANYA bila tak taruhan saldo
    "upgrade":   True,    # upgrade miner/level (auto-beli termurah)
    "shortlink": False,   # OFF (hemat resource)
    "offerwall": False,   # OFF (hemat resource)
}
# Fitur di bawah ini TIDAK ada endpoint-nya di cffaucet_auto.py ->
# jangan menebak; probe dulu sebelum diaktifkan:
# TODO(youtube): butuh probe endpoint
# TODO(ptc): butuh probe endpoint (hanya ada script terpisah ptc_probe.py)
# TODO(game): butuh probe endpoint + aturan WAJIB tanpa taruhan saldo
# TODO(upgrade): butuh probe endpoint upgrade miner/level
# TODO(shortlink): endpoint tak ada di kode; default OFF
# TODO(offerwall): endpoint tak ada di kode; default OFF
# ===============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()],
)
log = logging.info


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


def load_cookies():
    with open(COOKIE_FILE) as f:
        raw = f.read().strip()
    pairs = []
    for kv in raw.split(";"):
        if "=" in kv:
            k, v = kv.strip().split("=", 1)
            pairs.append({"name": k, "value": v, "domain": "cffaucet.com", "path": "/"})
    return pairs


# ----------------------------- bot -------------------------------
class CFFaucetBot:
    def __init__(self):
        self.state = load_state()
        self.state.setdefault("next_claim", 0)
        self.state.setdefault("next_bonus", 0)
        self.state.setdefault("next_mining", 0)
        self.state.setdefault("next_mission", 0)
        self.state.setdefault("next_tgtask", 0)
        self.state.setdefault("next_wd", 0)
        self.state.setdefault("claims_today", 0)
        self.state.setdefault("wd_count", 0)
        self.state.setdefault("mail_code_sent", False)
        self.state.setdefault("email_confirmed", False)
        self.balance = 0
        self.pw = None
        self.browser = None
        self.ctx = None
        self.page = None

    # ---------- lifecycle ----------
    def start(self):
        self.pw = sync_playwright().start()
        # 07/12/2026: HEADLESS dicoba tapi Turnstile error 600010 (bot
        # behavior) -> wajib headed. Aman: bot jalan di session 0 (services),
        # jendela TIDAK PERNAH tampil di layar PC = sudah background.
        self.browser = self.pw.chromium.launch(headless=False, args=CHROME_ARGS)
        self.ctx = self.browser.new_context(
            user_agent=UA, viewport=VIEWPORT, locale="en-US")
        self.ctx.add_cookies(load_cookies())
        self.page = self.ctx.new_page()
        log("browser siap")

    def stop(self):
        try:
            if self.browser:
                self.browser.close()
            if self.pw:
                self.pw.stop()
        except Exception:
            pass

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

    # ---------- Turnstile ----------
    def _trawl_turnstile(self, timeout=90):
        """Jalur GRATIS & UTAMA: token dibuat TRAWL (port 8191) lalu
        disuntik ke halaman ini. Token terikat sitekey+hostname+IP (sama
        semua di PC ini) sehingga sah. -> token | "OK_MODAL" | None"""
        import os
        import sys
        here = os.path.dirname(os.path.abspath(__file__))
        for root in (os.path.dirname(here), r"C:\Users\sshuser"):
            if root and os.path.isfile(os.path.join(root, "trawl_captcha.py")):
                if root not in sys.path:
                    sys.path.insert(0, root)
                break
        try:
            import trawl_captcha as tc
        except Exception as e:
            log("trawl_captcha tak bisa diimpor: %s", e)
            return None
        tok = tc.solve_turnstile(BASE_URL + "/", timeout=timeout, tag="cff")
        if not tok:
            log("TRAWL turnstile gagal: %s", tc.LAST_ERROR)
            return None
        try:
            self.page.evaluate(
                """(t) => {
                  document.querySelectorAll('[name="cf-turnstile-response"]')
                    .forEach(e => {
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
        except Exception as e:
            log("suntik token TRAWL gagal: %s", str(e)[:100])
            return None
        val = self.page.evaluate(
            """() => { const e = document.querySelector(
                 '[name="cf-turnstile-response"]'); return e ? e.value : ''; }""")
        if val:
            log("token TRAWL terpasang (%d char)", len(tok))
            return tok
        # modal mining (#cfm-ts): JS mengambil token via getResponse()
        log("token TRAWL dipasang via getResponse (modal mode)")
        return "OK_MODAL"

    def solve_turnstile(self, timeout=90):
        """Klik checkbox Turnstile sampai token masuk.

        Dua mode penerimaan token:
          - form (claim/bonus/wallet): token ditulis ke input
            [name=cf-turnstile-response]
          - modal #cfm-ts (mining collect/box): token diambil JS lewat
            turnstile.getResponse() lalu modal ditutup (tak ada input)
        """
        t0 = time.time()
        # jalur GRATIS & UTAMA dulu — hemat waktu & resource browser lokal
        trawl = self._trawl_turnstile(timeout=timeout)
        if trawl:
            return trawl
        clicked = set()
        last_reset = t0
        while time.time() - t0 < timeout:
            tok = self.page.evaluate(
                """()=>{let t='';document.querySelectorAll('[name="cf-turnstile-response"]')"""
                """.forEach(e=>{if(e.value)t=e.value});return t;}""")
            if tok:
                log("token turnstile OK (%d char, %.1fs)", len(tok), time.time() - t0)
                return tok
            # fallback: modal mining tertutup = callback terfire (token dipakai JS)
            done = self.page.evaluate(
                """()=>{const m=document.getElementById('cfm-ts');"""
                """if(m && !m.classList.contains('on')) return true;"""
                """try{const t=window.turnstile&&window.turnstile.getResponse();"""
                """if(t && String(t).length>20) return true;}catch(e){}return false;}""")
            if done:
                log("token via modal/getResponse (%.1fs)", time.time() - t0)
                return "OK_MODAL"
            # widget bisa re-init -> bersihkan riwayat klik tiap 15 detik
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

    def open_and_solve(self, opener_sel, timeout=90):
        """Buka modal security check, solve Turnstile, kembalikan token."""
        try:
            btn = self.page.locator(opener_sel)
            if btn.count() and btn.first.is_enabled():
                btn.first.click()
            else:
                log("opener %s tidak aktif", opener_sel)
                return None
        except Exception as e:
            log("buka %s gagal: %s", opener_sel, str(e)[:80])
            return None
        self.page.wait_for_timeout(1200)
        return self.solve_turnstile(timeout)

    def body_text(self):
        try:
            return self.page.inner_text("body")
        except Exception:
            return ""

    # ---------- aksi ----------
    def refresh_me(self):
        try:
            r = self.page.request.get(BASE_URL + "/wp-json/cfv/v1/me")
            d = r.json()
            self.balance = d.get("balance", 0)
            return d
        except Exception as e:
            log("me gagal: %s", str(e)[:80])
            return {}

    def claim(self):
        if not self.goto("/"):
            return False
        txt = self.body_text()
        m = re.search(r"Claims today:\s*(\d+)\s*/\s*(\d+)", txt)
        if m:
            self.state["claims_today"] = int(m.group(1))
        cd = re.search(r"Next claim in\s*(\d+):(\d+)", txt)
        if "Ready to claim" not in txt and cd:
            secs = int(cd.group(1)) * 60 + int(cd.group(2))
            self.state["next_claim"] = time.time() + secs + 3
            log("belum waktunya, lagi %d detik", secs)
            save_state(self.state)
            return False
        if self.state["claims_today"] >= CLAIMS_PER_DAY:
            self.state["next_claim"] = time.time() + 600
            log("kuota habis (%d/%d)", self.state["claims_today"], CLAIMS_PER_DAY)
            save_state(self.state)
            if not self.state.get("quota_notified"):
                self.state["quota_notified"] = True
                save_state(self.state)
                notify.send("🏁 CFFaucet: kuota klaim hari ini habis "
                            "(%s/%s). Balance %s CF"
                            % (self.state["claims_today"], CLAIMS_PER_DAY,
                               self.refresh_me().get("balance")),
                            force=True)
            return False
        self.state["quota_notified"] = False  # hari berganti, siap notif lagi

        tok = self.open_and_solve("#cfv-cm-open")
        if not tok:
            return False
        try:
            self.page.locator(".cfv-cm-go").first.click()
        except Exception as e:
            log("submit klaim gagal: %s", str(e)[:80])
            return False
        self.page.wait_for_timeout(5000)
        txt = self.body_text()
        me = self.refresh_me()
        m2 = re.search(r"Claims today:\s*(\d+)\s*/", txt)
        if m2:
            self.state["claims_today"] = int(m2.group(1))
        cd2 = re.search(r"Next claim in\s*(\d+):(\d+)", txt)
        if cd2:
            self.state["next_claim"] = time.time() + int(cd2.group(1)) * 60 + int(cd2.group(2)) + 3
        else:
            self.state["next_claim"] = time.time() + CLAIM_EVERY
        save_state(self.state)
        if "Security check not finished" in txt:
            log("klaim DITOLAK (security check)")
            return False
        log("KLAIM SUKSES | balance=%s | klaim hari ini %s/60",
            me.get("balance"), self.state["claims_today"])
        # notifikasi progres tiap 10 klaim (bukan tiap klaim — hemat chat)
        ct = self.state["claims_today"]
        if ct and ct % 10 == 0:
            notify.send("💧 CFFaucet: klaim %s/60 hari ini | balance %s CF"
                        % (ct, me.get("balance")))
        return True

    def bonus_spin(self):
        if not self.goto("/bonus/"):
            return False
        ok = False
        # id tombol berubah setelah salah satunya diklaim -> pakai teks
        for opener, label in (
                ('button.cfv-cm-open:has-text("Open my daily bonus")', "daily bonus"),
                ('button.cfv-cm-open:has-text("Spin the wheel")', "lucky spin")):
            try:
                btn = self.page.locator(opener)
                if not btn.count():
                    log("%s: tombol tidak ada (mungkin sudah diambil)", label)
                    continue
                if not btn.first.is_enabled():
                    log("%s: tombol nonaktif", label)
                    continue
            except Exception as e:
                log("%s: cek gagal %s", label, str(e)[:60])
                continue
            tok = self.open_and_solve(opener, timeout=75)
            if not tok:
                continue
            try:
                self.page.locator(".cfv-cm-go").first.click()
                self.page.wait_for_timeout(5000)
                txt = self.body_text()
                j = max(txt.find("bonus"), txt.find("spin"), txt.find("prize"))
                log("%s hasil: %s", label, txt[max(0, j - 80):j + 160].replace("\n", " ")[:240])
                ok = True
            except Exception as e:
                log("%s gagal: %s", label, str(e)[:80])
            self.page.wait_for_timeout(1500)
        self.state["next_bonus"] = time.time() + BONUS_EVERY
        save_state(self.state)
        if ok:
            notify.send("🎁 CFFaucet: daily bonus + lucky spin selesai | "
                        "balance %s CF" % self.refresh_me().get("balance"),
                        force=True)
        return ok

    def mining(self):
        if not self.goto("/mining/"):
            return False
        # status storage via API state (WAJIB bawa nonce dari DOM; tanpa nonce -> pend=0 palsu)
        try:
            st = self.page.evaluate(
                """async()=>{const root=document.querySelector('[data-api$="/mine"]');"""
                """const n=root?root.dataset.nonce:'';const wp=root?(root.dataset.wpn||''):'';"""
                """const r=await fetch('/wp-json/cfv/v1/mine',{method:'POST',"""
                """headers:{'Content-Type':'application/json','X-CFV-Nonce':n,'X-WP-Nonce':wp},"""
                """body:JSON.stringify({act:'state'})});return await r.json();}""")
        except Exception:
            st = None
        pend = (st or {}).get("pend", 0)
        full = (st or {}).get("full", False)
        log("mining: pend=%s full=%s box_in=%s ab=%s", pend, full,
            (st or {}).get("box_in"), (st or {}).get("ab_avail"))
        if not (full or pend >= 1000):
            # tak ada yang perlu dikumpulkan -> tetap buka box / adboost
            self._mine_side_acts(st)
            self.state["next_mining"] = time.time() + MINING_EVERY
            save_state(self.state)
            return False

        # klik Collect -> modal #cfm-ts muncul -> solve -> JS kirim token sendiri
        try:
            btn = self.page.locator(".cfm-collect").first
            if not btn.is_enabled():
                log("tombol Collect tidak aktif")
                self.state["next_mining"] = time.time() + MINING_EVERY
                save_state(self.state)
                return False
            btn.click()
        except Exception as e:
            log("klik collect gagal: %s", str(e)[:80])
            return False
        self.page.wait_for_timeout(1500)
        tok = self.solve_turnstile(timeout=75)
        if not tok:
            log("collect: token gagal")
            return False
        # tunggu modal tertutup + respons server
        for _ in range(15):
            self.page.wait_for_timeout(1000)
            on = self.page.evaluate(
                """()=>{const m=document.getElementById('cfm-ts');return !!(m&&m.classList.contains('on'));}""")
            if not on:
                break
        me = self.refresh_me()
        txt = self.body_text()
        log("collect selesai | balance=%s | %s", me.get("balance"),
            (txt[:120].replace("\n", " ")))
        self._mine_side_acts(st)
        self.state["next_mining"] = time.time() + MINING_EVERY
        save_state(self.state)
        return True

    def _mine_side_acts(self, st):
        """Mystery box (butuh Turnstile) + Ad Booster 2x (tanpa captcha)."""
        if (st or {}).get("box_in", 1) <= 0:
            try:
                b = self.page.locator('[data-act="box"]').first
                if b.count() and b.is_enabled():
                    b.click()
                    self.page.wait_for_timeout(1500)
                    tok = self.solve_turnstile(timeout=60)
                    if tok:
                        for _ in range(10):
                            self.page.wait_for_timeout(1000)
                            on = self.page.evaluate(
                                """()=>{const m=document.getElementById('cfm-ts');"""
                                """return !!(m&&m.classList.contains('on'));}""")
                            if not on:
                                break
                        log("🎁 mystery box dibuka | balance=%s",
                            self.refresh_me().get("balance"))
            except Exception as e:
                log("box gagal: %s", str(e)[:80])
        if (st or {}).get("ab_avail", 0) > 0:
            try:
                b = self.page.locator('[data-act="adboost"]').first
                if b.count() and b.is_enabled():
                    b.click()
                    self.page.wait_for_timeout(4000)
                    log("⚡ adboost 2x aktif | ab_avail=%s",
                        (self.page.evaluate("()=>1") and "ok"))
            except Exception as e:
                log("adboost gagal: %s", str(e)[:80])

    def missions(self):
        if not self.goto("/mining/"):
            return False
        js_state = (
            """async()=>{const root=document.querySelector('[data-api$="/mine"]');"""
            """const n=root?root.dataset.nonce:'';const wp=root?(root.dataset.wpn||''):'';"""
            """const r=await fetch('/wp-json/cfv/v1/mine',{method:'POST',"""
            """headers:{'Content-Type':'application/json','X-CFV-Nonce':n,'X-WP-Nonce':wp},"""
            """body:JSON.stringify(%s)});return await r.json();}""")
        try:
            st = self.page.evaluate(js_state % "{'act':'state'}")
        except Exception as e:
            log("state gagal: %s", str(e)[:80])
            return False
        if not isinstance(st, dict):
            return False
        # klaim semua misi yang sudah penuh (have >= need, belum done)
        ready = [m for m in st.get("missions", [])
                 if not m.get("done") and m.get("have", 0) >= m.get("need", 0)]
        claimed = []
        for m in ready:
            try:
                r = self.page.evaluate(js_state % "{'act':'mission','id':'%s'}" % m["id"])
            except Exception:
                continue
            if isinstance(r, dict) and not r.get("err"):
                fx = r.get("fx") or {}
                cf = fx.get("cf", m.get("reward"))
                claimed.append((m["id"], cf))
                log("🎯 MISI %s KLAIM +%s CF", m["id"], cf)
        # badge/achievement dikreditkan otomatis oleh server saat syarat terpenuhi
        badges = [a for a in st.get("ach", []) if a.get("got")]
        if claimed or badges:
            log("misi diklaim: %s | badge terbuka: %s",
                claimed, [b["id"] for b in badges])
        self.state["next_mission"] = time.time() + MISSION_EVERY
        save_state(self.state)
        return bool(claimed)

    def tgtask(self):
        if not self.goto("/earn/"):
            return False
        results = {}
        for task in ("bot", "channel", "group"):
            try:
                res = self.page.evaluate(
                    """async (task)=>{const c=document.querySelector('[data-api$="/tgtask"]');"""
                    """if(!c) return {err:'no-card'};"""
                    """const r=await fetch(c.dataset.api,{method:'POST',"""
                    """headers:{'Content-Type':'application/json','X-CFV-Nonce':c.dataset.n||'',"""
                    """'X-WP-Nonce':c.dataset.wpn||''},body:JSON.stringify({task:task})});"""
                    """return await r.json();}""", task)
            except Exception as e:
                res = {"err": str(e)[:60]}
            results[task] = res
            if isinstance(res, dict):
                if res.get("need_link"):
                    log("tg %s: perlu link Telegram -> %s", task, res.get("url"))
                elif res.get("done"):
                    log("✅ tg %s selesai: %s", task, res.get("msg", ""))
                elif res.get("err"):
                    log("tg %s: %s", task, res.get("err"))
                else:
                    log("tg %s: %s", task, str(res)[:150])
            if isinstance(res, dict) and res.get("done"):
                break
        self.state["next_tgtask"] = time.time() + TGTASK_EVERY
        save_state(self.state)
        return True

    def _send_mail_code(self):
        """Klik 'Send me the code' (form cfv_act=ad_code) sekali saja."""
        try:
            btn = self.page.locator('form:has(input[name="cfv_act"][value="ad_code"]) button')
            if not btn.count():
                log("tombol Send me the code tidak ditemukan")
                return False
            btn.first.click()
            self.page.wait_for_timeout(4000)
            txt = self.body_text()
            i = txt.find("code")
            log("kirim kode e-mail: %s",
                txt[max(0, i - 80):i + 160].replace("\n", " ")[:240])
            return True
        except Exception as e:
            log("kirim kode e-mail gagal: %s", str(e)[:80])
            return False

    def confirm_email(self, code):
        """Isi + submit form cfv_act=ad_verify dengan kode 6 digit dari user."""
        if not self.goto("/wallet/"):
            return False
        try:
            inp = self.page.locator('input[name="code"]')
            inp.first.fill(str(code))
            self.page.locator(
                'form:has(input[name="cfv_act"][value="ad_verify"]) button'
            ).first.click()
            self.page.wait_for_timeout(4000)
            txt = self.body_text()
            ok = ("Confirm your e-mail before your first withdrawal" not in txt)
            log("konfirmasi e-mail: %s | %s", "BERHASIL" if ok else "masih gagal",
                txt[:200].replace("\n", " "))
            if ok:
                self.state["email_confirmed"] = True
                save_state(self.state)
            return ok
        except Exception as e:
            log("konfirmasi e-mail gagal: %s", str(e)[:80])
            return False

    def withdraw(self):
        if not self.goto("/wallet/"):
            return False
        me = self.refresh_me()
        bal = me.get("balance", 0)
        if bal < WD_MIN:
            log("WD belum cukup: %s/%s CF", bal, WD_MIN)
            return False
        if time.time() < self.state.get("next_wd", 0):
            return False

        # --- gerbang sebelum bakar token Turnstile ---
        txt = self.body_text()
        m = re.search(r"first withdrawal opens when your account is "
                      r"24 hours old and has 15 claims \(you have (\d+)\)",
                      txt, re.I)
        if m:
            have = int(m.group(1))
            # klaim berikutnya tiap ~5 menit -> cek lagi dalam 15 menit
            self.state["next_wd"] = time.time() + 900
            log("WD ditahan gerbang: butuh 15 klaim (sekarang %d) + akun 24 jam",
                have)
            save_state(self.state)
            return False
        # perkiraan total klaim = baseline (total-ketika-gate-pertama terlihat)
        # + klaim hari ini; kalau masih jauh dari 15, jangan bakar token
        base = self.state.get("claims_baseline")
        if base is not None:
            total = base + self.state.get("claims_today", 0)
            if total < 15:
                need = 15 - total
                delay = max(600, need * 330)
                self.state["next_wd"] = time.time() + delay
                log("WD ditahan: total klaim ~%d/15 (kurang %d) "
                    "-> coba lagi %.0f menit lagi", total, need, delay / 60)
                save_state(self.state)
                return False
        if "Confirm your e-mail before your first withdrawal" in txt:
            if not self.state.get("mail_code_sent"):
                sent = self._send_mail_code()
                self.state["mail_code_sent"] = bool(sent)
                log("kode e-mail dikirim ke do***@gmail.com -> "
                    "minta kode 6 digit ke user (satu kali saja)")
            else:
                log("menunggu kode konfirmasi e-mail dari user")
            self.state["next_wd"] = time.time() + 600
            save_state(self.state)
            return False

        tok = self.open_and_solve("#cfv-cm-open", timeout=90)
        if not tok:
            log("WD: token gagal")
            return False
        try:
            self.page.locator(".cfv-cm-go").first.click()
            self.page.wait_for_timeout(6000)
        except Exception as e:
            log("WD submit gagal: %s", str(e)[:80])
            return False
        txt = self.body_text()
        me2 = self.refresh_me()
        # respons server bisa berupa gerbang usia akun + jumlah klaim
        m = re.search(r"first withdrawal opens when your account is "
                      r"24 hours old and has 15 claims \(you have (\d+)\)",
                      txt, re.I)
        if m:
            have = int(m.group(1))
            # simpan baseline: total klaim = have; hari ini = claims_today
            if self.state.get("claims_baseline") is None:
                self.state["claims_baseline"] = max(
                    0, have - self.state.get("claims_today", 0))
            need = max(0, 15 - have)
            # klaim kurang -> ~5 menit/klaim; kalau klaim cukup (usia akun
            # saja yang kurang) -> cek tiap jam (skala jam, hemat token)
            delay = max(900, need * 330 + 120) if need else 3600
            self.state["next_wd"] = time.time() + delay
            log("WD ditahan gerbang usia/klaim: %d/15 klaim "
                "-> coba lagi dalam %.0f menit", have, delay / 60)
            save_state(self.state)
            return False
        j = txt.lower().find("withdraw")
        log("WD hasil: %s | balance sekarang %s",
            txt[max(0, j - 60):j + 200].replace("\n", " ")[:260], me2.get("balance"))
        self.state["wd_count"] = self.state.get("wd_count", 0) + 1
        self.state["next_wd"] = time.time() + WD_COOLDOWN
        save_state(self.state)
        if me2.get("balance", bal) < bal:
            log("✅ WITHDRAW BERHASIL: %s -> %s CF", bal, me2.get("balance"))
            notify.send("💰 CFFaucet WITHDRAW BERHASIL: %s → %s CF "
                        "(→ FaucetPay USDT) | wd #%s"
                        % (bal, me2.get("balance"),
                           self.state.get("wd_count", "?")),
                        force=True)
            return True
        return False

    # ---------- loop utama ----------
    def tick(self):
        now = time.time()
        # --- MODE LENGKAP HEMAT: setiap fitur dicek sakelarnya dulu ---
        if MODE["daily"] and now >= self.state["next_bonus"]:
            try:
                self.bonus_spin()
            except Exception as e:
                log("bonus error: %s", str(e)[:120])
        if MODE["claim"] and now >= self.state["next_claim"]:
            try:
                self.claim()
            except Exception as e:
                log("claim error: %s", str(e)[:120])
        if MODE["mining"] and now >= self.state["next_mining"]:
            try:
                self.mining()
            except Exception as e:
                log("mining error: %s", str(e)[:120])
        if MODE["mission"] and now >= self.state["next_mission"]:
            try:
                self.missions()
            except Exception as e:
                log("mission error: %s", str(e)[:120])
        if MODE["task"] and now >= self.state.get("next_tgtask", 0):
            try:
                self.tgtask()
            except Exception as e:
                log("tgtask error: %s", str(e)[:120])
        if MODE["withdraw"] and AUTO_WD:
            me = self.refresh_me()
            if me.get("balance", 0) >= WD_MIN:
                try:
                    self.withdraw()
                except Exception as e:
                    log("wd error: %s", str(e)[:120])
        save_state(self.state)

    def run(self):
        t_end = time.time() + RUN_MINUTES * 60 if RUN_MINUTES else None
        self.state["next_bonus"] = min(self.state["next_bonus"], time.time())
        self.state["next_claim"] = min(self.state["next_claim"], time.time())
        self.state["next_mining"] = min(self.state["next_mining"], time.time())
        self.state["next_mission"] = min(self.state["next_mission"], time.time())
        self.state["next_tgtask"] = min(self.state.get("next_tgtask", 0), time.time())
        save_state(self.state)
        log("=== cffaucet bot mulai | balance awal=%s | WD min=%s ===",
            self.refresh_me().get("balance"), WD_MIN)
        log("MODE LENGKAP HEMAT: %s",
            {k: v for k, v in MODE.items()})
        notify.send("🟢 CFFaucet bot mulai di PC | balance awal %s CF | "
                    "WD min %s CF"
                    % (self.refresh_me().get("balance"), WD_MIN),
                    force=True)
        while True:
            try:
                self.tick()
            except Exception as e:
                log("tick error: %s", str(e)[:200])
            if t_end and time.time() > t_end:
                log("batas waktu tercapai, berhenti")
                break
            time.sleep(POLL_SEC + random.random() * 5)


def main():
    bot = CFFaucetBot()
    try:
        bot.start()
        bot.run()
    except Exception as e:
        notify.send("❌ CFFaucet bot crash di PC: %s" % str(e)[:300],
                    force=True)
        raise
    finally:
        bot.stop()


if __name__ == "__main__":
    main()
