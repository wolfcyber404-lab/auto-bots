#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pd_debug2.py — cek kenapa widget turnstile tidak muncul di claim-doge."""
import time

from playwright.sync_api import sync_playwright

EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def log(m):
    print(m, flush=True)


with sync_playwright() as p:
    b = p.chromium.launch(executable_path=EXE, headless=False,
                          args=["--no-sandbox"])
    try:
        ctx = b.new_context(locale="en-US")
        pg = ctx.new_page()
        # catat request yg gagal / diblokir
        pg.on("requestfailed", lambda r: log("FAILED %s -> %s"
                                             % (r.url[:110], r.failure)))
        pg.on("response", lambda r: log("RESP %d %s" % (r.status, r.url[:110]))
              if ("challenges.cloudflare" in r.url or r.status >= 400
                  and "bmcdn" not in r.url) else None)

        pg.goto("https://pandafaucet.com/claim-doge",
                wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(8000)

        log("== state ==")
        log("url: %s" % pg.url)
        log("overlay adblock visible: %s"
            % pg.locator("#adblock:not(.hide)").count())
        try:
            v = pg.locator("#adblock").first.is_visible()
            log("overlay adblock is_visible: %s" % v)
        except Exception:
            pass
        log("window.turnstile: %s"
            % pg.evaluate("()=>typeof window.turnstile"))
        log("iframe challenges: %d"
            % pg.locator("iframe[src*='challenges.cloudflare.com']").count())
        log("iframe total: %d" % pg.locator("iframe").count())
        for i in range(min(8, pg.locator("iframe").count())):
            try:
                f = pg.locator("iframe").nth(i)
                log("  iframe[%d] src=%s vis=%s"
                    % (i, (f.get_attribute("src") or "?")[:90],
                       f.is_visible()))
            except Exception:
                pass
        log("== widget html ==")
        try:
            h = pg.locator(".cf-turnstile").first.inner_html()
            log(h[:600])
        except Exception as e:
            log("no .cf-turnstile: %s" % str(e)[:120])
        log("== stage/err ==")
        log("stage=%r" % pg.locator("#stage").inner_text()[:150])
        if pg.locator("#err").count():
            log("err=%r" % pg.locator("#err").inner_text()[:150])
        pg.screenshot(path=r"C:\Users\botkasir\pd_debug2.png")
        log("screenshot: C:\\Users\\sshuser\\pd_debug2.png")
    finally:
        b.close()
