#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mf_login2.py - login monsterfaucet dgn deteksi guest_preview yg benar."""
import io, json, os, random, re, sys, time
import urllib.request, urllib.error, urllib.parse
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = "https://monsterfaucet.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
EMAIL = "dodykurniawan7590@gmail.com"
PW = "REDACTED"
JAR = {}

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

class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None
OP_NR = urllib.request.build_opener(NoRedir)

def req(method, path, data=None, referer=None, noredirect=False, timeout=60):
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
    op = OP_NR if noredirect else urllib.request.build_opener()
    try:
        with op.open(r, timeout=timeout) as resp:
            _ck(resp.headers)
            return resp.status, resp.geturl(), resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        _ck(e.headers)
        return e.code, e.geturl(), e.read(), dict(e.headers)

def field(html, name):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % re.escape(name), html)
    return m.group(1) if m else ""

def clean(html):
    t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def fetch_img(u):
    full = u if u.startswith("http") else BASE + (u if u.startswith("/") else "/" + u)
    s2, _, b2, _ = req("GET", full)
    return Image.open(io.BytesIO(b2)).convert("RGB")

def is_guest_dash(h):
    return "guest_preview" in h

def attempt(n):
    import imgmatch
    JAR.clear()
    st, url, raw, _ = req("GET", "/?ref=5019")
    html = raw.decode("utf-8", "replace")
    csrf = field(html, "csrf_token")
    chal = field(html, "mc_challenge")
    ftime = field(html, "form_time")
    ftoken = field(html, "form_token")
    refm = re.search(r'mfv-mcap-ref" src="([^"]+)"', html)
    tiles = re.findall(r'data-mc="([^"]+)"[^>]*><img src="([^"]+)"', html)
    if not refm or not tiles:
        log("#%d captcha tak lengkap" % n); return False
    tgt = fetch_img(refm.group(1).replace("&amp;", "&"))
    opt_imgs = [fetch_img(u.replace("&amp;", "&")) for _, u in tiles]
    ranked = imgmatch.match3(tgt, opt_imgs)
    for sc, idx, hn, hc in ranked[:3]:
        log(" #%d tile%d score=%.3f headncc=%.3f hist=%.3f" % (n, idx, float(sc), float(hn), float(hc)))
    choice = tiles[ranked[0][1]][0]
    st, url, raw, hd = req("POST", "/login", {
        "csrf_token": csrf, "profile0769": "",
        "js_challenge": str(random.randint(1000, 1000000)),
        "funnel": "hero", "form_time": ftime, "form_token": ftoken,
        "notrealfield": "", "email": EMAIL, "password": PW,
        "mc_challenge": chal, "mc_choice": choice,
    }, referer=BASE + "/?ref=5019", noredirect=True)
    loc = hd.get("Location") or hd.get("location") or ""
    log("#%d POST -> %s loc=%s cookies=%s" % (n, st, loc, list(JAR)))
    st2, url2, raw2, _ = req("GET", "/dashboard")
    h2 = raw2.decode("utf-8", "replace")
    guest = is_guest_dash(h2)
    log(" #%d dash guest=%s len=%d" % (n, guest, len(h2)))
    if not guest:
        t2 = clean(h2)
        log(" DASH:", t2[:1100])
        json.dump(JAR, open(os.path.join(HERE, "mf_session.json"), "w"))
        open(os.path.join(HERE, "mf_dashboard.html"), "w", encoding="utf-8").write(h2)
        return True
    return False

for n in range(1, 10):
    try:
        if attempt(n):
            log("LOGIN OK attempt", n)
            sys.exit(0)
    except Exception as e:
        import traceback
        traceback.print_exc()
        log("err:", e)
    time.sleep(2)
log("LOGIN GAGAL")
sys.exit(1)
