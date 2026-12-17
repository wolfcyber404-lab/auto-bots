"""ss_hc_click.py - uji klik checkbox hCaptcha langsung di Chrome kasir (tanpa solver)."""
import json
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "https://spaceshooter.net"
PORT = 9224
COIN = sys.argv[1] if len(sys.argv) > 1 else "pepe"


def wait_ok(page, tries=25):
    for _ in range(tries):
        page.wait_for_timeout(2000)
        t = page.title() or ""
        if t and not any(k in t.lower() for k in
                         ("moment", "verifikasi", "checking", "tunggu", "loading")):
            return True
    return False


def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % PORT)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        url = BASE + "/faucet/" + COIN
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        if not wait_ok(page):
            print("halaman gagal")
            return
        page.wait_for_timeout(3000)
        info = page.evaluate("""() => {
          const ifr = Array.from(document.querySelectorAll('iframe'))
            .map(f => (f.src||'').slice(0,90));
          const ts = Array.from(document.querySelectorAll(
            'textarea[name="h-captcha-response"], input[name="h-captcha-response"]'))
            .map(e => (e.value||'').length);
          return JSON.stringify({iframes: ifr, tokens: ts});
        }""")
        print("WIDGET:", info)
        # klik checkbox via frame hCaptcha
        clicked = False
        for fr in page.frames:
            if "hcaptcha.com" in (fr.url or ""):
                try:
                    box = fr.locator("div[role=checkbox], #checkbox, input[type=checkbox]")
                    if box.count() > 0:
                        box.first.click(timeout=8000)
                        clicked = True
                        print("checkbox diklik di frame:", fr.url[:70])
                except Exception as e:
                    print("klik gagal:", str(e)[:140])
        if not clicked:
            # fallback: klik koordinat iframe
            try:
                el = page.locator('iframe[src*="hcaptcha.com"]').first
                el.click(force=True, timeout=8000)
                clicked = True
                print("iframe diklik (force)")
            except Exception as e:
                print("iframe click gagal:", str(e)[:140])
        # tunggu + pantau
        for i in range(20):
            page.wait_for_timeout(3000)
            st = page.evaluate("""() => {
              const v = Array.from(document.querySelectorAll(
                'textarea[name="h-captcha-response"], input[name="h-captcha-response"]'))
                .map(e => e.value||'').sort((a,b)=>b.length-a.length)[0] || '';
              const ifr = Array.from(document.querySelectorAll('iframe[src*="hcaptcha"]'))
                .map(f => (f.src||'').slice(0,60));
              const vis = Array.from(document.querySelectorAll('iframe[src*="hcaptcha"]'))
                .map(f => { const r = f.getBoundingClientRect();
                  return Math.round(r.width)+'x'+Math.round(r.height); });
              return JSON.stringify({tokLen: v.length, tok: v.slice(0,40),
                                     ifr: ifr, size: vis});
            }""")
            d = json.loads(st)
            print("poll", i, "tokLen=", d["tokLen"], "| size=", d["size"])
            if d["tokLen"] > 30:
                print("TOKEN DIDAPAT:", d["tokLen"], "chars")
                break
            # kalau ada challenge (iframe besar), klik elemen di dalam
            if i % 4 == 3:
                for fr in page.frames:
                    if "hcaptcha.com" in (fr.url or ""):
                        try:
                            fr.evaluate("""() => {
                              const c = document.querySelector('div[role=checkbox]');
                              if (c) c.click();
                            }""")
                        except Exception:
                            pass
        after = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,300)")
        print("TEXT:", after)
    print("SELESAI")


if __name__ == "__main__":
    main()
