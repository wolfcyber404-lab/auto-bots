#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pd_debug4.py — klaim DOGE: akses turnstile via page.frames() (bukan DOM query).

Tambahan vs pd_test:
  - tutup sticky ad (tombol X)
  - scroll widget ke viewport
  - cari frame challenges.cloudflare.com lewat pg.frames()
  - klik checkbox di frame tersebut, poll token
  - lanjut alur klaim penuh
"""
import time

from playwright.sync_api import sync_playwright

EMAIL = "dodykurniaw4n@gmail.com"
COIN = "doge"
EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
BASE = "https://pandafaucet.com"


def log(m):
    print(m, flush=True)


def find_ts_frame(pg):
    for f in pg.frames:
        u = f.url or ""
        if "challenges.cloudflare.com" in u or "hagen.challenges" in u:
            return f
    return None


def token(pg):
    try:
        return pg.evaluate(
            "()=>{try{const w=window.turnstile;"
            "const a=(w&&w.getResponse)?(w.getResponse()||''):'';"
            "const i=document.querySelector('input[name=cf-turnstile-response]');"
            "const b=i?i.value:'';"
            "return a.length>=b.length?a:b;}catch(e){return '';}}")
    except Exception:
        return ""


def solve(pg, timeout_ms=60000):
    t0 = time.time()
    clicked = 0
    while (time.time() - t0) * 1000 < timeout_ms:
        t = token(pg)
        if len(t) > 200:
            return t
        f = find_ts_frame(pg)
        if f:
            try:
                bb = f.locator("body")
                bb.click(position={"x": 30, "y": 30}, timeout=1500)
                clicked += 1
                log("klik checkbox via frame (%d)" % clicked)
            except Exception as e:
                # fallback: klik elemen di dalam frame via evaluate pada frame
                try:
                    f.evaluate(
                        "()=>{const b=document.querySelector("
                        "'input[type=checkbox],label,div[role=checkbox]');"
                        "if(b){b.click();return 'el';}return 'none';}")
                    clicked += 1
                    log("klik via frame eval (%d)" % clicked)
                except Exception as e2:
                    log("frame click gagal: %s / %s"
                        % (str(e)[:60], str(e2)[:60]))
        else:
            # fallback: klik koordinat widget di halaman
            try:
                box = pg.locator(".cf-turnstile").first.bounding_box()
                if box and box["width"] > 10:
                    pg.mouse.click(box["x"] + 30, box["y"] + 30)
                    clicked += 1
                    log("klik koordinat widget (%d)" % clicked)
            except Exception:
                pass
        pg.wait_for_timeout(1500)
    return token(pg)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EXE, headless=False,
                          args=["--no-sandbox"])
    try:
        pg = b.new_context(locale="en-US").new_page()
        pg.goto("%s/claim-%s" % (BASE, COIN), wait_until="domcontentloaded",
                timeout=60000)
        pg.wait_for_timeout(5000)

        # tutup sticky ad: klik tombol X di pojok kanan atas overlay
        try:
            btns = pg.locator("button, [role=button], .close, span")
            # cari elemen kecil di area pojok kanan atas ad overlay
            for sel in ("[aria-label='Close'] [aria-label='Close']",
                        "button[aria-label=close]", ".btn-close",
                        "#stickyAd .close"):
                try:
                    if pg.locator(sel).count():
                        pg.locator(sel).first.click(timeout=1500)
                        log("tutup ad: %s" % sel)
                        break
                except Exception:
                    pass
        except Exception:
            pass

        # scroll widget ke tengah viewport
        try:
            pg.locator(".cf-turnstile").first.scroll_into_view_if_needed(
                timeout=5000)
            log("widget di-scroll")
        except Exception as e:
            log("scroll gagal: %s" % str(e)[:80])

        pg.wait_for_timeout(2000)
        log("frames: %s" % [f.url[:70] for f in pg.frames])

        t = solve(pg, 60000)
        log("token: %d char" % len(t))

        if len(t) <= 200:
            log("TOKEN KOSONG -> stop; dump:")
            log("frames: %s" % [f.url[:70] for f in pg.frames])
            try:
                log("widget box: %s" % pg.locator(".cf-turnstile").first
                    .bounding_box())
            except Exception:
                pass
            pg.screenshot(path=r"C:\Users\botkasir\pd_debug4.png")
        else:
            log("klik Claim...")
            pg.click("#b")
            try:
                pg.wait_for_url("**/final-claim-%s**" % COIN, timeout=90000)
                log("REDIRECT OK: %s" % pg.url[:110])
            except Exception:
                st = er = ""
                try:
                    st = pg.locator("#stage").inner_text()[:150]
                except Exception:
                    pass
                if pg.locator("#err").count():
                    er = pg.locator("#err").inner_text()[:150]
                log("tidak redirect; stage=%r err=%r" % (st, er))
                pg.screenshot(path=r"C:\Users\botkasir\pd_debug4.png")

            if "final-claim" in pg.url:
                try:
                    pg.wait_for_selector("#rb", timeout=90000)
                    log("tombol Claim now muncul")
                    pg.click("#rb")
                    pg.wait_for_selector("#emailModal:not(.hide)",
                                          timeout=15000)
                    log("modal email terbuka")
                    pg.fill("#emailInput", EMAIL)
                    pg.wait_for_timeout(500)
                    t2 = solve(pg, 60000)
                    log("token payout: %d char" % len(t2))
                    try:
                        pg.wait_for_function(
                            "()=>{const b=document.getElementById('emailSend');"
                            "return b && !b.disabled;}", timeout=45000)
                        log("Send aktif -> klik")
                        pg.click("#emailSend")
                    except Exception:
                        log("Send disabled; status=%r"
                            % pg.locator("#payoutStatus").inner_text()[:200])
                    t0 = time.time()
                    ok = False
                    while time.time() - t0 < 60:
                        st = pg.locator("#stage").inner_text()
                        low = st.lower()
                        if "payment sent" in st or "\u2713" in st:
                            log("SUKSES: %s" % st[:250].replace("\n", " | "))
                            ok = True
                            break
                        if "no ad-load" in low:
                            log("GAGAL ad-rule: %s" % st[:200])
                            ok = True
                            break
                        if "blocked" in low:
                            log("BLOCKED: %s" % st[:200])
                            ok = True
                            break
                        pg.wait_for_timeout(1500)
                    if not ok:
                        log("timeout; stage=%r"
                            % pg.locator("#stage").inner_text()[:250])
                except Exception as e:
                    log("final flow error: %s" % str(e)[:250])
                pg.screenshot(path=r"C:\Users\botkasir\pd_debug4.png")
    finally:
        b.close()
