#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe4.py - tahan klik fingerprint 12s penuh (tanpa lepas
dini), pantau progres, ulangi bila perlu."""
import json
import os
import sys
import time

DIR = os.path.dirname(os.path.abspath(__file__))
from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "https://faucetjems.top"
COOKIE = os.path.join(DIR, "cookies.json")


def log(m):
    line = time.strftime("%H:%M:%S") + " " + m
    print(line, flush=True)
    try:
        with open(os.path.join(DIR, "fj_adslab.log"), "a",
                  encoding="utf-8", errors="replace") as f:
            f.write(line + "\n")
    except Exception:
        pass


def ev(page, expr, t=8000):
    try:
        return page.evaluate(expr)
    except Exception as e:
        return "ERR:%s" % str(e)[:140]


def txt(page):
    return str(ev(page, "() => (document.body&&document.body.innerText||'')"
                         ".slice(0,400)"))


def state(page):
    return ev(page, """() => JSON.stringify({
      url: location.href.slice(0, 130),
      txt: (document.body ? document.body.innerText : '')
        .slice(0, 400).replace(/\\n+/g, ' / ')
    })""")


def find_fp(page):
    v = ev(page, """() => {
      const out = [];
      const all = document.querySelectorAll('img, canvas, svg, div, button');
      for (const e of all) {
        const r = e.getBoundingClientRect();
        if (r.width < 24 || r.height < 24 || r.width > 500) continue;
        const key = ((e.id||'') + ' ' + (e.className||'') + ' ' +
                     (e.getAttribute('src')||'')).toLowerCase();
        if (/finger|hold|press|verify|human|absolute/.test(key))
          out.push({x: Math.round(r.x + r.width/2),
                    y: Math.round(r.y + r.height/2),
                    w: Math.round(r.width), h: Math.round(r.height),
                    sel: e.tagName.toLowerCase() + '.' +
                         String(e.className||'').slice(0, 40)});
      }
      return JSON.stringify(out);
    }""")
    try:
        return json.loads(v)
    except Exception:
        return []


def hold(page, x, y, seconds):
    """Tahan mouse `seconds` penuh, catat perubahan teks tiap detik."""
    page.mouse.move(x, y, steps=6)
    page.wait_for_timeout(250)
    page.mouse.down()
    seq = []
    for i in range(seconds):
        page.wait_for_timeout(1000)
        t = txt(page).replace("\n", " ")[-120:]
        seq.append(t)
    page.mouse.up()
    page.wait_for_timeout(1500)
    return seq


def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=False, args=[
            "--no-sandbox", "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage", "--disable-gpu",
            "--dns-result-order=ipv4first"])
        ctx = b.new_context(viewport={"width": 1366, "height": 768},
                            locale="en-US",
                            storage_state=COOKIE if os.path.isfile(COOKIE)
                            else None)
        page = ctx.new_page()
        page.goto(BASE + "/", wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(3500)
        ev(page, "() => { const f = document.querySelector('#claim-form');"
                 " if (f) f.requestSubmit(); return 'ok'; }")
        for i in range(20):
            page.wait_for_timeout(3000)
            if "adslab.me" in page.url:
                break
        log("url: %s" % page.url[:140])
        page.wait_for_timeout(5000)

        # consent
        for k in range(3):
            r = ev(page, """() => {
              const c = [...document.querySelectorAll('button,[role=button],a')]
                .find(b => /^(agree|disagree|accept|got it)/i
                  .test((b.innerText||'').trim()));
              if (c) { c.click(); return 'klik ' +
                (c.innerText||'').trim().slice(0,20); }
              return 'tidak ada';
            }""")
            log("consent: %s" % r)
            page.wait_for_timeout(3000)
            if "HUMAN VERIFY" in txt(page):
                break

        # tunggu widget muncul
        fp = []
        for i in range(10):
            fp = find_fp(page)
            if fp:
                break
            page.wait_for_timeout(2500)
        log("kandidat: %s" % json.dumps(fp)[:600])

        # tahan 12s penuh, ulangi maks 4x
        for att in range(4):
            if not fp:
                fp = find_fp(page)
            if not fp:
                log("tak ada kandidat, stop")
                break
            c = fp[0]
            log("hold #%d @%d,%d (%dx%d) 12s" % (
                att + 1, c["x"], c["y"], c["w"], c["h"]))
            seq = hold(page, c["x"], c["y"], 12)
            for s in seq:
                log("   | %s" % s)
            st = state(page)
            log("state: %s" % str(st)[:600])
            if "faucetjems.top" in str(st):
                log("kembali!")
                break
            if "success" in str(st).lower() or "verified" in \
                    str(st).lower():
                log("terverifikasi, tunggu redirect...")
                for i in range(12):
                    page.wait_for_timeout(2000)
                    if "faucetjems.top" in page.url:
                        break
                break
            page.wait_for_timeout(2000)

        st = state(page)
        log("akhir: %s" % str(st)[:700])
        try:
            tok = page.evaluate(
                "() => { const i = document.querySelector("
                "'#claim-form input[name=captcha_token]');"
                " return i ? i.value.length : -1; }")
            log("token length: %s" % tok)
        except Exception as e:
            log("token err %s" % str(e)[:80])
        b.close()


if __name__ == "__main__":
    main()
