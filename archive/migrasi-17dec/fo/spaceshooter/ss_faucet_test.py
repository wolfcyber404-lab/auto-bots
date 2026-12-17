"""ss_faucet_test.py - uji klaim faucet 1 koin penuh (token TRAWL -> submit)."""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("TRAWL_API", "http://192.168.1.33:8191")

from playwright.sync_api import sync_playwright  # noqa: E402
import trawl_captcha as tc  # noqa: E402

BASE = "https://spaceshooter.net"
PORT = 9224
COIN = sys.argv[1] if len(sys.argv) > 1 else "pepe"
CK = ("_ga=GA1.1.1653293663.1796937034; bitmedia_fid=eyJmaWQiOiI1NTJlM2QwMDA4NTc1ZjU3ODg4NzVlYmIzNzIyOTczMCIsImZpZ25vdWEiOiJlMWU5ODgyOWU5MzEyZWVkYmU1YjI2OWFkMzRmYmJmZCJ9; "
      "ci_session=lllfo5p3np2i2fjcg0jolllq5gfej3h0; uf=21349236285028b95dae52be447a446b; utt=Asia/Jakarta; ls=id-ID,id,en-US,en,zh-TW,zh-CN; "
      "accountValidate=7444; _ga_930XKJJY64=GS2.1.s1796954130$o2$g1$t1796954180$j10$l0$h0")


def wait_ok(page, tries=25):
    for _ in range(tries):
        page.wait_for_timeout(2000)
        t = page.title() or ""
        if t and not any(k in t.lower() for k in
                         ("moment", "verifikasi", "checking", "tunggu", "loading")):
            return True
    return False


def main():
    cookies = []
    for kv in CK.split("; "):
        if "=" in kv:
            k, v = kv.split("=", 1)
            cookies.append({"name": k, "value": v,
                            "domain": ".spaceshooter.net", "path": "/"})
    url = BASE + "/faucet/" + COIN
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % PORT)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        if not wait_ok(page):
            print("halaman gagal/CF")
            return
        page.wait_for_timeout(2500)
        d = json.loads(page.evaluate("""() => {
          const f = document.querySelector('form[action*="faucet/verify"]');
          const b = f ? f.querySelector('button') : null;
          const body = (document.body.innerText||'').replace(/\\s+/g,' ');
          return JSON.stringify({form: !!f,
            btn: b ? (b.disabled?'dis':'en')+':'+(b.innerText||'').slice(0,25) : 'none',
            wait: (body.match(/Please wait (\\d+):(\\d+)/)||[]).slice(1,3).join(':'),
            text: body.slice(0,350)});
        }"""))
        print("HALAMAN:", d)
        if not d["form"]:
            return
        if d["wait"]:
            print("cooldown:", d["wait"])
            return
        t0 = time.time()
        tok = tc.solve_hcaptcha(url, timeout=240, tag="test" + COIN, cookies=cookies)
        print("TOKEN: %s (%.0fs) err=%s" % (
            (len(tok) if tok else "GAGAL"), time.time() - t0, tc.LAST_ERROR[:150]))
        if not tok:
            return
        page.evaluate("""(tok) => {
          document.querySelectorAll('textarea[name="h-captcha-response"], textarea[name="g-recaptcha-response"]')
            .forEach(e => { e.value = tok; e.dispatchEvent(new Event('input', {bubbles:true})); });
        }""", tok)
        state = "none"
        for _ in range(45):
            page.wait_for_timeout(1000)
            state = page.evaluate("""() => {
              const b = document.querySelector('form[action*="faucet/verify"] button');
              return b ? (b.disabled ? 'dis' : 'en') : 'none';
            }""")
            if state == "en":
                break
        print("tombol:", state)
        if state != "en":
            txt = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,400)")
            print("text:", txt)
            return
        page.evaluate("""() => {
          const b = document.querySelector('form[action*="faucet/verify"] button');
          if (b) b.click();
        }""")
        page.wait_for_timeout(9000)
        try:
            page.wait_for_load_state("domcontentloaded", timeout=15000)
        except Exception:
            pass
        after = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,700)")
        print("HASIL:", after)
        m = re.search(r"(success|claimed|berhasil|sent|received|earn)", after, re.I)
        print("SUKSES!" if m else "TANDA SUKSES TAK ADA")
    print("SELESAI")


if __name__ == "__main__":
    main()
