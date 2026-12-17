#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""os_dbg.py - reproduksi langkah chest_once dgn debug segmen captcha."""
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

def field(html, name):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % re.escape(name), html)
    return m.group(1) if m else ""

st, url, raw = req("GET", "/user/bonus")
h = raw.decode("utf-8", "replace")
sec = field(h, "@secury")
log("GET1 len=%d sec=%s" % (len(h), sec[:10]))
for action in ("start", "click"):
    st, url, raw = req("POST", "/user/bonus", {"@secury": sec, "faucet_gate_action": action},
                       referer=BASE + "/user/bonus")
    log(action, "->", st, "len", len(raw))
    time.sleep(1)
time.sleep(4)
st, url, raw = req("GET", "/user/bonus")
h = raw.decode("utf-8", "replace")
open(os.path.join(HERE, "os_dbg.html"), "w", encoding="utf-8").write(h)
log("GET2 len=%d" % len(h))
idxs = [m.start() for m in re.finditer(r"reward_gate_captcha_id", h)]
log("cid occurrences:", idxs)
for i in idxs[:3]:
    print("--- @%d ---\n%s" % (i, h[max(0, i - 500):i + 900].replace("\n", " ")[:1400]), flush=True)
tms = re.findall(r'src="([^"]*role=target[^"]*)"', h)
log("target imgs:", len(tms), tms[:2])
opts = re.findall(r'name="reward_gate_captcha_choice" value="([^"]+)"[^>]*><img src="([^"]+)"', h)
log("opts:", len(opts))
json.dump(JAR, open(os.path.join(HERE, "os_session.json"), "w"))
