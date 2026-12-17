#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_probe11.py - AdsLab: hold -> grid tampil -> dump outerHTML widget
(HUMAN VERIFY + 6 gif) untuk cari instruksi challenge. Tanpa klik."""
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


def ev(page, expr):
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
        page.wait_for_timeout(4000)
        for k in range(3):
            ev(page, """() => {
              const c = [...document.querySelectorAll('button,[role=button],a')]
                .find(b => /^(agree|disagree|accept|got it|continue)/i
                  .test((b.innerText||'').trim()));
              if (c) c.click();
              return 'ok';
            }""")
            page.wait_for_timeout(3000)
            t = str(ev(page, "() => document.body.innerText.slice(0,300)"))
            if "HUMAN VERIFY" in t:
                break
        # hold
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
              .querySelectorAll('img')].filter(i =>
                (i.src||'').includes('grid')).map(i => {
                const r = i.getBoundingClientRect();
                return {src: (i.src||'').slice(-46),
                        x: Math.round(r.x), y: Math.round(r.y),
                        w: Math.round(r.width), h: Math.round(r.height),
                        alt: i.alt||'', title: i.title||''};
              }))""") or "[]")
            if cells:
                break
        if not cells:
            log("grid tak tampil; teks=" + str(ev(
                page, "() => document.body.innerText.replace(/\\n+/g,' | ')"
                ".slice(0,400)")))
            b.close()
            return
        log("cells: " + json.dumps(cells))
        # instruksi: semua elemen berisi teks di sekitar HUMAN VERIFY
        log("WIDGET_TEXT: " + str(ev(page, """() => {
          const out = [];
          for (const e of document.querySelectorAll('div,span,p,h1,h2,h3,button')) {
            const t = (e.innerText||'').trim();
            if (t && t.length < 160 && e.children.length <= 3) {
              const r = e.getBoundingClientRect();
              if (r.width > 0 && r.y > 100 && r.y < 700)
                out.push(Math.round(r.x)+','+Math.round(r.y)+' ['+t+']');
            }
          }
          return JSON.stringify([...new Set(out)].slice(0, 40));
        }""")))
        # outerHTML container widget (cari pembungkus gif grid)
        log("HTML: " + str(ev(page, """() => {
          const img = [...document.querySelectorAll('img')]
            .find(i => (i.src||'').includes('grid'));
          if (!img) return 'no-img';
          let e = img;
          for (let i = 0; i < 5 && e.parentElement; i++) e = e.parentElement;
          return (e.outerHTML||'').slice(0, 3500);
        }""")))
        page.screenshot(path=os.path.join(DIR, "p11_full.png"))
        log("screenshot p11_full.png")
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
