import sys, re, io, json
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, r"C:\Users\botkasir\crinf")
import crinf_bot as C
st, page = C.req("GET", "/wallets/faucetpay_wallets/")
print("HTTP", st, "LEN", len(page))
# csrf
m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)
print("CSRF:", m.group(1)[:20] if m else "TIDAK ADA")
# form tags
for fm in re.findall(r'<form[^>]*>', page):
    print("FORM:", fm[:200])
# fields
for f in re.findall(r'<(?:input|select|textarea)[^>]*name="([^"]+)"[^>]*>', page):
    print("FIELD:", f)
