#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_waryono_test.py - uji solve AdsLab FaucetJems via API waryono.my.id.

Alur:
  1. submit claim (tanpa captcha_token) -> server arahkan ke
     adslab.me/captcha?token=<uuid segar>
  2. kirim uuid itu ke waryono (methods=adslab, domain=faucetjems.top)
  3. poll res.php -> solusi
  4. coba pakai solusi: isi captcha_token + submit ulang claim

Harga: adslab 0.3 token/solve (dibayar submit, walau gagal).
Guard: bila harga > 1 token -> STOP (aturan user).
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DIR = os.path.dirname(os.path.abspath(__file__))
BASE = "https://faucetjems.top"
WARYONO = "https://api.waryono.my.id"
KEY = "f8b954425fa7f7571852175e40e1292a"
PRICE = 0.3
MAX_PAID = 1.0
DOMAIN = "faucetjems.top"


def log(m):
    line = time.strftime("%H:%M:%S") + " " + str(m)
    print(line, flush=True)
    try:
        with open(os.path.join(DIR, "fj_waryono.log"), "a",
                  encoding="utf-8", errors="replace") as f:
            f.write(line + "\n")
    except Exception:
        pass


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36")


def wpost(path, body):
    req = urllib.request.Request(WARYONO + path,
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": UA,
                                          "Accept": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        log("in.php HTTP %s: %s" % (e.code, raw[:200]))
        try:
            return json.loads(raw)
        except Exception:
            return {"status": 0, "request": "HTTP%s" % e.code}


def wget(path):
    req = urllib.request.Request(WARYONO + path,
                                 headers={"User-Agent": UA,
                                          "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        log("res HTTP %s: %s" % (e.code, raw[:200]))
        try:
            return json.loads(raw)
        except Exception:
            return {"status": 0, "request": "HTTP%s" % e.code}


def solve(uuid_token):
    if PRICE > MAX_PAID:
        log("STOP harga adslab %.1f > %.1f - API tidak dipakai"
            % (PRICE, MAX_PAID))
        return None
    r = wpost("/in.php?json=1", {"apikey": KEY, "methods": "adslab",
                                 "domain": DOMAIN, "sitekey": uuid_token,
                                 "json": 1})
    log("in.php -> %s" % json.dumps(r)[:200])
    rid = str(r.get("request") or "")
    if r.get("status") != 1 or not rid.isdigit():
        return None
    t0 = time.time()
    while time.time() - t0 < 180:
        time.sleep(5)
        try:
            d = wget("/res.php?apikey=%s&id=%s&action=get&json=1"
                     % (KEY, rid))
        except Exception as e:
            log("res err %s" % repr(e)[:120])
            continue
        req = str(d.get("request") or "")
        if d.get("status") == 1 and len(req) > 20:
            log("SOLVED (-%.1f token): %s..." % (PRICE, req[:80]))
            return req
        if "ERROR" in req:
            log("gagal: %s" % req)
            return None
        log("poll: %s" % req)
    log("timeout poll")
    return None


def main():
    from playwright.sync_api import sync_playwright
    cookie = os.path.join(DIR, "cookies.json")
    adslab_token = None
    solution = None
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=[
            "--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"])
        ctx = b.new_context(viewport={"width": 1366, "height": 768},
                            locale="en-US",
                            storage_state=cookie if os.path.isfile(cookie)
                            else None)
        page = ctx.new_page()

        # --- 1. submit claim -> tangkap url adslab ---
        page.goto(BASE + "/", wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(2500)
        page.evaluate("() => { const f = document.querySelector('#claim-form');"
                      " if (f) f.requestSubmit(); }")
        for _ in range(20):
            page.wait_for_timeout(1500)
            u = page.url
            if "adslab.me" in u and "token=" in u:
                adslab_token = re.search(r"token=([0-9a-f-]{36})", u).group(1)
                break
            # popup/redirect terpisah
            for p in ctx.pages:
                if "adslab.me" in p.url and "token=" in p.url:
                    adslab_token = re.search(
                        r"token=([0-9a-f-]{36})", p.url).group(1)
                    break
            if adslab_token:
                break
        log("url=%s" % page.url[:140])
        log("adslab token=%s" % adslab_token)
        if not adslab_token:
            log("GAGAL dapat token adslab -> stop")
            b.close()
            return 1

        # --- 2/3. solve via waryono ---
        solution = solve(adslab_token)

        # --- 4. pakai solusi ---
        if solution:
            # kembali ke faucetjems, isi captcha_token, submit ulang
            back = [p for p in ctx.pages if "faucetjems.top" in p.url]
            tgt = back[0] if back else ctx.new_page()
            if "faucetjems.top" not in tgt.url:
                tgt.goto(BASE + "/", wait_until="domcontentloaded",
                         timeout=45000)
            tgt.wait_for_timeout(2000)
            res = tgt.evaluate(
                """(tok) => {
                  const i = document.querySelector(
                    '#claim-form input[name=captcha_token]');
                  if (!i) return 'input tak ada';
                  i.value = tok;
                  const f = document.querySelector('#claim-form');
                  f.dataset.fpAdShown = '1';
                  f.requestSubmit();
                  return 'submitted';
                }""", solution)
            log("resubmit: %s" % res)
            tgt.wait_for_timeout(6000)
            try:
                msg = tgt.evaluate(
                    "() => { const n = document.querySelector("
                    "'#claim-result'); return n ? n.innerText : '(no node)'; }")
                log("claim-result: %s" % str(msg)[:300])
            except Exception as e:
                log("baca hasil gagal: %s" % repr(e)[:150])
            log("url akhir: %s" % tgt.url[:140])
        b.close()
    return 0 if solution else 2


if __name__ == "__main__":
    sys.exit(main())
