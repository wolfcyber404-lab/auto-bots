import sys, re
sys.path.insert(0, r"C:\Users\botkasir\crinf")
import crinf_bot as B
st, body = B.req("GET", "/faucet/")
print("HTTP", st, "len", len(body))
t = B.clean(body)
# cari elemen countdown ala greasyfork
for pat in [r'id="countdown"[^>]*>([^<]{0,60})', r'class="[^"]*stop-watch[^"]*"[^>]*>([^<]{0,60})',
            r'CLAIM AGAIN[^<]{0,60}', r'(\d{2}:\d{2}:\d{2}:\d{2})']:
    m = re.findall(pat, body, re.I)
    print("PAT", pat[:40], "->", m[:3])
# info hasil parse bot
info = B.parse_faucet(body)
print("countdown=", repr(info.get("countdown")), "can_claim=", repr(info.get("can_claim")))
print("last5=", info.get("last5","")[:200])
# cari teks sekitar kata 'claim again' / timer
i = t.lower().find("claim again")
print("ctx claim again:", t[max(0,i-150):i+200] if i!=-1 else "TIDAK ADA")
