#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe10.py - eksplorasi mekanik: hold -> challenge tampil ->
klik tiap sel (6) berurutan, catat teks + screenshot setelah tiap klik."""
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
    """Sel yang terlihat (opacity1, z10)."""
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
      // dedup posisi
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


def shot(page, tag):
    p = os.path.join(DIR, "x_%s.png" % tag)
    try:
        page.screenshot(path=p, clip={"x": 515, "y": 390,
                                      "width": 330, "height": 135},
                        scale="css")
        log("shot %s" % tag)
    except Exception as e:
        log("shot %s gagal: %s" % (tag, str(e)[:80]))


def txt(page):
    return str(ev(page, """() => {
      const d = [...document.querySelectorAll('div')]
        .find(e => { const r = e.getBoundingClientRect();
          return Math.round(r.width) === 300 &&
                 Math.round(r.height) === 100; });
      const body = document.body.innerText.replace(/\\n+/g, ' | ');
      return ('BOX[' + (d ? d.innerText.replace(/\\n+/g, '|') : '-') +
              '] BODY[' + body.slice(0, 260) + ']');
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

        # hold sampai sel aktif muncul
        page.mouse.move(679, 454, steps=6)
        cells = []
        for att in range(3):
            page.mouse.down()
            page.wait_for_timeout(9000)
            page.mouse.up()
            page.wait_for_timeout(4000)
            cells = active_cells(page)
            log("hold#%d cells aktif: %d" % (att + 1, len(cells)))
            if len(cells) >= 4:
                break
        if len(cells) < 4:
            log("challenge tak tampil; teks: %s" % txt(page))
            b.close()
            return
        log("cells: %s" % json.dumps(cells))
        shot(page, "awal")

        # klik tiap sel berurutan (baris per kolom), pantau teks
        order = sorted(cells, key=lambda c: (c["y"], c["x"]))
        for i, c in enumerate(order):
            cx = c["x"] + c["w"] // 2
            cy = c["y"] + c["h"] // 2
            log("klik sel#%d @%d,%d" % (i + 1, cx, cy))
            page.mouse.click(cx, cy)
            page.wait_for_timeout(2500)
            log("  teks: %s" % txt(page))
            shot(page, "k%d" % (i + 1))
            u = page.url
            if "faucetjems.top" in u:
                log("KEMBALI KE FAUCETJEMS! url=%s" % u)
                break
            # kalau box hilang (selesai/reset besar), berhenti
            t = txt(page)
            if "BOX[-]" in t:
                log("box hilang -> berhenti")
                break
        log("url akhir: %s" % page.url[:130])
        log("teks akhir: %s" % txt(page))
        b.close()


if __name__ == "__main__":
    main()
