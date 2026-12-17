#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pd_api_test.py — uji klaim DOGE pandafaucet lewat API langsung (tanpa UI).

Alur (dari analisis JS halaman):
  1. GET  /claim-doge            -> cookie session + FLOW_ID
  2. POST pf_api action=status   flow_check=start  -> cek sesi klaim
  3. solve Turnstile (TRAWL)     action=pf_claim_start  cdata=FLOW_ID
  4. POST pf_api action=start    {turnstile_token, flow_id, email}
       -> {ok, token(64 hex), waitSeconds}
  5. tunggu waitSeconds
  6. POST pf_api action=status   flow_check=claim flow_only -> preflight
  7. solve Turnstile (TRAWL)     action=pf_claim_payout
  8. POST pf_api action=claim    {token, email, turnstile_token, flow_id}
"""
import json
import sys
import time

import requests

sys.path.insert(0, r"C:\Users\botkasir")
import trawl_captcha as tc  # noqa: E402

BASE = "https://pandafaucet.com"
COIN = "doge"
EMAIL = "dodykurniaw4n@gmail.com"
SITEKEY = "0x4AAAAAAFNN5K6al9CnC_2M"


def log(m):
    print(m, flush=True)


def jpost(s, action, body, timeout=45):
    r = s.post("%s/pf_api?coin=%s&action=%s" % (BASE, COIN, action),
               json=body, timeout=timeout,
               headers={"content-type": "application/json"})
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {"raw": r.text[:300]}


def main():
    s = requests.Session()
    s.headers.update({
        "user-agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/133.0.0.0 Safari/537.36"),
        "origin": BASE, "referer": BASE + "/",
    })

    # 1) halaman klaim -> FLOW_ID
    r = s.get("%s/claim-%s" % (BASE, COIN), timeout=45)
    log("GET claim: %d, cookies=%s" % (r.status_code,
                                       list(s.cookies.keys())))
    import re
    m = re.search(r'FLOW_ID="([a-f0-9]{64})"', r.text)
    if not m:
        log("FLOW_ID tidak ditemukan")
        return 1
    flow = m.group(1)
    log("flow=%s" % flow)

    # 2) status awal
    c, d = jpost(s, "status", {"email": EMAIL, "flow_id": flow,
                               "flow_check": "start"})
    log("status1: http=%s ok=%s flowCheck=%s secs=%s amount=%s" % (
        c, d.get("ok"), json.dumps(d.get("flowCheck"))[:200],
        d.get("secondsLeft"), d.get("amountCoin")))
    if d.get("blocked"):
        log("BLOCKED: %s" % d)
        return 2
    if d.get("secondsLeft"):
        log("cooldown %ss" % d["secondsLeft"])
        return 3
    fc = d.get("flowCheck") or {}
    if not fc.get("ok"):
        log("flowCheck tidak ok -> fresh claim mungkin perlu ulang")
        # coba GET ulang (flow baru) sekali
        r = s.get("%s/claim-%s" % (BASE, COIN), timeout=45)
        m = re.search(r'FLOW_ID="([a-f0-9]{64})"', r.text)
        flow = m.group(1)
        c, d = jpost(s, "status", {"email": EMAIL, "flow_id": flow,
                                   "flow_check": "start"})
        fc = d.get("flowCheck") or {}
        log("status1b: flowCheck=%s" % json.dumps(fc)[:200])
        if not fc.get("ok"):
            return 4

    # 3) solve turnstile start (pakai cookie sesi yang sama -> flow cocok)
    ck = [{"name": c.name, "value": c.value, "domain": "pandafaucet.com",
           "path": "/"} for c in s.cookies]
    log("cookies utk TRAWL: %s" % [c["name"] for c in ck])
    log("solve turnstile pf_claim_start ...")
    t0 = time.time()
    tok = tc.solve_turnstile("%s/claim-%s" % (BASE, COIN), sitekey=SITEKEY,
                             action="pf_claim_start", cdata=flow,
                             timeout=90, tag="pdstart", cookies=ck)
    log("token start: %d char (%.1fs) err=%s" % (
        len(tok or ""), time.time() - t0, tc.LAST_ERROR[:150]))
    if not tok or len(tok) < 200:
        return 5

    # 4) start
    c, d = jpost(s, "start", {"email": EMAIL, "flow_id": flow,
                              "turnstile_token": tok})
    log("start: http=%s %s" % (c, json.dumps(d)[:400]))
    if not d.get("ok"):
        return 6
    pending = d.get("token")
    wait = int(d.get("waitSeconds") or 12)
    if not pending or len(pending) != 64:
        log("token aneh: %r" % pending)
        return 6
    log("pending token ok, tunggu %ds ..." % wait)
    time.sleep(wait + 1)

    # 6) preflight claim
    c, d = jpost(s, "status", {"email": EMAIL, "flow_id": flow,
                               "flow_check": "claim", "flow_only": True})
    log("status2: http=%s ok=%s flowCheck=%s secs=%s" % (
        c, d.get("ok"), json.dumps(d.get("flowCheck"))[:200],
        d.get("secondsLeft")))
    if d.get("blocked"):
        log("BLOCKED: %s" % json.dumps(d)[:400])
        return 7
    fc = d.get("flowCheck") or {}
    if not fc.get("ok"):
        log("preflight gagal")
        return 7

    # 7) solve turnstile payout
    log("solve turnstile pf_claim_payout ...")
    t0 = time.time()
    tok2 = tc.solve_turnstile("%s/final-claim-%s" % (BASE, COIN),
                              sitekey=SITEKEY, action="pf_claim_payout",
                              cdata=flow, timeout=90, tag="pdpay",
                              cookies=ck)
    log("token payout: %d char (%.1fs) err=%s" % (
        len(tok2 or ""), time.time() - t0, tc.LAST_ERROR[:150]))
    if not tok2 or len(tok2) < 200:
        return 8

    # 8) claim
    c, d = jpost(s, "claim", {"token": pending, "email": EMAIL,
                              "turnstile_token": tok2, "flow_id": flow})
    log("claim: http=%s %s" % (c, json.dumps(d)[:600]))
    if d.get("ok") or d.get("success"):
        log("LUNAS!")
        return 0
    return 9


if __name__ == "__main__":
    sys.exit(main())
