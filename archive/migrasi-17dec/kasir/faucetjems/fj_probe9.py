# fj_probe9.py - dump seluruh script inline halaman yang menyebut captcha
# (cari kode yang mengisi captcha_token / dataset.captcha).
import re
import sys

sys.path.insert(0, r"C:\Users\botkasir\faucetjems")
import faucetjems_auto as A

b = A.FaucetJemsBot()
try:
    b.start()
    b.goto("/")
    html = b.page.content()
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
    for i, s in enumerate(scripts):
        if re.search(r"captcha|claim", s, re.I):
            print("===== script #%d len=%d =====" % (i, len(s)))
            print(s[:6000])
            print()
except Exception as e:
    print("PROBE ERR:", repr(e)[:300])
finally:
    try:
        b.stop()
    except Exception:
        pass
print("=== SELESAI ===")
