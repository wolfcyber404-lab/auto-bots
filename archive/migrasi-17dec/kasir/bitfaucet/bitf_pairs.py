#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bitf_pairs.py - ambil N soal EmojiProof (pro_new) simpan p1..pN. Di kasir."""
import base64, json, os, re, sys, time
import urllib.request, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://bitfaucet.net"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
JAR = {}
N = int(sys.argv[1]) if len(sys.argv) > 1 else 5

def _ck(hdrs):
    try: vals = hdrs.get_all("Set-Cookie") or []
    except Exception: vals = []
    for v in vals:
        m = re.match(r"([^=]+)=([^;]*)", v)
        if m: JAR[m.group(1)] = m.group(2)

def req(path, ajax=False):
    url = path if path.startswith("http") else BASE + path
    r = urllib.request.Request(url, method="GET")
    r.add_header("User-Agent", UA)
    if JAR:
        r.add_header("Cookie", "; ".join("%s=%s" % kv for kv in JAR.items()))
    if ajax:
        r.add_header("X-Requested-With", "XMLHttpRequest")
        r.add_header("Accept", "application/json, text/javascript, */*; q=0.01")
        r.add_header("Referer", BASE + "/")
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            _ck(resp.headers)
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        _ck(e.headers)
        return e.code, e.read()

def save_datauri(u, fn):
    hdr, _, dat = u.partition(",")
    img = base64.b64decode(dat)
    open(fn, "wb").write(img)
    return len(img)

st, _ = req("/")
print("GET / ->", st, list(JAR))
for i in range(1, N + 1):
    st, body = req("/ecaptcha/pro_new?c=login&_=%d" % int(time.time() * 1000), ajax=True)
    try:
        d = json.loads(body.decode("utf-8", "replace"))
    except Exception:
        print("p%d GAGAL parse http=%s len=%d" % (i, st, len(body)))
        continue
    if d.get("locked") or d.get("error"):
        print("p%d locked/error: %s" % (i, str(d)[:150]))
        time.sleep(5)
        continue
    ddir = os.path.join(HERE, "bf_pairs", "p%d" % i)
    os.makedirs(ddir, exist_ok=True)
    save_datauri(d["img"], os.path.join(ddir, "img.jpg"))
    save_datauri(d["target"], os.path.join(ddir, "target.jpg"))
    json.dump({"id": d["id"], "w": d.get("w"), "h": d.get("h")},
              open(os.path.join(ddir, "meta.json"), "w"))
    print("p%d id=%s w=%s h=%s saved" % (i, d["id"], d.get("w"), d.get("h")))
    time.sleep(1)
print("SELESAI")
