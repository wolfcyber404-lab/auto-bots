#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mf_attack2.py - attack dgn header AJAX + cek respons JSON."""
import json, os, re, sys, time
import urllib.request, urllib.error, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://monsterfaucet.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
JAR = json.load(open(os.path.join(HERE, "mf_session.json")))
print("cookies:", list(JAR))

def _ck(hdrs):
    try:
        vals = hdrs.get_all("Set-Cookie") or []
    except Exception:
        vals = []
    for v in vals:
        m = re.match(r"([^=]+)=([^;]*)", v)
        if m:
            JAR[m.group(1)] = m.group(2)

def req(method, path, data=None, referer=None, ajax=False, timeout=60):
    url = path if path.startswith("http") else BASE + path
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    r = urllib.request.Request(url, data=body, method=method)
    r.add_header("User-Agent", UA)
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

st, url, raw = req("GET", "/dashboard")
h = raw.decode("utf-8", "replace")
csrf = field(h, "csrf_token")
print("dash csrf:", csrf[:12], "logged-marker:", "Logout" in h)
for i in range(3):
    st, url, raw = req("POST", "/dungeon/attack", {"csrf_token": csrf},
                       referer=BASE + "/dashboard", ajax=True)
    body = raw.decode("utf-8", "replace")
    print("attack#%d ajax -> %s %s len=%d" % (i + 1, st, url, len(body)))
    print(" body:", body[:500].replace("\n", " "))
    # csrf bisa rotasi dari respons JSON?
    try:
        d = json.loads(body)
        if isinstance(d, dict) and d.get("csrf"):
            csrf = d["csrf"]
    except Exception:
        pass
    st, url, raw = req("GET", "/dashboard")
    h = raw.decode("utf-8", "replace")
    t = clean(h)
    m = re.search(r"([A-Za-z ]+) ([0-9,]+) / ([0-9,]+) HP", t)
    mp = re.search(r"Attack power\s*([0-9]+)", t)
    print(" sesudah: monster=%s power=%s" % (m.group(0) if m else "?", mp.group(0) if mp else "?"))
    csrf = field(h, "csrf_token")
    time.sleep(1)
json.dump(JAR, open(os.path.join(HERE, "mf_session.json"), "w"))
