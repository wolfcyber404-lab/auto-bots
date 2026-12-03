#!/usr/bin/env python3
"""Snapshot balance CryptoFisher (get_state) SEBELUM & SESUDAH sesi.

Dipakai workflow cryptofisher.yml:

    - name: Balance sebelum sesi
      run: python3 .github/balances.py before     # setelah config siap
    - name: Balance sesudah sesi
      if: always()
      run: python3 .github/balances.py after      # setelah bot selesai

Menulis /tmp/balances.json (di-merge, bukan ditimpa):

    {
      "faucetpay": "wallet@x.com",
      "before": {"at": "...", "balances": {"USDT": 0.1, "BTC": 0.0}},
      "after":  {"at": "...", "balances": {...}}
    }

Hasilnya dibaca .github/notify.py untuk tampil di notifikasi Telegram:
balance semua coin sebelum/sesudah sesi + selisih + tujuan FaucetPay.

Stdlib saja; gagal kirim/gagal fetch TIDAK PERNAH menjatuhkan job (exit 0).
"""
import datetime as _dt
import json
import os
import sys
import urllib.request

BASE = "https://cryptofisher.online"
CFG = os.environ.get("CF_CONFIG", "cryptofisher/cf_pro_config.json")
OUT = os.environ.get("BALANCES_FILE", "/tmp/balances.json")
FALLBACK_UA = ("Mozilla/5.0 (Linux; Android 13; SM-A536B) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")


def _load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print(f"tulis {path} gagal: {e}")


def fetch_balances(cookie, ua):
    """get_state -> dict balance (semua coin) ATAU None kalau gagal."""
    if not cookie:
        return None
    ck = cookie if "=" in cookie else f"PHPSESSID={cookie}"
    req = urllib.request.Request(
        BASE + "/ajax.php?action=get_state",
        headers={"X-Requested-With": "XMLHttpRequest",
                 "Referer": BASE + "/",
                 "Cookie": ck,
                 "User-Agent": ua or FALLBACK_UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            st = json.loads(r.read())
    except Exception as e:
        print(f"get_state gagal: {e}")
        return None
    if not st.get("success"):
        print(f"get_state tidak success: {str(st)[:120]}")
        return None
    bals = st.get("balances") or {}
    return {k: float(v or 0) for k, v in bals.items()}


def main():
    when = (sys.argv[1] if len(sys.argv) > 1 else "before").strip().lower()
    if when not in ("before", "after"):
        print(f"argumen tak dikenal: {when!r} (pakai before|after)")
        return 0

    data = _load_json(OUT, {})
    cfg = _load_json(CFG, {})
    cookie = (cfg.get("cookie") or "").strip() or \
        os.environ.get("CRYPTOFISHER_COOKIE", "").strip()
    ua = cfg.get("user_agent") or FALLBACK_UA
    email = (os.environ.get("FAUCETPAY_EMAIL") or "").strip() or \
        (cfg.get("wd_email") or "").strip()
    if email:
        data["faucetpay"] = email

    now = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    bals = fetch_balances(cookie, ua)
    if bals is None:
        data[when] = {"at": now, "error": "get_state gagal (cookie invalid?)"}
        print(f"balance {when}: gagal fetch — catat error saja")
    else:
        data[when] = {"at": now, "balances": bals}
        nonzero = {k: v for k, v in bals.items() if v > 0}
        print(f"balance {when} OK: "
              f"{json.dumps(nonzero) if nonzero else 'semua coin 0'}")
    _save_json(OUT, data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
