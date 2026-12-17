#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""catraid_ck.py — uji cookie catraid baru dari APOTIK."""
import sys

import requests

CK = open(r"C:\Users\sshuser\catraid\cookie.txt",
          encoding="utf-8").read().strip()
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
H = {"User-Agent": UA, "Cookie": CK,
     "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
     "Accept-Language": "id-ID,id;q=0.9,en;q=0.8",
     "Referer": "https://catraid.com/"}

for url in ("https://catraid.com/", "https://catraid.com/user",
            "https://www.catraid.com/", "https://catraid.com/login"):
    try:
        r = requests.get(url, headers=H, timeout=30, allow_redirects=True)
        print(url, "->", r.status_code, r.url, len(r.text),
              "| login-page?", "login" in r.url.lower() or
              "Password" in r.text[:3000])
        if r.status_code == 200 and "login" not in r.url.lower():
            import re
            t = re.sub(r"<[^>]+>", " ", r.text)
            t = re.sub(r"\s+", " ", t)
            print("   TEXT:", t[:260])
            break
    except Exception as e:
        print(url, "ERR", e)
