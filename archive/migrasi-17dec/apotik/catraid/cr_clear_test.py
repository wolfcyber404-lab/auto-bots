import os, sys, json, time
sys.path.insert(0, r"C:\Users\sshuser")
HERE = r"C:\Users\sshuser\catraid"

# 1) ambil cf_clearance + cookies segar via TRAWL (browser sungguhan)
import trawl_captcha as tc
sid = "cr-clear-%d" % (int(time.time()) % 1000000)
print("session:", tc._new_session(sid))
try:
    c, r = tc._scrape(sid, "https://catraid.com/user/battle", solve=True,
                      max_timeout_ms=90000)
    print("scrape:", c, "| keys:", sorted(r.keys()) if isinstance(r, dict) else type(r))
    ck = r.get("cookies") if isinstance(r, dict) else None
    items = []
    if isinstance(ck, dict):
        items = list(ck.items())
    elif isinstance(ck, list):
        items = [(x.get("name"), x.get("value")) for x in ck if isinstance(x, dict)]
    print("cookies:", [k for k, v in items])
    print("cf_clearance?", any(k == "cf_clearance" for k, v in items))
    html = r.get("html", "") if isinstance(r, dict) else ""
    print("html len:", len(html), "| login form?", 'type="password"' in html)
finally:
    tc._drop(sid)

# 2) gabung dengan cookie.txt lama
base = {}
old = open(os.path.join(HERE, "cookie.txt"), encoding="utf-8").read().strip()
for kv in old.split(";"):
    if "=" in kv:
        k, v = kv.split("=", 1)
        base[k.strip()] = v.strip()
for k, v in items:
    base[k] = v
ck = "; ".join("%s=%s" % (k, v) for k, v in base.items())
print("total kunci:", len(base), "| cf_clearance ada?", "cf_clearance" in base)

# 3) uji curl_cffi dengan header Chrome lengkap
from curl_cffi import requests as cfreq
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
H = {
    "User-Agent": UA, "Cookie": ck,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,"
              "image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "sec-ch-ua": '"Chromium";v="126", "Not(A:Brand";v="24"',
    "sec-ch-ua-mobile": "?0", "sec-ch-ua-platform": '"Linux"',
    "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin", "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
    "Referer": "https://catraid.com/user/battle",
}
for imp in ("chrome136", "chrome131", "firefox133"):
    try:
        rr = cfreq.get("https://catraid.com/user/battle?state=1", headers=H,
                       timeout=40, impersonate=imp, allow_redirects=True)
        js = rr.text.lstrip().startswith("{")
        print(imp, "->", rr.status_code, "| json:", js, "| len:", len(rr.text))
        if js:
            print("   SUKSES:", rr.text[:120])
    except Exception as e:
        print(imp, "EXC", str(e)[:100])
