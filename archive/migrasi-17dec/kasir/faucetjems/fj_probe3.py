import re, sys
sys.path.insert(0, r"C:\Users\botkasir\faucetjems")
import faucetjems_auto as A
b = A.FaucetJemsBot()
try:
    b.start()
    b.goto("/")
    html = b.page.content()
    print("== konteks adslab ==")
    for m in re.finditer("adslab", html, re.I):
        s = max(0, m.start() - 200)
        print("...", html[s:m.end() + 260].replace("\n", " ")[:440], "\n")
    print("== captcha_token value / name lain ==")
    print(re.findall(r'name="(captcha[^"]*|[^"]*response[^"]*)"', html))
finally:
    try: b.stop()
    except Exception: pass
print("=== SELESAI ===")
