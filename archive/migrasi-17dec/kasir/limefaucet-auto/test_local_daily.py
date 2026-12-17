#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Uji end-to-end: server Turnstile lokal → klaim daily NYATA.

Env yang wajib diset sebelum dijalankan (oleh config.env):
    SKB_BASE=http://127.0.0.1:8787
    CAPTCHA_APIKEY=local
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import limefaucet_auto as L

HERE = os.path.dirname(os.path.abspath(__file__))
L.load_dotenv(os.path.join(HERE, "config.env"))

print("SKB_BASE  =", os.environ.get("SKB_BASE"))
print("CAPTCHA   =", (os.environ.get("CAPTCHA_APIKEY") or "")[:20])

solver = L.make_solver(os.environ.get("CAPTCHA_APIKEY", ""))
print("kelas solver:", type(solver).__name__,
      "| supports_shortlink:", getattr(solver, "supports_shortlink", True))

bal = solver.balance()
print("balance() ->", bal)

EMAIL = os.environ.get("LIME_EMAIL", "")
client = L.LimeClient(EMAIL, cookie_file=os.path.join(HERE, ".lime_session.json"))
client.config()
client.ensure_auth()
print("login OK ->", client.user.get("email"),
      "| sitekey:", client.sitekey)

st = client.daily_status()
print("daily/status:", str(st)[:300])
if st.get("already_claimed"):
    print("SUDAH pernah klaim hari ini → uji stop di sini (token tetap diuji).")
    claimed = True
else:
    claimed = False

print("\n--- solve turnstile lewat server lokal ---")
tok = solver.turnstile(action="daily_bonus",
                       pageurl="https://limefaucet.com/daily",
                       sitekey=client.sitekey)
print("token len:", len(tok), "head:", tok[:50])

if not claimed:
    try:
        res = client.daily_claim(tok)
        print("\nDAILY CLAIM ✔ SUKSES:", str(res)[:400])
    except Exception as e:  # noqa: BLE001
        print("\nDAILY CLAIM GAGAL:", repr(e)[:400])
