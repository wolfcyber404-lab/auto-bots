#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bf_trawl_claim.py - klaim LTC: pass epro via urllib, submit form di TRAWL."""
import json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trawl_captcha as tc
import bf_claim_test as bt  # reuse req/JAR/solve_epro (impormu aman: main guard)

BASE = "https://bitfaucet.net"

def main():
    coin = sys.argv[1] if len(sys.argv) > 1 else "ltc"
    cookies = [{"name": k, "value": v, "domain": "bitfaucet.net", "path": "/"}
               for k, v in bt.JAR.items()]
    sid = None
    for attempt in range(3):
        sid = "bf-claim-%d-%d" % (int(time.time()) % 100000, attempt)
        if not tc._new_session(sid):
            print("TRAWL session #%d gagal dibuat" % attempt)
            time.sleep(5)
            continue
        c, r = tc._scrape(sid, BASE + "/faucet/currency/%s" % coin, solve=True,
                          cookies=cookies, max_timeout_ms=90000)
        print("scrape #%d http:" % attempt, c, "tier:", r.get("tier") if isinstance(r, dict) else "?")
        title = tc._ev(sid, "document.title", timeout=20)
        print(" title:", title)
        if isinstance(title, str) and "Bitfaucet" in title:
            break
        print(" sesi tak hidup (pool?) -> drop + retry")
        tc._drop(sid)
        sid = None
        time.sleep(5)
    if not sid:
        print("TRAWL sesi gagal setelah retry")
        return 3
    try:
        # 1) pass epro ctx=faucet via HTTP matcher (setelah sesi hidup:
        #    pass punya masa berlaku terbatas)
        epro_pass = bt.solve_epro("faucet")
        if not epro_pass:
            print("GAGAL epro")
            return 2
        print("epro_pass ok:", epro_pass[:16])

        # 2) isi epro_pass + klik submit (memicu interceptor fingerprint)
        js = """(() => {
          const pass = document.querySelector('input[name="epro_pass"]');
          const form = document.querySelector('form[action*="/faucet/verify/"]');
          const btn = form ? form.querySelector('button[type="submit"],input[type="submit"],button:not([type])') : null;
          if (!pass || !form || !btn) return 'NOTFOUND pass=' + !!pass + ' form=' + !!form + ' btn=' + !!btn;
          pass.value = '%s';
          btn.click();
          return 'CLICKED';
        })()""" % epro_pass
        print("submit:", tc._ev(sid, js, timeout=30))
        time.sleep(7)
        print("after url:", tc._ev(sid, "location.href", timeout=20))
        print("after title:", tc._ev(sid, "document.title", timeout=20))
        txt = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,1600)", timeout=20)
        print("after text:", txt)
        tok = tc._ev(sid, "(document.querySelector('input[name=\"token\"]')||{}).value||''", timeout=20)
        print("token baru:", str(tok)[:30])
        earns = tc._ev(sid, """(() => { const m = document.body.innerText.match(/Currently Earning[^A-Z]*([0-9.]+)\\s*(\\w+)/); return m ? m[0] : 'none'; })()""", timeout=20)
        print("earning:", earns)
        fc = tc._ev(sid, """(() => { const m = document.body.innerText.match(/Faucet claims[^\\n]*/); return m ? m[0] : 'none'; })()""", timeout=20)
        print("claims:", fc)
    finally:
        tc._drop(sid)
    return 0

if __name__ == "__main__":
    sys.exit(main())
