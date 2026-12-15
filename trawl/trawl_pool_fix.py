#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trawl_pool_fix.py - bersihkan sesi TRAWL yang bocor (409 Conflict)."""
import json
import sys
import urllib.request
import urllib.error

API = "http://127.0.0.1:8191"


def call(method, path, body=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read() or b"{}"
            code = r.status
    except urllib.error.HTTPError as e:
        raw = e.read() or b"{}"
        code = e.code
    except Exception as e:
        return 0, {"error": str(e)}
    try:
        return code, json.loads(raw)
    except ValueError:
        return code, {"raw": raw[:300].decode("utf-8", "replace")}


# 1) health
c, h = call("GET", "/health")
print("health:", c, str(h)[:100])

# 2) daftar sesi
for path in ("/sessions", "/session", "/list"):
    c, r = call("GET", path)
    print("GET", path, "->", c, str(r)[:300])
    if c == 200:
        items = r if isinstance(r, list) else (
            r.get("sessions") or r.get("data") or r.get("value") or [])
        if isinstance(items, dict):
            items = list(items.values())
        print("  jumlah sesi:", len(items))
        for it in items:
            sid = it if isinstance(it, str) else (
                it.get("id") or it.get("sessionId") or "")
            if not sid:
                continue
            dc, dr = call("DELETE", "/sessions/%s" % sid)
            print("  DROP", sid, "->", dc, str(dr)[:80])
        break

# 3) uji buat sesi baru
import time
sid = "fix%d" % (int(time.time()) % 1000000)
c, r = call("POST", "/sessions", {"id": sid, "keepPage": True})
print("NEW", sid, "->", c, str(r)[:200])
if c == 201:
    c2, r2 = call("DELETE", "/sessions/%s" % sid)
    print("cleanup ->", c2)
    print("POOL OK")
else:
    print("POOL MASIH BERMASALAH")
    sys.exit(1)
