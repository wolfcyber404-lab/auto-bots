import sys, os, json
HERE = r"C:\Users\sshuser\catraid"
ck = open(os.path.join(HERE, "cookie.txt"), encoding="utf-8", errors="replace").read().strip()
print("cookie len:", len(ck), "| names:", [p.split("=")[0].strip() for p in ck.split(";")][:20])
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
try:
    from curl_cffi import requests as cfreq
    for path in ("/user/battle?state=1", "/user/battle"):
        r = cfreq.get("https://catraid.com" + path,
                      headers={"User-Agent": UA, "Cookie": ck,
                               "Accept": "text/html,application/json,*/*",
                               "Referer": "https://catraid.com/user/battle"},
                      timeout=40, impersonate="firefox133", allow_redirects=True)
        print(path, "->", r.status_code, "| url:", r.url, "| len:", len(r.text))
        if r.status_code == 200:
            print("  head:", r.text[:120].replace("\n", " "))
        else:
            print("  body:", r.text[:300].replace("\n", " "))
except Exception as e:
    print("EXC", repr(e)[:300])
