#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pd_debug.py — debug langkah klaim DOGE: status setelah klik Claim."""
import time

from playwright.sync_api import sync_playwright

EMAIL = "dodykurniaw4n@gmail.com"
EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def log(m):
    print(m, flush=True)


def tok(pg):
    try:
        return pg.evaluate(
            "()=>{try{const w=window.turnstile;"
            "if(!w||!w.getResponse)return '';return w.getResponse()||'';}"
            "catch(e){return '';}}")
    except Exception:
        return ""


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EXE, headless=False,
                          args=["--no-sandbox"])
    try:
        pg = b.new_context(locale="en-US").new_page()
        pg.goto("https://pandafaucet.com/claim-doge",
                wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(4000)
        log("url: %s" % pg.url)
        log("stage: %r" % pg.locator("#stage").inner_text()[:200])
        log("err: %r" % (pg.locator("#err").inner_text()[:200] if
                         pg.locator("#err").count() else ""))
        log("btn #b ada: %d" % pg.locator("#b").count())

        # coba klik checkbox turnstile
        for i in range(15):
            t = tok(pg)
            if t:
                log("token: %d char" % len(t))
                break
            try:
                fr = pg.frame_locator("iframe[src*='challenges.cloudflare.com']")
                fr.locator("input[type=checkbox], body").first.click(timeout=1200)
                log("klik checkbox")
            except Exception as e:
                log("klik gagal: %s" % str(e)[:80])
            pg.wait_for_timeout(1500)
        else:
            log("token kosong setelah 15 percobaan")

        # klik claim kalau ada
        if pg.locator("#b").count():
            log("klik #b...")
            pg.click("#b")
            for i in range(20):
                pg.wait_for_timeout(1500)
                u = pg.url
                st = ""
                try:
                    st = pg.locator("#stage").inner_text()[:180]
                except Exception:
                    pass
                er = ""
                try:
                    if pg.locator("#err").count():
                        er = pg.locator("#err").inner_text()[:150]
                except Exception:
                    pass
                log("t+%ds url=%s stage=%r err=%r" % (i * 15 // 10, u[:90], st, er))
                if "final-claim" in u:
                    log("REDIRECT OK")
                    break
        else:
            log("tidak ada #b; html stage:")
            log(pg.locator("#stage").inner_html()[:500])
        pg.screenshot(path=r"C:\Users\botkasir\pd_debug.png")
    finally:
        b.close()
