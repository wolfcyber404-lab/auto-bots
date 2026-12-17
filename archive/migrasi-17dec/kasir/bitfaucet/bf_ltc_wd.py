#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bf_ltc_wd.py - cari withdraw/balance di bf_ltc.html (offline)."""
import os, re
HERE = os.path.dirname(os.path.abspath(__file__))
h = open(os.path.join(HERE, "bf_ltc.html"), encoding="utf-8", errors="replace").read()
print("len", len(h))
for m in re.finditer(r'href="([^"]*)"[^>]*>([^<]{0,70})', h):
    txt = (m.group(1) + " " + m.group(2)).lower()
    if any(k in txt for k in ("withdraw", "cashout", "payout", "balance")):
        print("LINK:", m.group(1)[:130], "|", m.group(2).strip()[:70])
for kw in ("withdraw", "balance", "antibotlinks", "Get Reward"):
    idx = [m.start() for m in re.finditer(kw, h, re.I)][:4]
    for i in idx:
        seg = re.sub(r"\s+", " ", h[max(0, i - 180):i + 260])
        print(" [%s] ...%s..." % (kw, seg[:420]))
print("--- antibotlinks html ---")
m = re.search(r'antibotlinks[\s\S]{0,500}', h)
print(m.group(0)[:500] if m else "(none)")
print("--- script srcs ---")
for u in re.findall(r'src="([^"]+\.js[^"]*)"', h):
    if "bitfaucet" in u or u.startswith("/"):
        print("  ", u[:160])
