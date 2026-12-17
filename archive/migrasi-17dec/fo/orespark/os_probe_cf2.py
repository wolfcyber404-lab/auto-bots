#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""os_probe_cf2.py - telusuri rantai redirect /i/558: tanpa cookie vs
cookie basi; cek apakah cf_clearance di JAR penyebab 403."""
import json
import os
import sys
import time

URL = "https://orespark.com/i/558"
DIR = os.path.dirname(os.path.abspath(__file__))

from curl_cffi import requests as cr  # noqa: E402

def show(tag, sess):
    try:
        r = sess.get(URL, impersonate="firefox133", timeout=25,
                     allow_redirects=False)
    except Exception as e:
        print("%s ERR %s" % (tag, str(e)[:120]), flush=True)
        return
    hops = [(r.status_code, r.headers.get("location", ""))]
    cur = r
    for _ in range(6):
        if cur.status_code in (301, 302, 303, 307, 308):
            loc = cur.headers.get("location")
            if not loc:
                break
            nxt = loc if loc.startswith("http") else "https://orespark.com" + loc
            try:
                cur = sess.get(nxt, impersonate="firefox133", timeout=25,
                               allow_redirects=False)
                hops.append((cur.status_code, nxt[:80]))
            except Exception as e:
                hops.append(("ERR", str(e)[:60]))
                break
        else:
            break
    html = cur.text[:6000] if hasattr(cur, "text") else ""
    cf = "Just a moment" in html
    print("%s hops=%s final_len=%d cf=%s cookies=%s" % (
        tag, hops, len(getattr(cur, "content", b"") or b""), cf,
        list(sess.cookies.keys())), flush=True)

# 1) sesi bersih (tanpa cookie)
show("BERSIH ", cr.Session())

# 2) sesi dgn cookie lama (os_session.json)
sess2 = cr.Session()
sf = os.path.join(DIR, "os_session.json")
if os.path.isfile(sf):
    try:
        jar = json.load(open(sf))
        for k, v in jar.items():
            sess2.cookies.set(k, str(v), domain="orespark.com")
        show("LAMA   ", sess2)
        # 3) sesi lama TANPA cookie cf_*
        for k in list(sess2.cookies.keys()):
            if k.lower().startswith(("cf_clearance", "__cf_bm", "cf_chl")):
                sess2.cookies.clear(domain="orespark.com", path="/")
                break
        sess3 = cr.Session()
        for k, v in jar.items():
            if k.lower().startswith(("cf_clearance", "__cf_bm", "cf_chl")):
                continue
            sess3.cookies.set(k, str(v), domain="orespark.com")
        show("LAMA-TANPA-CF", sess3)
    except Exception as e:
        print("cookie lama ERR %s" % str(e)[:120])
else:
    print("os_session.json tak ada")
print("=== SELESAI ===")
