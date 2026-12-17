#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mf_trawl_login.py - login monsterfaucet via TRAWL browser (FO)."""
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

def attempt(sid):
    # isi form + klik tile terbaik harus dilakukan setelah match; di sini:
    # 1) ambil data captcha dari DOM
    data = tc._ev(sid, """(() => {
      const ref = document.querySelector('.mfv-mcap-ref');
      const tiles = Array.from(document.querySelectorAll('[data-mc]')).map(b => ({
        tok: b.getAttribute('data-mc'), src: b.querySelector('img').src }));
      const chal = document.querySelector('[name="mc_challenge"]');
      return JSON.stringify({ref: ref ? ref.src : '', chal: chal ? chal.value : '', tiles});
    })()""", timeout=30)
    d = json.loads(data)
    log("captcha chal=%s tiles=%d" % (d["chal"][:10], len(d["tiles"])))
    tgt = fetch_img_browser(sid, d["ref"])
    opt_imgs = [fetch_img_browser(sid, t["src"]) for t in d["tiles"]]
    ranked = imgmatch.match3(tgt, opt_imgs)
    for sc, idx, hn, hc in ranked:
        log(" tile%d(%s) score=%.3f headncc=%.3f hist=%.3f" % (idx, d["tiles"][idx]["tok"][:10], float(sc), float(hn), float(hc)))
    choice = d["tiles"][ranked[0][1]]["tok"]
    js = """(() => {
      const form = document.getElementById('loginForm');
      form.querySelector('[name="email"]').value = %s;
      form.querySelector('[name="password"]').value = %s;
      const tile = form.querySelector('[data-mc="%s"]');
      if (tile) tile.click();
      const choiceEl = form.querySelector('[data-mc-choice]');
      if (choiceEl) choiceEl.value = %s;
      const btn = form.querySelector('button[type="submit"]');
      if (!btn) return 'NOBTN choice=' + (choiceEl ? choiceEl.value : '?');
      btn.click();
      return 'SUBMITTED choice=' + (choiceEl ? choiceEl.value : '?');
    })()""" % (json.dumps(EMAIL), json.dumps(PW), choice, json.dumps(choice))
    log("submit:", tc._ev(sid, js, timeout=30))
    time.sleep(6)
    log("url:", tc._ev(sid, "location.href", timeout=20))
    txt = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,1400)", timeout=20)
    log("text:", str(txt)[:1400])
    return txt

def main():
    sid = "mf-login-%d" % (int(time.time()) % 1000000)
    if not tc._new_session(sid):
        log("session gagal"); return 1
    try:
        c, r = tc._scrape(sid, BASE + "/?ref=5019", solve=True, max_timeout_ms=90000)
        log("scrape http=%s title=%s" % (c, tc._ev(sid, "document.title", timeout=20)))
        txt = attempt(sid)
        # harvest + cek dashboard
        c2, r2 = tc._scrape(sid, BASE + "/dashboard", solve=False, max_timeout_ms=60000)
        ck = r2.get("cookies") if isinstance(r2, dict) else None
        items = []
        if isinstance(ck, dict):
            items = list(ck.items())
        elif isinstance(ck, list):
            items = [(x.get("name"), x.get("value")) for x in ck if isinstance(x, dict)]
        html2 = r2.get("html", "") if isinstance(r2, dict) else ""
        guest = "guest_preview" in html2
        log("cookies:", [k for k, v in items], "guest_preview:", guest, "htmllen:", len(html2))
        if not guest and items:
            JAR = {k: v for k, v in items if k}
            json.dump(JAR, open(os.path.join(HERE, "mf_session.json"), "w"))
            open(os.path.join(HERE, "mf_dashboard.html"), "w", encoding="utf-8").write(html2)
            log("LOGIN OK")
            log("dash text:", clean(html2)[:1200])
            return 0
        log("belum login. text sesudah submit:", str(txt)[:600])
        return 1
    finally:
        tc._drop(sid)

if __name__ == "__main__":
    sys.exit(main())
