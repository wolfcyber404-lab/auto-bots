import json, os, sys
sys.path.insert(0, r"C:\Users\botkasir\spaceshooter")
from playwright.sync_api import sync_playwright
cfg = json.load(open(r"C:\Users\botkasir\spaceshooter\ss_config.json"))
print("cookie keys:", list(cfg.keys()))
raw = cfg.get("cookie","")
print("cookie len:", len(raw), "| head:", raw[:60])
ck = []
for kv in raw.split("; "):
    if "=" in kv:
        k, v = kv.split("=", 1)
        ck.append({"name": k, "value": v, "domain": ".spaceshooter.net", "path": "/"})
print("pairs:", [c["name"] for c in ck])
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9224")
    ctx = b.contexts[0]
    pg = ctx.new_page()
    ctx.add_cookies(ck)
    pg.goto("https://spaceshooter.net/dashboard", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(4000)
    print("url:", pg.url)
    txt = pg.evaluate("() => (document.body.innerText||'').slice(0,300)") or ""
    print("TXT:", txt.replace(chr(10), " | ")[:300])
    pg.close(); b.close()
