#!/usr/bin/env python3
"""Snapshot balance SEBELUM & SESUDAH sesi untuk semua bot.

Dipakai workflow (cryptofisher / gingerfaucet / scrapper):

    - name: Balance sebelum sesi
      env: { BAL_SITE: <situs>, BALANCES_FILE: /tmp/xxx.json }
      run: python3 .github/balances.py before
    - name: Balance sesudah sesi
      run: python3 .github/balances.py after

Situs didukung (env BAL_SITE / argumen ke-3):
    cryptofisher (default) -> get_state (cookie PHPSESSID)
    gingerfaucet           -> /api/session  (cookie faas_session)
    scrapper               -> 5 situs: POST /api/register (passwordless,
                              email FaucetPay) lalu /api/game/state

Menulis BALANCES_FILE (di-merge, bukan ditimpa):

    {
      "faucetpay": "wallet@x.com",
      "before": {"at": "...", "balances": {"USDT": 0.1, ...}},
      "after":  {"at": "...", "balances": {...}}
    }

Hasilnya dibaca .github/notify.py untuk tampil di notifikasi Telegram.
Stdlib saja; gagal fetch TIDAK PERNAH menjatuhkan job (exit 0).
"""
import datetime as _dt
import hashlib
import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.request

FALLBACK_UA = ("Mozilla/5.0 (Linux; Android 13; SM-A536B) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")

# 5 situs *Scrapper (label -> base), sama dengan scrapper/scrapper_auto.py
SCRAPPER_SITES = [
    ("TRX", "https://tronscrapper.up.railway.app"),
    ("DOGE", "https://dogescrapper.com"),
    ("PEPE", "https://pepescrapper.com"),
    ("BTC", "https://satoshiscrapper.com"),
    ("LTC", "https://ltcscrapper.com"),
]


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


def _load_env_file(path):
    """config.env gaya KEY=VALUE -> dict (untuk gingerfaucet)."""
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


def _http_json(url, headers, body=None, timeout=30, opener=None):
    data = (json.dumps(body, separators=(",", ":")).encode()
            if body is not None else None)
    req = urllib.request.Request(url, data=data, headers=headers)
    op = opener or urllib.request.build_opener()
    with op.open(req, timeout=timeout) as r:
        return json.loads(r.read())


def _raw(op, url, headers, body=None, timeout=30):
    """POST/GET -> (status, json); TIDAK raise (403 PoW = data, bukan exception)."""
    data = (json.dumps(body, separators=(",", ":")).encode()
            if body is not None else None)
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with op.open(req, timeout=timeout) as r:
            st, raw = r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        st, raw = e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, {"error": "NETWORK", "message": str(e)}
    if not raw.strip():
        return st, {}
    try:
        return st, json.loads(raw)
    except Exception:
        return st, {"error": "BAD_JSON", "message": raw[:160]}


def _leading_zero_bits(digest):
    n = 0
    for b in digest:
        if b == 0:
            n += 8
            continue
        n += 8 - b.bit_length()
        break
    return n


def _solve_pow(prefix, bits, cap=80_000_000):
    """Identik dengan scrapper_auto.solve_pow: sha256(f"{prefix}:{nonce}")."""
    head = prefix + ":"
    for nonce in range(cap):
        if _leading_zero_bits(hashlib.sha256(
                (head + str(nonce)).encode()).digest()) >= bits:
            return str(nonce)
    return None


# --------------------------------------------------------------- per-situs
def fetch_cryptofisher(cookie, ua):
    if not cookie:
        return None
    ck = cookie if "=" in cookie else f"PHPSESSID={cookie}"
    try:
        st = _http_json(
            "https://cryptofisher.online/ajax.php?action=get_state",
            {"X-Requested-With": "XMLHttpRequest",
             "Referer": "https://cryptofisher.online/",
             "Cookie": ck, "User-Agent": ua or FALLBACK_UA})
    except Exception as e:
        print(f"cryptofisher get_state gagal: {e}")
        return None
    if not st.get("success"):
        print(f"cryptofisher get_state tidak success: {str(st)[:120]}")
        return None
    return {k: float(v or 0) for k, v in (st.get("balances") or {}).items()}


def fetch_gingerfaucet(session):
    if not session:
        return None
    try:
        sess = _http_json(
            "https://gingerfaucet.site/api/session",
            {"Cookie": f"faas_session={session}",
             "User-Agent": FALLBACK_UA,
             "Accept": "application/json"})
    except Exception as e:
        print(f"gingerfaucet /api/session gagal: {e}")
        return None
    if not isinstance(sess, dict) or "balance" not in sess:
        print(f"gingerfaucet session tanpa balance: {str(sess)[:120]}")
        return None
    cur = (sess.get("balance_currency") or "USD").upper()
    try:
        return {cur: float(sess.get("balance") or 0)}
    except (TypeError, ValueError):
        return None


def fetch_scrapper(email):
    """Login passwordless (POST /api/register) di 5 situs -> balance.

    Sama dengan Site._login + Site.refresh di scrapper_auto.py, termasuk
    gerbang PoW "human" (403 {code: human}) yang harus dipecahkan dulu.
    """
    if not email:
        return None

    def call(op, base, h, path, body=None):
        """Request + pecahkan gerbang PoW bila ditantang, lalu ulangi."""
        hh = dict(h)
        if body is not None:
            hh["Content-Type"] = "application/json"
        st, res = _raw(op, base + path, hh, body)
        if st == 403 and isinstance(res, dict) and res.get("code") == "human":
            stc, ch = _raw(op, base + "/api/human/challenge", hh)
            nonce = None
            if stc == 200 and isinstance(ch, dict) and ch.get("prefix"):
                nonce = _solve_pow(ch["prefix"], int(ch.get("bits") or 0))
            if nonce is None:
                return st, res
            _raw(op, base + "/api/human", hh,
                 {"prefix": ch["prefix"], "nonce": nonce})
            st, res = _raw(op, base + path, hh, body)
        return st, res

    out = {}
    for label, base in SCRAPPER_SITES:
        try:
            jar = http.cookiejar.CookieJar()
            op = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(jar))
            h = {"User-Agent": FALLBACK_UA,
                 "Accept": "application/json, text/plain, */*",
                 "Origin": base, "Referer": base + "/",
                 "Accept-Language": "en-US,en;q=0.9"}
            st, res = call(op, base, h, "/api/register",
                           {"address": email, "lang": "en"})
            if st != 200:
                print(f"scrapper {label} register gagal: {st} "
                      f"{str(res)[:80]}")
                continue
            st, state = call(op, base, h, "/api/game/state")
            if not isinstance(state, dict) or "balance" not in state:
                print(f"scrapper {label} state gagal: {st} "
                      f"{str(state)[:80]}")
                continue
            ticker = ((state.get("site") or {}).get("ticker") or label)
            out[ticker] = float(state.get("balance") or 0)
        except Exception as e:
            print(f"scrapper {label} gagal: {e}")
    return out or None


def fetch(site, cfg_dir="."):
    """-> (balances dict | None, faucetpay email)."""
    email = (os.environ.get("FAUCETPAY_EMAIL") or "").strip()

    if site == "gingerfaucet":
        session = (os.environ.get("GINGER_FAAS_SESSION")
                   or os.environ.get("FAAS_SESSION") or "").strip()
        if not session:
            session = _load_env_file(
                os.path.join(cfg_dir, "gingerfaucet/config.env")
            ).get("FAAS_SESSION", "")
        return fetch_gingerfaucet(session), email

    if site == "scrapper":
        if not email:
            email = (_load_json(os.path.join(cfg_dir,
                                             "scrapper/scrapper_config.json"),
                                {}).get("email") or "").strip()
        return fetch_scrapper(email), email

    # cryptofisher (default)
    cfg = _load_json(os.path.join(cfg_dir,
                                  "cryptofisher/cf_pro_config.json"), {})
    cookie = (cfg.get("cookie") or "").strip() or \
        os.environ.get("CRYPTOFISHER_COOKIE", "").strip()
    ua = cfg.get("user_agent") or FALLBACK_UA
    if not email:
        email = (cfg.get("wd_email") or "").strip()
    return fetch_cryptofisher(cookie, ua), email


def main():
    when = (sys.argv[1] if len(sys.argv) > 1 else "before").strip().lower()
    if when not in ("before", "after"):
        print(f"argumen tak dikenal: {when!r} (pakai before|after)")
        return 0
    if len(sys.argv) >= 3:
        site = sys.argv[2].strip().lower()
    else:
        site = (os.environ.get("BAL_SITE") or "cryptofisher").strip().lower()

    out_path = os.environ.get("BALANCES_FILE", "/tmp/balances.json")
    data = _load_json(out_path, {})

    bals, email = fetch(site)
    if email:
        data["faucetpay"] = email

    now = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    if bals is None:
        data[when] = {"at": now,
                      "error": f"get_state {site} gagal (cookie/session?)"}
        print(f"balance {when} ({site}): gagal fetch — catat error saja")
    else:
        data[when] = {"at": now, "balances": bals}
        nonzero = {k: v for k, v in bals.items() if v > 0}
        print(f"balance {when} ({site}) OK: "
              f"{json.dumps(nonzero) if nonzero else 'semua coin 0'}")
    _save_json(out_path, data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
