#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bf_claim_test.py - satu klaim LTC bitfaucet dari kasir (uji e2e).
Token diambil dari bf_ltc.html / scrape TRAWL bila perlu. Debug tap disimpan."""
import base64, hashlib, io, json, os, re, sys, time
import urllib.request, urllib.error, urllib.parse
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = "https://bitfaucet.net"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
EMAIL = "dodykurniawan7590@gmail.com"
JAR = json.load(open(os.path.join(HERE, "bf_session.json")))
UF = JAR.get("uf") or hashlib.md5(("bitfaucet-" + EMAIL).encode()).hexdigest()
JAR["uf"] = UF; JAR["utt"] = "Asia/Jakarta"; JAR["ls"] = "en-US,en"

class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None
OP = urllib.request.build_opener(NoRedir)

def log(*a): print(*a, flush=True)

def _ck(hdrs):
    try: vals = hdrs.get_all("Set-Cookie") or []
    except Exception: vals = []
    for v in vals:
        m = re.match(r"([^=]+)=([^;]*)", v)
        if m: JAR[m.group(1)] = m.group(2)

def req(method, path, data=None, ajax=False, referer=None, timeout=60, opener=None):
    url = path if path.startswith("http") else BASE + path
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    r = urllib.request.Request(url, data=body, method=method)
    r.add_header("User-Agent", UA)
    r.add_header("Accept-Language", "en-US,en;q=0.9")
    if JAR:
        r.add_header("Cookie", "; ".join("%s=%s" % kv for kv in JAR.items()))
    if body:
        r.add_header("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
    if ajax:
        r.add_header("X-Requested-With", "XMLHttpRequest")
        r.add_header("Accept", "application/json, text/javascript, */*; q=0.01")
    if referer:
        r.add_header("Referer", referer)
    op = opener or OP
    try:
        with op.open(r, timeout=timeout) as resp:
            _ck(resp.headers)
            return resp.status, resp.read().decode("utf-8", "replace"), dict(resp.headers)
    except urllib.error.HTTPError as e:
        _ck(e.headers)
        return e.code, e.read().decode("utf-8", "replace"), dict(e.headers)

def save_debug(tag, scene_img, tgt_img, meta):
    d = os.path.join(HERE, "bf_debug")
    os.makedirs(d, exist_ok=True)
    n = int(time.time())
    scene_img.save(os.path.join(d, "%d_%s_img.jpg" % (n, tag)))
    tgt_img.save(os.path.join(d, "%d_%s_target.jpg" % (n, tag)))
    json.dump(meta, open(os.path.join(d, "%d_%s.json" % (n, tag)), "w"), indent=1)

def solve_epro(ctx, tries=40):
    import bf_match
    for t in range(1, tries + 1):
        st, body, _ = req("GET", "/ecaptcha/pro_new?c=%s&_=%d" % (ctx, int(time.time() * 1000)), ajax=True)
        try:
            d = json.loads(body)
        except Exception:
            log("pro_new #%d parse gagal http=%s" % (t, st)); time.sleep(3); continue
        if d.get("locked"):
            log("locked %ss" % d["locked"]); time.sleep(min(int(d["locked"]) + 2, 70)); continue
        if d.get("error"):
            log("pro_new error:", d["error"]); time.sleep(3); continue
        scene = Image.open(io.BytesIO(base64.b64decode(d["img"].partition(",")[2]))).convert("RGB")
        tgt = Image.open(io.BytesIO(base64.b64decode(d["target"].partition(",")[2]))).convert("RGB")
        ranked, tfaces = bf_match.rank_faces(scene, tgt)
        faces_n = len(ranked)
        if not tfaces or not ranked:
            log("epro #%d wajah tak lengkap t=%d s=%d -> gambar baru" % (t, len(tfaces), faces_n)); continue
        s0, cd0, f0, ncc0 = ranked[0]
        margin = (ranked[1][0] - s0) if len(ranked) > 1 else 9.9
        if s0 > 3.9 or margin < 0.8 or cd0 > 0.4:
            log("epro #%d kurang yakin best=%.2f margin=%.2f cd=%.3f ncc=%.2f" % (t, s0, margin, cd0, ncc0)); continue
        x, y = int(round(f0["cx"])), int(round(f0["cy"]))
        st, body, _ = req("POST", "/ecaptcha/pro_check", {"id": d["id"], "x": str(x), "y": str(y)}, ajax=True)
        try: r = json.loads(body)
        except Exception: r = {}
        ok = bool(r.get("ok") and r.get("pass"))
        log("epro #%d tap(%d,%d) score=%.2f margin=%.2f -> ok=%s %s" % (t, x, y, s0, margin, ok, body[:120]))
        save_debug("ok" if ok else "wrong", scene, tgt,
                   {"ctx": ctx, "x": x, "y": y, "score": s0, "margin": margin, "cd": cd0, "resp": body[:200]})
        if ok:
            return r["pass"]
        if r.get("locked"):
            time.sleep(min(int(r["locked"]) + 2, 70))
        time.sleep(2)
    return None

def fresh_token():
    # dari bf_ltc.html tersimpan
    p = os.path.join(HERE, "bf_ltc.html")
    if os.path.exists(p):
        h = open(p, encoding="utf-8", errors="replace").read()
        m = re.search(r'name="token" value="([^"]+)"', h)
        cm = re.search(r'name="csrf_token_name"[^>]*value="([^"]+)"', h)
        if m:
            log("token dari file:", m.group(1)[:12], "csrf:", (cm.group(1)[:12] if cm else "?"))
            return m.group(1), (cm.group(1) if cm else JAR.get("csrf_cookie_name", ""))
    # scrape via TRAWL
    import trawl_captcha as tc
    cookies = [{"name": k, "value": v, "domain": "bitfaucet.net", "path": "/"} for k, v in JAR.items()]
    sid = "bf-tok-%d" % (int(time.time()) % 1000000)
    if not tc._new_session(sid):
        return "", ""
    try:
        c, r = tc._scrape(sid, BASE + "/faucet/currency/ltc", solve=True,
                          cookies=cookies, max_timeout_ms=90000)
        html = r.get("html", "") if isinstance(r, dict) else ""
        open(os.path.join(HERE, "bf_ltc.html"), "w", encoding="utf-8").write(html)
        m = re.search(r'name="token" value="([^"]+)"', html)
        cm = re.search(r'name="csrf_token_name"[^>]*value="([^"]+)"', html)
        log("token via TRAWL http=%s: %s" % (c, (m.group(1)[:12] if m else "??")))
        return (m.group(1) if m else ""), (cm.group(1) if cm else "")
    finally:
        tc._drop(sid)

def main():
    coin = sys.argv[1] if len(sys.argv) > 1 else "ltc"
    token, csrf = fresh_token()
    if not token:
        log("token kosong"); return 1
    epro_pass = solve_epro("faucet")
    if not epro_pass:
        log("GAGAL epro faucet"); return 2
    data = {
        "csrf_token_name": csrf,
        "token": token,
        "uf": JAR["uf"], "utt": JAR["utt"], "ls": JAR["ls"],
        "captcha": "emoji_captcha",
        "epro_pass": epro_pass,
        "wallet": EMAIL,
    }
    print("== POST /faucet/verify/%s" % coin, flush=True)
    st, body, hdrs = req("POST", "/faucet/verify/%s" % coin, data,
                         referer=BASE + "/faucet/currency/%s" % coin)
    log("http", st, "loc:", hdrs.get("Location", ""), "len", len(body))
    open(os.path.join(HERE, "bf_verify_resp.html"), "w", encoding="utf-8").write(body)
    t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", body)
    t = re.sub(r"<[^>]+>", " ", t); t = re.sub(r"\s+", " ", t).strip()
    log("text:", t[:1200])
    for kw in ("success", "earned", "credited", "already", "wait", "error", "invalid"):
        i = t.lower().find(kw)
        if i != -1:
            log(" ctx[%s]: %s" % (kw, t[max(0, i - 120):i + 240]))
    json.dump(JAR, open(os.path.join(HERE, "bf_session.json"), "w"))
    return 0

if __name__ == "__main__":
    sys.exit(main())
