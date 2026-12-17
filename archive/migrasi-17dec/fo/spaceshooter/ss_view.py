"""ss_view.py - buka langsung href iklan PTC, rekam semua respons + HTML view."""
import json
import sys

from playwright.sync_api import sync_playwright

BASE = "https://spaceshooter.net"
PORT = 9224


def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % PORT)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(BASE + "/ptc/ltc", wait_until="domcontentloaded", timeout=60000)
        for i in range(20):
            page.wait_for_timeout(2000)
            t = page.title()
            if t and not any(k in t.lower() for k in ("moment", "verifikasi", "checking", "tunggu", "loading")):
                break
        page.wait_for_timeout(2000)
        href = page.evaluate("() => { const a = document.querySelector('a.btn_ptc'); return a ? a.href : null; }")
        print("href:", (href or "")[:200])
        if not href:
            return
        pg2 = ctx.new_page()
        evs = []
        pg2.on("response", lambda r: evs.append("%d %s" % (r.status, r.url[:170])))
        pg2.on("request", lambda r: evs.append("REQ %s %s" % (r.method, r.url[:170]))
               if "bitcotasks" in r.url and r.resource_type in ("document", "xhr", "fetch") else None)
        try:
            pg2.goto(href, wait_until="domcontentloaded", timeout=45000)
        except Exception as e:
            print("goto:", str(e)[:120])
        pg2.wait_for_timeout(12000)
        print("== events ==")
        for e in evs[:40]:
            print(" ", e)
        print("url akhir:", pg2.url[:170])
        html = pg2.evaluate("() => document.documentElement.outerHTML")
        print("== html (%d) ==" % len(html))
        print(html[:3500])
        txt = pg2.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,400)")
        print("== text ==", txt)
        pg2.close()
    print("SELESAI")


if __name__ == "__main__":
    main()
