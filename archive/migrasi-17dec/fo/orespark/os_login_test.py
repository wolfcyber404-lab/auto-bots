#!/usr/bin/env python3
"""os_login_test.py - satu percobaan login orespark dengan debug (FO)."""
import io, json, os, re, sys
import urllib.request, urllib.error, urllib.parse
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://orespark.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CFG = json.load(open(os.path.join(HERE, "os_config.json")))
EMAIL = CFG.get("email", "")
PW = CFG.get("password", "")
JAR = {}

def _ck(hdrs):
    try:
        vals = hdrs.get_all("Set-Cookie") or []
    except Exception:
        vals = []
    for v in vals:
        m = re.match(r"([^=]+)=([^;]*)", v)
        if m:
            JAR[m.group(1)] = m.group(2)

def req(method, path, data=None, referer=None):
    url = path if path.startswith("http") else BASE + path
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    r = urllib.request.Request(url, data=body, method=method)
    r.add_header("User-Agent", UA)
    if JAR:
        r.add_header("Cookie", "; ".join("%s=%s" % kv for kv in JAR.items()))
    if body:
        r.add_header("Content-Type", "application/x-www-form-urlencoded")
    if referer:
        r.add_header("Referer", referer)
    try:
        with urllib.request.urlopen(r, timeout=45) as resp:
            _ck(resp.headers)
            return resp.status, resp.geturl(), resp.read()
    except urllib.error.HTTPError as e:
        _ck(e.headers)
        return e.code, e.geturl(), e.read()

def field(html, name):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % re.escape(name), html)
    return m.group(1) if m else ""

def clean(html):
    t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def fetch_img(u):
    full = u if u.startswith("http") else BASE + (u if u.startswith("/") else "/" + u)
    s2, _, b2 = req("GET", full)
    return Image.open(io.BytesIO(b2)).convert("RGB")

def is_logged_in():
    st, url, raw = req("GET", "/user/game")
    h = raw.decode("utf-8", "replace")
    return ("Logout" in h) and ("Nest" in h), st, url, clean(h)[:220]

import imgmatch
st, url, raw = req("GET", "/i/558")
html = raw.decode("utf-8", "replace")
csrf = field(html, "csrf")
cid = field(html, "captcha_id")
tm = re.search(r'Pick this one\s*<img[^>]*src="([^"]+)"', html)
opts = re.findall(r'name="captcha_choice" value="([^"]+)"[^>]*><img src="([^"]+)"', html)
print("GET /i/558:", st, "csrf len", len(csrf), "cid", cid[:12], "target?", bool(tm), "opts", len(opts), "cookies", list(JAR))
tgt = fetch_img(tm.group(1).replace("&amp;", "&"))
opt_imgs = [fetch_img(u.replace("&amp;", "&")) for _, u in opts]
ranked = imgmatch.match3(tgt, opt_imgs)
print("match3 ranked:", ranked)
choice = opts[ranked[0][1]][0]
st, url, raw = req("POST", "/#login", {
    "csrf": csrf, "auth_action": "smart",
    "login": EMAIL, "pass": PW,
    "captcha_id": cid, "captcha_choice": choice,
    "agree_terms": "1",
}, referer=BASE + "/i/558")
h = raw.decode("utf-8", "replace")
print("POST /#login ->", st, url, "len", len(h), "cookies", list(JAR))
print("text:", clean(h)[:600])
print("is_logged_in:", is_logged_in())
