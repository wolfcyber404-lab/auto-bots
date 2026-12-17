"""ss_view3.py - ambil HTML view bitcotasks via fetch dari halaman spaceshooter."""
import sys

from playwright.sync_api import sync_playwright

BASE = "https://spaceshooter.net"
PORT = 9224


def main():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % PORT)
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(BASE + "/ptc/ltc", wait_until="domcontentloaded", timeout=60000)
        for i in range(20):
            page.wait_for_timeout(2000)
            t = page.title()
            if t and not any(k in t.lower() for k in ("moment", "verifikasi", "checking", "tunggu", "loading")):
                break
        page.wait_for_timeout(2000)
        href = page.evaluate("() => { const a = document.querySelector('a.btn_ptc'); return a ? a.href : null; }")
        print("href:", (href or "")[:130])
        if not href:
            return
        res = page.evaluate("""async (u) => {
          try {
            const r = await fetch(u, {credentials: 'include'});
            const t = await r.text();
            return JSON.stringify({st: r.status, len: t.length, body: t.slice(0, 6000)});
          } catch (e) { return JSON.stringify({err: String(e).slice(0, 200)}); }
        }""", href)
        print("FETCH:", res[:6500])
        # kalau HTML, simpan
        import json
        try:
            d = json.loads(res)
            if d.get("body"):
                open(r"C:\Users\botkasir\spaceshooter\bitco_view.html", "w", encoding="utf-8").write(d["body"])
                print("saved bitco_view.html", d["len"])
        except Exception as e:
            print("parse:", e)
    print("SELESAI")


if __name__ == "__main__":
    main()
