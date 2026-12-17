#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe14.py - challenge tampil -> screenshot -> TUNGGU file
solve.txt (berisi "x,y;x,y;x,y") -> klik urutan -> lapor hasil.
Mode: python fj_adslab_probe14.py [timeout_tunggu_detik=240]"""
import json
import os
import sys
import time

DIR = os.path.dirname(os.path.abspath(__file__))
from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "https://faucetjems.top"
COOKIE = os.path.join(DIR, "cookies.json")
SOLVE = os.path.join(DIR, "solve.txt")
READY = os.path.join(DIR, "solve_ready.png")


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


def box_text(page):
    return str(ev(page, """() => {
      const d = [...document.querySelectorAll('div')]
        .find(e => { const r = e.getBoundingClientRect();
          return Math.round(r.width) === 300 &&
                 Math.round(r.height) === 100; });
      return (d ? d.innerText.replace(/\\n+/g, '|') : '-');
    }"""))


def main():
    wait_max = int(sys.argv[1]) if len(sys.argv) > 1 else 240
    try:
        os.remove(SOLVE)
    except OSError:
        pass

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
            log("challenge tak tampil; teks=%s" % box_text(page))
            b.close()
            return
        log("cells: %s" % json.dumps(cells))
        try:
            page.screenshot(path=READY, clip={"x": 515, "y": 390,
                                              "width": 330, "height": 135},
                            scale="css")
            log("screenshot: %s" % READY)
        except Exception as e:
            log("shot gagal: %s" % str(e)[:80])

        # tunggu file solusi
        got = None
        t0 = time.time()
        while time.time() - t0 < wait_max:
            if os.path.isfile(SOLVE):
                try:
                    raw = open(SOLVE, encoding="utf-8").read().strip()
                    got = [[int(a), int(b)] for a, b in
                           (p.split(",") for p in raw.split(";") if "," in p)]
                    if len(got) >= 3:
                        break
                except Exception as e:
                    log("solve.txt rusak: %s" % str(e)[:80])
                got = None
            page.wait_for_timeout(3000)
        if not got:
            log("TUNGGU HABIS (%ds) - solve.txt tak ada" % wait_max)
            b.close()
            return
        log("solusi diterima: %s" % got)

        for i, (x, y) in enumerate(got[:3]):
            log("klik#%d @%d,%d" % (i + 1, x, y))
            page.mouse.move(x, y, steps=8)
            page.wait_for_timeout(500 + (i * 150))
            page.mouse.click(x, y)
            page.wait_for_timeout(5500)
            t = box_text(page)
            log("  teks: %s" % t)
            if "Suspicious" in t:
                log("SUSPICIOUS - jawaban/sikap ditolak")
                break
            if "faucetjems.top" in page.url:
                log("SUKSES - kembali ke faucetjems")
                break
        try:
            page.screenshot(path=os.path.join(DIR, "solve_after.png"),
                            clip={"x": 515, "y": 390, "width": 330,
                                  "height": 135}, scale="css")
        except Exception:
            pass
        for i in range(8):
            page.wait_for_timeout(2000)
            if "faucetjems.top" in page.url:
                break
        log("url akhir: %s" % page.url[:130])
        log("teks akhir: %s" % box_text(page))
        b.close()


if __name__ == "__main__":
    main()
