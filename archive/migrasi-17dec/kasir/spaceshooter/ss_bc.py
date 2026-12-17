"""ss_bc.py - telusuri rantai request bitcotasks dari PTC spaceshooter."""
import json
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
        log = []
        pg2_holder = {}

        def on_resp(r):
            if "bitcotasks" in r.url:
                try:
                    hdr = r.request.headers
                except Exception:
                    hdr = {}
                log.append({"st": r.status, "url": r.url[:160],
                            "req_headers": {k: v[:80] for k, v in hdr.items()
                                            if k.lower() in ("referer", "origin", "user-agent", "cookie", "sec-fetch-site")}})

        def on_page(pg):
            pg2_holder["pg"] = pg
            pg.on("response", on_resp)

        ctx.on("page", on_page)
        with page.expect_popup(timeout=15000) as pi:
            page.locator("a.btn_ptc").first.click()
        pg2 = pi.value
        pg2.on("response", on_resp)
        pg2.wait_for_timeout(8000)
        print("== responses ==")
        for e in log:
            print(json.dumps(e)[:400])
        # body /lead
        body = pg2.evaluate("() => document.documentElement.outerHTML.slice(0, 1500)")
        print("== body ==\n", body)
        # coba reload /lead dgn referer spaceshooter
        u = pg2.url
        print("== retry dgn referer ==")
        try:
            r = pg2.request.get(u, headers={"Referer": "https://spaceshooter.net/ptc/ltc",
                                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"})
            print("status:", r.status, "| body:", (r.text() or "")[:400])
        except Exception as e:
            print("err:", str(e)[:200])
        try:
            pg2.close()
        except Exception:
            pass
    print("SELESAI")


if __name__ == "__main__":
    main()
