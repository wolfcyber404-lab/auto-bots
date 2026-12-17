#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_submit_test.py - submit form asli faucetjems di sesi TRAWL + poll hasil."""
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

sid = "fjs-%d" % int(time.time())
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

try:
    c, r = tc._scrape(sid, URL, solve=False, max_timeout_ms=60000,
                      cookies=cookies)
    print("load:", c, "err:", str(r.get("error"))[:150], flush=True)

    # submit form ASLI -> listener interstitial adslab jalan
    expr = (
        "(async()=>{try{"
        "const out=document.getElementById('claim-result');"
        "const f=document.querySelector('#claim-form');"
        "if(!f) return JSON.stringify({e:'no form'});"
        "f.requestSubmit();"
        "const t0=Date.now();"
        "let lastUrl=location.href;"
        "while(Date.now()-t0<45000){"
        "  if(location.href!==lastUrl){lastUrl=location.href;"
        "    return JSON.stringify({step:'nav',url:location.href.slice(0,160)});}"
        "  const txt=(out&&out.innerText||'').trim();"
        "  if(txt) return JSON.stringify({step:'result',txt:txt.slice(0,400)});"
        "  const i=f.querySelector('input[name=captcha_token]');"
        "  if(i&&i.value.length>30) return JSON.stringify({step:'token',"
        "    len:i.value.length});"
        "  await new Promise(r=>setTimeout(r,1000));"
        "}"
        "return JSON.stringify({step:'timeout'});"
        "}catch(e){return JSON.stringify({err:String(e).slice(0,200)});}})()"
    )
    v = tc._ev(sid, expr, timeout=60)
    print("submit:", str(v)[:600], flush=True)

    # kalau navigasi ke adslab -> cek url sekarang + tunggu kembali
    v2 = tc._ev(sid, "JSON.stringify({url:location.href.slice(0,160),"
                     "token:(document.querySelector("
                     "'#claim-form input[name=captcha_token]')||{}).value?"
                     ".length||0,txt:(document.getElementById("
                     "'claim-result')||{innerText:''}).innerText.slice(0,300)})",
                timeout=25)
    print("state:", str(v2)[:600], flush=True)
finally:
    tc._drop(sid)
