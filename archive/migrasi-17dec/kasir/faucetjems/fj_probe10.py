#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_probe10.py - AdsLab: hold fingerprint -> grid tampil -> dump ATURAN
tanpa klik sama sekali (hemat attempt): innerText penuh, isi tiap tile,
screenshot full page."""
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
        return "ERR:%s" % str(e)[:200]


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
        log("url: " + page.url[:110])
        page.wait_for_timeout(5000)
        # consent / privacy
        for k in range(3):
            ev(page, """() => {
              const c = [...document.querySelectorAll('button,[role=button],a')]
                .find(b => /^(agree|disagree|accept|got it)/i
                  .test((b.innerText||'').trim()));
              if (c) c.click();
              return 'ok';
            }""")
            page.wait_for_timeout(3000)
            t = str(ev(page, "() => document.body.innerText.slice(0,300)"))
            if "HUMAN VERIFY" in t or "fingerprint" in t:
                break
        log("teks awal: " + str(ev(
            page, "() => document.body.innerText.replace(/\\n+/g,' | ')"
            ".slice(0,500)")))
        # hold fingerprint (privacy dialog kadang muncul belakangan ->
        # klik consent lagi tiap iterasi sebelum hold)
        page.mouse.move(679, 454, steps=6)
        cells = []
        for att in range(5):
            ev(page, """() => {
              const c = [...document.querySelectorAll('button,[role=button],a')]
                .find(b => /^(agree|disagree|accept|got it|continue)/i
                  .test((b.innerText||'').trim()));
              if (c) c.click();
              return 'ok';
            }""")
            page.wait_for_timeout(2500)
            page.mouse.move(679, 454, steps=6)
            page.mouse.down()
            page.wait_for_timeout(9000)
            page.mouse.up()
            page.wait_for_timeout(4000)
            cells = json.loads(ev(page, """() => JSON.stringify([...document
              .querySelectorAll('div.absolute.cursor-pointer')].map(c => {
                const r = c.getBoundingClientRect();
                return {x: Math.round(r.x), y: Math.round(r.y),
                        w: Math.round(r.width), h: Math.round(r.height),
                        t: (c.innerText||'').slice(0,60),
                        h: (c.innerHTML||'').slice(0,180)};
              }).filter(o => o.w >= 50 && o.h >= 20))""") or "[]")
            if len(cells) >= 4:
                break
        if not cells:
            log("grid tak tampil; teks=" + str(ev(
                page, "() => document.body.innerText.replace(/\\n+/g,' | ')"
                ".slice(0,400)")))
            log("DOM: " + str(ev(page, """() => JSON.stringify({
                iframes: [...document.querySelectorAll('iframe')]
                  .map(f => (f.src||'').slice(0,110)),
                canvas: document.querySelectorAll('canvas').length,
                imgs: [...document.querySelectorAll('img')]
                  .map(i => (i.src||'').slice(0,110)).slice(0,8),
                fp: [...document.querySelectorAll('[id*=finger],[class*=fingerprint],[id*=hold]')]
                  .map(e => e.id + '|' + e.className).slice(0,6)
              })""")))
            page.screenshot(path=os.path.join(DIR, "p10_fail.png"))
            log("screenshot: p10_fail.png")
            b.close()
            return
        log("cells: " + json.dumps(cells))
        # ATURAN: instruksi + semua teks halaman
        log("FULLTEXT: " + str(ev(
            page, "() => document.body.innerText.replace(/\\n+/g,' | ')")))
        # elemen instruksi di sekitar grid
        log("HEADERS: " + str(ev(page, """() => JSON.stringify([...document
            .querySelectorAll('h1,h2,h3,h4,p,span,label,div')]
            .map(e => (e.innerText||'').trim())
            .filter(t => t && t.length < 140 &&
              /click|select|choose|letter|word|find|hold|all|the\\b/i.test(t))
            .slice(0, 30))""")))
        page.screenshot(path=os.path.join(DIR, "p10_full.png"),
                        full_page=False)
        log("screenshot: p10_full.png")
        page.wait_for_timeout(2000)
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
