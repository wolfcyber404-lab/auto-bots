# fj_probe2.py - inspeksi detail: konteks "turnstile" di HTML, isi
# #claim-form, countdown, dan script error.
import re
import sys

sys.path.insert(0, r"C:\Users\botkasir\faucetjems")
import faucetjems_auto as A

b = A.FaucetJemsBot()
try:
    b.start()
    b.goto("/")
    p = b.page
    html = p.content()
    print("== konteks turnstile ==")
    for m in re.finditer("turnstile", html, re.I):
        s = max(0, m.start() - 140)
        print("...", html[s:m.end() + 160].replace("\n", " ")[:320], "\n")
    print("== claim-form outerHTML ==")
    print(p.evaluate(
        """() => { const f = document.getElementById('claim-form');
                   return f ? f.outerHTML.slice(0, 1200) : 'TIDAK ADA'; }"""))
    print("== countdown ==", p.evaluate(
        """() => { const c = document.getElementById('countdown');
                   return c ? JSON.stringify({next: c.dataset.next,
                     txt: c.textContent.trim().slice(0, 40)}) : 'no el'; }"""))
    print("== script src cf/turnstile ==", p.evaluate(
        """() => [...document.scripts].map(s => s.src)
                    .filter(s => /turnstile|challenges|cf/.test(s))"""))
    print("== window.turnstile ==", p.evaluate(
        """() => typeof window.turnstile"""))
    print("== error console ==", p.evaluate(
        """() => window.__errs || 'n/a'"""))
    # dengar error selama 3 detik
    p.evaluate("""() => { window.__e2 = [];
        window.addEventListener('error', e => window.__e2.push(
            String(e.message).slice(0,120) + ' @' + String(e.filename).slice(0,60))); }""")
    p.wait_for_timeout(3000)
    print("== error 3 dtk ==", p.evaluate("() => window.__e2"))
    # klik CLAIM NOW kalau ada
    try:
        loc = p.locator("text=CLAIM NOW").first
        if loc.count():
            loc.click(timeout=3000)
            p.wait_for_timeout(2500)
            print("== setelah klik CLAIM NOW ==")
            print("sitekey:", p.evaluate(
                """() => { const el = document.querySelector(
                             '#claim-form [data-sitekey], [data-sitekey]');
                           return el ? el.dataset.sitekey : ''; }"""))
            print("iframe cf:", p.evaluate(
                """() => [...document.querySelectorAll('iframe')]
                         .map(f => f.src.slice(0, 90))"""))
    except Exception as e:
        print("klik CLAIM NOW err:", str(e)[:120])
except Exception as e:
    print("PROBE ERR:", repr(e)[:300])
finally:
    try:
        b.stop()
    except Exception:
        pass
print("=== SELESAI ===")
