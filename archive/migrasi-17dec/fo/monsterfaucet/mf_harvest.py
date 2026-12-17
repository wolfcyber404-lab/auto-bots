#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mf_harvest.py - ambil cookie dari sesi LOGIN terakhir (FO)."""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trawl_captcha as tc

addr = "http://" + tc.API.replace("http://", "").split(":")[0] + ":8191/sessions"
c, r = tc._call("GET", "/sessions", timeout=20)
sess = r.get("sessions", []) if isinstance(r, dict) else []
print("sessions:", [(s.get("id"), s.get("busy")) for s in sess])
target = None
for s in sess:
    sid = s.get("id", "")
    if sid.startswith("mf-login"):
        target = sid
print("target:", target)
if not target:
    sys.exit(1)
c2, r2 = tc._scrape(target, "https://monsterfaucet.com/dashboard", solve=False,
                    max_timeout_ms=60000)
ck = r2.get("cookies") if isinstance(r2, dict) else None
items = []
if isinstance(ck, dict):
    items = list(ck.items())
elif isinstance(ck, list):
    items = [(x.get("name"), x.get("value")) for x in ck if isinstance(x, dict)]
print("cookies:", [k for k, v in items])
html = r2.get("html", "") if isinstance(r2, dict) else ""
print("guest_preview:", "guest_preview" in html, "len:", len(html))
if items and "guest_preview" not in html:
    JAR = {k: v for k, v in items if k}
    json.dump(JAR, open(os.path.join(HERE, "mf_session.json"), "w"))
    open(os.path.join(HERE, "mf_dashboard.html"), "w", encoding="utf-8").write(html)
    print("DITERIMA -> mf_session.json")
else:
    print("DITOLAK (masih guest / tanpa cookie)")
