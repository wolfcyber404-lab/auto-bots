#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bf_trawl_claim2.py - klaim bitfaucet: epro + submit semua di sesi TRAWL."""
import base64, io, json, os, re, sys, time
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trawl_captcha as tc
import bf_match

BASE = "https://bitfaucet.net"
JAR = json.load(open(os.path.join(HERE, "bf_session.json")))

def log(*a): print(*a, flush=True)

def save_debug(tag, scene_img, tgt_img, meta):
    d = os.path.join(HERE, "bf_debug")
    os.makedirs(d, exist_ok=True)
    n = int(time.time())
    scene_img.save(os.path.join(d, "%d_%s_img.jpg" % (n, tag)))
    tgt_img.save(os.path.join(d, "%d_%s_target.jpg" % (n, tag)))
    json.dump(meta, open(os.path.join(d, "%d_%s.json" % (n, tag)), "w"), indent=1)

def ev_fetch(sid, url, method="GET", data=None, timeout=30):
    if data:
        js = """fetch(%s, {method:'POST', credentials:'same-origin',
          headers:{'X-Requested-With':'XMLHttpRequest','Content-Type':'application/x-www-form-urlencoded'},
          body:new URLSearchParams(%s).toString()}).then(r=>r.text())""" % (
            json.dumps(url), json.dumps(data))
    else:
        js = """fetch(%s, {credentials:'same-origin',
          headers:{'X-Requested-With':'XMLHttpRequest'}}).then(r=>r.text())""" % json.dumps(url)
    return tc._ev(sid, js, timeout=timeout)

def solve_epro_browser(sid, ctx, tries=40):
    for t in range(1, tries + 1):
        body = ev_fetch(sid, "/ecaptcha/pro_new?c=%s&_=%d" % (ctx, int(time.time() * 1000)))
        if not isinstance(body, str):
            log("pro_new #%d non-string: %s" % (t, str(body)[:150])); time.sleep(3); continue
        try:
            d = json.loads(body)
        except Exception:
            log("pro_new #%d parse gagal len=%d %s" % (t, len(body), body[:120])); time.sleep(3); continue
        if d.get("locked"):
            log("locked %ss" % d["locked"]); time.sleep(min(int(d["locked"]) + 2, 70)); continue
        if d.get("error"):
            log("pro_new error:", d["error"]); time.sleep(3); continue
        scene = Image.open(io.BytesIO(base64.b64decode(d["img"].partition(",")[2]))).convert("RGB")
        tgt = Image.open(io.BytesIO(base64.b64decode(d["target"].partition(",")[2]))).convert("RGB")
        ranked, tfaces = bf_match.rank_faces(scene, tgt)
        if not tfaces or not ranked:
            log("epro #%d wajah tak lengkap t=%d r=%d" % (t, len(tfaces), len(ranked))); continue
        s0, cd0, f0, ncc0 = ranked[0]
        margin = (ranked[1][0] - s0) if len(ranked) > 1 else 9.9
        if s0 > 3.9 or margin < 0.8 or cd0 > 0.4:
            log("epro #%d kurang yakin best=%.2f margin=%.2f cd=%.3f ncc=%.2f" % (t, s0, margin, cd0, ncc0)); continue
        x, y = int(round(f0["cx"])), int(round(f0["cy"]))
        body2 = ev_fetch(sid, "/ecaptcha/pro_check", method="POST",
                         data={"id": d["id"], "x": str(x), "y": str(y)})
        try:
            r = json.loads(body2) if isinstance(body2, str) else {}
        except Exception:
            r = {}
        ok = bool(r.get("ok") and r.get("pass"))
        log("epro #%d tap(%d,%d) score=%.2f margin=%.2f -> ok=%s %s" % (t, x, y, s0, margin, ok, str(body2)[:140]))
        save_debug("ok" if ok else "wrong", scene, tgt,
                   {"ctx": ctx, "x": x, "y": y, "score": s0, "margin": margin, "cd": cd0, "resp": str(body2)[:200]})
        if ok:
            return r["pass"]
        if r.get("locked"):
            time.sleep(min(int(r["locked"]) + 2, 70))
        time.sleep(2)
    return None

def main():
    coin = sys.argv[1] if len(sys.argv) > 1 else "ltc"
    cookies = [{"name": k, "value": v, "domain": "bitfaucet.net", "path": "/"}
               for k, v in JAR.items()]
    sid = None
    for attempt in range(3):
        sid = "bf-cl2-%d-%d" % (int(time.time()) % 100000, attempt)
        if not tc._new_session(sid):
            log("session #%d gagal" % attempt); time.sleep(5); continue
        c, r = tc._scrape(sid, BASE + "/faucet/currency/%s" % coin, solve=True,
                          cookies=cookies, max_timeout_ms=90000)
        log("scrape #%d http=%s tier=%s" % (attempt, c, r.get("tier") if isinstance(r, dict) else "?"))
        if isinstance(r, dict) and isinstance(r.get("cookies"), (list, dict)):
            ck = r["cookies"]
            try:
                items = ck.items() if isinstance(ck, dict) else [(x.get("name"), x.get("value")) for x in ck]
                for k, v in items:
                    if k in ("bf_session", "csrf_cookie_name", "cf_clearance"):
                        log(" browser cookie %s=%s (jar=%s)" % (k, str(v)[:16], str(JAR.get(k, ""))[:16]))
            except Exception as e:
                log(" cookie print err", str(e)[:100])
        title = tc._ev(sid, "document.title", timeout=20)
        log(" title:", title)
        if isinstance(title, str) and "Bitfaucet" in title:
            break
        tc._drop(sid); sid = None; time.sleep(5)
    if not sid:
        log("sesi TRAWL gagal")
        return 3
    try:
        # tunggu fingerprint siap (cookie uf ter-set JS)
        for i in range(15):
            ck = tc._ev(sid, "document.cookie", timeout=15)
            if isinstance(ck, str) and "uf=" in ck:
                log("fp cookie siap:", ck[:160])
                break
            time.sleep(2)
        else:
            log("fp cookie BELUM siap, lanjut saja. cookie:", str(ck)[:160])

        epro_pass = solve_epro_browser(sid, "faucet")
        if not epro_pass:
            log("GAGAL epro")
            return 2
        log("pass ok:", epro_pass[:16])

        js = """(() => {
          const pass = document.querySelector('input[name="epro_pass"]');
          const form = document.querySelector('form[action*="/faucet/verify/"]');
          const btn = form ? form.querySelector('button[type="submit"],input[type="submit"],button:not([type])') : null;
          if (!pass || !form || !btn) return 'NOTFOUND pass=' + !!pass + ' form=' + !!form + ' btn=' + !!btn;
          pass.value = '%s';
          btn.click();
          return 'CLICKED';
        })()""" % epro_pass
        log("submit:", tc._ev(sid, js, timeout=30))
        time.sleep(7)
        log("after url:", tc._ev(sid, "location.href", timeout=20))
        txt = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,1600)", timeout=20)
        log("after text:", txt)
    finally:
        tc._drop(sid)
    return 0

if __name__ == "__main__":
    sys.exit(main())
