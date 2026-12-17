#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""os_probe_cf3.py - pakai req() asli os_bot utk GET /i/558, lalu varian
header utk isolasi penyebab 403."""
import sys

sys.argv = ["os_bot.py"]  # hindari arg masuk
import os_bot  # noqa: E402

print("BASE=%s CURLok=%s JAR=%s" % (
    os_bot.BASE, os_bot._CURL.get("ok"), list(os_bot.JAR.keys())), flush=True)

# 1) req() asli
st, url, raw = os_bot.req("GET", "/i/558")
h = raw.decode("utf-8", "replace")
print("REQ-ASLI st=%s len=%d cf=%s parse=%s" % (
    st, len(raw), "Just a moment" in h,
    "Pick this one" in h), flush=True)

# 2) lewat _open_curl tanpa Cookie & tanpa Accept-Language
from curl_cffi import requests as cr  # noqa: E402
url2 = os_bot.BASE + "/i/558"
for tag, hdrs in [
        ("polos", {}),
        ("AL", {"Accept-Language": "en-US,en;q=0.9"}),
        ("CK", {"Cookie": "; ".join("%s=%s" % kv
                                   for kv in os_bot.JAR.items())}),
        ("AL+CK", {"Accept-Language": "en-US,en;q=0.9",
                   "Cookie": "; ".join("%s=%s" % kv
                                       for kv in os_bot.JAR.items())}),
]:
    try:
        r = cr.get(url2, headers=hdrs, impersonate="firefox133",
                   timeout=25, allow_redirects=False)
        hh = r.text[:6000]
        print("%-6s st=%d len=%d cf=%s parse=%s" % (
            tag, r.status_code, len(r.content),
            "Just a moment" in hh, "Pick this one" in hh), flush=True)
    except Exception as e:
        print("%-6s ERR %s" % (tag, str(e)[:100]), flush=True)

# 3) lewat _open_curl (fungsi bot) langsung
try:
    st3, h3, raw3, _ = os_bot._open_curl(
        "GET", url2, None,
        {"User-Agent": os_bot.UA, "Accept-Language": "en-US,en;q=0.9",
         "Cookie": "; ".join("%s=%s" % kv for kv in os_bot.JAR.items())},
        25)
    hh = raw3.decode("utf-8", "replace")[:6000]
    print("OPEN_CURL st=%s len=%d cf=%s parse=%s" % (
        st3, len(raw3), "Just a moment" in hh,
        "Pick this one" in hh), flush=True)
except Exception as e:
    print("OPEN_CURL ERR %s" % str(e)[:150], flush=True)
print("=== SELESAI ===")
