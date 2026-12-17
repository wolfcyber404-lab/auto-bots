import sys, re
sys.path.insert(0, r"D:\bots\orespark")
import os_bot as B
st, url, raw = B.req("GET", "/i/558")
h = raw.decode("utf-8", "replace")
print("HTTP", st, "url", url, "len", len(h))
print("csrf:", bool(B.field(h, "csrf")), "captcha_id:", B.field(h, "captcha_id") or "KOSONG")
print("Pick this one:", "Pick this one" in h)
opts = re.findall(r'name="captcha_choice" value="([^"]+)"[^>]*><img src="([^"]+)"', h)
print("opts:", len(opts))
# deteksi blokir/redirect
t = B.clean(h)
print("ctx:", t[:250].replace("\n", " "))
if "Cloudflare" in h or "Just a moment" in h: print("*** CF CHALLENGE ***")
if "Logout" in h: print("*** SUDAH LOGIN ***")
# cek login page lain
st2, url2, raw2 = B.req("GET", "/user/bonus")
h2 = raw2.decode("utf-8", "replace")
print("bonus HTTP", st2, "url", url2, "Logout:", "Logout" in h2)
