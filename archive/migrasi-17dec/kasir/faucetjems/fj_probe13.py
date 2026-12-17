#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_probe13.py - AdsLab: tutup privacy -> hold -> grid tampil ->
dump teks instruksi + innerHTML tiap tile + screenshot clip widget.
Tanpa klik tile (hemat attempt)."""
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
    for sel in ("button:has-text('AGREE')", "button:has-text('Accept')",
                "[role=button]:has-text('AGREE')"):
        try:
            loc = page.locator(sel).last
            if loc.count() and loc.is_visible():
                loc.click(timeout=4000)
                page.wait_for_timeout(1200)
        except Exception:
            pass
    try:
        page.wait_for_function(
            """() => !document.body.innerText.includes('We value your privacy')""",
            timeout=6000)
        return True
    except Exception:
        return False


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
        page.wait_for_timeout(6000)
        log("privacy: %s" % close_privacy(page))
        # hold sampai teks instruksi berganti dari "Please hold..."
        page.mouse.move(679, 454, steps=6)
        instr = ""
        for att in range(6):
            close_privacy(page)
            page.mouse.move(655 + att * 9, 450, steps=8)
            page.mouse.down()
            page.wait_for_timeout(9500)
            page.mouse.up()
            page.wait_for_timeout(4000)
            instr = str(ev(page, """() => {
              const el = [...document.querySelectorAll('div')].find(e => {
                const t = (e.innerText||'');
                return t.includes('Click') || t.includes('click the') ||
                       t.includes('then');
              });
              return el ? (el.innerText||'').replace(/\\n+/g,' | ')
                        .slice(0,240) : '';
            }"""))
            if instr and "hold the click" not in instr:
                break
            log("att %d instr=%r" % (att, instr[:80]))
        log("INSTRUKSI: " + instr)
        # dump tile
        tiles = json.loads(ev(page, """() => JSON.stringify([...document
          .querySelectorAll('div')].filter(c => {
            const r = c.getBoundingClientRect();
            const cs = getComputedStyle(c);
            return Math.round(r.width) >= 90 && Math.round(r.width) <= 110 &&
                   Math.round(r.height) >= 30 && Math.round(r.height) <= 46 &&
                   cs.cursor === 'pointer';
          }).map(c => {
            const r = c.getBoundingClientRect();
            return {x: Math.round(r.x), y: Math.round(r.y),
                    html: (c.outerHTML||'').slice(0,300)};
          }))""") or "[]")
        log("TILES(%d): %s" % (len(tiles), json.dumps(tiles)[:2500]))
        # screenshot clip widget 300x100 di sekitar 533,408
        page.screenshot(path=os.path.join(DIR, "p13_widget.png"),
                        clip={"x": 525, "y": 395, "width": 320,
                              "height": 135}, scale="css")
        page.screenshot(path=os.path.join(DIR, "p13_full.png"))
        log("screenshot ok")
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
