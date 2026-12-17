#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_trawl_test.py - uji TRAWL solve AdsLab di faucetjems.top."""
import json
import sys
import time

sys.path.insert(0, r"C:\Users\botkasir")
import trawl_captcha as tc  # noqa: E402

URL = "https://faucetjems.top/"
st = json.load(open(r"C:\Users\botkasir\faucetjems\cookies.json"))
cookies = [{"name": c["name"], "value": c["value"],
            "domain": c.get("domain", ".faucetjems.top"),
            "path": c.get("path", "/")}
           for c in st.get("cookies", [])]
print("cookies:", len(cookies), flush=True)

sid = "fjt-%d" % int(time.time())
ok = False
for att in range(5):
    tc._call("DELETE", "/sessions/%s" % sid)
    c, r = tc._call("POST", "/sessions", {"id": sid, "keepPage": True})
    print("session att%d: http=%s r=%s" % (att + 1, c, str(r)[:200]),
          flush=True)
    if c == 201:
        ok = True
        break
    time.sleep(8)
if not ok:
    print("session gagal total", flush=True)
    sys.exit(1)
try:
    c, r = tc._scrape(sid, URL, solve=True, max_timeout_ms=150000,
                      cookies=cookies)
    print("load:", c, "tier:", r.get("tier"),
          "solved:", json.dumps(r.get("captchasSolved")),
          "err:", str(r.get("error"))[:200], flush=True)
    v = tc._ev(sid, (
        "(()=>{const i=document.querySelector("
        "'#claim-form input[name=captcha_token]');"
        "return i?i.value.length:-1;})()"), timeout=20)
    print("token di halaman:", v, flush=True)
    v2 = tc._ev(sid, tc._GET_TS, timeout=20)
    print("GET_TS:", str(v2)[:150], flush=True)
    # info halaman
    v3 = tc._ev(sid, "document.body.innerText.slice(0,300).replace(/\\n+/g,' / ')",
                timeout=20)
    print("page:", str(v3)[:400], flush=True)
finally:
    tc._drop(sid)
