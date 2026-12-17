"""ss_view4.py - ambil HTML view via ctx.request (lolos CORS, cookie konteks)."""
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
        try:
            r = ctx.request.get(href, headers={"Referer": BASE + "/ptc/ltc",
                                               "Accept": "text/html,application/xhtml+xml"},
                                timeout=30000)
            body = r.text()
            print("status:", r.status, "| len:", len(body))
            print(body[:5000])
            open(r"C:\Users\botkasir\spaceshooter\bitco_view.html", "w", encoding="utf-8").write(body)
            print("saved bitco_view.html")
        except Exception as e:
            print("err:", str(e)[:300])
    print("SELESAI")


if __name__ == "__main__":
    main()
