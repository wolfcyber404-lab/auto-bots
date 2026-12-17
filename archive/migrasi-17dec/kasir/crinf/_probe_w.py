import sys, re
sys.path.insert(0, r"C:\Users\botkasir\crinf")
import crinf_bot as B
st, body = B.req("GET", "/faucet/")
# widget turnstile
for m in re.finditer(r'<div[^>]*cf-turnstile[^>]*>', body):
    print("WIDGET:", m.group(0))
# script turnstile render
for m in re.finditer(r'turnstile\.render\([^)]{0,300}\)', body):
    print("RENDER:", m.group(0)[:300])
# action/cdata
print("data-action:", set(re.findall(r'data-action="([^"]*)"', body)))
print("data-cdata:", set(re.findall(r'data-cdata="([^"]*)"', body)))
# pesan flash sekarang
t = B.clean(body)
i = t.find("Invalid")
print("flash:", t[max(0,i-80):i+140] if i!=-1 else "tanpa flash")
