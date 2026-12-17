# -*- coding: utf-8 -*-
"""Diag AztlaCoin: kenapa siklus tidak memainkan game."""
import sys, io, json, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, r"D:\bots\aztlacoin")
import os
os.chdir(r"D:\bots\aztlacoin")
import aztla_auto as A

print("today_key:", A.today_key())
print("state games:", A.state.get("games_date"), A.state.get("games_today"),
      "captcha_notified:", A.state.get("captcha_notified_date"))
try:
    print("captcha_needed:", A.rpc("game_captcha_needed"))
except Exception as e:
    print("captcha_needed EXC:", e)
try:
    prof = A.get_profile()
    print("profile balance:", (prof or {}).get("balance"),
          "power:", A.total_power(prof) if prof else None)
except Exception as e:
    print("profile EXC:", e)
try:
    ms = A.get_missions()
    print("missions:", len(ms) if ms is not None else None)
    if ms:
        for m in ms[:6]:
            mm = m.get("_m") or {}
            print("  -", mm.get("mission_type"), mm.get("requirement_type"),
                  "prog", m.get("progress"), "/", mm.get("requirement_value"),
                  "done", m.get("is_completed"), "claimed", m.get("is_claimed"))
except Exception as e:
    print("missions EXC:", e)
# coba main 1 game
try:
    g = (A.FAST_GAMES or ["math"])[0]
    print("play", g, "->", A.play_game(g))
except Exception as e:
    print("play EXC:", e)
