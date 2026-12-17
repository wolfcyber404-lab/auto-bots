#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""catraid_trawl_login.py - login CatRaid via browser TRAWL (APOTIK)."""
import json, os, re, sys, time
sys.path.insert(0, r"C:\Users\sshuser")
import trawl_captcha as tc

BASE = "https://catraid.com"
HERE = r"C:\Users\sshuser\catraid"
CANDIDATES = [
    ("dodykurniaw4n@gmail.com", "REDACTED_PW"),
    ("dodykurniawan7590@gmail.com", "REDACTED_PW"),
]

def log(*a): print(*a, flush=True)

def try_login(email, pw):
    sid = "cr-login-%d" % (int(time.time()) % 1000000)
    if not tc._new_session(sid):
        log("session gagal")
        return False
    try:
        c, r = tc._scrape(sid, BASE + "/user/battle", solve=True, max_timeout_ms=90000)
        log("scrape http=%s title=%s" % (c, tc._ev(sid, "document.title", timeout=20)))
        js = """(() => {
          const f = document.querySelector('form[data-guest-continue]');
          if (!f) return 'NOFORM';
          const idEl = f.querySelector('input[name="identity"]');
          const pwEl = f.querySelector('input[name="password"]');
          const btn = f.querySelector('button[name="guest_continue"],button[type="submit"]');
          if (!idEl || !pwEl || !btn) return 'NOFIELD';
          idEl.value = %s;
          pwEl.value = %s;
          idEl.dispatchEvent(new Event('input', {bubbles:true}));
          pwEl.dispatchEvent(new Event('input', {bubbles:true}));
          btn.click();
          return 'CLICKED';
        })()""" % (json.dumps(email), json.dumps(pw))
        log("submit:", tc._ev(sid, js, timeout=30))
        time.sleep(6)
        log("url:", tc._ev(sid, "location.href", timeout=20))
        txt = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,900)", timeout=20)
        log("text:", str(txt)[:900])
        # cek state JSON (login -> ada data pemain)
        st = tc._ev(sid, "fetch('/user/battle?state=1',{credentials:'same-origin'}).then(r=>r.text()).then(t=>t.slice(0,600))", timeout=30)
        log("state:", str(st)[:600])
        # harvest cookie via scrape ulang (respons memuat cookies browser)
        c2, r2 = tc._scrape(sid, BASE + "/user/battle", solve=False, max_timeout_ms=60000)
        ck = r2.get("cookies") if isinstance(r2, dict) else None
        items = []
        if isinstance(ck, dict):
            items = list(ck.items())
        elif isinstance(ck, list):
            items = [(x.get("name"), x.get("value")) for x in ck if isinstance(x, dict)]
        names = [k for k, v in items if k]
        log("cookies browser:", names)
        html2 = r2.get("html", "") if isinstance(r2, dict) else ""
        logged = ('name="identity"' not in html2) and len(html2) > 3000
        log("logged-marker:", logged, "htmllen:", len(html2))
        if logged and items:
            cookie_str = "; ".join("%s=%s" % (k, v) for k, v in items if k)
            open(os.path.join(HERE, "cookie.txt"), "w").write(cookie_str)
            log("SUKSES -> cookie.txt ditulis (%d chars)" % len(cookie_str))
            return True
        return False
    finally:
        tc._drop(sid)

for email, pw in CANDIDATES:
    log("== coba", email)
    try:
        if try_login(email, pw):
            break
    except Exception as e:
        log("ERR", str(e)[:200])
else:
    log("SEMUA GAGAL")
