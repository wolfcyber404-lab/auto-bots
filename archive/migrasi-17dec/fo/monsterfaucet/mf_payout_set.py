#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mf_payout_set.py - set FaucetPay email payout monsterfaucet (browser)."""
import base64, io, json, os, re, sys, time
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trawl_captcha as tc
import imgmatch

BASE = "https://monsterfaucet.com"
EMAIL = "dodykurniawan7590@gmail.com"
PW = "REDACTED"

def log(*a): print(*a, flush=True)

def fetch_img_browser(sid, u):
    full = u if u.startswith("http") else BASE + (u if u.startswith("/") else "/" + u)
    js = """fetch(%s, {credentials:'same-origin'}).then(r=>r.blob()).then(b=>new Promise(res=>{
      const fr = new FileReader(); fr.onload = () => res(fr.result); fr.readAsDataURL(b);
    }))""" % json.dumps(full)
    uri = tc._ev(sid, js, timeout=45)
    if not isinstance(uri, str) or not uri.startswith("data:"):
        raise RuntimeError("img gagal: %s" % str(uri)[:150])
    return Image.open(io.BytesIO(base64.b64decode(uri.partition(",")[2]))).convert("RGB")

def login(sid):
    c, r = tc._scrape(sid, BASE + "/?ref=5019", solve=True, max_timeout_ms=90000)
    for attempt in range(1, 6):
        data = tc._ev(sid, """(() => {
          const ref = document.querySelector('.mfv-mcap-ref');
          const tiles = Array.from(document.querySelectorAll('[data-mc]')).map(b => ({
            tok: b.getAttribute('data-mc'), src: b.querySelector('img').src }));
          return JSON.stringify({ref: ref ? ref.src : '', tiles});
        })()""", timeout=30)
        try:
            d = json.loads(data)
        except Exception:
            d = {}
        if not d.get("tiles"):
            c, r = tc._scrape(sid, BASE + "/?ref=5019", solve=True, max_timeout_ms=90000)
            continue
        tgt = fetch_img_browser(sid, d["ref"])
        opt_imgs = [fetch_img_browser(sid, t["src"]) for t in d["tiles"]]
        ranked = imgmatch.match3(tgt, opt_imgs)
        choice = d["tiles"][ranked[0][1]]["tok"]
        js = """(() => {
          const form = document.getElementById('loginForm');
          if (!form) return 'NOFORM';
          form.querySelector('[name="email"]').value = %s;
          form.querySelector('[name="password"]').value = %s;
          const tile = form.querySelector('[data-mc="%s"]');
          if (tile) tile.click();
          const choiceEl = form.querySelector('[data-mc-choice]');
          if (choiceEl) choiceEl.value = %s;
          const btn = form.querySelector('button[type="submit"]');
          if (!btn) return 'NOBTN';
          btn.click();
          return 'SUBMITTED';
        })()""" % (json.dumps(EMAIL), json.dumps(PW), choice, json.dumps(choice))
        log("#%d submit: %s best=%d %.3f" % (attempt, tc._ev(sid, js, timeout=30), ranked[0][1], float(ranked[0][0])))
        time.sleep(5)
        txt = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,500)", timeout=20)
        if txt and "dodykurniawan" in txt and "guest_preview" not in txt:
            return True
        c, r = tc._scrape(sid, BASE + "/?ref=5019", solve=True, max_timeout_ms=90000)
    return False

def main():
    sid = "mf-pay-%d" % (int(time.time()) % 1000000)
    if not tc._new_session(sid):
        log("session gagal"); return 1
    try:
        if not login(sid):
            log("LOGIN GAGAL"); return 1
        log("LOGIN OK")
        c, r = tc._scrape(sid, BASE + "/withdraw", solve=True, max_timeout_ms=90000)
        log("withdraw scrape http=%s title=%s" % (c, tc._ev(sid, "document.title", timeout=20)))
        js = """(() => {
          const form = document.querySelector('form[data-wd-save="faucetpay"]');
          if (!form) return 'NOFORM';
          const em = form.querySelector('[name="faucetpay_email"]');
          const pw = form.querySelector('[name="password"]');
          if (!em || !pw) return 'NOFIELD em=' + !!em + ' pw=' + !!pw;
          em.value = %s;
          pw.value = %s;
          form.submit();
          return 'SUBMITTED';
        })()""" % (json.dumps(EMAIL), json.dumps(PW))
        log("payout submit:", tc._ev(sid, js, timeout=30))
        time.sleep(6)
        log("url:", tc._ev(sid, "location.href", timeout=20))
        txt = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,1600)", timeout=20)
        log("text:", str(txt)[:1600])
        # harvest session utk bot
        c2, r2 = tc._scrape(sid, BASE + "/dashboard", solve=False, max_timeout_ms=60000)
        ck = r2.get("cookies") if isinstance(r2, dict) else None
        items = []
        if isinstance(ck, dict):
            items = list(ck.items())
        elif isinstance(ck, list):
            items = [(x.get("name"), x.get("value")) for x in ck if isinstance(x, dict)]
        if items:
            json.dump({k: v for k, v in items if k}, open(os.path.join(HERE, "mf_session.json"), "w"))
            log("session disimpan:", [k for k, v in items if k][:8])
        return 0
    finally:
        tc._drop(sid)

if __name__ == "__main__":
    sys.exit(main())
