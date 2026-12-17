#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe.py - ikuti alur klaim faucetjems sampai AdsLab, snapshot tiap 5 dtk."""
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


def snap(page, tag):
    try:
        info = page.evaluate(
            """() => JSON.stringify({
              url: location.href.slice(0, 170),
              title: document.title.slice(0, 80),
              txt: (document.body ? document.body.innerText : '')
                .slice(0, 500).replace(/\\n+/g, ' / '),
              frames: [...document.querySelectorAll('iframe')]
                .map(f => (f.src || '').slice(0, 130)),
              inputs: [...document.querySelectorAll('input')]
                .map(i => (i.name || i.type || '') + '=' +
                     (i.value || '').slice(0, 40))
            })""")
        log("%s %s" % (tag, info[:1200]))
    except Exception as e:
        log("%s SNAP-ERR %s" % (tag, str(e)[:140]))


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
        page.wait_for_timeout(4000)
        snap(page, "halaman-awal")
        # submit form asli -> memicu navigasi adslab
        try:
            page.evaluate(
                "() => { const f = document.querySelector('#claim-form');"
                " if (f) f.requestSubmit(); return 'ok'; }")
        except Exception as e:
            log("submit err %s" % str(e)[:120])
        # snapshot tiap 5 dtk selama 90 dtk, ikuti navigasi
        for i in range(18):
            page.wait_for_timeout(5000)
            snap(page, "t+%ds" % ((i + 1) * 5))
            u = page.url
            if "faucetjems.top" in u and i > 1:
                # sudah kembali? tunggu hasil claim
                page.wait_for_timeout(3000)
                snap(page, "kembali")
                break
        # coba isi ulang / klaim lagi kalau sudah kembali
        try:
            tok = page.evaluate(
                "() => { const i = document.querySelector("
                "'#claim-form input[name=captcha_token]');"
                " return i ? i.value.length : -1; }")
            log("token length: %s" % tok)
        except Exception as e:
            log("token err %s" % str(e)[:100])
        b.close()


if __name__ == "__main__":
    main()
