import re
from curl_cffi import requests as cr
r = cr.get("https://orespark.com/i/558", impersonate="firefox133", timeout=30)
h = r.text
print("HTTP", r.status_code, "len", len(h), "cookies:", dict(r.cookies))
i = h.find("Pick this one")
print("ctx Pick:", h[max(0,i-200):i+400].replace("\n"," ")[:600])
opts = re.findall(r'name="captcha_choice" value="([^"]+)"[^>]*><img src="([^"]+)"', h)
print("regex1 opts:", len(opts))
opts2 = re.findall(r'name="captcha_choice"[^>]*value="([^"]+)"', h)
print("regex2 values:", len(opts2), opts2[:5])
print("csrf field:", re.search(r'name="csrf"[^>]*value="([^"]*)"', h) is not None)
print("captcha_id:", (re.search(r'name="captcha_id"[^>]*value="([^"]*)"', h) or [None,"KOSONG"])[1])
imgs = re.findall(r'<img[^>]*src="([^"]+)"', h)
print("total img:", len(imgs), imgs[:6])
