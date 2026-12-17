import sys, re, io, json
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, r"C:\Users\botkasir\crinf")
import crinf_bot as C

DASH = "Xjc1L51Qtbgdo2ME4E3oQDWhSFuXPaMW9e"
st, page = C.req("GET", "/wallets/faucetpay_wallets/")
i = page.find('class="admin-dashboard-form admin-dashboard-form-top withdraw-address-setting-form"')
seg = page[i:]
j = seg.find("</form>")
seg = seg[:j]
print("=== form fields ===")
for t in re.findall(r'<(?:input|button|select|textarea)[^>]*>', seg):
    print("TAG:", t[:200])

m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', seg)
csrf = m.group(1)

# POST minimal
data = {"csrfmiddlewaretoken": csrf, "faucet_pay_dash_address": DASH}
st2, body = C.req("POST", "/wallets/faucetpay_wallets/", data,
                  referer="https://crinf.net/wallets/faucetpay_wallets/", ajax=True)
print("POST-minimal", st2, "len", len(body))
if st2 != 200:
    # cari pesan error
    for pat in (r'<h1>([^<]{5,120})</h1>', r'class="errorlist"[^>]*>([^<]{5,200})', r'<title>([^<]{5,120})</title>'):
        for mm in re.finditer(pat, body):
            print("ERR:", mm.group(1).strip()[:180])
else:
    try:
        print("JSON:", body[:300])
    except Exception:
        pass
# verif
st3, p2 = C.req("GET", "/wallets/faucetpay_wallets/")
mm = re.search(r'name="faucet_pay_dash_address"(?:\s+value="([^"]*)")?', p2)
print("VERIF:", repr(mm.group(1)) if mm else "field tak ketemu")
