import json, os, sys
sys.path.insert(0, r"C:\Users\botkasir\spaceshooter")
os.environ.setdefault("TRAWL_API", "http://192.168.1.33:8191")
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9224")
    ctx = b.contexts[0]
    print("tabs:", len(ctx.pages))
    pg = ctx.new_page()
    pg.goto("https://spaceshooter.net/dashboard", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(3000)
    print("url:", pg.url)
    txt = pg.evaluate("() => (document.body.innerText||'').slice(0,500)") or ""
    print("TXT:", txt.replace(chr(10), " | ")[:400])
    pg.close()
    b.close()
