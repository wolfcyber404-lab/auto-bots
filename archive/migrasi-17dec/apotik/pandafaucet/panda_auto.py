#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""panda_auto.py — auto-claim semua koin di pandafaucet.com (API langsung).

Terbukti: klaim DOGE sukses 0.00146757 (7 Des 2026).

Alur per koin (tanpa UI browser, semua di dalam sesi TRAWL):
  1. GET  /claim-<coin>                 -> FLOW_ID + sitekey (cookie flow)
  2. solve Turnstile embedded           -> token pf_claim_start
  3. POST status  flow_check=start      -> validasi sesi
  4. POST start   {turnstile_token}     -> pending token + waitSeconds
  5. tunggu waitSeconds
  6. GET  /final-claim-<coin>?flow=...  -> memicu final timer server
  7. tunggu 25s (final timer)
  8. POST status  flow_check=claim      -> preflight
  9. render Turnstile pf_claim_payout (cdata=flow) -> token bayar
 10. POST claim   {token,email,turnstile_token,flow_id} -> LUNAS

Config: C:\\Users\\sshuser\\pandafaucet\\config.env (PF_EMAIL=...)
Log   : auto.log (rotasi) + stdout -> bot.log via run-forever_pd.bat
"""
import json
import os
import random
import re
import signal
import sys
import time
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.env")
sys.path.insert(0, r"C:\Users\sshuser")
import trawl_captcha as tc  # noqa: E402

BASE = "https://pandafaucet.com"

# ==================== MODE LENGKAP HEMAT ========================
# Sakelar fitur (True = jalan, False = mati). Hemat resource:
# TIDAK menambah thread, TIDAK mempercepat polling, TIDAK menambah
# browser — interval WAIT_BETWEEN tetap seperti semula.
MODE = {
    "claim":     True,    # auto-klaim faucet (fitur inti)
    "youtube":   True,    # tonton video -> aktif bila endpoint tersedia
    "daily":     True,    # daily/login bonus -> aktif bila endpoint tersedia
    "ptc":       True,    # PTC -> aktif bila endpoint tersedia
    "game":      True,    # game/dice/limbo -> HANYA bila tak taruhan saldo
    "upgrade":   True,    # upgrade miner/level (auto-beli termurah)
    "shortlink": False,   # OFF (hemat resource)
    "offerwall": False,   # OFF (hemat resource)
}
# Fitur di bawah TIDAK ada endpoint-nya di panda_auto.py (hanya ada
# alur klaim pf_api) -> jangan menebak; probe dulu sebelum diaktifkan:
# TODO(youtube): butuh probe endpoint
# TODO(daily): butuh probe endpoint
# TODO(ptc): butuh probe endpoint
# TODO(game): butuh probe endpoint + aturan WAJIB tanpa taruhan saldo
# TODO(upgrade): butuh probe endpoint upgrade miner/level
# TODO(shortlink): endpoint tak ada di kode; default OFF
# TODO(offerwall): endpoint tak ada di kode; default OFF
# ===============================================================

DEFAULTS = {
    "PF_EMAIL": "dodykurniaw4n@gmail.com",
    "COINS": "doge,usdt,eth,ltc,bch,dash,trx,bnb,sol,xrp,ada,ton",
    "WAIT_BETWEEN": "15",
    "LOG_MAX": "6000",
}
_stop = False
_state = {"paid": 0, "errors": 0, "last": "-", "amt": {}}


def _handler(s, f):
    global _stop
    _stop = True


def log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    line = "%s  %s" % (ts, msg)
    print(line, flush=True)
    try:
        p = os.path.join(BASE_DIR, "auto.log")
        with open(p, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        if os.path.getsize(p) > int(CFG.get("LOG_MAX", "6000")) * 40:
            os.replace(p, p + ".old")
    except OSError:
        pass


def load_config():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
    return cfg


CFG = load_config()


def new_session(sid, tries=6, delay=20):
    """TRAWL serial: POST /sessions bisa gagal saat bot lain scrape."""
    for n in range(tries):
        if _stop:
            return False
        if tc._new_session(sid):
            return True
        log("  sesi TRAWL gagal (%d/%d), tunggu %ds" % (n + 1, tries, delay))
        time.sleep(delay)
    return False


def ev(sid, expr, timeout=45):
    return tc._ev(sid, expr, timeout=timeout)


def api(sid, coin, action, body, timeout=60):
    """POST pf_api dari dalam halaman TRAWL (credentials same-origin)."""
    expr = (
        "(async()=>{try{"
        "const r=await fetch('/pf_api?coin=%s&action=%s',{"
        "method:'POST',headers:{'content-type':'application/json'},"
        "credentials:'same-origin',body:JSON.stringify(%s)});"
        "const t=await r.text();"
        "return JSON.stringify({http:r.status,body:t});"
        "}catch(e){return JSON.stringify({err:String(e).slice(0,200)});}})()"
    ) % (coin, action, json.dumps(body))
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


def solve_payout(sid, sitekey, flow, page_url, timeout=120):
    """Render widget pf_claim_payout (cdata=flow) lalu tunggu token.

    Fallback: kalau ~12s token belum keluar (challenge interaktif),
    jalankan scrape-solve (navigasi hash + solver TRAWL klik widget).
    Widget dirender VISIBLE supaya solver bisa mengkliknya.
    """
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
        "el.style.cssText='position:fixed;right:8px;bottom:8px;z-index:2147483647;"
        "width:300px;height:70px;background:#fff';"
        "document.body.appendChild(el);"
        "window.__pay={tok:'',err:''};"
        "window.turnstile.render(el,{sitekey:%s,action:'pf_claim_payout',"
        "cData:%s,theme:'dark',"
        "callback:(t)=>{window.__pay.tok=t;},"
        "'error-callback':(e)=>{window.__pay.err=String(e);}});"
        "return 'rendered';"
        "}catch(e){return 'err:'+String(e).slice(0,150);}})()"
    ) % (json.dumps(sitekey), json.dumps(flow)), timeout=40)
    if v not in ("rendered", "sudah"):
        log("  render payout: %s" % str(v)[:120])

    def _poll(deadline):
        while time.time() < deadline and not _stop:
            time.sleep(3)
            pv = ev(sid, (
                "JSON.stringify({"
                "tok:(window.__pay&&window.__pay.tok)||'',"
                "inp:(()=>{try{const i=document.querySelector("
                "'#__pay [name=cf-turnstile-response]');"
                "return i?i.value:'';}catch(e){return '';}})(),"
                "err:(window.__pay&&window.__pay.err)||''})"), timeout=20)
            try:
                pd = json.loads(pv) if isinstance(pv, str) else {}
            except ValueError:
                pd = {}
            best = max(pd.get("tok") or "", pd.get("inp") or "",
                       key=len)
            if len(best) > 200:
                return best
            if pd.get("err"):
                log("  payout widget error: %s" % str(pd.get("err"))[:120])
                return ""
        return ""

    tok = _poll(time.time() + 12)
    if tok:
        return tok

    # challenge interaktif -> biar solver TRAWL yang klik widget-embed.
    # PENTING: hapus dulu widget embedded LAMA (pf_claim_start) supaya
    # solver hanya melihat widget payout (__pay), bukan yang lama.
    ev(sid, ("(()=>{try{const els=[...document.querySelectorAll("
             "'.cf-turnstile')].filter(e=>e.id!=='__pay');"
             "els.forEach(e=>{try{e.remove();}catch(x){}});"
             "return 'removed='+els.length;}catch(e){return String(e);}})()"),
       timeout=20)
    log("  payout: pakai solver TRAWL ...")
    c, r = tc._scrape(sid, tc._hash_url(page_url, "pay"),
                      solve=True, max_timeout_ms=60000)
    log("  scrape-solve: http=%s solved=%s" % (c, r.get("captchasSolved")))
    # kalau halaman reload (bukan same-document), __pay hilang -> render ulang
    has_pay = ev(sid, "String(!!window.__pay)", timeout=20)
    if has_pay != "true":
        log("  __pay hilang (reload) -> render ulang")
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
            "el.style.cssText='position:fixed;right:8px;bottom:8px;"
            "z-index:2147483647;width:300px;height:70px;background:#fff';"
            "document.body.appendChild(el);"
            "window.__pay={tok:'',err:''};"
            "window.turnstile.render(el,{sitekey:%s,action:'pf_claim_payout',"
            "cData:%s,theme:'dark',"
            "callback:(t)=>{window.__pay.tok=t;},"
            "'error-callback':(e)=>{window.__pay.err=String(e);}});"
            "return 'rendered';"
            "}catch(e){return 'err:'+String(e).slice(0,150);}})()"
        ) % (json.dumps(sitekey), json.dumps(flow)), timeout=40)
        log("  render ulang: %s" % str(v)[:80])
        # scrape-solve sekalian (widget baru, mungkin tetap interaktif)
        if v == "rendered":
            tc._scrape(sid, tc._hash_url(page_url, "pay2"),
                       solve=True, max_timeout_ms=60000)
    return _poll(time.time() + min(timeout, 45))


def claim_coin(coin, email):
    """Klaim satu koin. Return: paid|cooldown|quota|fresh|blocked|error."""
    sid = "pd-%s-%d" % (coin, int(time.time()) % 1000000)
    if not new_session(sid):
        return "error"
    try:
        # 1) halaman klaim -> flow + sitekey
        c, r = tc._scrape(sid, "%s/claim-%s" % (BASE, coin), solve=False,
                          max_timeout_ms=60000)
        if c != 200:
            log("  %s: scrape http=%s" % (coin.upper(), c))
            return "error"
        html = r.get("html") or ""
        m = re.search(r'FLOW_ID="([a-f0-9]{64})"', html)
        flow = m.group(1) if m else ""
        m2 = re.search(r'data-sitekey="([^"]+)"', html)
        sitekey = m2.group(1) if m2 else "0x4AAAAAAFNN5K6al9CnC_2M"
        if len(flow) != 64:
            log("  %s: FLOW_ID tidak ada" % coin.upper())
            return "fresh"
        # status awal (deteksi cooldown/blocked lebih awal)
        d = api(sid, coin, "status", {"email": email, "flow_id": flow,
                                      "flow_check": "start"})
        j = d.get("json", {})
        if j.get("blocked"):
            log("  %s: BLOCKED %s" % (coin.upper(),
                                      str(j.get("error"))[:120]))
            return "blocked"
        if j.get("secondsLeft"):
            return "cooldown"
        if (j.get("globalQuota") or {}).get("limited"):
            log("  %s: quota harian habis" % coin.upper())
            return "quota"
        fc = j.get("flowCheck") or {}
        if not fc.get("ok"):
            log("  %s: flowCheck awal gagal" % coin.upper())
            return "fresh"

        # 2) solve turnstile start (retry: widget kadang belum siap)
        tok = ""
        for attempt in range(2):
            c, r = tc._scrape(sid, tc._hash_url("%s/claim-%s" % (BASE, coin),
                                                "s%d" % attempt),
                              solve=True, max_timeout_ms=90000)
            tok = ev(sid, tc._GET_TS, timeout=25)
            if isinstance(tok, str) and len(tok) >= 200:
                break
            log("  %s: token start kosong (%s) -> retry %d/2" % (
                coin.upper(), str(tc.LAST_ERROR)[:70], attempt + 1))
            tok = ""
        if not tok:
            return "error"

        # 3) start
        d = api(sid, coin, "start", {"email": email, "flow_id": flow,
                                     "turnstile_token": tok})
        j = d.get("json", {})
        if not j.get("ok"):
            err = str(j.get("error"))[:120]
            if "fresh" in err or "session is no longer" in err:
                return "fresh"
            log("  %s: start gagal: %s" % (coin.upper(), err))
            return "error"
        pending = j.get("token") or ""
        wait = int(j.get("waitSeconds") or 12)
        if len(pending) != 64:
            log("  %s: pending token aneh" % coin.upper())
            return "error"

        # 4) tunggu waitSeconds lalu muat halaman final (final timer mulai)
        t_end = time.time() + wait + 1
        while time.time() < t_end and not _stop:
            time.sleep(1)
        v = ev(sid, (
            "(async()=>{try{"
            "const r=await fetch('/final-claim-%s?flow='+FLOW_ID,"
            "{credentials:'same-origin'});"
            "return String(r.status);"
            "}catch(e){return 'err';}})()" % coin), timeout=45)
        if v != "200":
            log("  %s: GET final = %s" % (coin.upper(), v))
            return "fresh"

        # 5) final timer server (wait2 ~20s) + margin
        t_end = time.time() + 26
        while time.time() < t_end and not _stop:
            time.sleep(1)

        # 6) preflight
        d = api(sid, coin, "status", {"email": email, "flow_id": flow,
                                      "flow_check": "claim",
                                      "flow_only": True})
        j = d.get("json", {})
        fc = j.get("flowCheck") or {}
        if j.get("blocked"):
            return "blocked"
        if j.get("secondsLeft"):
            return "cooldown"
        if not fc.get("ok"):
            log("  %s: preflight gagal" % coin.upper())
            return "fresh"

        # 7) token payout
        tok2 = solve_payout(sid, sitekey, flow,
                            "%s/claim-%s" % (BASE, coin))
        if len(tok2) < 200:
            log("  %s: token payout kosong" % coin.upper())
            return "error"

        # 8) claim
        d = api(sid, coin, "claim", {"token": pending, "email": email,
                                     "turnstile_token": tok2,
                                     "flow_id": flow})
        j = d.get("json", {})
        if j.get("ok") or j.get("success"):
            amt = j.get("amountCoin") or 0
            nxt = j.get("nextSeconds") or 60
            _state["amt"][coin] = amt
            log("LUNAS: +%s %s (next %ss)" % (amt, coin.upper(), nxt))
            return "paid"
        err = str(j.get("error"))[:140]
        if "final timer" in err:
            return "fresh"
        if "quota" in err.lower() or "limit" in err.lower():
            log("  %s: quota: %s" % (coin.upper(), err))
            return "quota"
        log("  %s: claim gagal: %s" % (coin.upper(), err))
        return "error"
    except Exception as e:
        log("  %s: EXC %s" % (coin.upper(), str(e)[:180]))
        return "error"
    finally:
        tc._drop(sid)


def main():
    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)

    coins = [c.strip().lower() for c in CFG["COINS"].split(",")
             if c.strip()]
    email = CFG["PF_EMAIL"]

    log("=" * 58)
    log("PandaFaucet API auto mulai")
    log("  email : %s" % email)
    log("  koin  : %s" % ",".join(coins))
    log("  MODE  : %s" % MODE)
    log("=" * 58)
    if not email:
        log("PF_EMAIL kosong — berhenti.")
        return 1

    idx = 0
    while not _stop:
        # --- MODE LENGKAP HEMAT: fitur lain belum punya endpoint (TODO) ---
        if not MODE["claim"]:
            log("MODE.claim mati & fitur lain TODO -> idle 600s (hemat)")
            t_end = time.time() + 600
            while time.time() < t_end and not _stop:
                time.sleep(1)
            continue
        coin = coins[idx % len(coins)]
        idx += 1
        t0 = time.time()
        try:
            res = claim_coin(coin, email)
        except Exception as e:
            log("%s: EXC luar %s" % (coin.upper(), str(e)[:160]))
            res = "error"

        wall = int(time.time() - t0)
        if res == "paid":
            _state["paid"] += 1
            _state["last"] = "%s OK" % coin.upper()
            wait = int(CFG["WAIT_BETWEEN"]) + random.randint(3, 8)
        elif res == "cooldown":
            _state["last"] = "%s cooldown" % coin.upper()
            wait = 30 + random.randint(5, 15)
        elif res == "quota":
            _state["last"] = "%s quota" % coin.upper()
            wait = 900
        elif res == "blocked":
            _state["errors"] += 1
            _state["last"] = "%s blocked" % coin.upper()
            wait = 600
        elif res == "fresh":
            wait = 5
        else:
            _state["errors"] += 1
            _state["last"] = "%s error" % coin.upper()
            wait = 60

        log("status: paid=%d errors=%d last=%s wall=%ds -> tunggu %ds"
            % (_state["paid"], _state["errors"], _state["last"], wall, wait))
        t_end = time.time() + wait
        while time.time() < t_end and not _stop:
            time.sleep(1)

    log("berhenti.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
