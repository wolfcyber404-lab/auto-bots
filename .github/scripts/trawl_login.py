#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trawl_login.py — demo LOGIN BENERAN bux4btc lewat TRAWL (stdlib saja).

v2: masalah v1 — solver internal mengklik widget 40x tapi token tidak
pernah terbit (kemungkinan klik berulang mereset verifikasi). Sekarang:
  1. scrape /login dengan solveEmbeddedCaptchas=false (biarkan widget
     render tenang) + screenshot untuk diagnostik
  2. eval -> cek state widget (iframe, token, getResponse, teks error)
  3. eval -> turnstile.execute() tunggu hasil (polling)
  4. kalau kosong -> render ulang widget segar + polling lagi
  5. token ada -> isi form -> klik Sign In -> verifikasi /dashboard

Kredensial dari env (GitHub secret) — TIDAK pernah dicetak.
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
        return True
    log("screenshot", "tidak ada di response")
    return False


FILL_EXPR = (
    "(() => {"
    " const u=document.querySelector('input[name=\"username\"]');"
    " const p=document.querySelector('input[name=\"password\"]');"
    " if(!u||!p) return JSON.stringify({ok:false,reason:'form tidak ketemu'});"
    " u.value=%s; p.value=%s;"
    " u.dispatchEvent(new Event('input',{bubbles:true}));"
    " p.dispatchEvent(new Event('input',{bubbles:true}));"
    " return JSON.stringify({ok:true,"
    "  tokenLen:(document.querySelector('input[name=\"cf-turnstile-response\"]')"
    "           ||{value:''}).value.length,"
    "  title:document.title});"
    "})()"
) % (json.dumps(USER), json.dumps(PASS))

# state widget: panjang token di input, getResponse() via API, iframe, teks
INSPECT_EXPR = (
    "JSON.stringify((() => {"
    " const c=document.querySelector('.cf-turnstile');"
    " const i=document.querySelector('input[name=\"cf-turnstile-response\"]');"
    " let api='n/a';"
    " if(typeof turnstile!=='undefined' && turnstile.getResponse){"
    "   try{ api=String((turnstile.getResponse()||'').length); }"
    "   catch(e){ api='err:'+e.message; } }"
    " return {"
    "   inputLen: i&&i.value ? i.value.length : 0,"
    "   apiLen: api,"
    "   iframes: document.querySelectorAll('iframe').length,"
    "   widgetText: c ? (c.innerText||'').slice(0,120) : '(no .cf-turnstile)',"
    "   widgetHTML: c ? c.innerHTML.slice(0,400) : '',"
    "   title: document.title"
    " }; })())"
)

EXECUTE_EXPR = (
    "(() => { try { if(typeof turnstile==='undefined') return 'no-api';"
    " turnstile.execute(); return 'execute-ok'; }"
    " catch(e) { return 'execute-gagal: '+e.message; } })()"
)

# token via API juga (callback kadang tidak mengisi input)
TOKEN_POLL_EXPR = (
    "(() => {"
    " const i=document.querySelector('input[name=\"cf-turnstile-response\"]');"
    " const a=(typeof turnstile!=='undefined'&&turnstile.getResponse)"
    "   ? (function(){try{return (turnstile.getResponse()||'').length}"
    "      catch(e){return -1}})() : -2;"
    " return String((i&&i.value)?i.value.length:0)+'|'+String(a);"
    "})()"
)

RENDER_EXPR = (
    "(() => { const c=document.querySelector('.cf-turnstile');"
    " if(!c) return 'container-tidak-ada';"
    " if(typeof turnstile==='undefined') return 'api-tidak-ada';"
    " const sk=c.getAttribute('data-sitekey');"
    " c.innerHTML='';"
    " try { const w=turnstile.render(c,{sitekey:sk,theme:'auto'});"
    "       return 'render-ok|'+w; }"
    " catch(e){ return 'render-gagal: '+e.message; } })()"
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


def poll_token(label, tries=15, gap=4):
    """-> panjang token (int) terbesar yang terlihat; -1 kalau API error."""
    best_in, best_api = 0, -99
    for i in range(tries):
        code, val = ev(TOKEN_POLL_EXPR)
        try:
            a, b = str(val).split("|")
            tin, api = int(a), int(b)
        except (ValueError, AttributeError):
            tin, api = 0, -99
        best_in = max(best_in, tin)
        best_api = max(best_api, api)
        if tin > 0 or api > 0:
            log(label, "TOKEN TERBIT (input=%d api=%d) setelah ~%ds" % (
                tin, api, gap * (i + 1)))
            return max(tin, api)
        if i == 0 or (i + 1) % 4 == 0:
            log(label, "poll ke-%d: input=%d api=%s" % (i + 1, tin, api))
        time.sleep(gap)
    log(label, "token TETAP kosong setelah ~%ds (input=%d api=%s)" % (
        gap * tries, best_in, best_api if best_api > -99 else "n/a"))
    return 0


def main():
    if not USER or not PASS:
        print("::error::BUX4BTC_USER / BUX4BTC_PASS tidak tersedia di secret")
        sys.exit(1)

    print("=" * 78)
    print("TRAWL demo LOGIN bux4btc v2 — session '%s'" % SID)
    print("=" * 78)

    code, res = call("POST", "/sessions", {"id": SID, "keepPage": True})
    if code in (201, 409):
        log("session", "dibuat (HTTP %s)" % code)
    else:
        log("session", "GAGAL HTTP %s -> %s" % (code, res))
        sys.exit(1)

    try:
        # 1. buka halaman login TANPA gangguan solver internal + screenshot
        log("scrape /login", "membuka (solveEmbeddedCaptchas=false) ...")
        code, r = scrape("https://bux4btc.com/login",
                         solveEmbeddedCaptchas=False, screenshot=True)
        if code != 200:
            log("scrape /login", "GAGAL HTTP %s err=%s timings=%s" % (
                code, r.get("error"),
                [(t.get("tier"), t.get("status"), t.get("reason"))
                 for t in (r.get("timings") or [])]))
            sys.exit(1)
        html = r.get("html") or ""
        save_html("trawl-login-1-form.html", html)
        save_shot(r, "trawl-login-1-form.jpg")
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        log("scrape /login", "OK tier=%s totalMs=%s title=%r" % (
            r.get("tier"), r.get("totalMs"),
            re.sub(r"\s+", " ", m.group(1)).strip()[:60] if m else "?"))

        # 2. inspect state widget
        code, val = ev(INSPECT_EXPR)
        log("inspect widget", "HTTP %s -> %s" % (code, val))

        # 3. execute tunggu token
        log("turnstile", "panggil turnstile.execute()")
        code, val = ev(EXECUTE_EXPR)
        log("turnstile", "execute -> %s" % val)
        token_len = poll_token("execute+poll")

        # 4. render ulang widget segar kalau masih kosong
        if token_len <= 0:
            log("re-render", "widget tidak menghasil -> render ulang segar")
            code, val = ev(RENDER_EXPR)
            log("re-render", "-> %s" % val)
            code, val = ev(EXECUTE_EXPR)
            log("re-render", "execute -> %s" % val)
            token_len = poll_token("render+poll")

        # 5. isi form + klik (token sudah siap atau memaksa coba)
        code, val = ev(FILL_EXPR)
        log("eval isi-form", "HTTP %s -> %s" % (code, val))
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

        # 6. bukti: /dashboard di session yang sama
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
            if code == 200 else ["(gagal HTTP %s)" % code]
        log("cookies", "nama: %s" % ", ".join(names))

        print("=" * 78)
        logged_in = dash_ok and "/login" not in final_url
        if logged_in:
            print("KESIMPULAN: LOGIN BERHASIL ✅")
            print("  token turnstile : %d char" % token_len)
            print("  URL sesudah submit : %s" % final_url)
            print("  dashboard       : %s" % dash_url)
            print("  cookie session  : %s" % ", ".join(names))
            print("  teks awal       : %s" %
                  re.sub(r"\s+", " ", body_txt)[:300])
        else:
            print("KESIMPULAN: LOGIN GAGAL ❌ (token=%d char)" % token_len)
            print("  URL sesudah submit : %s" % final_url)
            print("  teks awal halaman   : %s" %
                  re.sub(r"\s+", " ", body_txt)[:400])
            print("  lihat: trawl-login-1-form.jpg (tampilan widget),")
            print("         baris 'inspect widget' di log atas")
        print("=" * 78)

        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump({"loggedIn": logged_in, "finalUrl": final_url,
                       "title": state.get("title"), "tokenLen": token_len,
                       "cookies": names, "log": log_rows},
                      f, indent=2, ensure_ascii=False)
        print("Ringkasan tersimpan di %s" % OUT_JSON)
        sys.exit(0 if logged_in else 2)
    finally:
        call("DELETE", "/sessions/%s" % SID)


if __name__ == "__main__":
    main()
