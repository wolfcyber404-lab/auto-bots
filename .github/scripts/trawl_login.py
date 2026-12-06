#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trawl_login.py — demo LOGIN BENERAN bux4btc lewat TRAWL (stdlib saja).

v3: diagnosis v1/v2 — widget Turnstile menampilkan "Verification failed"
merah dari IP datacenter GitHub (screenshot membuktikan), jadi token tidak
pernah terbit secara lokal. Rencana:
  1. scrape /login (solveEmbeddedCaptchas=false) -> CSRF token + UA browser
  2. eval isi username/password
  3. selesaikan Turnstile lewat AnySolver (TurnstileTokenProxyLess,
     key dari GitHub secret) -> token segar (berlaku 300 dtk, sekali pakai)
  4. eval suntik token ke input cf-turnstile-response
  5. eval klik Sign In SEGERA (dalam jendela 300 dtk)
  6. verifikasi /dashboard di session yang sama

Kredensial & key dari env (GitHub secret) — TIDAK pernah dicetak.
"""
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = "http://127.0.0.1:8191"
ANY = "https://api.anysolver.com"
SID = "buxdemo"
OUT_JSON = "trawl-login.json"
SITEKEY = "0x4AAAAAAGWGso1jBzN23aLJ"
LOGIN_URL = "https://bux4btc.com/login"

USER = os.environ.get("BUX4BTC_USER", "")
PASS = os.environ.get("BUX4BTC_PASS", "")
ANYKEY = os.environ.get("ANYSOLVER_KEY", "").strip()

log_rows = []


def log(step, detail):
    line = "[%s] %s" % (step, detail)
    print(line, flush=True)
    log_rows.append({"step": step, "detail": detail})


def call(method, path, body=None, timeout=300, base=API):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        base + path, data=data, method=method,
        headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read() or b"{}"
            code = r.status
    except urllib.error.HTTPError as e:
        raw = e.read() or b"{}"
        code = e.code
    except Exception as e:  # noqa: BLE001
        return 0, {"error": "%s: %s" % (type(e).__name__, e)}
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = {"error": raw[:400].decode("utf-8", "replace")}
    parsed["_http"] = code
    parsed["_wall"] = round(time.time() - t0, 1)
    return code, parsed


def scrape(url, **kw):
    body = dict({"url": url, "maxTimeout": 300000}, **kw)
    return call("POST", "/sessions/%s/scrape" % SID, body, timeout=330)


def ev(expr, timeout=60):
    code, res = call("POST", "/sessions/%s/eval" % SID,
                     {"expression": expr, "maxTimeout": timeout * 1000},
                     timeout=timeout + 15)
    return code, res.get("value", res)


def save_html(name, html):
    with open(name, "w", encoding="utf-8") as f:
        f.write(html or "")


def save_shot(res, name):
    shot = res.get("screenshot")
    if shot:
        with open(name, "wb") as f:
            f.write(base64.b64decode(shot))
        log("screenshot", "tersimpan %s (%d byte)" % (name, len(shot)))


def fill_expr():
    return (
        "(() => {"
        " const u=document.querySelector('input[name=\"username\"]');"
        " const p=document.querySelector('input[name=\"password\"]');"
        " if(!u||!p) return JSON.stringify({ok:false,reason:'form tidak ketemu'});"
        " u.value=%s; p.value=%s;"
        " u.dispatchEvent(new Event('input',{bubbles:true}));"
        " p.dispatchEvent(new Event('input',{bubbles:true}));"
        " return JSON.stringify({ok:true, title:document.title});"
        "})()"
    ) % (json.dumps(USER), json.dumps(PASS))


INJECT_EXPR_TMPL = (
    "(() => {"
    " const i=document.querySelector('input[name=\"cf-turnstile-response\"]');"
    " if(!i) return 'input-tidak-ada';"
    " i.value=%s;"
    " return 'token-disuntik|'+i.value.length;"
    "})()"
)

CLICK_EXPR = (
    "(() => {"
    " const b=document.querySelector('button[type=\"submit\"].btn-login')"
    "      || document.querySelector('button[type=\"submit\"]');"
    " if(b) { b.click(); return 'klik-tombol'; }"
    " const f=document.querySelector('form[action=\"/login\"]');"
    " if(f) { f.submit(); return 'form-submit'; }"
    " return 'tombol-tidak-ada'; })()"
)

STATE_EXPR = (
    "JSON.stringify({url:location.href, title:document.title,"
    " body:(document.body?document.body.innerText:'').slice(0,700)})"
)

TOKEN_CHECK_EXPR = (
    "(() => { const i=document.querySelector('input[name=\"cf-turnstile-response\"]');"
    " return String(i&&i.value?i.value.length:0); })()"
)


def solve_turnstile(ua):
    """-> (token, cost, provider) atau (None, 0, alasan_gagal)."""
    if not ANYKEY:
        return None, 0, "ANYSOLVER_KEY kosong"
    log("anysolver", "kirim TurnstileTokenProxyLess (sitekey %s...)" % SITEKEY[:12])
    task = {"type": "TurnstileTokenProxyLess",
            "websiteURL": LOGIN_URL, "websiteKey": SITEKEY}
    if ua:
        task["userAgent"] = ua
    code, r = call("POST", "/createTask",
                   {"clientKey": ANYKEY, "task": task}, base=ANY)
    if r.get("errorId") or not r.get("taskId"):
        return None, 0, "createTask ditolak: %s" % str(r)[:200]
    tid = r["taskId"]
    log("anysolver", "task %s dibuat — polling..." % tid)
    for i in range(60):
        time.sleep(2)
        code, r = call("POST", "/getTaskResult",
                       {"clientKey": ANYKEY, "taskId": tid}, base=ANY)
        st = str(r.get("status", "")).lower()
        if st == "ready":
            sol = r.get("solution") or {}
            tok = sol.get("token") or ""
            cost = r.get("cost", 0)
            prov = r.get("provider", "?")
            if tok:
                log("anysolver", "TOKEN siap (%d char) via %s — biaya $%s" % (
                    len(tok), prov, cost))
                return tok, cost, prov
            return None, 0, "ready tapi token kosong: %s" % str(sol)[:160]
        if st == "failed" or r.get("errorId"):
            return None, 0, "gagal: %s" % str(r)[:200]
        if i % 10 == 9:
            log("anysolver", "poll ke-%d status=%s" % (i + 1, st))
    return None, 0, "timeout 120s"


def main():
    if not USER or not PASS:
        print("::error::BUX4BTC_USER / BUX4BTC_PASS tidak tersedia")
        sys.exit(1)

    print("=" * 78)
    print("TRAWL demo LOGIN bux4btc v3 (anysolver untuk Turnstile)")
    print("=" * 78)

    code, res = call("POST", "/sessions", {"id": SID, "keepPage": True})
    if code in (201, 409):
        log("session", "dibuat (HTTP %s)" % code)
    else:
        log("session", "GAGAL HTTP %s -> %s" % (code, res))
        sys.exit(1)

    cost_total = 0.0
    try:
        # 1. buka halaman login
        log("scrape /login", "membuka halaman ...")
        code, r = scrape(LOGIN_URL, solveEmbeddedCaptchas=False,
                         screenshot=True)
        if code != 200:
            log("scrape /login", "GAGAL HTTP %s err=%s" % (code, r.get("error")))
            sys.exit(1)
        html = r.get("html") or ""
        ua = r.get("userAgent") or ""
        save_html("trawl-login-1-form.html", html)
        save_shot(r, "trawl-login-1-form.jpg")
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        log("scrape /login", "OK tier=%s totalMs=%s title=%r ua=%r" % (
            r.get("tier"), r.get("totalMs"),
            re.sub(r"\s+", " ", m.group(1)).strip()[:50] if m else "?",
            ua[:60]))

        # 2. isi form lebih dulu (token disuntik belakangan, jendela 300 dtk)
        code, val = ev(fill_expr())
        log("eval isi-form", "HTTP %s -> %s" % (code, val))

        # 3. solve Turnstile via AnySolver
        token, cost, prov = solve_turnstile(ua)
        if not token:
            log("anysolver", "GAGAL: %s" % prov)
            with open(OUT_JSON, "w", encoding="utf-8") as f:
                json.dump({"loggedIn": False, "stage": "solve",
                           "reason": prov, "log": log_rows},
                          f, indent=2, ensure_ascii=False)
            sys.exit(3)
        cost_total = float(cost or 0)

        # 4. suntik token + klik SEGERA
        code, val = ev(INJECT_EXPR_TMPL % json.dumps(token))
        log("eval suntik", "HTTP %s -> %s" % (code, val))
        code, val = ev(TOKEN_CHECK_EXPR)
        log("verifikasi input", "panjang token di form = %s" % val)
        code, val = ev(CLICK_EXPR)
        log("eval klik", "HTTP %s -> %s" % (code, val))
        time.sleep(8)

        # 5. baca keadaan
        code, val = ev(STATE_EXPR)
        try:
            state = json.loads(val) if isinstance(val, str) else {}
        except (ValueError, TypeError):
            state = {"raw": str(val)[:400]}
        log("eval sesudah-submit", "HTTP %s -> %s" % (code, state))
        final_url = state.get("url", "")
        body_txt = state.get("body", "")

        # 6. bukti: /dashboard
        log("scrape /dashboard", "membuka dashboard ...")
        code, r = scrape("https://bux4btc.com/dashboard", screenshot=True)
        dash_ok = False
        dash_url = ""
        if code == 200:
            dash_html = r.get("html") or ""
            save_html("trawl-login-2-dashboard.html", dash_html)
            save_shot(r, "trawl-login-2-dashboard.jpg")
            dash_url = r.get("url") or ""
            low = dash_html.lower()
            dash_ok = ("/login" not in dash_url) and 'name="password"' not in low
            log("scrape /dashboard", "OK tier=%s url=%s bytes=%d" % (
                r.get("tier"), dash_url, len(dash_html)))
        else:
            log("scrape /dashboard", "GAGAL HTTP %s err=%s" % (
                code, r.get("error")))

        code, r = call("GET", "/sessions/%s/cookies" % SID)
        names = [c.get("name") for c in (r.get("cookies") or [])] \
            if code == 200 else ["(gagal)"]
        log("cookies", "nama: %s" % ", ".join(names))

        print("=" * 78)
        logged_in = dash_ok and "/login" not in final_url
        if logged_in:
            print("KESIMPULAN: LOGIN BERHASIL ✅")
            print("  turnstile   : %s (biaya $%.5f)" % (prov, cost_total))
            print("  URL submit  : %s" % final_url)
            print("  dashboard   : %s" % dash_url)
            print("  cookie      : %s" % ", ".join(names))
            print("  teks awal   : %s" % re.sub(r"\s+", " ", body_txt)[:300])
        else:
            print("KESIMPULAN: LOGIN GAGAL ❌")
            print("  URL submit  : %s" % final_url)
            print("  teks awal   : %s" %
                  re.sub(r"\s+", " ", body_txt)[:400])
            print("  lihat trawl-login-*.jpg + baris log di atas")
        print("=" * 78)

        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump({"loggedIn": logged_in, "finalUrl": final_url,
                       "title": state.get("title"), "provider": prov,
                       "cost": cost_total, "cookies": names,
                       "log": log_rows}, f, indent=2, ensure_ascii=False)
        print("Ringkasan tersimpan di %s" % OUT_JSON)
        sys.exit(0 if logged_in else 2)
    finally:
        call("DELETE", "/sessions/%s" % SID)


if __name__ == "__main__":
    main()
