import json, sys, time
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9224")
    ctx = b.contexts[0]
    pg = ctx.new_page()
    pg.goto("https://spaceshooter.net/dashboard", wait_until="domcontentloaded", timeout=60000)
    for i in range(15):
        pg.wait_for_timeout(3000)
        txt = (pg.evaluate("() => (document.body.innerText||'')") or "")
        u = pg.url
        if "security verification" not in txt and "Performing security" not in txt:
            break
    txt = (pg.evaluate("() => (document.body.innerText||'').slice(0,400)") or "")
    print("url:", pg.url)
    print("TXT:", txt.replace(chr(10), " | ")[:400])
    cks = [c for c in ctx.cookies() if c["name"] in ("cf_clearance","ci_session")]
    for c in cks:
        print("CK", c["name"], c["domain"], c["value"][:30])
    pg.close(); b.close()
