#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pd_diag3.py — alur klaim PENUH di dalam satu sesi TRAWL (tanpa cookie suntik).

Kenapa: token turnstile terikat cdata = FLOW_ID halaman. Kalau cookie flow
kita disuntik, server penerbit flow baru -> cdata tak cocok -> start ditolak.
Jadi biarkan TRAWL punya flow sendiri, dan semua request (status/start/claim)
dijalankan in-page dengan FLOW_ID halaman itu.

Langkah:
  1. scrape halaman klaim (tanpa solve, tanpa cookie)
  2. solve widget embedded (navigasi hash, tanpa cookie)
  3. in-page: status flow_check=start  -> pastikan ok
  4. in-page: start {email, flow_id:FLOW_ID, turnstile_token} -> pending token
  5. tunggu waitSeconds
  6. in-page: status flow_check=claim flow_only -> preflight
  7. render widget pf_claim_payout (inject, cdata=FLOW_ID) -> token
  8. in-page: claim {token, email, turnstile_token, flow_id}
"""
import json
import sys
import time

sys.path.insert(0, r"C:\Users\botkasir")
import trawl_captcha as tc  # noqa: E402

BASE = "https://pandafaucet.com"
COIN = "doge"
EMAIL = "dodykurniaw4n@gmail.com"
SITEKEY = "0x4AAAAAAFNN5K6al9CnC_2M"


def log(m):
    print(m, flush=True)


def ev(sid, expr, timeout=45):
    return tc._ev(sid, expr, timeout=timeout)


def api(sid, action, body, timeout=60):
    """POST pf_api dari dalam halaman (credentials same-origin)."""
    expr = (
        "(async()=>{try{"
        "const r=await fetch('/pf_api?coin=%s&action=%s',{"
        "method:'POST',headers:{'content-type':'application/json'},"
        "credentials:'same-origin',body:JSON.stringify(%s)});"
        "const t=await r.text();"
        "return JSON.stringify({http:r.status,body:t});"
        "}catch(e){return JSON.stringify({err:String(e).slice(0,200)});}})()"
    ) % (COIN, action, json.dumps(body))
    v = ev(sid, expr, timeout=timeout)
    if not isinstance(v, str):
        return {"err": str(v)[:200]}
    try:
        d = json.loads(v)
    except ValueError:
        return {"err": v[:200]}
    if "body" in d:
        try:
            d["json"] = json.loads(d["body"])
        except ValueError:
            d["json"] = {"raw": d["body"][:300]}
    return d


def new_session_retry(sid, tries=6, delay=20):
    """TRAWL serial: POST /sessions bisa timeout saat scrape bot lain jalan."""
    for n in range(tries):
        if tc._new_session(sid):
            return True
        log("session gagal (%d/%d) -> tunggu %ds" % (n + 1, tries, delay))
        time.sleep(delay)
    return False


def main():
    sid = "pd-full-%d" % int(time.time())
    if not new_session_retry(sid):
        log("session gagal")
        return 1
    try:
        # 1) load halaman klaim (flow milik sesi TRAWL)
        c, r = tc._scrape(sid, "%s/claim-%s" % (BASE, COIN), solve=False,
                          max_timeout_ms=60000)
        log("scrape1: %s" % c)
        flow = ev(sid, "(()=>{const m=document.documentElement.innerHTML."
                  "match(/FLOW_ID=\\\"([a-f0-9]{64})\\\"/);return m?m[1]:'';})()",
                  timeout=20)
        log("flow: %s" % flow)
        if not isinstance(flow, str) or len(flow) != 64:
            return 1

        # 2) solve widget embedded
        c, r = tc._scrape(sid, tc._hash_url("%s/claim-%s" % (BASE, COIN), "s"),
                          solve=True, max_timeout_ms=90000)
        log("scrape2: http=%s solved=%s tier=%s" % (
            c, r.get("captchasSolved"), r.get("tier")))
        tok = ev(sid, tc._GET_TS, timeout=25)
        log("token: %d char" % (len(tok) if isinstance(tok, str) else -1))
        if not isinstance(tok, str) or len(tok) < 200:
            return 2

        # 3) status start
        d = api(sid, "status", {"email": EMAIL, "flow_id": flow,
                                "flow_check": "start"})
        j = d.get("json", {})
        log("status1: http=%s ok=%s fc=%s secs=%s" % (
            d.get("http"), j.get("ok"), json.dumps(j.get("flowCheck"))[:180],
            j.get("secondsLeft")))
        fc = j.get("flowCheck") or {}
        if not fc.get("ok"):
            log("flowCheck gagal: %s" % json.dumps(j)[:400])
            return 3

        # 4) start
        d = api(sid, "start", {"email": EMAIL, "flow_id": flow,
                               "turnstile_token": tok})
        j = d.get("json", {})
        log("start: http=%s %s" % (d.get("http"), json.dumps(j)[:400]))
        if not j.get("ok"):
            return 4
        pending = j.get("token")
        wait = int(j.get("waitSeconds") or 12)
        if not pending or len(pending) != 64:
            log("pending aneh: %r" % pending)
            return 4
        log("pending ok, tunggu %ds" % wait)
        time.sleep(wait + 1)

        # 6a) muat halaman final (di UI: start -> location.href final-claim).
        #     Server membuat/menyegarkan sesi klaim saat GET ini.
        v = ev(sid, (
            "(async()=>{try{"
            "const r=await fetch('/final-claim-%s?flow='+FLOW_ID,"
            "{credentials:'same-origin'});"
            "return JSON.stringify({http:r.status,len:(await r.text()).length,"
            "url:location.pathname});"
            "}catch(e){return JSON.stringify({err:String(e).slice(0,150)});}})()"
        ) % COIN, timeout=45)
        log("GET final page: %s" % v)
        # server memulai "final timer" saat halaman final dimuat (wait2=20s)
        log("tunggu final timer 25s ...")
        time.sleep(25)

        # 6b) preflight
        d = api(sid, "status", {"email": EMAIL, "flow_id": flow,
                                "flow_check": "claim", "flow_only": True})
        j = d.get("json", {})
        log("status2: http=%s ok=%s fc=%s" % (
            d.get("http"), j.get("ok"), json.dumps(j.get("flowCheck"))[:180]))
        fc = j.get("flowCheck") or {}
        if not fc.get("ok"):
            log("preflight gagal: %s" % json.dumps(j)[:400])
            return 6

        # 7) token payout: inject widget dengan cdata = flow halaman
        v = ev(sid, (
            "(async()=>{try{"
            "if(!window.turnstile){"
            " await new Promise((res)=>{const s=document.createElement('script');"
            " s.src='https://challenges.cloudflare.com/turnstile/v0/api.js"
            "?render=explicit';"
            " s.onload=()=>res('l');s.onerror=()=>res('e');"
            " document.head.appendChild(s);"
            " setTimeout(()=>res('t'),14000);});}"
            "if(!window.turnstile)return 'no-ts';"
            "const el=document.createElement('div');el.id='__pay';"
            "el.style.cssText='position:fixed;left:-9999px;top:0;"
            "width:300px;height:70px;background:#fff';"
            "document.body.appendChild(el);"
            "window.__pay={tok:'',err:''};"
            "window.turnstile.render(el,{sitekey:%s,action:'pf_claim_payout',"
            "cData:%s,theme:'dark',"
            "callback:(t)=>{window.__pay.tok=t;},"
            "'error-callback':(e)=>{window.__pay.err=String(e);}});"
            "return 'rendered';"
            "}catch(e){return 'err:'+String(e).slice(0,150);}})()"
        ) % (json.dumps(SITEKEY), json.dumps(flow)), timeout=40)
        log("render payout: %s" % v)
        t0 = time.time()
        tok2 = ""
        while time.time() - t0 < 90:
            time.sleep(3)
            pv = ev(sid, "JSON.stringify(window.__pay||{})", timeout=20)
            try:
                pd = json.loads(pv) if isinstance(pv, str) else {}
            except ValueError:
                pd = {}
            if len(pd.get("tok") or "") > 200:
                tok2 = pd["tok"]
                break
            if pd.get("err"):
                log("payout widget error: %s" % pd["err"])
                break
        log("token payout: %d char" % len(tok2))
        if len(tok2) < 200:
            return 7

        # 8) claim
        d = api(sid, "claim", {"token": pending, "email": EMAIL,
                               "turnstile_token": tok2, "flow_id": flow})
        j = d.get("json", {})
        log("claim: http=%s %s" % (d.get("http"), json.dumps(j)[:600]))
        if j.get("ok") or j.get("success"):
            log("LUNAS!")
            return 0
        return 8
    finally:
        tc._drop(sid)


if __name__ == "__main__":
    sys.exit(main())
