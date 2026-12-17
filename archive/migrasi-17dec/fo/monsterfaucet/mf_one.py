#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mf_one.py - login + attack monsterfaucet dalam SATU sesi TRAWL (FO)."""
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

def clean(html):
    t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()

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
    log("scrape http=%s title=%s" % (c, tc._ev(sid, "document.title", timeout=20)))
    for attempt in range(1, 6):
        data = tc._ev(sid, """(() => {
          const ref = document.querySelector('.mfv-mcap-ref');
          const tiles = Array.from(document.querySelectorAll('[data-mc]')).map(b => ({
            tok: b.getAttribute('data-mc'), src: b.querySelector('img').src }));
          const chal = document.querySelector('[name="mc_challenge"]');
          return JSON.stringify({ref: ref ? ref.src : '', chal: chal ? chal.value : '', tiles});
        })()""", timeout=30)
        d = json.loads(data)
        if not d.get("tiles"):
            log(" #%d tiles kosong" % attempt); continue
        tgt = fetch_img_browser(sid, d["ref"])
        opt_imgs = [fetch_img_browser(sid, t["src"]) for t in d["tiles"]]
        ranked = imgmatch.match3(tgt, opt_imgs)
        choice = d["tiles"][ranked[0][1]]["tok"]
        log(" #%d best tile%d score=%.3f" % (attempt, ranked[0][1], float(ranked[0][0])))
        js = """(() => {
          const form = document.getElementById('loginForm');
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
        log(" submit:", tc._ev(sid, js, timeout=30))
        time.sleep(5)
        txt = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,500)", timeout=20)
        log(" text:", str(txt)[:500])
        if txt and "dodykurniawan" in txt and "guest_preview" not in txt:
            return True
        # form masih ada? reload captcha
        c, r = tc._scrape(sid, BASE + "/?ref=5019", solve=True, max_timeout_ms=90000)
    return False

def attack(sid):
    c, r = tc._scrape(sid, BASE + "/dashboard", solve=True, max_timeout_ms=90000)
    log("dash scrape http=%s title=%s" % (c, tc._ev(sid, "document.title", timeout=20)))
    txt = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,500)", timeout=20)
    log("dash text:", str(txt)[:500])
    for i in range(3):
        js = """(() => {
          const b = document.querySelector('[data-mf-attack]');
          if (!b) return 'NOBTN';
          b.click();
          return 'CLICKED';
        })()"""
        log("attack #%d:" % (i + 1), tc._ev(sid, js, timeout=30))
        for k in range(5):
            time.sleep(3)
            t = tc._ev(sid, """(() => {
              const gate = document.querySelector('[data-ad-gate]');
              const gt = gate ? gate.innerText.replace(/\\s+/g,' ').slice(0,300) : '';
              const body = (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,500);
              return JSON.stringify({gate: gt, hidden: gate ? gate.hidden : null, body});
            })()""", timeout=20)
            try:
                dd = json.loads(t)
            except Exception:
                dd = {"gate": "", "body": str(t)}
            log(" poll%d gate(hidden=%s): %s | body: %s" % (k, dd.get("hidden"), dd.get("gate", "")[:200], dd.get("body", "")[:240]))
            if dd.get("gate"):
                break
        # ad-gate click via fetch dalam sesi
        g = tc._ev(sid, """(() => {
          const gate = document.querySelector('[data-ad-gate]');
          if (!gate) return 'NOGATE';
          const frames = gate.querySelectorAll('iframe[data-sizes]');
          const csrf = document.querySelector('[name="csrf_token"]');
          return JSON.stringify({n: frames.length,
            sizes: Array.from(frames).map(f => f.getAttribute('data-sizes')).slice(0,2),
            csrf: csrf ? csrf.value.slice(0,10) : ''});
        })()""", timeout=30)
        log(" gateinfo:", str(g)[:600])
        break

def main():
    sid = "mf-one-%d" % (int(time.time()) % 1000000)
    if not tc._new_session(sid):
        log("session gagal"); return 1
    try:
        if not login(sid):
            log("LOGIN GAGAL")
            return 1
        log("LOGIN OK")
        attack(sid)
        # harvest cookie sesi ini
        c2, r2 = tc._scrape(sid, BASE + "/dashboard", solve=False, max_timeout_ms=60000)
        ck = r2.get("cookies") if isinstance(r2, dict) else None
        items = []
        if isinstance(ck, dict):
            items = list(ck.items())
        elif isinstance(ck, list):
            items = [(x.get("name"), x.get("value")) for x in ck if isinstance(x, dict)]
        JAR = {k: v for k, v in items if k}
        log("cookies:", list(JAR))
        json.dump(JAR, open(os.path.join(HERE, "mf_session.json"), "w"))
        log("SELESAI")
        return 0
    finally:
        tc._drop(sid)

if __name__ == "__main__":
    sys.exit(main())
