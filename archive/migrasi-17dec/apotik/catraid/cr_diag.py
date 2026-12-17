import json, sys, time
sys.path.insert(0, r"C:\Users\sshuser")
import trawl_captcha as tc

sid = "cr-diag-%d" % (int(time.time()) % 1000000)
print("session:", tc._new_session(sid))
try:
    c, r = tc._scrape(sid, "https://catraid.com/user/battle", solve=False,
                      max_timeout_ms=60000)
    print("scrape:", c)
    if isinstance(r, dict):
        for k in ("statusCode", "url", "proxyUsed", "waf", "tier",
                  "sessionCached", "totalMs", "userAgent", "contentType"):
            print(" ", k, "=", str(r.get(k))[:200])
        print("  headers:", json.dumps(r.get("responseHeaders"))[:400])
        # uji fetch state JSON dari dalam browser (lolos CF)
        st = tc._ev(sid, "fetch('/user/battle?state=1',{credentials:'same-origin'}).then(r=>r.status+'|'+r.text().then(t=>t.slice(0,150)))", timeout=30)
        print("  fetch state:", str(st)[:300])
finally:
    tc._drop(sid)
