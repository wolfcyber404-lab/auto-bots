#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""os_welcome.py - redeem kode WELCOME20 (+20% earning) di orespark (FO)."""
import io, json, os, re, sys, time
import urllib.request, urllib.error, urllib.parse
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = "https://orespark.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
JAR = json.load(open(os.path.join(HERE, "os_session.json")))

def log(*a): print(*a, flush=True)

def _ck(hdrs):
    try:
        vals = hdrs.get_all("Set-Cookie") or []
    except Exception:
        vals = []
    for v in vals:
        m = re.match(r"([^=]+)=([^;]*)", v)
        if m:
            JAR[m.group(1)] = m.group(2)

def req(method, path, data=None, referer=None, timeout=60):
    url = path if path.startswith("http") else BASE + path
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    r = urllib.request.Request(url, data=body, method=method)
    r.add_header("User-Agent", UA)
    if JAR:
        r.add_header("Cookie", "; ".join("%s=%s" % kv for kv in JAR.items()))
    if body:
        r.add_header("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
    if referer:
        r.add_header("Referer", referer)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            _ck(resp.headers)
            return resp.status, resp.geturl(), resp.read()
    except urllib.error.HTTPError as e:
        _ck(e.headers)
        return e.code, e.geturl(), e.read()

def clean(html):
    t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def field(html, name):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % re.escape(name), html)
    return m.group(1) if m else ""

def fetch_img(u):
    full = u if u.startswith("http") else BASE + (u if u.startswith("/") else "/" + u)
    s2, _, b2 = req("GET", full)
    return Image.open(io.BytesIO(b2)).convert("RGB")

def solve_coupon(html):
    import imgmatch
    i = html.find("coupon_captcha_id")
    seg = html[max(0, i - 2500):i + 3500] if i != -1 else html
    tm = re.search(r'src="([^"]*scope=coupon[^"]*role=target[^"]*)"', seg)
    if not tm:
        tm = re.search(r'Pick this one\s*<img[^>]*src="([^"]+)"', seg)
    opts = re.findall(r'name="coupon_captcha_choice" value="([^"]+)"[^>]*><img src="([^"]+)"', seg)
    if not tm or not opts:
        log("coupon captcha parse gagal tm=%s opts=%d" % (bool(tm), len(opts)))
        return None
    tgt = fetch_img(tm.group(1).replace("&amp;", "&"))
    opt_imgs = [fetch_img(u.replace("&amp;", "&")) for _, u in opts]
    ranked = imgmatch.match3(tgt, opt_imgs)
    for sc, idx, hn, hc in ranked:
        log(" opt%d score=%.3f headncc=%.3f hist=%.3f" % (idx, float(sc), float(hn), float(hc)))
    return opts[ranked[0][1]][0]

for attempt in range(1, 5):
    st, url, raw = req("GET", "/user/bonus")
    h = raw.decode("utf-8", "replace")
    t = clean(h)
    if "Welcome code" in t and ("redeemed" in t.lower() or "+20%" in t and "active" in t.lower()):
        log("sudah redeemed? ctx:", t[t.find("Welcome code"):t.find("Welcome code") + 300])
    sec = field(h, "@secury")
    cid = field(h, "coupon_captcha_id")
    log("#%d sec=%s cid=%s" % (attempt, sec[:10], cid[:12]))
    choice = solve_coupon(h)
    if not choice:
        time.sleep(2); continue
    st, url, raw = req("POST", "/user/bonus", {
        "@secury": sec, "code": "WELCOME20",
        "coupon_captcha_id": cid, "coupon_captcha_choice": choice,
        "redeem_coupon": "1",
    }, referer=BASE + "/user/bonus")
    body = raw.decode("utf-8", "replace")
    tb = clean(body)
    log("POST -> %s %s len=%d" % (st, url, len(body)))
    i = tb.find("Welcome code")
    log("welcome ctx:", tb[max(0, i - 100):i + 400] if i != -1 else tb[:400])
    for kw in ("invalid", "wrong", "error", "redeemed", "already", "activated", "+20%"):
        j = tb.lower().find(kw.lower())
        if j != -1:
            log(" [%s]: %s" % (kw, tb[max(0, j - 120):j + 240][:360]))
            break
    open(os.path.join(HERE, "os_welcome_resp.html"), "w", encoding="utf-8").write(body)
    json.dump(JAR, open(os.path.join(HERE, "os_session.json"), "w"))
    if "Invalid" not in tb and "Wrong" not in tb:
        break
    time.sleep(2)
