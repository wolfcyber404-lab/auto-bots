from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9224")
    ctx = b.contexts[0]
    pg = ctx.new_page()
    try:
        pg.goto("https://spaceshooter.net/", wait_until="commit", timeout=90000)
    except Exception as e:
        print("goto warn:", str(e)[:100])
    for i in range(15):
        pg.wait_for_timeout(3000)
        txt = (pg.evaluate("() => (document.body.innerText||'')") or "")
        if "security verification" not in txt and len(txt) > 200:
            break
    links = pg.evaluate("""() => Array.from(document.querySelectorAll('a')).map(a => ((a.innerText||'').trim().slice(0,25) + ' -> ' + a.getAttribute('href'))).filter(s => /login|sign|auth|dashboard|faucet/i.test(s))""")
    for l in links[:20]:
        print("LINK", l)
    # klik Login -> lihat modal/form
    try:
        pg.click("text=Login", timeout=8000)
        pg.wait_for_timeout(4000)
    except Exception as e:
        print("klik login warn:", str(e)[:100])
    print("url setelah klik:", pg.url)
    txt = (pg.evaluate("() => (document.body.innerText||'').slice(0,400)") or "")
    print("TXT:", txt.replace(chr(10), " | ")[:380])
    forms = pg.evaluate("""() => Array.from(document.querySelectorAll('form')).map(f => ({
        action: f.action, method: f.method,
        inputs: Array.from(f.querySelectorAll('input,button,select,textarea')).map(i => (i.type||'') + ':' + (i.name||i.id||'') + ':' + (i.placeholder||i.innerText||'').slice(0,40))
    }))""")
    for f in forms:
        print("FORM", f["action"], f["method"])
        for i in f["inputs"]:
            print("   ", i)
    pg.close(); b.close()
