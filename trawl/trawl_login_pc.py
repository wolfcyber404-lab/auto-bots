#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trawl_login_pc.py -- demo LOGIN bux4btc via TRAWL yang berjalan di PC APOTIK.

Bedanya dengan trawl_login.py (GitHub):
  - memakai solver Turnstile TERTANAM milik TRAWL (solveEmbeddedCaptchas=True)
    karena PC memakai IP rumah/residential, bukan IP datacenter GitHub yang
    membuat widget merah "Verification failed".
  - TANPA AnySolver -> biaya $0.
Kredensial dari env (BUX4BTC_USER / BUX4BTC_PASS) - tidak pernah dicetak.
Stdlib saja.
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
SID = "pclogin"
LOGIN_URL = "https://bux4btc.com/login"
DASH_URL = "https://bux4btc.com/dashboard"
OUT_JSON = "trawl-login-pc.json"

USER = os.environ.get("BUX4BTC_USER", "")
PASS = os.environ.get("BUX4BTC_PASS", "")
log_rows = []

# konsol Windows memakai cp1252 -> paksa UTF-8 supaya emoji tidak crash
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass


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


def save_file(name, data, binary=False):
    # encoding eksplisit: default Windows cp1252 gagal menulis emoji/UTF-8
    if binary:
        with open(name, "wb") as f:
            f.write(data or b"")
    else:
        with open(name, "w", encoding="utf-8") as f:
            f.write(data or "")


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


TOKEN_CHECK_EXPR = (
    "(() => { const i=document.querySelector('input[name=\"cf-turnstile-response\"]');"
    " const w=document.querySelector('.cf-turnstile');"
    " return JSON.stringify({len: String(i&&i.value?i.value.length:0),"
    "  widget: !!w, body: (document.body?document.body.innerText:'').slice(0,200)});"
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


def main():
    if not USER or not PASS:
        print("ERROR: BUX4BTC_USER / BUX4BTC_PASS kosong di env")
        sys.exit(1)

    print("=" * 78)
    print("TRAWL LOGIN bux4btc dari PC APOTIK (solver tertanam, biaya $0)")
    print("=" * 78)

    code, res = call("POST", "/sessions", {"id": SID, "keepPage": True})
    if code in (201, 409):
        log("session", "dibuat (HTTP %s)" % code)
    else:
        log("session", "GAGAL HTTP %s -> %s" % (code, res))
        sys.exit(1)

    try:
        # 1. buka login + biarkan TRAWL menyelesaikan Turnstile di halaman
        log("scrape /login", "membuka dengan solveEmbeddedCaptchas=True ...")
        code, r = scrape(LOGIN_URL, solveEmbeddedCaptchas=True, screenshot=True)
        if code != 200:
            log("scrape /login", "GAGAL HTTP %s err=%s" % (code, r.get("error")))
            sys.exit(1)
        html = r.get("html") or ""
        ua = r.get("userAgent") or ""
        save_file("trawl-login-pc-1-form.html", html)
        shot = r.get("screenshot")
        if shot:
            save_file("trawl-login-pc-1-form.jpg",
                      base64.b64decode(shot), binary=True)
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        log("scrape /login", "OK tier=%s totalMs=%s title=%r ua=%r" % (
            r.get("tier"), r.get("totalMs"),
            re.sub(r"\s+", " ", m.group(1)).strip()[:50] if m else "?",
            ua[:60]))

        # 2. isi form
        code, val = ev(fill_expr())
        log("eval isi-form", "HTTP %s -> %s" % (code, val))

        # 3. tunggu token Turnstile terisi solver tertanam (maks 120 dtk)
        token_len = 0
        last = ""
        for i in range(60):
            time.sleep(2)
            code, val = ev(TOKEN_CHECK_EXPR)
            try:
                st = json.loads(val) if isinstance(val, str) else {}
            except (ValueError, TypeError):
                st = {}
            token_len = int(st.get("len") or 0)
            body = st.get("body") or ""
            if body and body != last:
                log("eval token", "halaman: %s" % re.sub(r"\s+", " ", body)[:160])
                last = body
            if token_len > 0:
                log("eval token", "TOKEN TERISI (%d char) setelah ~%ds"
                    % (token_len, (i + 1) * 2))
                break
            if i % 10 == 9:
                log("eval token", "poll ke-%d len=%s" % (i + 1, token_len))
        if token_len == 0:
            log("eval token", "TOKEN TIDAK PERNAH TERBIT (120 dtk) - widget "
                              "mungkin merah; lihat jpg")
            save_file(OUT_JSON, json.dumps(
                {"loggedIn": False, "stage": "token", "log": log_rows},
                indent=2, ensure_ascii=False))
            sys.exit(3)

        # 4. klik submit
        code, val = ev(CLICK_EXPR)
        log("eval klik", "HTTP %s -> %s" % (code, val))
        time.sleep(8)

        code, val = ev(STATE_EXPR)
        try:
            state = json.loads(val) if isinstance(val, str) else {}
        except (ValueError, TypeError):
            state = {"raw": str(val)[:400]}
        log("eval sesudah-submit", "HTTP %s -> %s" % (code, state))
        final_url = state.get("url", "")
        body_txt = state.get("body", "")

        # 5. bukti dashboard
        log("scrape /dashboard", "membuka dashboard ...")
        code, r = scrape(DASH_URL, screenshot=True)
        dash_ok = False
        dash_url = ""
        if code == 200:
            dash_html = r.get("html") or ""
            save_file("trawl-login-pc-2-dashboard.html", dash_html)
            shot = r.get("screenshot")
            if shot:
                save_file("trawl-login-pc-2-dashboard.jpg",
                          base64.b64decode(shot), binary=True)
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
            print("KESIMPULAN: LOGIN BERHASIL DARI PC")
            print("  URL submit : %s" % final_url)
            print("  dashboard  : %s" % dash_url)
            print("  cookie     : %s" % ", ".join(names))
            print("  teks awal  : %s" % re.sub(r"\s+", " ", body_txt)[:300])
        else:
            print("KESIMPULAN: LOGIN GAGAL")
            print("  URL submit : %s" % final_url)
            print("  teks awal  : %s" % re.sub(r"\s+", " ", body_txt)[:400])
        print("=" * 78)

        save_file(OUT_JSON, json.dumps(
            {"loggedIn": logged_in, "finalUrl": final_url,
             "title": state.get("title"), "cookies": names, "log": log_rows},
            indent=2, ensure_ascii=False))
        sys.exit(0 if logged_in else 2)
    finally:
        call("DELETE", "/sessions/%s" % SID)


if __name__ == "__main__":
    main()
