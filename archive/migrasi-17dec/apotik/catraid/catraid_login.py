#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""catraid_login.py - coba login CatRaid dgn kredensial user; bila sukses
tulis cookie.txt baru. Jalankan di APOTIK."""
import os, re, sys
import urllib.request, urllib.error, urllib.parse

BASE = "https://catraid.com"
HERE = r"C:\Users\sshuser\catraid"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CANDIDATES = [
    ("dodykurniaw4n@gmail.com", "REDACTED_PW"),
    ("dodykurniawan7590@gmail.com", "REDACTED_PW"),
    ("dodykurniawan7590", "REDACTED_PW"),
    ("dodykurniaw4n", "REDACTED_PW"),
    ("wolfcyber404", "REDACTED_PW"),
]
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
            return resp.status, resp.geturl(), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        _ck(e.headers)
        return e.code, e.geturl(), e.read().decode("utf-8", "replace")

def secury(html):
    m = re.search(r'data-guest-continue[\s\S]{0,400}?name="@secury" value="([^"]+)"', html)
    return m.group(1) if m else ""

for email, pw in CANDIDATES:
    JAR = {}
    st, url, html = req("GET", "/user/battle")
    sec = secury(html)
    log("== %s | GET /user/battle %s sec=%s cookies=%s" % (email, st, sec[:10], list(JAR)))
    if not sec:
        log("  @secury tak ada")
        continue
    st, url, body = req("POST", "/user/battle", {
        "@secury": sec, "identity": email, "password": pw,
        "rules_ok": "1", "guest_continue": "1",
    }, referer=BASE + "/user/battle")
    t = re.sub(r"<[^>]+>", " ", body)
    t = re.sub(r"\s+", " ", t).strip()
    for kw in ("invalid", "wrong", "error", "incorrect", "not found", "exist", "taken", "welcome", "battle"):
        i = t.lower().find(kw)
        if i != -1:
            log("  ctx[%s]: %s" % (kw, t[max(0, i - 120):i + 240][:360]))
    logged = ("battle" in body.lower() and "identity" not in body.lower()) or \
             ("logout" in body.lower())
    log("  POST -> %s url=%s len=%d cookies=%s" % (st, url, len(body), list(JAR)))
    log("  text:", t[:350])
    # verifikasi: GET /user/battle
    st2, url2, b2 = req("GET", "/user/battle")
    log("  GET /user/battle -> %s %s len=%d has-identity=%s" % (
        st2, url2, len(b2), 'name="identity"' in b2))
    if st2 == 200 and 'name="identity"' not in b2 and len(b2) > 3000:
        cookie_str = "; ".join("%s=%s" % kv for kv in JAR.items())
        open(os.path.join(HERE, "cookie.txt"), "w").write(cookie_str)
        log("  SUKSES LOGIN -> cookie.txt ditulis (%d chars)" % len(cookie_str))
        break
    else:
        log("  belum login")
else:
    log("SEMUA CANDIDATE GAGAL")
