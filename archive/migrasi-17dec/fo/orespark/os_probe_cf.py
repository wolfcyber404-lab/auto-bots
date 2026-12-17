#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""os_probe_cf.py - uji transport login OreSpark: impersonate variants."""
import sys
import time

URL = "https://orespark.com/i/558"
if len(sys.argv) > 1:
    URL = sys.argv[1]

from curl_cffi import requests as cr  # noqa: E402

variants = ["firefox133", "firefox134", "firefox135", "chrome131",
            "chrome133", "safari17_0", "edge101", "firefox120",
            "chrome110", "firefox115"]
for v in variants:
    try:
        t0 = time.time()
        r = cr.get(URL, impersonate=v, timeout=25,
                   allow_redirects=False)
        html = r.text[:4000]
        cf = "Just a moment" in html or "cf-chl" in html
        mark = "CF" if cf else ("OK" if r.status_code == 200 else "?")
        print("%-14s st=%d len=%d cf=%s %s %.1fs" % (
            v, r.status_code, len(r.content), cf, mark, time.time() - t0),
            flush=True)
        if r.status_code == 200 and not cf:
            # simpan cookie cf_clearance kalau ada
            ck = "; ".join("%s=%s" % (k, val)
                           for k, val in r.cookies.items())
            print("  cookies: %s" % ck[:300])
            break
    except Exception as e:
        print("%-14s ERR %s" % (v, str(e)[:120]), flush=True)
print("=== SELESAI ===")
