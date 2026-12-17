#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe9.py - hold sampai challenge tampil, screenshot grid
berkala + dump cell rects. Untuk analisis vision offline."""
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
        return "ERR:%s" % str(e)[:160]


def challenge_text(page):
    return str(ev(page, """() => {
      const d = [...document.querySelectorAll('div')]
        .find(e => { const r = e.getBoundingClientRect();
          return Math.round(r.width) === 300 &&
                 Math.round(r.height) === 100; });
      return d ? d.innerText.replace(/\\n+/g, ' | ').slice(0, 300) : '';
    }"""))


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
        page.wait_for_timeout(5000)
        for k in range(3):
            ev(page, """() => {
              const c = [...document.querySelectorAll('button,[role=button],a')]
                .find(b => /^(agree|disagree|accept|got it)/i
                  .test((b.innerText||'').trim()));
              if (c) c.click();
              return 'ok';
            }""")
            page.wait_for_timeout(3000)
            t = str(ev(page, "() => document.body.innerText.slice(0,250)"))
            if "HUMAN VERIFY" in t:
                break
        page.wait_for_timeout(2500)
        log("sebelum hold: %s" % challenge_text(page))

        # hold tunggal 10s, lalu poll teks challenge 40s
        page.mouse.move(679, 454, steps=6)
        page.wait_for_timeout(300)
        page.mouse.down()
        page.wait_for_timeout(10000)
        page.mouse.up()
        log("hold selesai, poll...")

        found = ""
        for i in range(20):
            page.wait_for_timeout(2000)
            t = challenge_text(page)
            if t and "HUMAN VERIFY" in t and len(t) > 30:
                found = t
                log("challenge tampil t+%ds: %s" % ((i + 1) * 2, t))
                break
            if t and "AdsLab Captcha" in t and "Reset" in t and i % 4 == 0:
                log("state t+%ds: %s" % ((i + 1) * 2, t))
        if not found:
            log("belum tampil; innerText: %s" % challenge_text(page))

        # dump cell rects + badge children
        cells = ev(page, """() => {
          const out = [];
          const cells = [...document.querySelectorAll(
            'div.absolute.cursor-pointer')];
          for (const c of cells) {
            const r = c.getBoundingClientRect();
            if (r.width < 50 || r.height < 20) continue;
            const cs = getComputedStyle(c);
            const badge = c.querySelector('div');
            out.push({x: Math.round(r.x), y: Math.round(r.y),
                      w: Math.round(r.width), h: Math.round(r.height),
                      op: cs.opacity, z: cs.zIndex,
                      badge: badge ? (badge.innerText || '').slice(0, 6)
                                   : ''});
          }
          return JSON.stringify(out);
        }""")
        log("cells: %s" % cells)

        # screenshot grid (area challenge + instruksi)
        for tag in ("a", "b"):
            shot = os.path.join(DIR, "grid_%s.png" % tag)
            try:
                page.screenshot(path=shot, clip={
                    "x": 520, "y": 395, "width": 320, "height": 125},
                    scale="css")
                log("screenshot %s -> %s" % (tag, shot))
            except Exception as e:
                log("screenshot gagal: %s" % str(e)[:100])
            if tag == "a":
                page.wait_for_timeout(4000)
        log("akhir innerText: %s" % challenge_text(page))
        b.close()


if __name__ == "__main__":
    main()
