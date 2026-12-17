#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bf_trawl_faucet.py - ambil /faucet/currency/ltc via TRAWL (lepas CF)."""
import json, os, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trawl_captcha as tc

BASE = "https://bitfaucet.net"
JAR = json.load(open(os.path.join(HERE, "bf_session.json")))

def clean(html):
    t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def main():
    cookies = [{"name": k, "value": v, "domain": "bitfaucet.net", "path": "/"}
               for k, v in JAR.items()]
    sid = "bf-faucet-%d" % (int(time.time()) % 1000000)
    if not tc._new_session(sid):
        print("session gagal")
        return 1
    try:
        c, r = tc._scrape(sid, BASE + "/faucet/currency/ltc", solve=True,
                          cookies=cookies, max_timeout_ms=90000)
        print("scrape http:", c)
        if isinstance(r, dict):
            print("keys:", list(r.keys()))
            print("tier:", r.get("tier"), "| solved:", r.get("captchasSolved"))
            for k, v in r.items():
                if isinstance(v, str):
                    print(" strfield %s len=%d head=%r" % (k, len(v), v[:120]))
        else:
            print("resp type:", type(r))
        url = tc._ev(sid, "location.href", timeout=20)
        title = tc._ev(sid, "document.title", timeout=20)
        print("url:", url)
        print("title:", title)
        # HTML halaman via eval (paling lengkap)
        html = tc._ev(sid, "document.documentElement.outerHTML", timeout=30)
        if isinstance(html, str) and len(html) > 1000:
            open(os.path.join(HERE, "bf_ltc.html"), "w", encoding="utf-8").write(html)
            print("html tersimpan len=%d" % len(html))
            t = clean(html)
            print("TEXT:", t[:1800])
            print("--- forms ---")
            for m in re.finditer(r"<form([^>]*)>(.*?)</form>", html, re.S):
                attrs, inner = m.group(1), m.group(2)
                act = re.search(r'action="([^"]*)"', attrs)
                fields = []
                for f in re.finditer(r"<(input|button|select)[^>]*>", inner):
                    tag = f.group(0)
                    nm = re.search(r'name="([^"]*)"', tag)
                    tp = re.search(r'type="([^"]*)"', tag)
                    fields.append("%s:%s" % (tp.group(1) if tp else "?", nm.group(1) if nm else "?"))
                print(" FORM action=%s fields=%s" % (act.group(1)[:110] if act else "(self)", fields[:18]))
            print("--- epro ---")
            for m in re.finditer(r'<div class="epro"[^>]*>', html):
                print("  ", m.group(0)[:260])
        else:
            print("html eval gagal:", str(html)[:300])
    finally:
        tc._drop(sid)
    return 0

if __name__ == "__main__":
    sys.exit(main())
