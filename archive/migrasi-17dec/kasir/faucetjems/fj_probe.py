# fj_probe.py - inspeksi halaman faucetjems.top (KASIR):
# kenapa sitekey tak terbaca & widget CF tak pernah muncul.
import sys

sys.path.insert(0, r"C:\Users\botkasir\faucetjems")
import faucetjems_auto as A

b = A.FaucetJemsBot()
try:
    b.start()
    ok = b.goto("/")
    print("goto:", ok, "| url:", b.page.url)
    print("title:", b.page.title())
    html = b.page.content()
    print("html len:", len(html))
    print("data-sitekey:", html.count("data-sitekey"),
          "| cf-frame:", html.count("challenges.cloudflare.com"),
          "| claim-form:", html.count("claim-form"),
          "| turnstile:", html.count("turnstile"))
    low = html.lower()
    print("CF challenge page:", "just a moment" in low)
    print("sitekey attr:", [v for v in __import__("re").findall(
        r'data-sitekey="([^"]+)"', html)][:3])
    print("iframe src:", [s[:110] for s in __import__("re").findall(
        r'<iframe[^>]*src="([^"]+)"', html)][:4])
    try:
        txt = b.page.inner_text("body")[:500].replace("\n", " | ")
        print("body:", txt)
    except Exception as e:
        print("body err:", e)
    for f in b.page.frames:
        print("frame:", (f.url or "")[:110])
    print("sitekey via helper:", repr(b._get_sitekey()))
except Exception as e:
    print("PROBE ERR:", repr(e)[:300])
finally:
    try:
        b.stop()
    except Exception:
        pass
print("=== SELESAI ===")
