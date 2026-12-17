#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pd_debug3.py — diagnosa widget turnstile + lanjut klaim penuh kalau token ada.

Cek per 2s: iframe (semua src), hidden input cf-turnstile-response, getResponse(),
shadowRoot. Kalau token dapat -> alur klaim lengkap sampai hasil.
"""
import json
import time

from playwright.sync_api import sync_playwright

EMAIL = "dodykurniaw4n@gmail.com"
COIN = "doge"
EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
BASE = "https://pandafaucet.com"


def log(m):
    print(m, flush=True)


def tok(pg):
    try:
        return pg.evaluate(
            "()=>{try{const w=window.turnstile;"
            "const a=(w&&w.getResponse)?(w.getResponse()||''):'';"
            "const i=document.querySelector('input[name=cf-turnstile-response]');"
            "const b=i?i.value:'';"
            "return a.length>=b.length?a:b;}catch(e){return '';}}")
    except Exception:
        return ""


def click_checkbox(pg):
    # klik langsung via JS pada box widget (tanpa frame_locator)
    try:
        pg.evaluate(
            "()=>{const b=document.querySelector('.cf-turnstile');"
            "if(!b)return 'no box';"
            "const r=b.getBoundingClientRect();"
            "if(r.width<1)return 'zero box';"
            "const el=document.elementFromPoint(r.left+28,r.top+28);"
            "if(el){el.dispatchEvent(new MouseEvent('click',{bubbles:true,"
            "clientX:r.left+28,clientY:r.top+28}));return 'pt';}"
            "return 'nothing';}")
    except Exception as e:
        log("click eval gagal: %s" % str(e)[:80])


def solve(pg, timeout_ms=50000):
    t0 = time.time()
    while (time.time() - t0) * 1000 < timeout_ms:
        t = tok(pg)
        if len(t) > 200:
            return t
        click_checkbox(pg)
        pg.wait_for_timeout(1200)
    return tok(pg)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EXE, headless=False,
                          args=["--no-sandbox"])
    try:
        pg = b.new_context(locale="en-US").new_page()
        pg.goto("%s/claim-%s" % (BASE, COIN), wait_until="domcontentloaded",
                timeout=60000)

        # tutup sticky ad kalau ada tombol close
        for sel in ("#adblock button", ".close", "[aria-label=close]"):
            try:
                if pg.locator(sel).count():
                    pg.locator(sel).first.click(timeout=1500)
                    log("tutup: %s" % sel)
                    break
            except Exception:
                pass

        # diagnosa 20 detik
        for i in range(10):
            pg.wait_for_timeout(2000)
            info = pg.evaluate(
                "()=>{const ifs=[...document.querySelectorAll('iframe')]"
                ".map(f=>(f.src||'').slice(0,60));"
                "const box=document.querySelector('.cf-turnstile');"
                "const inp=document.querySelector('input[name=cf-turnstile-response]');"
                "return JSON.stringify({n:ifs.length,ifs:ifs,"
                "shadow:!!(box&&box.shadowRoot),"
                "boxHtml:box?box.innerHTML.slice(0,160):null,"
                "inp:inp?inp.value.length:-1,"
                "ts:(typeof window.turnstile)});}")
            log("t+%ds %s" % ((i + 1) * 2, info))
            d = json.loads(info)
            if d["inp"] > 200:
                break

        t = tok(pg)
        log("token: %d char" % len(t))
        log("stage: %r" % pg.locator("#stage").inner_text()[:120])

        if len(t) <= 200:
            log("TOKEN KOSONG -> stop")
            pg.screenshot(path=r"C:\Users\botkasir\pd_debug3.png")
        else:
            log("klik Claim...")
            pg.click("#b")
            try:
                pg.wait_for_url("**/final-claim-%s**" % COIN, timeout=90000)
                log("REDIRECT OK: %s" % pg.url[:110])
            except Exception:
                st = ""
                try:
                    st = pg.locator("#stage").inner_text()[:150]
                except Exception:
                    pass
                er = ""
                if pg.locator("#err").count():
                    er = pg.locator("#err").inner_text()[:150]
                log("tidak redirect; stage=%r err=%r" % (st, er))
                pg.screenshot(path=r"C:\Users\botkasir\pd_debug3.png")

            # kalau di final page -> lanjut
            if "final-claim" in pg.url:
                try:
                    pg.wait_for_selector("#rb", timeout=90000)
                    log("tombol Claim now muncul")
                    pg.click("#rb")
                    pg.wait_for_selector("#emailModal:not(.hide)", timeout=15000)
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
                    while time.time() - t0 < 60:
                        st = pg.locator("#stage").inner_text()
                        if "Payment sent" in st or "\u2713" in st:
                            log("SUKSES: %s" % st[:250].replace("\n", " | "))
                            break
                        if "no ad-load" in st.lower():
                            log("GAGAL ad-rule: %s" % st[:200])
                            break
                        pg.wait_for_timeout(1500)
                    else:
                        log("timeout; stage=%r"
                            % pg.locator("#stage").inner_text()[:250])
                except Exception as e:
                    log("final flow error: %s" % str(e)[:250])
                pg.screenshot(path=r"C:\Users\botkasir\pd_debug3.png")
    finally:
        b.close()
