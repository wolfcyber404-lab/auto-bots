#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bitf_login.py - login bitfaucet.net (email FaucetPay) dgn EmojiProof.
Loop pro_new -> matcher bf_match -> pro_check -> POST /auth/login.
Hanya tap bila yakin (skor rendah + margin aman); selain itu ambil gambar baru.
Jalankan di pc-kasir."""
import base64, io, json, os, re, sys, time
import urllib.request, urllib.error, urllib.parse
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = "https://bitfaucet.net"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
EMAIL = "dodykurniawan7590@gmail.com"
JAR = {}

def log(*a): print(*a, flush=True)

def _ck(hdrs):
    try: vals = hdrs.get_all("Set-Cookie") or []
    except Exception: vals = []
    for v in vals:
        m = re.match(r"([^=]+)=([^;]*)", v)
        if m: JAR[m.group(1)] = m.group(2)

def req(method, path, data=None, ajax=False, referer=None, timeout=60):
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
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            _ck(resp.headers)
            return resp.status, resp.read().decode("utf-8", "replace"), dict(resp.headers)
    except urllib.error.HTTPError as e:
        _ck(e.headers)
        return e.code, e.read().decode("utf-8", "replace"), dict(e.headers)

def field(html, name):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % re.escape(name), html)
    if not m:
        m = re.search(r'id="%s"[^>]*value="([^"]*)"' % re.escape(name), html)
    return m.group(1) if m else ""

def decode_uri(u):
    hdr, _, dat = u.partition(",")
    return base64.b64decode(dat)

def solve_epro(ctx, tries=40):
    import bf_match
    for t in range(1, tries + 1):
        st, body, _ = req("GET", "/ecaptcha/pro_new?c=%s&_=%d" % (ctx, int(time.time() * 1000)), ajax=True)
        try:
            d = json.loads(body)
        except Exception:
            log("pro_new(%s) #%d parse gagal http=%s len=%d %s" % (ctx, t, st, len(body), body[:120]))
            time.sleep(3)
            continue
        if d.get("locked"):
            log("pro_new locked %ss -> tunggu" % d["locked"])
            time.sleep(min(int(d["locked"]) + 2, 70))
            continue
        if d.get("error"):
            log("pro_new error:", d["error"])
            time.sleep(3)
            continue
        t0 = time.time()
        scene = Image.open(io.BytesIO(decode_uri(d["img"]))).convert("RGB")
        tgt = Image.open(io.BytesIO(decode_uri(d["target"]))).convert("RGB")
        ranked, tfaces = bf_match.rank_faces(scene, tgt)
        if not tfaces or not ranked:
            log("epro #%d: wajah tak lengkap (target=%d ranked=%d) -> gambar baru (%.1fs)" %
                (t, len(tfaces), len(ranked), time.time() - t0))
            continue
        s0, cd0, f0, ncc0 = ranked[0]
        margin = (ranked[1][0] - s0) if len(ranked) > 1 else 9.9
        log("epro #%d: best=%.3f cd=%.3f margin=%.3f ncc=%.2f @(%d,%d) (%.1fs)" %
            (t, s0, cd0, margin, ncc0, round(f0["cx"]), round(f0["cy"]), time.time() - t0))
        if s0 > 3.9 or margin < 0.8 or cd0 > 0.4:
            log("  kurang yakin -> gambar baru")
            continue
        x, y = int(round(f0["cx"])), int(round(f0["cy"]))
        st, body, _ = req("POST", "/ecaptcha/pro_check",
                          {"id": d["id"], "x": str(x), "y": str(y)}, ajax=True)
        try:
            r = json.loads(body)
        except Exception:
            r = {}
        log("  pro_check(%d,%d) -> http=%s %s" % (x, y, st, body[:200]))
        if r.get("ok") and r.get("pass"):
            return r["pass"]
        if r.get("locked"):
            log("  terkunci %ss" % r["locked"])
            time.sleep(min(int(r["locked"]) + 2, 70))
        # salah tap: server bisa lock; ambil gambar baru
        time.sleep(2)
    return None

def main():
    st, html, _ = req("GET", "/")
    log("GET / ->", st, "len", len(html), "cookies:", list(JAR))
    csrf = field(html, "csrf_token_name") or field(html, "token")
    # FingerprintJS: uf=visitorId cookie+field, utt=timezone, ls=languages.
    # Server kemungkinan memeriksa kekonsistenan cookie<->field.
    import hashlib
    uf_v = hashlib.md5(("bitfaucet-" + EMAIL).encode()).hexdigest()
    utt_v = "Asia/Jakarta"
    ls_v = "en-US,en"
    JAR["uf"] = uf_v
    JAR["utt"] = utt_v
    JAR["ls"] = ls_v
    log("csrf=%s uf=%s utt=%s ls=%s" % (csrf[:10], uf_v[:12], utt_v, ls_v))

    print("== solve epro login", flush=True)
    epro_pass = solve_epro("login")
    if not epro_pass:
        log("GAGAL epro")
        return 2
    log("epro_pass:", epro_pass[:40], "...")

    data = {
        "wallet": EMAIL,
        "csrf_token_name": csrf,
        "uf": uf_v, "utt": utt_v, "ls": ls_v,
        "captcha": "emoji_captcha",
        "epro_pass": epro_pass,
    }
    print("== POST /auth/login", flush=True)
    st, body, hdrs = req("POST", "/auth/login", data, referer=BASE + "/")
    log("http", st, "len", len(body), "loc:", hdrs.get("Location", ""))
    log("body head:", body[:400].replace("\n", " "))
    for kw in ("alert", "error", "incorrect", "invalid", "msg", "toast", "welcome", "dashboard"):
        i = body.lower().find(kw)
        if i != -1:
            log(" ctx[%s]: %s" % (kw, body[max(0, i - 120):i + 240].replace("\n", " ")[:360]))
    json.dump(JAR, open(os.path.join(HERE, "bf_session.json"), "w"))
    log("cookies:", list(JAR))

    for path, fn in [("/", "bf_after.html"), ("/faucet", "bf_faucet.html"),
                     ("/dashboard", "bf_dashboard.html")]:
        st2, h2, hd2 = req("GET", path)
        open(os.path.join(HERE, fn), "w", encoding="utf-8").write(h2)
        det = EMAIL in h2 or "logout" in h2.lower()
        log("GET %s -> %s len=%d logged-ish=%s loc=%s" % (path, st2, len(h2), det, hd2.get("Location", "")))
    json.dump(JAR, open(os.path.join(HERE, "bf_session.json"), "w"))
    return 0

if __name__ == "__main__":
    sys.exit(main())
