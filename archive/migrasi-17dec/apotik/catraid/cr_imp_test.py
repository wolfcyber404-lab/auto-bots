import os, sys
HERE = r"C:\Users\sshuser\catraid"
ck = open(os.path.join(HERE, "cookie.txt"), encoding="utf-8", errors="replace").read().strip()
from curl_cffi import requests as cfreq

UAS = {
    "chrome131": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "chrome126lin": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
}
IMP = ["firefox133", "chrome136", "chrome131", "chrome124", "safari17_0", "edge101", "chrome110", "chrome100"]
URL = "https://catraid.com/user/battle?state=1"
for imp in IMP:
    for uname, ua in UAS.items():
        try:
            r = cfreq.get(URL, headers={"User-Agent": ua, "Cookie": ck,
                                        "Accept": "text/html,application/json,*/*",
                                        "Referer": "https://catraid.com/user/battle"},
                          timeout=35, impersonate=imp, allow_redirects=True)
            ok = r.status_code == 200 and r.text.lstrip().startswith("{")
            print("%-12s %-13s -> %s len=%d json=%s" % (imp, uname, r.status_code, len(r.text), ok))
            if ok:
                print("   SUKSES! head:", r.text[:100])
                sys.exit(0)
        except Exception as e:
            print("%-12s %-13s -> EXC %s" % (imp, uname, str(e)[:80]))
print("tidak ada yang lolos")
