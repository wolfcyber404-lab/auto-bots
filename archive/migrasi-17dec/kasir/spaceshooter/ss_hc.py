"""ss_hc.py - uji solve hCaptcha TRAWL + klaim faucet spaceshooter (kasir)."""
import os
import sys
import time

os.environ.setdefault("TRAWL_API", "http://192.168.1.33:8191")
sys.path.insert(0, r"C:\Users\botkasir\spaceshooter")
import trawl_captcha as tc  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "https://spaceshooter.net"
PORT = 9224
COIN = sys.argv[1] if len(sys.argv) > 1 else "ltc"


def main():
    url = BASE + "/faucet/" + COIN
    print("minta token TRAWL untuk", url, flush=True)
    t0 = time.time()
    tok = tc.solve_hcaptcha(url, timeout=150, tag="ss" + COIN)
    print("token:", (len(tok) if tok else None), "wall=%.1fs" % (time.time() - t0),
          "| err:", tc.LAST_ERROR[:200], flush=True)
    if not tok:
        return 1
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % PORT)
        ctx = browser.contexts[0]
        page = ctx.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            for i in range(20):
                page.wait_for_timeout(2000)
                t = page.title()
                if t and not any(k in t.lower() for k in ("moment", "verifikasi", "checking", "tunggu", "loading")):
                    break
            page.wait_for_timeout(2000)
            # suntik token ke SEMUA textarea respons
            filled = page.evaluate("""(tok) => {
              let n = 0;
              document.querySelectorAll('textarea[name="h-captcha-response"], textarea[name="g-recaptcha-response"]')
                .forEach(e => { e.value = tok; e.dispatchEvent(new Event('input', {bubbles:true})); n++; });
              return n;
            }""", tok)
            print("textarea diisi:", filled)
            # tunggu tombol aktif lalu klik
            for i in range(30):
                page.wait_for_timeout(1000)
                state = page.evaluate("""() => {
                  const b = document.querySelector('form[action*="faucet/verify"] button');
                  return b ? (b.disabled ? 'dis' : 'en:' + (b.innerText||'').slice(0,20)) : 'none';
                }""")
                if state.startswith("en:"):
                    break
            print("tombol:", state)
            page.evaluate("""() => {
              const b = document.querySelector('form[action*="faucet/verify"] button');
              if (b) b.click();
            }""")
            page.wait_for_timeout(8000)
            try:
                page.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                pass
            txt = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,1400)")
            print("url:", page.url[:120])
            print("HASIL:", txt)
        finally:
            page.close()
    print("SELESAI")
    return 0


if __name__ == "__main__":
    sys.exit(main())
