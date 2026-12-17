#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mf_trawl_attack.py - attack via fetch di sesi browser TRAWL (FO)."""
import json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trawl_captcha as tc

BASE = "https://monsterfaucet.com"
JAR = json.load(open(os.path.join(HERE, "mf_session.json")))

def log(*a): print(*a, flush=True)

def main():
    cookies = [{"name": k, "value": v, "domain": "monsterfaucet.com", "path": "/"}
               for k, v in JAR.items() if k]
    sid = "mf-atk-%d" % (int(time.time()) % 1000000)
    if not tc._new_session(sid):
        log("session gagal"); return 1
    try:
        c, r = tc._scrape(sid, BASE + "/dashboard", solve=True, cookies=cookies,
                          max_timeout_ms=90000)
        log("scrape http=%s title=%s" % (c, tc._ev(sid, "document.title", timeout=20)))
        txt = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,700)", timeout=20)
        log("dash text:", str(txt)[:700])
        # 1) fetch POST attack langsung
        js = """fetch('/dungeon/attack', {method:'POST', credentials:'same-origin',
          headers:{'Content-Type':'application/x-www-form-urlencoded','X-Requested-With':'XMLHttpRequest'},
          body:new URLSearchParams({csrf_token: document.querySelector('[name="csrf_token"]').value}).toString()
        }).then(r=>r.text()).then(t=>t.slice(0,900))"""
        log("fetch attack:", tc._ev(sid, js, timeout=40))
        time.sleep(2)
        # 2) klik tombol attack (alur ladder)
        js2 = """(() => {
          const b = document.querySelector('[data-mf-attack]');
          if (!b) return 'NOBTN';
          b.click();
          return 'CLICKED';
        })()"""
        log("klik attack:", tc._ev(sid, js2, timeout=30))
        for i in range(6):
            time.sleep(4)
            t = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,900)", timeout=20)
            log(" poll%d: %s" % (i, str(t)[:900]))
            if t and ("ad-gate" in str(t).lower() or "stay on" in str(t).lower() or "seconds left" in str(t).lower()):
                log("  -> gate terlihat")
                break
        # 3) struktur gate di DOM
        g = tc._ev(sid, """(() => {
          const gate = document.querySelector('[data-ad-gate]');
          if (!gate) return 'NOGATE';
          return 'gate hidden=' + gate.hidden + ' text=' + gate.innerText.replace(/\\s+/g,' ').slice(0,400);
        })()""", timeout=30)
        log("gate:", g)
    finally:
        tc._drop(sid)
    return 0

if __name__ == "__main__":
    sys.exit(main())
