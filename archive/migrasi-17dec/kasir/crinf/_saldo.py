import sys, re, io, json
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, r"C:\Users\botkasir\crinf")
import crinf_bot as C
# saldo dashboard
st, page = C.req("GET", "/core/dashboard/")
print("HTTP", st, "LEN", len(page))
# baris saldo coin
for m in re.finditer(r'\b(BTC|BCH|DASH|LTC|PIVX|BTX|DGB|ZEC|DOGE|TRX)\s+([0-9.]+)\s+([0-9.]+)', page):
    print("COIN", m.group(1), "bal", m.group(2), "minwd", m.group(3))
for m in re.finditer(r'minimum_(\w+)_withdraw_faucetpay\s*=\s*"([0-9.]+)"', page):
    print("MINWD", m.group(1), m.group(2))
# field alamat terakhir
st2, p2 = C.req("GET", "/wallets/faucetpay_wallets/")
for name, val in re.findall(r'name="(faucet_pay_\w+_address)"(?:\s+value="([^"]*)")?', p2):
    if val:
        print("ADDR", name, "=", val)
