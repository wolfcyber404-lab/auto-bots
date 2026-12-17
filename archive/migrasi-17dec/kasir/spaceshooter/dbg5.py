import json, sys
from playwright.sync_api import sync_playwright
cfg = json.load(open(r"C:\Users\botkasir\spaceshooter\ss_config.json"))
print("site:", cfg.get("site"), "| email:", cfg.get("email"))
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9224")
    ctx = b.contexts[0]
    pg = ctx.new_page()
    pg.goto("https://spaceshooter.net/login", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(5000)
    print("url:", pg.url)
    txt = (pg.evaluate("() => (document.body.innerText||'').slice(0,500)") or "")
    print("TXT:", txt.replace(chr(10), " | ")[:450])
    # daftar form & input
    forms = pg.evaluate("""() => Array.from(document.querySelectorAll('form')).map(f => ({
        action: f.action, method: f.method,
        inputs: Array.from(f.querySelectorAll('input,button,select,textarea')).map(i => i.type + ':' + (i.name||i.id||'') + ':' + (i.placeholder||i.innerText||'').slice(0,40))
    }))""")
    for f in forms:
        print("FORM", f["action"], f["method"])
        for i in f["inputs"]:
            print("   ", i)
    pg.close(); b.close()
