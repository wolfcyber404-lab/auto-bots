#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""crinf_login.py - login crinf.net (akun sudah ada) via TRAWL Turnstile.
Simpan sesi ke cr_session.json + HTML dashboard/faucet. Jalankan di kasir."""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://crinf.net"
SITEKEY = "0x4AAAAAAA_kn5PzypHnIFPv"
EMAIL = "dodykurniawan7590@gmail.com"
PW = "REDACTED"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
JAR = {}


def log(*a): print(*a, flush=True)


def _cookies(hdrs):
    try:
        vals = hdrs.get_all("Set-Cookie") or []
    except Exception:
        vals = []
    if not vals and hasattr(hdrs, "items"):
        vals = [v for k, v in hdrs.items() if k.lower() == "set-cookie"]
    for v in vals:
        m = re.match(r"([^=]+)=([^;]*)", v)
        if m: JAR[m.group(1)] = m.group(2)


def req(method, path, data=None, referer=None, ajax=False, timeout=60):
    url = path if path.startswith("http") else BASE + path
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    r = urllib.request.Request(url, data=body, method=method)
    r.add_header("User-Agent", UA)
    if JAR:
        r.add_header("Cookie", "; ".join("%s=%s" % kv for kv in JAR.items()))
    if body:
        r.add_header("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
        r.add_header("Accept", "application/json, text/javascript, */*; q=0.01")
    if ajax:
        r.add_header("X-Requested-With", "XMLHttpRequest")
    if referer:
        r.add_header("Referer", referer)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            _cookies(resp.headers)
            return resp.status, raw, dict(resp.headers)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        _cookies(e.headers)
        return e.code, raw, dict(e.headers)


def save_session():
    json.dump(JAR, open(os.path.join(HERE, "cr_session.json"), "w"))


def logged_in(html):
    low = html.lower()
    return ("user/logout" in low and "sign_up_url" not in low) or \
           ("logout_url = " in low and '"/user/logout/"' not in low) or \
           ("my account" in low) or ("sign out" in low)


def main():
    log("== GET page")
    st, html, _ = req("GET", "/?login=true&ref=36114")
    m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', html)
    csrf = m.group(1) if m else ""
    log("   http", st, "csrf", csrf[:10], "cookies", list(JAR))
    if not csrf: return 1

    log("== solve Turnstile (login)")
    import trawl_captcha as tc
    tok = tc.solve_turnstile(BASE + "/?login=true&ref=36114",
                             sitekey=SITEKEY, timeout=120, tag="crlog")
    log("   token:", (tok[:40] + "...") if tok else "GAGAL: " + tc.LAST_ERROR)
    if not tok: return 2

    log("== POST /user/login/")
    st, body, hdrs = req("POST", "/user/login/", {
        "csrfmiddlewaretoken": csrf, "email": EMAIL, "password": PW,
        "captcha_type": "cf-turnstile", "cf-turnstile-response": tok,
    }, referer=BASE + "/?login=true&ref=36114", ajax=True)
    log("   http", st, "len", len(body))
    log("   body:", body[:1000].replace("\n", " "))
    save_session()
    log("   cookies:", list(JAR))

    for path, fn in [("/core/dashboard/", "cr_dash.html"),
                     ("/faucet/", "cr_faucet_in.html")]:
        st2, h2, _ = req("GET", path, referer=BASE + "/")
        open(os.path.join(HERE, fn), "w", encoding="utf-8").write(h2)
        # deteksi login: teks username/email atau tombol logout sbg link (bukan JS var)
        det = bool(re.search(r'href="/user/logout/"', h2)) or EMAIL in h2
        log("GET %s -> %s len=%d logged=%s" % (path, st2, len(h2), det))
    save_session()
    return 0


if __name__ == "__main__":
    sys.exit(main())
