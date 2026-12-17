import sys, re, io, json, urllib.parse
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, r"C:\Users\botkasir\crinf")
import crinf_bot as C

DASH = "Xjc1L51Qtbgdo2ME4E3oQDWhSFuXPaMW9e"
st, page = C.req("GET", "/wallets/faucetpay_wallets/")
m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)
csrf = m.group(1) if m else ""
print("GET", st, "csrf", csrf[:12])

# kumpulkan semua field form address (value lama) lalu override dash
data = {"csrfmiddlewaretoken": csrf, "value": "withdraw_address_setting_form"}
for name, val in re.findall(r'name="(faucet_pay_\w+_address)"(?:\s+value="([^"]*)")?', page):
    data[name] = val or ""
data["faucet_pay_dash_address"] = DASH
print("payload keys:", sorted(data.keys()))

st2, body = C.req("POST", "/wallets/faucetpay_wallets/", data, referer="https://crinf.net/wallets/faucetpay_wallets/", ajax=True)
print("POST", st2, "len", len(body))

# verifikasi
st3, page2 = C.req("GET", "/wallets/faucetpay_wallets/")
mm = re.search(r'name="faucet_pay_dash_address"(?:\s+value="([^"]*)")?', page2)
print("VERIF dash value =", repr(mm.group(1)) if mm else "FIELD TIDAK KETEMU")
