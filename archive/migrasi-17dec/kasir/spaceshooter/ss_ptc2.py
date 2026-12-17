"""ss_ptc2.py - uji PTC spaceshooter: klik anchor asli (popup + referrer)."""
import json
import sys

from playwright.sync_api import sync_playwright

BASE = "https://spaceshooter.net"
PORT = 9224


def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % PORT)
        ctx = browser.contexts[0]
        popups = []
        ctx.on("page", lambda pg: popups.append(pg))
        page = ctx.new_page()
        try:
            page.goto(BASE + "/ptc/ltc", wait_until="domcontentloaded", timeout=60000)
            for i in range(20):
                page.wait_for_timeout(2000)
                t = page.title()
                if t and not any(k in t.lower() for k in ("moment", "verifikasi", "checking", "tunggu", "loading")):
                    break
            page.wait_for_timeout(2500)
            print("url:", page.url[:100], "| title:", page.title())
            n = page.evaluate("() => document.querySelectorAll('a.btn_ptc').length")
            print("jumlah iklan:", n)
            # klik iklan pertama sambil dengar popup
            page.evaluate("() => { const a = document.querySelector('a.btn_ptc'); if (a) a.click(); }")
            pg2 = None
            for _ in range(20):
                page.wait_for_timeout(1000)
                if popups:
                    pg2 = popups[0]
                    break
            if not pg2:
                print("tidak ada popup; tab aktif:", [x.url[:80] for x in ctx.pages])
                return
            print("popup:", pg2.url[:120])
            for i in range(30):
                pg2.wait_for_timeout(4000)
                info = pg2.evaluate("""() => JSON.stringify({
                  url: location.href.slice(0, 130),
                  title: document.title.slice(0, 50),
                  text: (document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 300),
                  btns: Array.from(document.querySelectorAll('button, a.btn, input[type=submit], a'))
                    .map(b => (b.innerText || b.value || '').trim().replace(/\\s+/g,' ').slice(0, 35))
                    .filter(t => /claim|reward|continue|next|back|verify|closed|goto/i.test(t)).slice(0, 8)
                })""")
                d = json.loads(info)
                print("poll", i, d["url"][:110], "|", d["btns"], "|", d["text"][:140])
                if "spaceshooter.net" in d["url"]:
                    print("KEMBALI KE SITUS:", d["url"])
                    break
                if i % 6 == 5:
                    klik = pg2.evaluate("""() => {
                      const c = Array.from(document.querySelectorAll('button, a.btn, input[type=submit], a'))
                        .find(b => /claim|reward|continue|verify|next/i.test((b.innerText || b.value || '').trim()));
                      if (c) { c.click(); return 'klik:' + (c.innerText || c.value || '').trim().slice(0, 40); }
                      return 'no-btn';
                    }""")
                    print("  coba klik:", klik)
            pg2.wait_for_timeout(4000)
            print("akhir popup:", pg2.url[:130])
            # cek status ptc setelahnya
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(3000)
            sisa = page.evaluate("() => document.querySelectorAll('a.btn_ptc').length")
            txt = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,400)")
            print("sisa iklan:", sisa, "|", txt)
            try:
                pg2.close()
            except Exception:
                pass
        finally:
            try:
                page.close()
            except Exception:
                pass
    print("SELESAI")


if __name__ == "__main__":
    main()
