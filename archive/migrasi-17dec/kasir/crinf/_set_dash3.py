import sys, re, io
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, r"C:\Users\botkasir\crinf")
import crinf_bot as C

DASH = "Xjc1L51Qtbgdo2ME4E3oQDWhSFuXPaMW9e"
st, page = C.req("GET", "/wallets/faucetpay_wallets/")
# semua kemunculan form address-setting
starts = [m.start() for m in re.finditer(r'withdraw-address-setting-form', page)]
print("jumlah form:", len(starts))
for k, i in enumerate(starts):
    seg = page[i:i+4000]
    j = seg.find("</form>")
    seg = seg[:j] if j > 0 else seg
    fields = re.findall(r'name="([^"]+)"', seg)
    print("form%d fields:" % k, fields[:15])

# ambil csrf dari form pertama
i0 = starts[0]
seg0 = page[i0:i0+4000]
m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', seg0)
csrf = m.group(1)

# POST pakai field lengkap semua form
data = {"csrfmiddlewaretoken": csrf}
for i in starts:
    seg = page[i:i+4000]
    j = seg.find("</form>")
    seg = seg[:j] if j > 0 else seg
    for name, val in re.findall(r'name="(faucet_pay_\w+_address)"(?:\s+value="([^"]*)")?', seg):
        data[name] = val or ""
data["faucet_pay_dash_address"] = DASH
print("payload:", sorted(data.keys()))
st2, body = C.req("POST", "/wallets/faucetpay_wallets/", data,
                  referer="https://crinf.net/wallets/faucetpay_wallets/", ajax=True)
print("POST", st2, "len", len(body))
if st2 == 500:
    for pat in (r'Exception Value</th>\s*<td><pre>([^<]{3,300})', r'<pre class="exception_value">([^<]{3,300})', r'<title>([^<]{5,120})</title>', r'"detail":\s*"([^"]{5,200})'):
        for mm in re.finditer(pat, body):
            print("ERRVAL:", mm.group(1).strip()[:250])
else:
    print("BODY:", body[:400])
st3, p2 = C.req("GET", "/wallets/faucetpay_wallets/")
mm = re.search(r'name="faucet_pay_dash_address"(?:\s+value="([^"]*)")?', p2)
print("VERIF:", repr(mm.group(1)) if mm else "field tak ketemu")
