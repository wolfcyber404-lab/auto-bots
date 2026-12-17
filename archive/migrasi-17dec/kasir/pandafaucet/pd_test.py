#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pd_test.py — uji klaim 1 koin (DOGE) di pandafaucet via browser Edge headed.

Alur halaman (dari analisis JS):
  claim-doge  : solve turnstile(pf_claim_start) -> klik Claim -> tunggu 7s
                -> POST start -> redirect final-claim-doge?flow=...
  final       : tunggu 20s -> "Claim now" -> modal email -> isi email
                -> solve turnstile(pf_claim_payout) -> klik Send -> sukses
"""
import sys
import time

from playwright.sync_api import sync_playwright

EMAIL = "dodykurniaw4n@gmail.com"
COIN = "doge"
EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
BASE = "https://pandafaucet.com"


def log(m):
    print(m, flush=True)


def solve_turnstile(pg, timeout_ms=45000):
    """Klik checkbox turnstile sampai token terisi. Return token atau ''."""
    t0 = time.time()
    while (time.time() - t0) * 1000 < timeout_ms:
        try:
            tok = pg.evaluate(
                "()=>{try{const w=window.turnstile;"
                "if(!w||!w.getResponse)return '';"
                "return w.getResponse()||'';}catch(e){return '';}}")
            if tok:
                return tok
        except Exception:
            pass
        # klik checkbox di dalam iframe turnstile
        try:
            fr = pg.frame_locator("iframe[src*='challenges.cloudflare.com']")
            cb = fr.locator("input[type=checkbox], body")
            cb.first.click(timeout=1500)
        except Exception:
            try:
                box = pg.locator("div.cf-turnstile, .cf-turnstile").first
                box.click(position={"x": 25, "y": 25}, timeout=1500)
            except Exception:
                pass
        pg.wait_for_timeout(1200)
    return ""


def run():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=EXE, headless=False,
                              args=["--no-sandbox", "--disable-blink-features=AutomationControlled"])
        try:
            ctx = b.new_context(locale="en-US",
                                user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                            "AppleWebKit/537.36 (KHTML, like Gecko) "
                                            "Chrome/133.0.0.0 Safari/537.36"))
            pg = ctx.new_page()

            # ---------- LANGKAH 1: halaman claim ----------
            log("buka %s/claim-%s" % (BASE, COIN))
            pg.goto("%s/claim-%s" % (BASE, COIN), wait_until="domcontentloaded",
                    timeout=60000)
            pg.wait_for_timeout(3000)

            # pastikan tidak ada overlay adblock
            try:
                if pg.locator("#adblock:not(.hide)").count() \
                        and pg.locator("#adblock:not(.hide)").first.is_visible():
                    log("PERINGATAN: overlay adblock terlihat")
            except Exception:
                pass

            # tunggu tombol claim (state=start)
            try:
                pg.wait_for_selector("#b", timeout=30000)
                log("tombol Claim siap")
            except Exception:
                log("tombol Claim tidak muncul; stage=%r"
                    % pg.locator("#stage").inner_text()[:200])
                pg.screenshot(path=r"C:\Users\botkasir\pd_fail1.png")
                return 1

            # solve turnstile
            tok = solve_turnstile(pg)
            log("token start: %d char" % len(tok))
            if not tok:
                log("token kosong -> coba klik claim langsung (auto-pass?)")

            # klik claim
            pg.click("#b")
            log("klik Claim -> tunggu 7s + redirect...")

            # tunggu pindah ke final-claim
            pg.wait_for_url("**/final-claim-%s**" % COIN, timeout=60000)
            log("final page: %s" % pg.url[:110])

            # tunggu countdown 20s -> tombol "Claim now"
            pg.wait_for_selector("#rb", timeout=60000)
            log("tombol Claim now muncul")

            # klik Claim now -> modal email
            pg.click("#rb")
            pg.wait_for_selector("#emailModal:not(.hide)", timeout=15000)
            log("modal email terbuka")

            # isi email
            pg.fill("#emailInput", EMAIL)
            pg.wait_for_timeout(500)

            # solve turnstile payout (action pf_claim_payout)
            tok2 = solve_turnstile(pg, timeout_ms=60000)
            log("token payout: %d char" % len(tok2))

            # tunggu tombol Send aktif
            try:
                pg.wait_for_function(
                    "()=>{const b=document.getElementById('emailSend');"
                    "return b && !b.disabled;}", timeout=45000)
                log("tombol Send aktif")
            except Exception:
                log("Send tetap disabled; status=%r"
                    % pg.locator("#payoutStatus").inner_text()[:200])
                pg.screenshot(path=r"C:\Users\botkasir\pd_fail2.png")
                return 1

            pg.click("#emailSend")
            log("klik Send -> tunggu respons...")

            # tunggu hasil
            t0 = time.time()
            while time.time() - t0 < 60:
                txt = pg.locator("#stage").inner_text()
                if "Payment sent" in txt or "✓" in txt or "success" in txt.lower():
                    log("SUKSES: %s" % txt[:300].replace("\n", " | "))
                    return 0
                if "no ad-load" in txt.lower():
                    log("GAGAL ad-rule: %s" % txt[:200])
                    return 2
                if "blocked" in txt.lower() and "Access blocked" in txt:
                    log("BLOCKED: %s" % txt[:200])
                    return 3
                pg.wait_for_timeout(1500)
            log("timeout; stage=%r status=%r"
                % (pg.locator("#stage").inner_text()[:250],
                   pg.locator("#payoutStatus").inner_text()[:150]))
            pg.screenshot(path=r"C:\Users\botkasir\pd_fail3.png")
            return 1
        finally:
            b.close()


if __name__ == "__main__":
    sys.exit(run())
