"""ss_cf.py - uji lolos Cloudflare spaceshooter.net di kasir (tunggu lama)."""
import time

from playwright.sync_api import sync_playwright

COOKIE_STR = ("_ga=GA1.1.1653293663.1796937034; "
              "bitmedia_fid=eyJmaWQiOiI1NTJlM2QwMDA4NTc1ZjU3ODg4NzVlYmIzNzIyOTczMCIsImZpZ25vdWEiOiJlMWU5ODgyOWU5MzEyZWVkYmU1YjI2OWFkMzRmYmJmZCJ9; "
              "ci_session=lllfo5p3np2i2fjcg0jolllq5gfej3h0; uf=21349236285028b95dae52be447a446b; "
              "utt=Asia/Jakarta; ls=id-ID,id,en-US,en,zh-TW,zh-CN; accountValidate=7444; "
              "_ga_930XKJJY64=GS2.1.s1796954130$o2$g1$t1796954180$j10$l0$h0")
BASE = "https://spaceshooter.net"
PROFILE = r"C:\Users\botkasir\spaceshooter\chrome-profile"


def main():
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False,
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled",
                  "--disable-features=IsolateOrigins,site-per-process"],
            locale="id-ID", viewport={"width": 1366, "height": 900},
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"))
        cookies = []
        for kv in COOKIE_STR.split("; "):
            if "=" in kv:
                k, v = kv.split("=", 1)
                cookies.append({"name": k, "value": v, "domain": ".spaceshooter.net", "path": "/"})
        ctx.add_cookies(cookies)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            print("goto:", str(e)[:120])
        ok = False
        for i in range(45):
            page.wait_for_timeout(2000)
            t = page.title()
            if t and not any(k in t.lower() for k in ("moment", "verifikasi", "checking", "tunggu", "loading")):
                ok = True
                break
        print("iter:", i, "title:", page.title(), "| url:", page.url[:120], "| lolos:", ok)
        page.wait_for_timeout(3000)
        txt = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,600)")
        print("TEXT:", txt)
        ctx.close()


if __name__ == "__main__":
    main()
