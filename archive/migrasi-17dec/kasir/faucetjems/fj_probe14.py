#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_probe14.py - AdsLab: tutup privacy via klik koordinat (tembus iframe),
hold fingerprint, baca INSTRUKSI penuh + isi 6 tile nyata + screenshot clip.
Tanpa klik tile."""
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


def privacy_open(page):
    return "We value your privacy" in str(
        ev(page, "() => document.body.innerText.slice(0,4000)"))


def close_privacy(page):
    """Klik AGREE pakai koordinat dari bounding rect (tembus iframe)."""
    for attempt in range(4):
        if not privacy_open(page):
            return True
        xy = ev(page, """() => {
          const els = [...document.querySelectorAll('button,[role=button]')]
            .filter(b => /^agree$/i.test((b.innerText||'').trim()));
          if (!els.length) return '';
          const r = els[0].getBoundingClientRect();
          if (r.width < 5) return '';
          return Math.round(r.x + r.width/2) + ',' +
                 Math.round(r.y + r.height/2);
        }""")
        if not xy or "," not in str(xy):
            # fallback: klik tombol ber-teks AGREE mana pun di semua frame
            for f in page.frames:
                try:
                    loc = f.locator("button:has-text('AGREE')").last
                    if loc.count() and loc.is_visible():
                        loc.click(timeout=3000)
                        page.wait_for_timeout(1200)
                        break
                except Exception:
                    pass
        else:
            x, y = [int(v) for v in str(xy).split(",")]
            page.mouse.click(x, y)
            page.wait_for_timeout(1500)
        page.wait_for_timeout(1500)
    return not privacy_open(page)


def real_tiles(page):
    return json.loads(ev(page, """() => JSON.stringify([...document
      .querySelectorAll('div.absolute.cursor-pointer')].filter(c => {
        const cs = getComputedStyle(c);
        return parseFloat(cs.opacity) > 0.5;
      }).map(c => {
        const r = c.getBoundingClientRect();
        return {x: Math.round(r.x), y: Math.round(r.y),
                w: Math.round(r.width), h: Math.round(r.height),
                html: (c.innerHTML||'').slice(0,260),
                txt: (c.innerText||'').slice(0,40)};
      }))""") or "[]")


def widget_text(page):
    return str(ev(page, """() => {
      const el = [...document.querySelectorAll('div,h2,h3,p')].find(e =>
        (e.innerText||'').includes('HUMAN VERIFY'));
      return el ? (el.innerText||'').replace(/\\n+/g,' | ').slice(0,400) : '';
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
        page.wait_for_timeout(6000)
        log("privacy tertutup: %s" % close_privacy(page))
        log("teks awal: " + widget_text(page))
        instr = ""
        tiles = []
        for att in range(6):
            if privacy_open(page):
                log("privacy muncul lagi -> tutup")
                close_privacy(page)
            page.mouse.move(660 + att * 8, 450, steps=8)
            page.mouse.down()
            page.wait_for_timeout(9500)
            page.mouse.up()
            page.wait_for_timeout(4000)
            wt = widget_text(page)
            tiles = real_tiles(page)
            log("att %d wt=%r tiles=%d" % (att, wt[:120], len(tiles)))
            if tiles and "hold the click" not in wt:
                instr = wt
                break
        log("INSTRUKSI: " + instr)
        log("TILES: " + json.dumps(tiles)[:3000])
        # dump seluruh HTML pembungkus widget (instruksi + tile)
        log("WRAP: " + str(ev(page, """() => {
          const el = [...document.querySelectorAll('div')].find(e =>
            (e.innerText||'').includes('HUMAN VERIFY'));
          if (!el) return 'no-wrap';
          let w = el;
          for (let i = 0; i < 4 && w.parentElement; i++) w = w.parentElement;
          return (w.outerHTML||'').slice(0, 7000);
        }""")))
        # semua elemen visual di area widget (img/canvas/svg/text)
        log("VISUAL: " + str(ev(page, """() => {
          const out = [];
          for (const e of document.querySelectorAll('img,canvas,svg,text,picture,source')) {
            const r = e.getBoundingClientRect();
            if (r.width > 5 && r.x > 500 && r.x < 850 && r.y > 380 &&
                r.y < 540) {
              out.push(e.tagName + ' @' + Math.round(r.x) + ',' +
                Math.round(r.y) + ' ' + Math.round(r.width) + 'x' +
                Math.round(r.height) + ' src=' +
                String(e.getAttribute('src')||'').slice(-60) + ' alt=' +
                (e.alt||'') + ' txt=' +
                (e.innerText||'').slice(0,40) + ' vb=' +
                (e.getAttribute('viewBox')||''));
            }
          }
          return JSON.stringify(out.slice(0, 30));
        }""")))
        page.screenshot(path=os.path.join(DIR, "p14_widget.png"),
                        clip={"x": 525, "y": 395, "width": 320,
                              "height": 135}, scale="css")
        log("screenshot ok")
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
