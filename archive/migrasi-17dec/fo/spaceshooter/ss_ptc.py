"""ss_ptc.py - uji alur PTC/Surf spaceshooter (kasir): buka iklan, tunggu, klaim."""
import sys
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
            page.goto(BASE + "/ptc/ltc", wait_until="domcontentloaded", timeout=60000)
            for i in range(20):
                page.wait_for_timeout(2000)
                t = page.title()
                if t and not any(k in t.lower() for k in ("moment", "verifikasi", "checking", "tunggu", "loading")):
                    break
            page.wait_for_timeout(2500)
            print("url:", page.url[:110], "| title:", page.title())
            ad = page.evaluate("""() => {
              const links = Array.from(document.querySelectorAll('a'));
              const out = [];
              for (const a of links) {
                const t = (a.innerText || '').trim();
                if (/visit/i.test(t)) {
                  const card = a.closest('.common_card, .card, .ptc, li, tr') || a.parentElement;
                  const txt = card ? card.innerText.replace(/\\s+/g, ' ').slice(0, 140) : '';
                  out.push({ href: a.href, txt, attrs: Array.from(a.attributes).map(x => x.name + '=' + x.value.slice(0, 60)) });
                }
              }
              return JSON.stringify(out.slice(0, 4), null, 1);
            }""")
            print("ADS:", ad)
            import json
            ads = json.loads(ad)
            if not ads:
                print("tidak ada iklan"); return
            href = ads[0]["href"]
            print("buka:", href)
            pg2 = ctx.new_page()
            try:
                pg2.goto(href, wait_until="domcontentloaded", timeout=60000)
            except Exception as e:
                print("goto:", str(e)[:120])
            for i in range(24):
                pg2.wait_for_timeout(5000)
                info = pg2.evaluate("""() => JSON.stringify({
                  url: location.href.slice(0, 120),
                  title: document.title.slice(0, 60),
                  btns: Array.from(document.querySelectorAll('button, a.btn, input[type=submit], a'))
                    .map(b => (b.innerText || b.value || '').trim().replace(/\\s+/g,' ').slice(0, 40))
                    .filter(t => /claim|reward|continue|next|back|verify|closed/i.test(t)).slice(0, 8),
                  text: (document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 350)
                })""")
                print("poll", i, info)
                if "spaceshooter.net" in info and "ptc" in info:
                    break
            klik = pg2.evaluate("""() => {
              const c = Array.from(document.querySelectorAll('button, a.btn, input[type=submit], a'))
                .find(b => /claim|reward|continue|verify/i.test((b.innerText || b.value || '').trim()));
              if (c) { c.click(); return 'klik:' + (c.innerText || c.value || '').trim().slice(0, 40); }
              return 'no-btn';
            }""")
            print("klik:", klik)
            pg2.wait_for_timeout(8000)
            print("akhir url:", pg2.url[:130])
            akhir = pg2.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,500)")
            print("akhir text:", akhir)
            pg2.close()
        finally:
            try:
                page.close()
            except Exception:
                pass
    print("SELESAI")


if __name__ == "__main__":
    main()
