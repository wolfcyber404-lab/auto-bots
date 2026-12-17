#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Diagnostik: kenapa /daily/claim menolak token Turnstile.

Pakai sesi login ASLI (cookie .lime_session.json) — hanya HTTP, tanpa browser.
Membakar maks 2 token (≈$0.003).
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import limefaucet_auto as L

HERE = os.path.dirname(os.path.abspath(__file__))
L.load_dotenv(os.path.join(HERE, "config.env"))

KEY = os.environ.get("CAPTCHA_APIKEY", "")
EMAIL = os.environ.get("LIME_EMAIL", "")
print("key:", (KEY[:10] + "...") if KEY else "(kosong)")
print("email:", EMAIL)

client = L.LimeClient(EMAIL, cookie_file=os.path.join(HERE, ".lime_session.json"))
client.config()
client.ensure_auth()
print("login OK ->", client.user.get("email"), "| sitekey:", client.sitekey)

# --- 1) status daily (GRATIS, tanpa token) ------------------------------
try:
    st = client.daily_status()
    print("\n[daily/status]", str(st)[:500])
except Exception as e:
    print("\n[daily/status] err:", repr(e))

solver = L.AnySolver(KEY) if KEY.startswith("anysolver_") else L.SkibidiSolver(KEY)
print("solver:", type(solver).__name__)

SITEKEY = client.sitekey or L.DEFAULT_TURNSTILE_SITEKEY


def attempt(label, token):
    print(f"\n--- klaim dengan token [{label}] len={len(token)} ---")
    try:
        res = client.daily_claim(token)
        print("  SUKSES:", str(res)[:400])
        return True
    except Exception as e:
        print("  GAGAL:", repr(e)[:400])
        return False


# --- 2) token DENGAN action (seperti bot) -------------------------------
print("\n=== solve DENGAN action=daily_bonus ===")
try:
    t1 = solver.turnstile(action="daily_bonus",
                          pageurl="https://limefaucet.com/daily",
                          sitekey=SITEKEY)
    if attempt("action=daily_bonus", t1):
        sys.exit(0)
except Exception as e:
    print("solve gagal:", repr(e))

time.sleep(2)

# --- 3) token TANPA action ---------------------------------------------
print("\n=== solve TANPA action ===")
try:
    t2 = solver.turnstile(action=None,
                          pageurl="https://limefaucet.com/daily",
                          sitekey=SITEKEY)
    if attempt("tanpa action", t2):
        sys.exit(0)
except Exception as e:
    print("solve gagal:", repr(e))

print("\nKESIMPULAN: kedua token ditolak situs.")
