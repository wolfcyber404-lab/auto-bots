import sys, re, io
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass
sys.path.insert(0, r"C:\Users\botkasir\crinf")
import crinf_bot as C

DASH = "Xjc1L51Qtbgdo2ME4E3oQDWhSFuXPaMW9e"
st, page = C.req("GET", "/wallets/faucetpay_wallets/")
starts = [m.start() for m in re.finditer(r'withdraw-address-setting-form', page)]
# ambil form kedua utuh sampai </form> berikutnya
i1 = starts[1]
end = page.find("</form>", i1)
seg = page[i1:end]
print("=== form1 utuh ===")
for t in re.findall(r'<(?:input|button)[^>]*>', seg):
    print("TAG:", t[:220])

m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', seg)
csrf = m.group(1)
data = {"csrfmiddlewaretoken": csrf}
for name, val in re.findall(r'name="([^"]+)"(?:\s+value="([^"]*)")?', seg):
    if name == "csrfmiddlewaretoken":
        continue
    data[name] = val or ""
data["faucet_pay_dash_address"] = DASH
print("payload:", data)

st2, body = C.req("POST", "/wallets/faucetpay_wallets/", data,
                  referer="https://crinf.net/wallets/faucetpay_wallets/", ajax=True)
print("POST", st2, "len", len(body))
if st2 != 200:
    # print 600 char sekitar kata Error/Exception
    low = body.lower()
    for key in ("exception", "error", "traceback", "bad request"):
        k = low.find(key)
        if k >= 0:
            print("SNIP[%s]:" % key, body[max(0,k-100):k+400].replace("\n", " ")[:500])
            break
    else:
        print("HEAD:", body[:400].replace("\n", " "))
else:
    print("BODY:", body[:400])
st3, p2 = C.req("GET", "/wallets/faucetpay_wallets/")
mm = re.search(r'name="faucet_pay_dash_address"(?:\s+value="([^"]*)")?', p2)
print("VERIF:", repr(mm.group(1)) if mm else "field tak ketemu")
