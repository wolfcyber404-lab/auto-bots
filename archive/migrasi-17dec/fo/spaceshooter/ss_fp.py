"""ss_fp.py - probe halaman faucet spaceshooter (kasir): widget, timer, submit."""
import time

from playwright.sync_api import sync_playwright

BASE = "https://spaceshooter.net"
PORT = 9224


def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % PORT)
        ctx = browser.contexts[0]
        page = ctx.new_page()
        try:
            page.goto(BASE + "/faucet/ltc", wait_until="domcontentloaded", timeout=60000)
            for i in range(20):
                page.wait_for_timeout(2000)
                t = page.title()
                if t and not any(k in t.lower() for k in ("moment", "verifikasi", "checking", "tunggu", "loading")):
                    break
            page.wait_for_timeout(2500)
            print("url:", page.url[:110], "| title:", page.title())
            info = page.evaluate("""() => {
              const f = document.querySelector('form[action*="faucet/verify"]');
              const sels = Array.from(document.querySelectorAll('select[name=captcha] option'))
                .map(o => o.value + (o.selected ? '*' : ''));
              const sites = Array.from(document.querySelectorAll('[data-sitekey]'))
                .map(e => e.getAttribute('data-sitekey') + '@' + (e.className || ''));
              const ifr = Array.from(document.querySelectorAll('iframe'))
                .map(i => (i.src || '').slice(0, 90));
              const ta = Array.from(document.querySelectorAll('textarea, input[name*="response"]'))
                .map(e => e.name + '=' + (e.value || '').length);
              return JSON.stringify({
                form: f ? { action: f.action, html: f.outerHTML.slice(0, 1500) } : null,
                selects: sels, sitekeys: sites, iframes: ifr, resp: ta,
                btn: (document.querySelector('form[action*="faucet/verify"] button, form[action*="faucet/verify"] input[type=submit]') || {}).outerHTML || null,
              }, null, 1);
            }""")
            print("INFO:", info)
            # klik tombol klaim tanpa token -> lihat reaksi
            clicked = page.evaluate("""() => {
              const b = document.querySelector('form[action*="faucet/verify"] button, form[action*="faucet/verify"] input[type=submit]');
              if (!b) return 'no-btn';
              b.click(); return 'clicked:' + (b.innerText || b.value || '').slice(0, 30);
            }""")
            print("klik:", clicked)
            page.wait_for_timeout(6000)
            txt = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,1200)")
            print("SESUDAH KLIK:", txt)
            print("url:", page.url[:120])
        finally:
            page.close()
    print("SELESAI")


if __name__ == "__main__":
    main()
