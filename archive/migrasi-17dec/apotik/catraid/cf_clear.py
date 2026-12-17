#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cf_clear.py — ambil cf_clearance Cloudflare utk catraid.com (sekali jalan).

Gabungkan clearance dgn cookie login asli di cookie.txt, lalu bot
catraid_auto cukup di-restart.  UA WAJIB sama dgn UA bot.
"""
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "catraid_auto.py")
CK = os.path.join(HERE, "cookie.txt")

src = open(SRC, encoding="utf-8", errors="replace").read()
m = re.search(r'UA = \(\s*"([^"]*)"\s*"([^"]*)"', src)
UA = (m.group(1) + m.group(2)) if m else (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
print("UA:", UA)

old = open(CK, encoding="utf-8").read().strip()
base = {}
for kv in old.split(";"):
    kv = kv.strip()
    if "=" in kv:
        k, v = kv.split("=", 1)
        base[k.strip()] = v.strip()

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    br = p.chromium.launch(headless=False, args=[
        "--no-sandbox", "--disable-dev-shm-usage",
        "--disable-blink-features=AutomationControlled",
        "--start-maximized"])
    ctx = br.new_context(user_agent=UA, locale="en-US",
                         viewport={"width": 1280, "height": 800})
    pg = ctx.new_page()
    pg.goto("https://catraid.com/", wait_until="domcontentloaded",
            timeout=60000)
    title = ""
    for i in range(45):
        title = pg.title()
        if "just a moment" not in title.lower():
            break
        # coba klik checkbox Turnstile di dalam iframe challenge
        try:
            for fr in pg.frames:
                if "challenges.cloudflare.com" in (fr.url or ""):
                    for sel in ("input[type='checkbox']",
                                "#challenge-stage input",
                                ".cb-lb", "label"):
                        loc = fr.locator(sel)
                        if loc.count() > 0:
                            loc.first.click(timeout=3000)
                            print("klik", sel, "di iframe challenge")
                            break
        except Exception as e:
            print("klik gagal:", str(e)[:120])
        try:
            pg.mouse.move(400 + (i % 7) * 30, 300 + (i % 5) * 20)
        except Exception:
            pass
        time.sleep(2)
    print("judul akhir:", repr(title), "| url:", pg.url)
    print("frames:", [f.url[:80] for f in pg.frames])
    cks = ctx.cookies()
    br.close()

for c in cks:
    if c["domain"].replace(".", "") in ("catraidcom", "wwwcatraidcom") or \
            "catraid" in c["domain"]:
        base[c["name"]] = c["value"]

names = sorted(base)
out = "; ".join("%s=%s" % (k, base[k]) for k in names)
open(CK, "w", encoding="utf-8").write(out + "\n")
print("cookie.txt ditulis ulang:", len(names),
      "kunci | cf_clearance?", "cf_clearance" in base)
print("kunci:", ", ".join(names))
