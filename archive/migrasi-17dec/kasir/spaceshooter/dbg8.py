import json, os, sys, time
sys.path.insert(0, r"C:\Users\botkasir\spaceshooter")
os.environ.setdefault("TRAWL_API", "http://192.168.1.33:8191")
from playwright.sync_api import sync_playwright
import trawl_captcha as tc
cfg = json.load(open(r"C:\Users\botkasir\spaceshooter\ss_config.json"))
email = cfg["email"]
print("email:", email)
tok = tc.solve_hcaptcha("https://spaceshooter.net/", timeout=180, tag="sslogin", attempts=3, cookies=[])
print("token:", (len(tok) if tok else "GAGAL"), tc.LAST_ERROR[:120])
if not tok:
    sys.exit(1)
with sync_playwright() as p:
    b = p.chromium.connect_over_cdp("http://127.0.0.1:9224")
    ctx = b.contexts[0]
    pg = ctx.new_page()
    pg.goto("https://spaceshooter.net/", wait_until="domcontentloaded", timeout=90000)
    pg.wait_for_timeout(4000)
    r = pg.evaluate("""(d) => {
      const f = document.querySelector('form[action*="auth/login"]');
      if (!f) return 'noform';
      const sel = f.querySelector('select[name="captcha"]');
      if (sel) { sel.value = 'hcaptcha'; sel.dispatchEvent(new Event('change',{bubbles:true})); }
      const em = f.querySelector('input[name="email"]');
      em.value = d.email; em.dispatchEvent(new Event('input',{bubbles:true}));
      f.querySelectorAll('textarea[name="h-captcha-response"], textarea[name="g-recaptcha-response"]')
        .forEach(e => { e.value = d.tok; e.dispatchEvent(new Event('input',{bubbles:true})); });
      return 'ok:' + (sel ? Array.from(sel.options).map(o=>o.value).join(',') : 'nosel');
    }""", {"email": email, "tok": tok})
    print("isi form:", r)
    pg.wait_for_timeout(1000)
    pg.evaluate("""() => { const f = document.querySelector('form[action*="auth/login"]'); if (f) f.requestSubmit ? f.requestSubmit() : f.submit(); }""")
    pg.wait_for_timeout(8000)
    try: pg.wait_for_load_state("domcontentloaded", timeout=15000)
    except Exception: pass
    print("url:", pg.url)
    txt = (pg.evaluate("() => (document.body.innerText||'').slice(0,400)") or "")
    print("TXT:", txt.replace(chr(10), " | ")[:380])
    cks = [c for c in ctx.cookies() if "spaceshooter" in c["domain"]]
    sess = [c for c in cks if c["name"] == "ci_session"]
    for c in sess:
        print("ci_session BARU:", c["value"][:40])
    pg.close(); b.close()
