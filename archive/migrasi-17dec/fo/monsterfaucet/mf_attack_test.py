#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mf_attack_test.py - satu serangan dungeon + cek halaman withdraw (FO)."""
import json, os, re, sys, time
import urllib.request, urllib.error, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://monsterfaucet.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
JAR = json.load(open(os.path.join(HERE, "mf_session.json")))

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

st, url, raw = req("GET", "/dashboard")
h = raw.decode("utf-8", "replace")
t = clean(h)
log("dash:", st, "len", len(h))
for pat in (r"Attack power\s*([0-9]+)\s*/\s*([0-9]+)", r"([A-Za-z ]+) ([0-9,]+) / ([0-9,]+) HP", r"Earn\s*([0-9.,]+)"):
    m = re.search(pat, t)
    log(" pat:", m.group(0) if m else None)
csrf = field(h, "csrf_token")
log("csrf:", csrf[:12])

for i in range(3):
    st, url, raw = req("POST", "/dungeon/attack", {"csrf_token": csrf},
                       referer=BASE + "/dashboard")
    body = raw.decode("utf-8", "replace")
    log("attack #%d -> %s %s len=%d" % (i + 1, st, url, len(body)))
    try:
        d = json.loads(body)
        log(" json:", str(d)[:400])
    except Exception:
        tb = clean(body)
        log(" text:", tb[:500])
    open(os.path.join(HERE, "mf_attack_resp.html"), "w", encoding="utf-8").write(body)
    st, url, raw = req("GET", "/dashboard")
    h = raw.decode("utf-8", "replace")
    t = clean(h)
    m = re.search(r"Attack power\s*([0-9]+)\s*/\s*([0-9]+)", t)
    mh = re.search(r"([A-Za-z ]+) ([0-9,]+) / ([0-9,]+) HP", t)
    log(" sesudah: power=%s monster=%s" % (m.group(0) if m else "?", mh.group(0) if mh else "?"))
    csrf = field(h, "csrf_token")
    time.sleep(2)

# halaman withdraw/Earn
for path in ("/withdraw", "/wallet", "/earn"):
    st, url, raw = req("GET", path)
    hx = raw.decode("utf-8", "replace")
    log("GET %s -> %s %s len=%d" % (path, st, url, len(hx)))
    if st == 200 and len(hx) > 5000:
        tx = clean(hx)
        for kw in ("minimum", "withdraw", "MONS", "FaucetPay"):
            i = tx.lower().find(kw.lower())
            if i != -1:
                log(" ctx[%s]: %s" % (kw, tx[max(0, i - 120):i + 260][:380]))
                break
        for m in re.finditer(r"<form[^>]*>(.*?)</form>", hx, re.S):
            act = re.search(r'action="([^"]*)"', m.group(0))
            names = re.findall(r'name="([^"]+)"', m.group(1))
            if any(k in (act.group(1) if act else "") for k in ("withdraw", "cash", "payout")) or "amount" in names:
                log(" WD FORM action=%s fields=%s" % (act.group(1)[:100] if act else "?", names))
        open(os.path.join(HERE, "mf_" + path.strip("/").replace("/", "_") + ".html"),
             "w", encoding="utf-8").write(hx)
json.dump(JAR, open(os.path.join(HERE, "mf_session.json"), "w"))
