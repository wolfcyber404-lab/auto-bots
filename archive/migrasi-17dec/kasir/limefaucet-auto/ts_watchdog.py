#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ts_watchdog.py — pantau turnstile_server lokal, restart bila macet.

Latar (5 Des 2026): server solve Turnstile pernah hang berjam-jam —
proses hidup, health jawab, tapi antrian menumpuk (24 job) dan semua
PTC timeout 5 menit. Bot tetap jalan tapi PTC nyaris mati senyap.

Tugas:
  1. tiap 30 menit (Task Scheduler "TurnstileWatchdog") GET /health
  2. sehat            -> catat & selesai
  3. antrian > MAX_QUEUE atau health gagal -> taskkill pid python
     turnstile_server; loop run-ts.bat otomatis hidupkan lagi ±10 dtk
  4. MIN_GAP mencegah restart beruntun (jangan bunuh proses baru)
"""
import json
import os
import subprocess
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
HEALTH = "http://127.0.0.1:8787/health"
LOG = os.path.join(HERE, "ts_watchdog.log")
STATE = os.path.join(HERE, "ts_watchdog.state")
MIN_GAP = 600      # detik minimal antar-restart
MAX_QUEUE = 5      # antrian sehat biasanya 0-2


def log(msg):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    if os.path.getsize(LOG) > 1000000:
        os.replace(LOG, LOG + ".old")


def last_restart():
    try:
        return float(open(STATE).read().strip())
    except Exception:
        return 0.0


def mark():
    with open(STATE, "w") as f:
        f.write(str(time.time()))


def find_pid():
    """PID python yang menjalankan turnstile_server.py."""
    try:
        out = subprocess.run(
            ["wmic", "process", "where", "name='python.exe'",
             "get", "processid,commandline"],
            capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return None
    for line in out.splitlines():
        if "turnstile_server" in line:
            for tok in reversed(line.split()):
                if tok.isdigit():
                    return tok
    return None


def main():
    h = None
    reason = ""
    try:
        with urllib.request.urlopen(HEALTH, timeout=8) as r:
            h = json.loads(r.read().decode("utf-8"))
        antrian = int(h.get("antrian") or 0)
        if antrian <= MAX_QUEUE:
            log("sehat — antrian=%d proses=%s"
                % (antrian, h.get("proses")))
            return
        reason = "antrian menumpuk: %d > %d" % (antrian, MAX_QUEUE)
    except Exception as e:
        reason = "health gagal: %s" % e

    gap = time.time() - last_restart()
    if gap < MIN_GAP:
        log("MACET (%s) tapi baru restart %d dtk lalu — menunggu"
            % (reason, int(gap)))
        return
    pid = find_pid()
    if not pid:
        log("MACET (%s) tapi pid turnstile tidak ditemukan "
            "(mungkin sedang restart sendiri) — dilewati" % reason)
        return
    subprocess.run(["taskkill", "/f", "/pid", pid], capture_output=True)
    mark()
    log("RESTART — %s | pid %s dibunuh, run-ts.bat hidupkan lagi ±10 dtk"
        % (reason, pid))


if __name__ == "__main__":
    main()
