# fj_probe5.py - cetak JS handler submit asli halaman (dataset.captcha,
# showInterstitial, redirect) untuk memetakan alur AdsLab.
import re
import sys

sys.path.insert(0, r"C:\Users\botkasir\faucetjems")
import faucetjems_auto as A

b = A.FaucetJemsBot()
try:
    b.start()
    b.goto("/")
    html = b.page.content()
    # semua script inline
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
    print("jumlah script inline:", len(scripts))
    for i, s in enumerate(scripts):
        if re.search(r"dataset\.captcha|showInterstitial|adslab|/claim", s, re.I):
            print("== script #%d (len %d) ==" % (i, len(s)))
            # cetak sekitar kunci
            for kw in ("dataset.captcha", "showInterstitial", "adslab",
                       "fetch('/claim'", 'fetch("/claim"'):
                for m in re.finditer(re.escape(kw), s, re.I):
                    st = max(0, m.start() - 350)
                    print("--[%s]--" % kw)
                    print(s[st:m.end() + 700].replace("\n", " ")[:1050])
                    print()
except Exception as e:
    print("PROBE ERR:", repr(e)[:300])
finally:
    try:
        b.stop()
    except Exception:
        pass
print("=== SELESAI ===")
