"""ss_ptc3.py - uji PTC spaceshooter: trusted click + expect_popup, tunggu hop host."""
import json
import sys

from playwright.sync_api import sync_playwright

BASE = "https://spaceshooter.net"
PORT = 9224


def host_of(u):
    try:
        return u.split("//", 1)[1].split("/", 1)[0]
    except Exception:
        return ""


def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % PORT)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto(BASE + "/ptc/ltc", wait_until="domcontentloaded", timeout=60000)
            for i in range(20):
                page.wait_for_timeout(2000)
                t = page.title()
                if t and not any(k in t.lower() for k in ("moment", "verifikasi", "checking", "tunggu", "loading")):
                    break
            page.wait_for_timeout(2500)
            n = page.evaluate("() => document.querySelectorAll('a.btn_ptc').length")
            print("jumlah iklan:", n, "| page:", page.url[:90])
            pg2 = None
            try:
                with page.expect_popup(timeout=15000) as pi:
                    page.locator("a.btn_ptc").first.click()
                pg2 = pi.value
            except Exception as e:
                print("tidak ada popup:", str(e)[:140])
            if not pg2:
                print("tab sekarang:", [x.url[:80] for x in ctx.pages])
                return
            print("popup awal:", pg2.url[:120])
            # fase 1: tunggu sampai keluar dari spaceshooter (max 40s)
            hopped = False
            for i in range(20):
                pg2.wait_for_timeout(2000)
                u = pg2.url
                if u and "spaceshooter.net" not in u and not u.startswith("about:"):
                    hopped = True
                    print("hop ke:", u[:130], "(%ds)" % ((i + 1) * 2))
                    break
            if not hopped:
                print("tak hop; url:", pg2.url[:130])
                txt = pg2.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,300)")
                print("text:", txt)
            # fase 2: poll sampai kembali ke spaceshooter / ada tombol klaim
            for i in range(30):
                pg2.wait_for_timeout(4000)
                info = pg2.evaluate("""() => JSON.stringify({
                  url: location.href.slice(0, 130),
                  text: (document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 260),
                  btns: Array.from(document.querySelectorAll('button, a.btn, input[type=submit], a'))
                    .map(b => (b.innerText || b.value || '').trim().replace(/\\s+/g,' ').slice(0, 35))
                    .filter(t => /claim|reward|continue|next|back|verify|closed|go to/i.test(t)).slice(0, 8)
                })""")
                d = json.loads(info)
                print("poll", i, host_of(d["url"]), "|", d["btns"], "|", d["text"][:120])
                if "spaceshooter.net" in d["url"] and i > 0:
                    print("KEMBALI:", d["url"])
                    break
                if d["btns"]:
                    klik = pg2.evaluate("""() => {
                      const c = Array.from(document.querySelectorAll('button, a.btn, input[type=submit], a'))
                        .find(b => /claim|reward|continue|verify|next|go to/i.test((b.innerText || b.value || '').trim()));
                      if (c) { c.click(); return 'klik:' + (c.innerText || c.value || '').trim().slice(0, 40); }
                      return 'no-btn';
                    }""")
                    print("  klik:", klik)
            pg2.wait_for_timeout(3000)
            print("akhir popup:", pg2.url[:130])
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
            sisa = page.evaluate("() => document.querySelectorAll('a.btn_ptc').length")
            head = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,330)")
            print("sisa iklan:", sisa, "|", head)
            try:
                pg2.close()
            except Exception:
                pass
        finally:
            pass
    print("SELESAI")


if __name__ == "__main__":
    main()
