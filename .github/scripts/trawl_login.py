#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trawl_login.py — demo LOGIN BENERAN bux4btc lewat TRAWL (stdlib saja).

Alur (semua di dalam satu browser session `keepPage`):
  1. POST /sessions          -> buat session bernama
  2. scrape /login           -> buka halaman login (challenge + Turnstile)
  3. eval                    -> isi username/password + cek token Turnstile
  4. eval                    -> kalau token kosong: panggil turnstile.execute()
  5. eval                    -> klik tombol Sign In (submit form asli)
  6. eval                    -> baca URL/judul/halaman sesudah submit
  7. scrape /dashboard       -> bukti login (harusnya bukan halaman login lagi)

Kredensial dari env (GitHub secret) — TIDAK pernah dicetak.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = "http://127.0.0.1:8191"
SID = "buxdemo"
OUT_JSON = "trawl-login.json"
USER = os.environ.get("BUX4BTC_USER", "")
PASS = os.environ.get("BUX4BTC_PASS", "")

log_rows = []


def log(step, detail):
    line = "[%s] %s" % (step, detail)
    print(line, flush=True)
    log_rows.append({"step": step, "detail": detail})


def call(method, path, body=None, timeout=300):
    """-> (http_code, dict)"""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        API + path, data=data, method=method,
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
    body = dict({"url": url, "maxTimeout": 240000}, **kw)
    return call("POST", "/sessions/%s/scrape" % SID, body, timeout=300)


def ev(expr, timeout=60):
    code, res = call("POST", "/sessions/%s/eval" % SID,
                     {"expression": expr, "maxTimeout": timeout * 1000},
                     timeout=timeout + 15)
    return code, res.get("value", res)


def save_html(name, html):
    with open(name, "w", encoding="utf-8") as f:
        f.write(html or "")
    return name


def fill_expr():
    return (
        "(() => {"
        " const u=document.querySelector('input[name=\"username\"]');"
        " const p=document.querySelector('input[name=\"password\"]');"
        " const t=document.querySelector('input[name=\"cf-turnstile-response\"]');"
        " if(!u||!p) return JSON.stringify({ok:false,reason:'form tidak ketemu'});"
        " u.value=%s; p.value=%s;"
        " u.dispatchEvent(new Event('input',{bubbles:true}));"
        " p.dispatchEvent(new Event('input',{bubbles:true}));"
        " return JSON.stringify({ok:true,"
        "  tokenLen:(t&&t.value)?t.value.length:0,"
        "  hasTurnstile:(typeof turnstile!=='undefined'),"
        "  action:(document.querySelector('form')||{}).action||null,"
        "  title:document.title});"
        "})()"
    ) % (json.dumps(USER), json.dumps(PASS))


TOKEN_LEN_EXPR = (
    "(() => { const t=document.querySelector('input[name=\"cf-turnstile-response\"]');"
    " return String(t&&t.value?t.value.length:0); })()"
)

EXECUTE_EXPR = (
    "(() => { try { if(typeof turnstile==='undefined') return 'no-turnstile';"
    " turnstile.execute(); return 'execute-ok'; }"
    " catch(e) { return 'execute-gagal: '+e.message; } })()"
)

CLICK_EXPR = (
    "(() => {"
    " const b=document.querySelector('button[type=\"submit\"].btn-login')"
    "      || document.querySelector('button[type=\"submit\"]')"
    "      || document.querySelector('input[type=\"submit\"]');"
    " if(b) { b.click(); return 'klik-tombol'; }"
    " const f=document.querySelector('form[action=\"/login\"]')"
    "      || document.querySelector('form');"
    " if(f) { f.submit(); return 'form-submit'; }"
    " return 'tombol-tidak-ada';"
    "})()"
)

STATE_EXPR = (
    "JSON.stringify({url:location.href, title:document.title,"
    " body:(document.body?document.body.innerText:'').slice(0,700)})"
)


def main():
    if not USER or not PASS:
        print("::error::BUX4BTC_USER / BUX4BTC_PASS tidak tersedia di secret")
        sys.exit(1)

    print("=" * 78)
    print("TRAWL demo LOGIN bux4btc — session '%s'" % SID)
    print("=" * 78)

    # 1. buat session (keepPage agar eval bisa dipakai bolak-balik)
    code, res = call("POST", "/sessions", {"id": SID, "keepPage": True})
    if code in (201, 409):
        log("session", "dibuat (HTTP %s)" % code)
    else:
        log("session", "GAGAL HTTP %s -> %s" % (code, res))
        sys.exit(1)

    try:
        # 2. buka halaman login
        log("scrape /login", "membuka halaman login ...")
        code, r = scrape("https://bux4btc.com/login")
        if code != 200:
            log("scrape /login", "GAGAL HTTP %s err=%s timings=%s" % (
                code, r.get("error"),
                [(t.get("tier"), t.get("status"), t.get("reason"))
                 for t in (r.get("timings") or [])]))
            sys.exit(1)
        html = r.get("html") or ""
        save_html("trawl-login-1-form.html", html)
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        log("scrape /login", "OK tier=%s totalMs=%s captchaSolved=%s title=%r" % (
            r.get("tier"), r.get("totalMs"), r.get("captchasSolved"),
            re.sub(r"\s+", " ", m.group(1)).strip()[:60] if m else "?"))

        # 3. isi form
        code, val = ev(fill_expr())
        try:
            fill = json.loads(val) if isinstance(val, str) else val
        except (ValueError, TypeError):
            fill = {"ok": False, "reason": "eval balikan aneh: %r" % (val,)}
        log("eval isi-form", "HTTP %s -> %s" % (code, fill))
        if not fill.get("ok"):
            sys.exit(1)

        # 4. token Turnstile (kalau kosong, paksa widget execute lalu poll)
        token_len = int(fill.get("tokenLen") or 0)
        if token_len <= 0 and fill.get("hasTurnstile"):
            log("turnstile", "token kosong -> panggil turnstile.execute()")
            code, val = ev(EXECUTE_EXPR)
            log("turnstile", "execute -> %s" % val)
            for i in range(14):
                time.sleep(3)
                code, val = ev(TOKEN_LEN_EXPR)
                try:
                    token_len = int(val)
                except (ValueError, TypeError):
                    token_len = 0
                if token_len > 0:
                    log("turnstile", "token terisi (%d char) setelah ~%ds" % (
                        token_len, 3 * (i + 1)))
                    break
            else:
                log("turnstile", "token TETAP kosong setelah ~42s")
        else:
            log("turnstile", "token siap (%d char)" % token_len)

        # 5. klik Sign In
        code, val = ev(CLICK_EXPR)
        log("eval klik", "HTTP %s -> %s" % (code, val))
        time.sleep(8)

        # 6. baca keadaan sesudah submit
        code, val = ev(STATE_EXPR)
        try:
            state = json.loads(val) if isinstance(val, str) else {}
        except (ValueError, TypeError):
            state = {"raw": str(val)[:400]}
        log("eval sesudah-submit", "HTTP %s -> %s" % (code, state))
        final_url = state.get("url", "")
        body_txt = state.get("body", "")

        # kalau masih di /login, coba ulangi sekali dengan token baru
        if "/login" in final_url:
            log("retry", "masih di /login -> isi ulang + execute + klik lagi")
            ev(fill_expr())
            ev(EXECUTE_EXPR)
            for _ in range(10):
                time.sleep(3)
                code, val = ev(TOKEN_LEN_EXPR)
                try:
                    if int(val) > 0:
                        break
                except (ValueError, TypeError):
                    pass
            ev(CLICK_EXPR)
            time.sleep(8)
            code, val = ev(STATE_EXPR)
            try:
                state = json.loads(val) if isinstance(val, str) else {}
            except (ValueError, TypeError):
                state = {"raw": str(val)[:400]}
            log("retry sesudah", "HTTP %s -> %s" % (code, state))
            final_url = state.get("url", final_url)
            body_txt = state.get("body", body_txt)

        # 7. bukti: buka /dashboard di session yang sama
        log("scrape /dashboard", "membuka dashboard ...")
        code, r = scrape("https://bux4btc.com/dashboard")
        dash_html = ""
        dash_ok = False
        if code == 200:
            dash_html = r.get("html") or ""
            save_html("trawl-login-2-dashboard.html", dash_html)
            low = dash_html.lower()
            dash_ok = ("/login" not in (r.get("url") or "")) and not (
                'name="password"' in low)
            log("scrape /dashboard", "OK tier=%s url=%s bytes=%d" % (
                r.get("tier"), r.get("url"), len(dash_html)))
        else:
            log("scrape /dashboard", "GAGAL HTTP %s err=%s" % (
                code, r.get("error")))

        # 8. cookie session (nama saja, tanpa nilai)
        code, r = call("GET", "/sessions/%s/cookies" % SID)
        names = [c.get("name") for c in (r.get("cookies") or [])] \
            if code == 200 else ["(gagal HTTP %s)" % code]
        log("cookies", "nama: %s" % ", ".join(names))

        # --- kesimpulan ---
        print("=" * 78)
        logged_in = dash_ok and "/login" not in final_url
        if logged_in:
            print("KESIMPULAN: LOGIN BERHASIL ✅")
            print("  URL sesudah submit : %s" % final_url)
            print("  judul               : %s" % state.get("title"))
            print("  dashboard           : terbuka, bukan halaman login")
            print("  cookie session      : %s" % ", ".join(names))
            print("  teks awal halaman   : %s" %
                  re.sub(r"\s+", " ", body_txt)[:300])
        else:
            print("KESIMPULAN: LOGIN GAGAL ❌")
            print("  URL sesudah submit : %s" % final_url)
            print("  judul               : %s" % state.get("title"))
            print("  teks awal halaman   : %s" %
                  re.sub(r"\s+", " ", body_txt)[:400])
            print("  (lihat trawl-login-1-form.html & log eval di atas)")
        print("=" * 78)

        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump({"loggedIn": logged_in, "finalUrl": final_url,
                       "title": state.get("title"),
                       "cookies": names, "log": log_rows},
                      f, indent=2, ensure_ascii=False)
        print("Ringkasan tersimpan di %s" % OUT_JSON)
        sys.exit(0 if logged_in else 2)
    finally:
        call("DELETE", "/sessions/%s" % SID)


if __name__ == "__main__":
    main()
