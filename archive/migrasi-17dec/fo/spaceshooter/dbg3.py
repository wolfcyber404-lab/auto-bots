import json, sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9224")
    ctx = b.contexts[0]
    cks = [c for c in ctx.cookies() if "spaceshooter" in c["domain"]]
    for c in cks:
        print("CK", c["name"], "| dom", c["domain"], "| path", c["path"], "| exp", c.get("expires"), "| val", c["value"][:40])
    # bersihkan semua cookie spaceshooter, lalu suntik config
    if cks:
        ctx.clear_cookies()
        print("dibersihkan:", len(cks))
    cfg = json.load(open(r"C:\Users\botkasir\spaceshooter\ss_config.json"))
    ck = []
    for kv in cfg["cookie"].split("; "):
        if "=" in kv:
            k, v = kv.split("=", 1)
            ck.append({"name": k, "value": v, "domain": ".spaceshooter.net", "path": "/"})
    ctx.add_cookies(ck)
    pg = ctx.new_page()
    pg.goto("https://spaceshooter.net/dashboard", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(4000)
    print("url:", pg.url)
    txt = pg.evaluate("() => (document.body.innerText||'').slice(0,200)") or ""
    print("TXT:", txt.replace(chr(10), " | ")[:200])
    pg.close(); b.close()
