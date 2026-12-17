"""ss_cf2.py - luncurkan Chrome manual (tanpa flag automation) + connect CDP, uji CF kasir."""
import subprocess
import time

from playwright.sync_api import sync_playwright

COOKIE_STR = ("_ga=GA1.1.1653293663.1796937034; "
              "bitmedia_fid=eyJmaWQiOiI1NTJlM2QwMDA4NTc1ZjU3ODg4NzVlYmIzNzIyOTczMCIsImZpZ25vdWEiOiJlMWU5ODgyOWU5MzEyZWVkYmU1YjI2OWFkMzRmYmJmZCJ9; "
              "ci_session=lllfo5p3np2i2fjcg0jolllq5gfej3h0; uf=21349236285028b95dae52be447a446b; "
              "utt=Asia/Jakarta; ls=id-ID,id,en-US,en,zh-TW,zh-CN; accountValidate=7444; "
              "_ga_930XKJJY64=GS2.1.s1796954130$o2$g1$t1796954180$j10$l0$h0")
BASE = "https://spaceshooter.net"
PROFILE = r"C:\Users\botkasir\spaceshooter\chrome-profile"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PORT = 9224


def chrome_up():
    import urllib.request
    try:
        urllib.request.urlopen("http://127.0.0.1:%d/json/version" % PORT, timeout=3).read()
        return True
    except Exception:
        pass
    subprocess.Popen([CHROME,
                      "--remote-debugging-port=%d" % PORT,
                      "--user-data-dir=" + PROFILE,
                      "--no-first-run", "--no-default-browser-check",
                      "--disable-background-timer-throttling",
                      "--window-size=1366,900",
                      "about:blank"],
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(30):
        time.sleep(2)
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/json/version" % PORT, timeout=3).read()
            return True
        except Exception:
            continue
    return False


def main():
    if not chrome_up():
        print("CHROME GAGAL START")
        return
    print("chrome CDP siap")
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % PORT)
        ctx = browser.contexts[0]
        cookies = []
        for kv in COOKIE_STR.split("; "):
            if "=" in kv:
                k, v = kv.split("=", 1)
                cookies.append({"name": k, "value": v, "domain": ".spaceshooter.net", "path": "/"})
        ctx.add_cookies(cookies)
        page = ctx.new_page()
        try:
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
            print("iter:", i, "title:", page.title(), "| url:", page.url[:110], "| lolos:", ok)
            page.wait_for_timeout(3000)
            txt = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,500)")
            print("TEXT:", txt)
        finally:
            page.close()
        # biarkan chrome hidup untuk bot berikutnya
    print("SELESAI")


if __name__ == "__main__":
    main()
