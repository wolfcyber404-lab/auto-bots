import sys, re, io, json
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, r"C:\Users\botkasir\crinf")
try:
    import crinf_bot as C
    st, page = C.req("GET", "/wallets/faucetpay_wallets/")
    print("HTTP", st, "LEN", len(page))
    fields = re.findall(r'name="faucet_pay_(\w+)_address"(?:\s+value="([^"]*)")?', page)
    print("FIELDS:", json.dumps(fields))
except Exception as e:
    print("ERR:", repr(e))
