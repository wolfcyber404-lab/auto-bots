#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_probe12.py - AdsLab: pastikan dialog privacy TERTUTUP (locator AGREE),
baru hold fingerprint; dump teks instruksi + grid bila tampil. Tanpa klik."""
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


def close_privacy(page):
    """Tutup dialog privacy pakai locator Playwright; tunggu sampai hilang."""
    for sel in ("button:has-text('AGREE')", "button:has-text('I AGREE')",
                "button:has-text('Accept')", "button:has-text('Reject')",
                "[role=button]:has-text('AGREE')"):
        try:
            loc = page.locator(sel).last
            if loc.count() and loc.is_visible():
                loc.click(timeout=4000)
                page.wait_for_timeout(1500)
        except Exception:
            pass
    try:
        page.wait_for_function(
            """() => !document.body.innerText.includes('We value your privacy')
                 && !document.body.innerText.includes('MORE OPTIONS')""",
            timeout=8000)
        return True
    except Exception:
        return False


def grid_cells(page):
    return json.loads(ev(page, """() => JSON.stringify([...document
      .querySelectorAll('div.absolute.cursor-pointer')].map(c => {
        const r = c.getBoundingClientRect();
        return {x: Math.round(r.x), y: Math.round(r.y),
                w: Math.round(r.width), h: Math.round(r.height),
                t: (c.innerText||'').slice(0,50)};
      }).filter(o => o.w >= 50 && o.h >= 20))""") or "[]")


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
        ok = close_privacy(page)
        log("privacy tertutup: %s" % ok)
        t = str(ev(page, "() => document.body.innerText.replace(/\\n+/g,' | ')"
                          ".slice(0,400)"))
        log("teks: " + t)
        # hold
        page.mouse.move(679, 454, steps=6)
        cells = []
        for att in range(5):
            if not close_privacy(page):
                log("privacy masih terbuka di att %d" % att)
            page.mouse.move(660 + att * 8, 450, steps=8)
            page.mouse.down()
            page.wait_for_timeout(9500)
            page.mouse.up()
            page.wait_for_timeout(4500)
            cells = grid_cells(page)
            if cells:
                break
            log("att %d: grid belum ada; teks=%s" % (
                att, str(ev(page, "() => document.body.innerText"
                                   ".replace(/\\n+/g,' | ').slice(0,260)"))))
        if not cells:
            log("grid tak tampil")
            page.screenshot(path=os.path.join(DIR, "p12_fail.png"))
            b.close()
            return
        log("GRID: " + json.dumps(cells))
        log("INSTR: " + str(ev(page, """() => {
          const out = [];
          for (const e of document.querySelectorAll('div,span,p,h2,h3')) {
            const t = (e.innerText||'').trim();
            if (t && t.length < 200 && e.children.length <= 4) {
              const r = e.getBoundingClientRect();
              if (r.width > 40 && r.height > 0 && r.y > 300 && r.y < 640)
                out.push(Math.round(r.x)+','+Math.round(r.y)+' ['+
                         t.replace(/\\n+/g,' / ')+']');
            }
          }
          return JSON.stringify([...new Set(out)].slice(0, 40));
        }""")))
        page.screenshot(path=os.path.join(DIR, "p12_grid.png"))
        log("screenshot p12_grid.png")
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
