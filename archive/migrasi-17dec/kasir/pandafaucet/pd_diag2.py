#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pd_diag2.py — jalankan action=start DI DALAM sesi TRAWL (satu konteks).

Kalau start dari dalam halaman berhasil -> masalah binding konteks.
Kalau gagal juga -> token/cdata memang ditolak server.
"""
import json
import re
import sys
import time

import requests

sys.path.insert(0, r"C:\Users\botkasir")
import trawl_captcha as tc  # noqa: E402

BASE = "https://pandafaucet.com"
COIN = "doge"
EMAIL = "dodykurniaw4n@gmail.com"


def log(m):
    print(m, flush=True)


s = requests.Session()
s.headers.update({"user-agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                 "AppleWebKit/537.36 (KHTML, like Gecko) "
                                 "Chrome/133.0.0.0 Safari/537.36")})
r = s.get("%s/claim-%s" % (BASE, COIN), timeout=45)
m = re.search(r'FLOW_ID="([a-f0-9]{64})"', r.text)
flow = m.group(1) if m else ""
log("flow kita = %s" % flow)
ck = [{"name": c.name, "value": c.value, "domain": "pandafaucet.com",
       "path": "/"} for c in s.cookies]

sid = "pd-diag-%d" % int(time.time())
if not tc._new_session(sid):
    log("session gagal")
    sys.exit(1)
try:
    # 1) load dengan cookie kita, tanpa solve
    c, rr = tc._scrape(sid, "%s/claim-%s" % (BASE, COIN), solve=False,
                       max_timeout_ms=60000, cookies=ck)
    log("scrape1: %s" % c)
    page_flow = tc._ev(sid, "(window.FLOW_ID||'')", timeout=20)
    # FLOW_ID adalah const di script inline -> akses via re-eval string html
    page_flow = tc._ev(
        sid, "(()=>{const m=document.documentElement.innerHTML.match("
             "/FLOW_ID=\\\"([a-f0-9]{64})\\\"/);return m?m[1]:'';})()",
        timeout=20)
    log("flow di halaman TRAWL = %s" % page_flow)
    log("cocok: %s" % (page_flow == flow))

    # 2) solve embedded
    c, rr = tc._scrape(sid, tc._hash_url("%s/claim-%s" % (BASE, COIN), "s1"),
                       solve=True, max_timeout_ms=90000, cookies=ck)
    log("scrape2: http=%s solved=%s tier=%s" % (
        c, rr.get("captchasSolved"), rr.get("tier")))
    tok = tc._ev(sid, tc._GET_TS, timeout=25)
    log("token: %d char" % (len(tok) if isinstance(tok, str) else -1))
    if not isinstance(tok, str) or len(tok) < 200:
        sys.exit(2)

    # 3) start dari dalam halaman
    expr = (
        "(async()=>{try{"
        "const r=await fetch('/pf_api?coin=%s&action=start',{"
        "method:'POST',headers:{'content-type':'application/json'},"
        "credentials:'same-origin',"
        "body:JSON.stringify({email:%s,"
        "flow_id:(typeof FLOW_ID!=='undefined'?FLOW_ID:'%s'),"
        "turnstile_token:%s})});"
        "const t=await r.text();"
        "return JSON.stringify({http:r.status,body:t.slice(0,500)});"
        "}catch(e){return JSON.stringify({err:String(e).slice(0,200)});}})()"
    ) % (COIN, json.dumps(EMAIL), flow, json.dumps(tok))
    v = tc._ev(sid, expr, timeout=60)
    log("start-inpage: %s" % v)
finally:
    tc._drop(sid)
