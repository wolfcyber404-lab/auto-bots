#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trawl_cf.py — scrape catraid.com via TRAWL, cari cf_clearance."""
import json
import sys
import urllib.request

API = "http://127.0.0.1:8191"
CK = open(r"C:\Users\sshuser\catraid\cookie.txt", encoding="utf-8").read().strip()

cookies = []
for kv in CK.split(";"):
    kv = kv.strip()
    if "=" in kv:
        k, v = kv.split("=", 1)
        cookies.append({"name": k.strip(), "value": v.strip(),
                        "domain": ".catraid.com", "path": "/"})

body = {"url": "https://catraid.com/", "maxTimeout": 120000,
        "solveEmbeddedCaptchas": True, "cookies": cookies}
req = urllib.request.Request(API + "/scrape", data=json.dumps(body).encode(),
                             headers={"Content-Type": "application/json"})
try:
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.loads(r.read() or b"{}")
except Exception as e:
    print("ERR", e)
    sys.exit(1)

print("keys:", sorted(data.keys()))
for k in ("statusCode", "tier", "error", "url", "finalUrl", "title"):
    if k in data:
        print(k, "=", str(data[k])[:200])
cks = data.get("cookies") or data.get("setCookies") or []
print("jumlah cookie di respons:", len(cks))
for c in cks:
    print("  ", c.get("name"), "=", str(c.get("value"))[:70])
html = data.get("html") or ""
print("html len:", len(html), "| ada cf_clearance?", "cf_clearance" in json.dumps(data))
import re
m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
print("title:", m.group(1).strip()[:80] if m else None)
json.dump(data, open(r"C:\Users\sshuser\catraid\trawl_cf.json", "w",
                     encoding="utf-8"), indent=1)
