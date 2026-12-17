import sys, re
sys.path.insert(0, r"C:\Users\botkasir\crinf")
import crinf_bot as B
st, body = B.req("GET", "/faucet/")
print("SITEKEY bot:", B.SITEKEY)
for m in set(re.findall(r'data-sitekey="([^"]+)"', body)):
    print("SITEKEY halaman:", m)
for m in set(re.findall(r'sitekey["\']?\s*[:=]\s*["\']([^"\']+)', body)):
    print("sitekey js:", m)
# name form & hidden input
print("hidden inputs:", re.findall(r'<input[^>]*type="hidden"[^>]*>', body)[:8])
