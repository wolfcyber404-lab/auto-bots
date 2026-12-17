#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""crinf_wd_finish.py - selesaikan WD crinf step2 dgn token email.
Pakai: python crinf_wd_finish.py --token KODE   (di pc-kasir)"""
import json, os, re, sys, time
import urllib.request, urllib.parse, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://crinf.net"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CFG = json.load(open(os.path.join(HERE, "cr_config.json")))
PENDING_F = os.path.join(HERE, "cr_wd_pending.json")
JAR = json.load(open(os.path.join(HERE, "cr_session.json")))

def req(method, path, data=None, referer=None, ajax=False):
    url = BASE + path
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    r = urllib.request.Request(url, data=body, method=method)
    r.add_header("User-Agent", UA)
    if JAR:
        r.add_header("Cookie", "; ".join("%s=%s" % kv for kv in JAR.items()))
    if body:
        r.add_header("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
        r.add_header("Accept", "application/json, text/html, */*; q=0.01")
    if ajax:
        r.add_header("X-Requested-With", "XMLHttpRequest")
    if referer:
        r.add_header("Referer", referer)
    try:
        with urllib.request.urlopen(r, timeout=90) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")

def main():
    if "--token" not in sys.argv:
        print("pakai: python crinf_wd_finish.py --token KODE"); return 2
    token = sys.argv[sys.argv.index("--token") + 1]
    pend = json.load(open(PENDING_F))
    print("pending:", pend)
    st, page = req("GET", "/balance/withdraw/")
    m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)
    csrf = m.group(1) if m else ""
    data = {
        "csrfmiddlewaretoken": csrf,
        "withdraw_coin_type": str(pend["coin_id"]),
        "withdraw_method": "faucet_pay",
        "withdraw_address": pend["address"],
        "amount": "%.8f" % (__import__("math").floor(float(pend["amount"]) * 100000000) / 100000000),
        "withdrawal-address": pend["address"],
        "submit": "withdraw_form",
        "token": token,
        "has_token_submit": "true",
        "password": CFG["password"],
    }
    st, body = req("POST", "/balance/withdraw/", data,
                   referer=BASE + "/balance/withdraw/", ajax=True)
    print("http", st)
    print(body[:1500])
    try:
        j = json.loads(body)
    except Exception:
        j = {}
    if j.get("is_token_request") is False or j.get("msg"):
        os.remove(PENDING_F)
        print("WD SELESAI, pending dihapus")
        return 0
    print("belum selesai - cek respons di atas (token salah/kedaluwarsa?)")
    return 1

if __name__ == "__main__":
    sys.exit(main())
