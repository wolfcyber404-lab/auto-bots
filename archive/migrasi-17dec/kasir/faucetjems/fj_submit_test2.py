#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_submit_test2.py - poll lama + snapshot iframe adslab."""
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

sid = "fjs2-%d" % int(time.time())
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
    print("load:", c, flush=True)

    expr = (
        "(async()=>{try{"
        "const out=document.getElementById('claim-result');"
        "const f=document.querySelector('#claim-form');"
        "if(!f) return JSON.stringify({e:'no form'});"
        "f.requestSubmit();"
        "const seen=[];"
        "const t0=Date.now();"
        "while(Date.now()-t0<95000){"
        "  const i=f.querySelector('input[name=captcha_token]');"
        "  if(i&&i.value.length>30) return JSON.stringify({step:'token',"
        "    len:i.value.length,seen:seen.slice(-4)});"
        "  const txt=(out&&out.innerText||'').trim();"
        "  if(txt && !/Opening/i.test(txt))"
        "    return JSON.stringify({step:'result',txt:txt.slice(0,400),"
        "      seen:seen.slice(-4)});"
        "  const ifs=[...document.querySelectorAll('iframe')]"
        "    .map(x=>(x.src||'').slice(0,120))"
        "    .filter(s=>/adslab|captcha|challenge/.test(s));"
        "  if(ifs.length&&seen[seen.length-1]!==ifs[0]){seen.push(ifs[0]);"
        "    if(seen.length>6)seen.shift();}"
        "  await new Promise(r=>setTimeout(r,1500));"
        "}"
        "return JSON.stringify({step:'timeout',seen:seen,"
        "  txt:(out&&out.innerText||'').slice(0,200)});"
        "}catch(e){return JSON.stringify({err:String(e).slice(0,200)});}})()"
    )
    v = tc._ev(sid, expr, timeout=120)
    print("submit:", str(v)[:800], flush=True)

    snap = tc._ev(sid, (
        "JSON.stringify({url:location.href.slice(0,140),"
        "iframes:[...document.querySelectorAll('iframe')]"
        ".map(x=>(x.src||'').slice(0,140)),"
        "txt:(document.body.innerText||'').slice(0,350).replace(/\\n+/g,' / '),"
        "token:((document.querySelector("
        "'#claim-form input[name=captcha_token]')||{}).value||'').length})"),
        timeout=25)
    print("snap:", str(snap)[:900], flush=True)
finally:
    tc._drop(sid)
