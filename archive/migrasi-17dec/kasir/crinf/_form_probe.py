import sys, re, io
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, r"C:\Users\botkasir\crinf")
import crinf_bot as C
st, page = C.req("GET", "/wallets/faucetpay_wallets/")
i = page.find("withdraw-address-setting-form")
seg = page[i-200:i+3500]
# print semua tag input dalam segmen itu
for t in re.findall(r'<(?:input|button|select)[^>]*>', seg):
    print("TAG:", t[:220])
