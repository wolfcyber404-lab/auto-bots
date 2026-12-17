#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gingerfaucet auto — claim tiap 60 detik (hCaptcha via browser + Gemini vision)
   + PTC otomatis + tracking level. Config-file only, tanpa CLI flag.

   Jalankan: python3 gingerfaucet_auto.py   (atau via run-forever.sh)
"""
import base64
import json
import os
import random
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timezone

import requests

# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.env")
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

DEFAULTS = {
    "FAAS_SESSION": "",
    "GEMINI_API_KEY": "",
    "CLAIM_INTERVAL": "60",
    "PTC_ENABLED": "1",
    "LOG_MAX": "5000",
}


def load_config():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
    return cfg


CFG = load_config()

# --------------------------------------------------------------------------
# MODE LENGKAP HEMAT — sakelar fitur (True = aktif, False = mati).
# Atur di sini saja; tidak menambah thread, request polling, atau browser.
#   claim    : klaim faucet utama (claim_worker, 1 browser — tetap jalan)
#   ptc      : PTC otomatis (endpoint /api/ptc/* sudah ada di kode)
#   daily    : bonus harian / login bonus
#   youtube  : tugas YouTube / watch video
#   game     : game (dice/limbo/towers/spin) — HANYA yang gratis/berhadiah XP,
#              JANGAN PERNAH mempertaruhkan saldo
#   upgrade  : auto-beli upgrade miner/level termurah dari saldo yang ada
#   shortlink: shortlink (default OFF = hemat)
#   offerwall: offerwall (default OFF = hemat)
# --------------------------------------------------------------------------
MODE = {
    "claim": True,
    "ptc": True,
    "daily": True,
    "youtube": True,
    "game": True,
    "upgrade": True,
    "shortlink": False,
    "offerwall": False,
}

# Fitur yang TIDAK ADA di kode saat ini (endpoint belum pernah di-probe):
# TODO(daily): butuh probe endpoint — tidak ada kode bonus harian/login bonus
# TODO(youtube): butuh probe endpoint — tidak ada kode tugas YouTube/watch video
# TODO(game): butuh probe endpoint — tidak ada kode game sama sekali;
#             kalau nanti ada, hanya boleh yang TANPA taruhan saldo
# TODO(upgrade): butuh probe endpoint — yang ada hanya baca level
#                (/api/levels/me, /api/levels/state); belum ada endpoint beli
#                upgrade miner/level, jadi jangan ditebak
# TODO(shortlink): tidak ada di kode — tetap OFF
# TODO(offerwall): tidak ada di kode — tetap OFF

BASE = "https://gingerfaucet.site"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36")

LOG_LOCK = threading.Lock()
_stop = threading.Event()

_state = {
    "balance": "?",
    "level": "?",
    "xp": "?",
    "ptc_earned_usd": 0,
    "claims": 0,
    "claim_errors": 0,
}


# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------
def log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"{ts}  {msg}"
    with LOG_LOCK:
        print(line, flush=True)
        try:
            with open(os.path.join(BASE_DIR, "auto.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


# --------------------------------------------------------------------------
# HTTP client (cookie FaucetPay OAuth)
# --------------------------------------------------------------------------
def make_session():
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Cookie": f"faas_session={CFG['FAAS_SESSION']}",
        "Accept-Language": "en-US,en;q=0.9",
    })
    return s


def http_json(s, method, path, **kw):
    r = s.request(method, BASE + path, timeout=30, **kw)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {"_raw": r.text[:300]}


# --------------------------------------------------------------------------
# PTC — murni HTTP: ads -> session -> heartbeat per bucket -> complete
# --------------------------------------------------------------------------
def ptc_once(s):
    code, payload = http_json(s, "GET", "/api/ptc/ads")
    if code != 200 or not isinstance(payload, dict):
        log(f"PTC ads gagal: HTTP {code}")
        return False
    if payload.get("reason") == "daily_cap_reached":
        log("PTC: daily cap tercapai, besok lagi")
        return False
    ads = payload.get("ads") or []
    if not ads:
        log("PTC: tidak ada iklan tersedia")
        return False

    ad = ads[0]
    ad_id = ad["id"]
    code, sess = http_json(s, "POST", "/api/ptc/session",
                           json={"ad_id": ad_id})
    if code == 409:
        # sesi lama masih terkunci — tunggu sabar lalu coba lagi
        wait = random.randint(70, 100)
        log(f"PTC ad {ad_id}: terkunci (409), tunggu {wait}s")
        _stop.wait(wait)
        return False
    if code != 200 or not isinstance(sess, dict) or "session_key" not in sess:
        err = (sess or {}).get("error", "") if isinstance(sess, dict) else ""
        log(f"PTC session ad {ad_id}: HTTP {code} {err}")
        return False

    key = sess["session_key"]
    buckets = int(sess.get("buckets", 6))
    bucket_s = float(sess.get("bucket_seconds", 5))
    duration = float(sess.get("duration_seconds", 30))
    log(f"PTC '{ad['title'][:30]}' dimulai ({duration:.0f}s, {buckets} bucket)")

    reported = set()
    t0 = time.time()
    while not _stop.is_set():
        elapsed = time.time() - t0
        bucket = int(elapsed // bucket_s)
        if 0 <= bucket < buckets and bucket not in reported:
            reported.add(bucket)
            c, b = http_json(s, "POST", "/api/ptc/heartbeat",
                             json={"session_key": key, "bucket": bucket})
            if c != 200:
                log(f"PTC heartbeat bucket {bucket}: HTTP {c}")
        if elapsed >= duration:
            break
        _stop.wait(0.5)

    # beri jeda longgar sebelum complete (server cek "on screen long enough")
    _stop.wait(random.uniform(1.0, 2.5))
    code, res = http_json(s, "POST", "/api/ptc/complete",
                          json={"session_key": key})
    if code == 200:
        reward = res.get("reward_usd_micros") or res.get("reward_micros") or 0
        _state["ptc_earned_usd"] += float(reward or 0) / 1_000_000
        log(f"PTC LUNAS: +${float(reward or 0)/1_000_000:.6f} | {json.dumps(res)[:160]}")
        return True
    log(f"PTC complete gagal: HTTP {code} {json.dumps(res)[:200]}")
    return False


def ptc_worker():
    s = make_session()
    while not _stop.is_set():
        try:
            ok = ptc_once(s)
        except Exception as e:
            log(f"PTC error: {e}")
            ok = False
        # MODE HEMAT: jeda antar siklus PTC dilonggarkan (dulu 15/45s)
        # supaya lebih sedikit request polling — klaim tak terpengaruh.
        _stop.wait(30 if ok else 60)


# --------------------------------------------------------------------------
# Levels / status
# --------------------------------------------------------------------------
def status_worker():
    s = make_session()
    while not _stop.is_set():
        try:
            _, sess = http_json(s, "GET", "/api/session")
            if isinstance(sess, dict) and "balance" in sess:
                _state["balance"] = f"{sess['balance']} {sess.get('balance_currency','')}"
                claim = sess.get("claim") or {}
                _state["interval"] = claim.get("interval_seconds", 60)
            _, me = http_json(s, "GET", "/api/levels/me")
            if isinstance(me, dict):
                lvl = me.get("level") or me.get("current_level") or "?"
                xp = me.get("xp") or me.get("total_xp") or me.get("experience") or "?"
                _state["level"], _state["xp"] = lvl, xp
            _, st = http_json(s, "GET", "/api/levels/state")
            if isinstance(st, dict):
                _state["levels_state"] = st
        except Exception as e:
            log(f"status error: {e}")
        _stop.wait(60)


# --------------------------------------------------------------------------
# Gemini vision — solve challenge image hCaptcha
# --------------------------------------------------------------------------
def gemini_pick_tiles(api_key, prompt, img_b64, n_tiles=9):
    """Kirim screenshot grid ke Gemini, minta index tile yang benar.
    Return: set of 0-based tile index, atau None kalau gagal."""
    # gemini-2.5-flash sudah dicabut untuk user baru (HTTP 404)
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           "gemini-3.5-flash:generateContent?key=" + api_key)
    body = {
        "contents": [{
            "parts": [
                {"text": (
                    "This is an hCaptcha image challenge with a "
                    f"{n_tiles}-tile grid (3x3, row-major, top-left is index 0). "
                    "The instruction text is: "
                    f'"{prompt}". '
                    "Look at the tiles and return ONLY a JSON array of the "
                    "indexes (0 based) of tiles that match the instruction. "
                    "If none match, return []. No explanation, no markdown."
                )},
                {"inline_data": {"mime_type": "image/png", "data": img_b64}},
            ]
        }],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 256},
    }
    r = requests.post(url, json=body, timeout=60)
    if r.status_code != 200:
        log(f"Gemini HTTP {r.status_code}: {r.text[:200]}")
        return None
    try:
        txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, ValueError) as e:
        log(f"Gemini respons tak terduga: {e} {r.text[:200]}")
        return None
    m = re.search(r"\[[\d,\s]*\]", txt)
    if not m:
        log(f"Gemini output tak terbaca: {txt[:150]}")
        return None
    try:
        return set(json.loads(m.group(0)))
    except ValueError:
        return None


def _stop_handler(signum, frame):
    log(f"Signal {signum} diterima — berhenti dengan sopan...")
    _stop.set()


def main():
    signal.signal(signal.SIGTERM, _stop_handler)
    signal.signal(signal.SIGINT, _stop_handler)

    log("=" * 60)
    log("Gingerfaucet auto mulai")
    log(f"  session: {CFG['FAAS_SESSION'][:16]}...")
    log(f"  gemini : {'ADA' if CFG['GEMINI_API_KEY'] else 'KOSONG (claim dilewati)'}")
    log(f"  MODE   : {json.dumps(MODE)}")
    log("=" * 60)

    if not CFG["FAAS_SESSION"]:
        log("FAAS_SESSION kosong di config.env — berhenti.")
        return 1

    # verifikasi login
    s = make_session()
    code, sess = http_json(s, "GET", "/api/session")
    if code != 200 or not isinstance(sess, dict) or not sess.get("logged_in"):
        log(f"Login gagal (HTTP {code}): {json.dumps(sess)[:200]}")
        log("Refresh cookie via gf_oauth.py lalu update config.env")
        return 1
    log(f"Login OK: {sess.get('name')} | balance {sess.get('balance')} {sess.get('balance_currency')}")

    # PTC: aktif bila MODE['ptc'] DAN config PTC_ENABLED=1 (dua-duanya True)
    if MODE.get("ptc", True) and CFG.get("PTC_ENABLED", "1") == "1":
        threading.Thread(target=ptc_worker, name="ptc", daemon=True).start()
        log("PTC worker aktif")
    else:
        log("PTC mati (MODE['ptc'] atau PTC_ENABLED=0)")
    threading.Thread(target=status_worker, name="status", daemon=True).start()

    # TODO(daily)/TODO(youtube)/TODO(game)/TODO(upgrade): endpoint belum ada
    # di kode — sengaja TIDAK dijalankan supaya tidak menebak endpoint.

    # klaim utama — dijalankan di main thread (butuh browser)
    if not MODE.get("claim", True):
        log("MODE['claim']=False — klaim dimatikan, hanya status worker jalan")
        while not _stop.is_set():
            _stop.wait(60)
        return 0
    from claim_worker import claim_loop
    try:
        claim_loop(CFG, _state, _stop, log)
    except Exception as e:
        log(f"Claim worker fatal: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
