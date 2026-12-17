#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_nav_test.py - submit -> pantau navigasi adslab -> tunggu auto-kembali."""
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

sid = "fjn-%d" % int(time.time())
ok = False
for att in range(5):
    tc._call("DELETE", "/sessions/%s" % sid)
    c, r = tc._call("POST", "/sessions", {"id": sid, "keepPage": True})
    print("session att%d: http=%s" % (att + 1, c), flush=True)
    if c == 201:
        ok = True
        break
    time.sleep(8)
if not ok:
    sys.exit("session gagal")


def ev(expr, t=25):
    try:
        return tc._ev(sid, expr, timeout=t)
    except Exception as e:
        return "EVERR: %s" % str(e)[:120]


try:
    c, r = tc._scrape(sid, URL, solve=False, max_timeout_ms=60000,
                      cookies=cookies)
    print("load:", c, flush=True)
    v = ev("(async()=>{const f=document.querySelector('#claim-form');"
           "if(!f)return 'no form';f.requestSubmit();await new Promise(r=>"
           "setTimeout(r,500));return 'submitted';})()", t=20)
    print("submit:", v, flush=True)

    for i in range(14):  # ~70s
        time.sleep(5)
        v = ev("JSON.stringify({url:location.href.slice(0,150),"
               "txt:(document.body&&document.body.innerText||'')"
               ".slice(0,420).replace(/\\n+/g,' / '),"
               "token:((document.querySelector("
               "'#claim-form input[name=captcha_token]')||{}).value||'')"
               ".length})", t=20)
        print("t+%ds: %s" % ((i + 1) * 5, str(v)[:700]), flush=True)
        s = str(v)
        if "faucetjems.top" in s and "token\\\":3" in s.replace(" ", ""):
            pass
        try:
            d = json.loads(v)
            if d.get("token", 0) > 30:
                print("TOKEN TERISI!", flush=True)
                break
            if "faucetjems.top" in d.get("url", "") and \
                    d.get("txt") and "Opening" not in d.get("txt") and \
                    i > 1:
                print("kembali + hasil: " + d.get("txt", "")[:300],
                      flush=True)
                if "success" in d.get("txt", "").lower() or \
                        "added" in d.get("txt", "").lower():
                    break
        except Exception:
            pass
finally:
    tc._drop(sid)
