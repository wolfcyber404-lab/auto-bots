#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trawl_ses_check.py - cek sesi TRAWL: busy berapa lama, masih hidup?"""
import json
import time
import urllib.request

API = "http://127.0.0.1:8191"
now_ms = int(time.time() * 1000)


def call(method, path, body=None, timeout=20):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except Exception as e:
        return 0, {"error": str(e)}


c, r = call("GET", "/sessions")
items = r.get("sessions", []) if isinstance(r, dict) else []
print("waktu sekarang:", now_ms)
for it in items:
    sid = it.get("id")
    busy = it.get("busy")
    created = it.get("createdAt", 0)
    expires = it.get("expiresAt", 0)
    age = (now_ms - created) // 1000
    left = (expires - now_ms) // 1000
    print("  %-22s busy=%-5s umur=%ds sisa=%ds" % (sid, busy, age, left))
    if busy:
        # cek masih merespons eval? (eval akan nunggu; pakai timeout pendek)
        t0 = time.time()
        c2, r2 = call("POST", "/sessions/%s/eval" % sid,
                      {"expression": "1+1", "maxTimeout": 3000}, timeout=8)
        print("     eval ->", c2, str(r2)[:90], "%.1fs" % (time.time() - t0))
print("jumlah:", len(items))
