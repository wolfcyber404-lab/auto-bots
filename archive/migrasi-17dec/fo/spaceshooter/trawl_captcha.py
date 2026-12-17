#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trawl_captcha.py — solver captcha bersama lewat TRAWL lokal (port 8191).

Semua bot di PC memakai helper ini supaya token dibuat oleh TRAWL (gratis,
tanpa jasa berbayar, tanpa klik manual). Dua jalur:

  Turnstile
    A. embedded — scrape url (solveEmbeddedCaptchas) lalu baca
       input [name=cf-turnstile-response] / window.turnstile.getResponse()
       (terbukti: bux4btc.com/login -> 645 char).
    B. inject   — suntik api.js + turnstile.render(sitekey) bila widget tak ada
       di halaman (terbukti: limefaucet.com -> 645/666 char).

  hCaptcha (terbukti di cryptofisher.online -> token 2059 char)
    1. scrape halaman (tanpa solve) -> widget ada tapi modal tertutup.
    2. eval `prep` -> buka modal sehingga widget terlihat & stabil.
    3. scrape LAGI dengan hash berbeda (#trawl) -> Playwright melakukan
       navigasi same-document (TIDAK reload), jadi modal tetap terbuka lalu
       solver TRAWL mengeklik checkbox dan menyelesaikan challenge gambar
       lewat VISION (Gemini).
    4. baca input [name=h-captcha-response].

Token terikat sitekey + hostname pageurl (+ IP mesin), BUKAN sesi browser,
sehingga hasil TRAWL sah dipakai di form bot mana pun selama hostname & IP
sama (semuanya di PC ini).

Stdlib saja.
"""
import json
import os
import time
import urllib.error
import urllib.request

# Bisa dioverride per mesin (mis. dari pc-kasir: TRAWL ada di APOTIK).
API = os.environ.get("TRAWL_API", "http://127.0.0.1:8191")

# Diagnosa terakhir (dibaca bot untuk laporan Telegram).
LAST_ERROR = ""
VERBOSE = False


def _log(msg):
    global LAST_ERROR
    LAST_ERROR = str(msg)
    if VERBOSE:
        try:
            print("[trawl_captcha] %s" % msg, flush=True)
        except Exception:
            pass


# --- JS bawaan ----------------------------------------------------------
_GET_TS = (
    "(() => { let t='';"
    " document.querySelectorAll('[name=\"cf-turnstile-response\"]').forEach(e=>{"
    "   if(e.value) t=e.value; });"
    " if(!t){ try{ const v=window.turnstile&&window.turnstile.getResponse();"
    "   if(v) t=String(v); }catch(e){} }"
    " return t; })()"
)

_GET_HC = (
    "(()=>{let t='';"
    "document.querySelectorAll('textarea[name=h-captcha-response],"
    "input[name=h-captcha-response]')"
    ".forEach(e=>{if(e.value&&e.value.length>t.length)t=e.value;});"
    "return t;})()"
)


# --- transport ----------------------------------------------------------
def _call(method, path, body=None, timeout=300):
    """Panggil TRAWL. Kembalikan (http_code, parsed_json)."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        API + path, data=data, method=method,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read() or b"{}"
            code = r.status
    except urllib.error.HTTPError as e:
        raw = e.read() or b"{}"
        code = e.code
    except Exception as e:
        return 0, {"error": "%s: %s" % (type(e).__name__, e)}
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = {"error": raw[:300].decode("utf-8", "replace")}
    return code, parsed


def _ev(sid, expr, timeout=45):
    """Eval JS di sesi. Kembalikan value-nya saja (atau dict error)."""
    c, r = _call("POST", "/sessions/%s/eval" % sid,
                 {"expression": expr, "maxTimeout": timeout * 1000},
                 timeout=timeout + 15)
    if c != 200:
        return r.get("error", r) if isinstance(r, dict) else r
    return r.get("value", r)


def _new_session(sid):
    _call("DELETE", "/sessions/%s" % sid)
    c, r = _call("POST", "/sessions", {"id": sid, "keepPage": True})
    return c == 201


def _drop(sid):
    _call("DELETE", "/sessions/%s" % sid)


def _scrape(sid, url, solve=True, max_timeout_ms=90000, cookies=None):
    body = {"url": url, "maxTimeout": max_timeout_ms,
            "solveEmbeddedCaptchas": bool(solve)}
    if cookies:
        # Cookie sesi bot dikirim ke TRAWL supaya halaman tampil login
        # (widget hCaptcha Gingerfaucet hanya render untuk sesi login).
        body["cookies"] = cookies
    return _call("POST", "/sessions/%s/scrape" % sid, body,
                 timeout=max_timeout_ms // 1000 + 60)


def _hash_url(url, tag):
    """Ganti/ tambah fragment supaya navigasi same-document (tanpa reload)."""
    base = url.split("#", 1)[0]
    return "%s#%s" % (base, tag)


# --- Turnstile ----------------------------------------------------------
def solve_turnstile(url, sitekey=None, action=None, timeout=90, tag="ts",
                    cdata=None, cookies=None):
    """Kembalikan token Turnstile untuk `url`, atau None."""
    global LAST_ERROR
    LAST_ERROR = ""
    sid = "cap-%s-%d" % (tag, int(time.time() * 1000) % 1000000)
    if not _new_session(sid):
        _log("session gagal dibuat")
        return None
    t0 = time.time()
    try:
        # --- teknik A: widget embedded yang sudah ada di halaman ---
        c, r = _scrape(sid, url, solve=True, cookies=cookies)
        if c != 200:
            _log("scrape http=%s err=%s" % (c, json.dumps(r.get("error"))[:160]))
            return None
        _log("scrape ok tier=%s solved=%s" % (
            r.get("tier"), json.dumps(r.get("captchasSolved"))))
        tok = _ev(sid, _GET_TS, timeout=20)
        if isinstance(tok, str) and len(tok) > 30:
            return tok
        _log("GET_TS awal -> %s" % json.dumps(tok)[:200])

        # --- teknik B: inject + render (butuh sitekey) ---
        if not sitekey:
            while time.time() - t0 < min(timeout, 45):
                time.sleep(3)
                tok = _ev(sid, _GET_TS, timeout=20)
                if isinstance(tok, str) and len(tok) > 30:
                    return tok
            _log("poll habis tanpa token (sitekey kosong)")
            return None

        load = (
            "(() => new Promise((res) => {"
            " if (window.turnstile) return res('sudah');"
            " const s=document.createElement('script');"
            " s.src='https://challenges.cloudflare.com/turnstile/v0/api.js"
            "?render=explicit';"
            " s.onload=()=>res('loaded');"
            " s.onerror=()=>res('gagal');"
            " document.head.appendChild(s);"
            " setTimeout(()=>res('timeout'), 14000);"
            "}))()"
        )
        v = _ev(sid, load, timeout=25)
        if v not in ("loaded", "sudah"):
            _log("api.js gagal muat: %s" % v)
            return None

        render = (
            "(() => { try {"
            " const el=document.createElement('div');"
            " el.id='__cap';"
            " el.style.cssText='position:fixed;left:-9999px;top:0;"
            "width:300px;height:65px;background:#fff';"
            " document.body.appendChild(el);"
            " window.__cap={tok:'',err:''};"
            " window.turnstile.render(el, {sitekey:%s, theme:'auto'%s,"
            "  callback:(t)=>{window.__cap.tok=t;},"
            "  'error-callback':(e)=>{window.__cap.err=String(e);}});"
            " return JSON.stringify({ok:true});"
            " } catch(e){ return JSON.stringify({ok:false,"
            "  why:String(e).slice(0,160)}); } })()"
        ) % (json.dumps(sitekey),
             ((", action:" + json.dumps(action)) if action else "")
             + ((", cData:" + json.dumps(cdata)) if cdata else ""))
        v = _ev(sid, render, timeout=30)
        try:
            if not json.loads(v).get("ok"):
                _log("render gagal: %s" % json.dumps(v)[:160])
                return None
        except Exception:
            _log("render aneh: %s" % json.dumps(v)[:160])
            return None

        while time.time() - t0 < timeout:
            time.sleep(3)
            v = _ev(sid, "JSON.stringify(window.__cap||{})", timeout=20)
            try:
                d = json.loads(v) if isinstance(v, str) else {}
            except Exception:
                d = {}
            if len(d.get("tok") or "") > 30:
                return d["tok"]
            if d.get("err"):
                _log("widget error-callback: %s" % str(d.get("err"))[:120])
                return None
        _log("timeout tunggu token inject (%ss)" % timeout)
        return None
    finally:
        _drop(sid)


# --- hCaptcha -----------------------------------------------------------
def solve_hcaptcha(url, prep=None, timeout=150, tag="hc", attempts=3,
                   cookies=None):
    """Kembalikan token hCaptcha untuk `url`, atau None.

    `prep` = ekspresi JS yang dijalankan setelah halaman termuat, dipakai
    untuk membuka modal/popup supaya widget terlihat (contoh milik
    cryptofisher: `openAuth('login')`).

    `cookies` = list InputCookie ([{"name","value","domain",...}]) agar
    halaman termuat dalam sesi login bot (widget Gingerfaucet hanya muncul
    untuk sesi login).

    Percobaan diulang karena hCaptcha kadang tak membuka challenge.
    """
    global LAST_ERROR
    LAST_ERROR = ""
    for n in range(max(1, attempts)):
        sid = "hc-%s-%d-%d" % (tag, int(time.time() * 1000) % 1000000, n)
        if not _new_session(sid):
            _log("session gagal dibuat (pool sibuk) - tunggu 20s lalu ulang")
            time.sleep(20)
            sid = "hc-%s-%d-%db" % (tag, int(time.time() * 1000) % 1000000, n)
            if not _new_session(sid):
                _log("session gagal lagi")
                continue
        t0 = time.time()
        try:
            # 1) muat halaman tanpa solve (modal masih tertutup)
            c, r = _scrape(sid, url, solve=False, max_timeout_ms=120000,
                           cookies=cookies)
            if c != 200:
                _log("scrape awal http=%s err=%s" % (
                    c, json.dumps(r.get("error"))[:160]))
                continue

            # 2) buka modal sehingga widget tampak & stabil
            if prep:
                v = _ev(sid, prep, timeout=30)
                _log("prep -> %s" % str(v)[:160])

            # 3) scrape lagi dengan fragment berbeda = navigasi same-document,
            #    modal tetap terbuka lalu solver TRAWL bekerja
            c, r = _scrape(sid, _hash_url(url, "trawl%d" % n), solve=True,
                           max_timeout_ms=timeout * 1000, cookies=cookies)
            _log("scrape solve http=%s wall=%.1fs tier=%s solved=%s err=%s" % (
                c, time.time() - t0, r.get("tier"),
                json.dumps(r.get("captchasSolved")),
                json.dumps(r.get("error"))[:160]))
            if c != 200:
                continue
            if "hcaptcha" in (r.get("captchasSolved") or []):
                tok = _ev(sid, _GET_HC, timeout=25)
                # Token hCaptcha asli selalu panjang (>=1000 char);
                # nilai pendek = sampah -> jangan dipakai.
                if isinstance(tok, str) and len(tok) > 200:
                    return tok

            # 4) solver selesai tapi token belum terbaca -> tunggu sebentar
            deadline = time.time() + 25
            while time.time() < deadline:
                time.sleep(4)
                tok = _ev(sid, _GET_HC, timeout=25)
                if isinstance(tok, str) and len(tok) > 200:
                    return tok
            _log("percobaan %d: token kosong" % (n + 1))
        finally:
            _drop(sid)
    if not LAST_ERROR:
        _log("hCaptcha gagal setelah %d percobaan" % attempts)
    return None


if __name__ == "__main__":
    # Uji cepat:
    #   python trawl_captcha.py <url> [sitekey]              -> Turnstile
    #   python trawl_captcha.py --hc <url> [prep_js]         -> hCaptcha
    import sys
    VERBOSE = True
    if len(sys.argv) > 1 and sys.argv[1] == "--hc":
        u = sys.argv[2] if len(sys.argv) > 2 else "https://cryptofisher.online/"
        prep = sys.argv[3] if len(sys.argv) > 3 else "openAuth('login')"
        cookies = None
        if len(sys.argv) > 4 and "=" in sys.argv[4]:
            from urllib.parse import urlparse
            _n, _v = sys.argv[4].split("=", 1)
            cookies = [{"name": _n, "value": _v,
                        "domain": urlparse(u).hostname, "path": "/"}]
        t0 = time.time()
        tok = solve_hcaptcha(u, prep=prep, attempts=2, cookies=cookies)
        print("hcaptcha len=%s wall=%.1fs err=%s" % (
            len(tok) if tok else 0, time.time() - t0, LAST_ERROR), flush=True)
        if tok:
            print("token head=%s" % tok[:60], flush=True)
    else:
        u = sys.argv[1] if len(sys.argv) > 1 else "https://bux4btc.com/login"
        sk = sys.argv[2] if len(sys.argv) > 2 else None
        t0 = time.time()
        tok = solve_turnstile(u, sitekey=sk, timeout=75)
        print("hasil len=%s wall=%.1fs err=%s" % (
            len(tok) if tok else 0, time.time() - t0, LAST_ERROR), flush=True)
        if tok:
            print("token head=%s" % tok[:50], flush=True)
