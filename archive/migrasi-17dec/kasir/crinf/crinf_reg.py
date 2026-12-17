#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""crinf_reg.py - registrasi akun crinf.net (satu kali) via TRAWL Turnstile.

POST /user/enter/ (AJAX Django) dgn ref=36114. Bila sukses: simpan cookie
ke cr_session.json + simpan HTML dashboard/faucet utk pemetaan alur klaim.
Jalankan di pc-kasir:  python crinf_reg.py
"""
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
USERNAME = "dodykurniawan7590"
PW = "REDACTED"
REF = "36114"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

JAR = {}


def log(*a):
    print(*a, flush=True)


def _save_cookies(hdrs):
    for k, v in hdrs.items():
        if k.lower() == "set-cookie":
            m = re.match(r"([^=]+)=([^;]*)", v)
            if m:
                JAR[m.group(1)] = m.group(2)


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
            _save_cookies(dict(resp.headers))
            return resp.status, raw, dict(resp.headers)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        _save_cookies(dict(e.headers))
        return e.code, raw, dict(e.headers)


def save_session():
    try:
        json.dump(JAR, open(os.path.join(HERE, "cr_session.json"), "w"))
    except Exception as e:
        log("simpan sesi gagal:", e)


def main():
    ref_url = BASE + "/?login=true&ref=" + REF
    log("== GET register page")
    st, html, _ = req("GET", "/?login=true&ref=" + REF)
    log("   http", st, "len", len(html))
    m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', html)
    csrf = m.group(1) if m else ""
    log("   csrf", csrf[:12], "| cookies:", list(JAR))
    if not csrf:
        log("GAGAL: csrf tak ada")
        open(os.path.join(HERE, "cr_reg_page.html"), "w", encoding="utf-8").write(html)
        return 1

    log("== solve Turnstile crinf")
    import trawl_captcha as tc
    tok = tc.solve_turnstile(BASE + "/?login=true&ref=" + REF,
                             sitekey=SITEKEY, timeout=120, tag="crreg")
    log("   token:", (tok[:40] + "...") if tok else "GAGAL: " + tc.LAST_ERROR)
    if not tok:
        return 2

    data = {
        "csrfmiddlewaretoken": csrf,
        "email": EMAIL,
        "username": USERNAME,
        "gender": "male",
        "date_of_birth": "15",
        "month_of_birth": "8",
        "year_of_birth": "1996",
        "country": "101",
        "department": "",
        "city": "",
        "postal_code": "",
        "languages": "42",
        "password1": PW,
        "password2": PW,
        "ref": REF,
        "captcha-type": "cf-turnstile",
        "captcha_type": "cf-turnstile",
        "cf-turnstile-response": tok,
    }
    log("== POST /user/enter/")
    st, body, hdrs = req("POST", "/user/enter/", data, referer=ref_url, ajax=True)
    log("   http", st, "len", len(body))
    log("   body:", body[:1200].replace("\n", " "))
    save_session()

    for path, fn in [("/core/dashboard/", "cr_dash.html"),
                     ("/faucet/", "cr_faucet_in.html")]:
        st2, h2, _ = req("GET", path, referer=BASE + "/")
        logged = ("logout" in h2.lower() or USERNAME in h2)
        log("GET %s -> %s len=%d logged=%s" % (path, st2, len(h2), logged))
        open(os.path.join(HERE, fn), "w", encoding="utf-8").write(h2)
    save_session()
    log("cookies:", list(JAR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
