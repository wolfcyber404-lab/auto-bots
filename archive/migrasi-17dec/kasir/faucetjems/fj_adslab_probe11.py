#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe11.py - MODE READY: sampai challenge tampil lalu STOP
(screenshot + sel rects), tanpa klik. Untuk analisis vision manual."""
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


def active_cells(page):
    v = ev(page, """() => {
      const out = [];
      const cells = [...document.querySelectorAll(
        'div.absolute.cursor-pointer')];
      for (const c of cells) {
        const r = c.getBoundingClientRect();
        const cs = getComputedStyle(c);
        if (r.width < 50 || r.height < 20) continue;
        if (parseFloat(cs.opacity) < 0.5 || parseInt(cs.zIndex || 0) < 0)
          continue;
        out.push({x: Math.round(r.x), y: Math.round(r.y),
                  w: Math.round(r.width), h: Math.round(r.height)});
      }
      const seen = {};
      return JSON.stringify(out.filter(o => {
        const k = o.x + ',' + o.y;
        if (seen[k]) return false;
        seen[k] = 1; return true;
      }));
    }""")
    try:
        return json.loads(v)
    except Exception:
        return []


def main():
    # mode EXEC: ./fj_adslab_probe11.py exec "x1,y1;x2,y2;x3,y3" [jeda]
    mode = sys.argv[1] if len(sys.argv) > 1 else "ready"
    coords = None
    delay = 5.0
    if mode == "exec":
        coords = [[int(a), int(b)] for a, b in
                  (p.split(",") for p in sys.argv[2].split(";"))]
        if len(sys.argv) > 3:
            delay = float(sys.argv[3])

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

        page.mouse.move(679, 454, steps=6)
        cells = []
        for att in range(3):
            page.mouse.down()
            page.wait_for_timeout(9000)
            page.mouse.up()
            page.wait_for_timeout(4000)
            cells = active_cells(page)
            if len(cells) >= 4:
                break
        if len(cells) < 4:
            log("challenge tak tampil")
            b.close()
            return
        log("cells: %s" % json.dumps(cells))

        if mode == "ready":
            p = os.path.join(DIR, "ready.png")
            page.screenshot(path=p, clip={"x": 515, "y": 390,
                                          "width": 330, "height": 135},
                            scale="css")
            log("screenshot ready: %s" % p)
            b.close()
            return

        # exec mode
        for i, (x, y) in enumerate(coords):
            log("klik#%d @%d,%d" % (i + 1, x, y))
            page.mouse.move(x, y, steps=5)
            page.wait_for_timeout(400)
            page.mouse.click(x, y)
            page.wait_for_timeout(int(delay * 1000))
            t = str(ev(page, """() => {
              const d = [...document.querySelectorAll('div')]
                .find(e => { const r = e.getBoundingClientRect();
                  return Math.round(r.width) === 300 &&
                         Math.round(r.height) === 100; });
              return (d ? d.innerText.replace(/\\n+/g, '|') : '-') +
                     ' ## ' + location.href.slice(0, 60);
            }"""))
            log("  hasil: %s" % t)
            if "faucetjems.top" in t:
                log("SUKSES - kembali ke faucetjems")
                break
            if "Suspicious" in t:
                log("SUSPICIOUS - gagal")
                break
        p = os.path.join(DIR, "exec.png")
        try:
            page.screenshot(path=p, clip={"x": 515, "y": 390,
                                          "width": 330, "height": 135},
                            scale="css")
            log("shot exec")
        except Exception:
            pass
        # tunggu kemungkinan redirect
        for i in range(8):
            page.wait_for_timeout(2000)
            if "faucetjems.top" in page.url:
                break
        log("url akhir: %s" % page.url[:120])
        try:
            tok = page.evaluate(
                "() => { const i = document.querySelector("
                "'#claim-form input[name=captcha_token]');"
                " return i ? i.value.length : -1; }")
            log("token: %s" % tok)
        except Exception:
            pass
        b.close()


if __name__ == "__main__":
    main()
