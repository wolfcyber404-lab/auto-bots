#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe12.py - rekam request/response API AdsLab setelah tiap
klik (diagnostik benar/salah)."""
import json
import os
import sys
import time

DIR = os.path.dirname(os.path.abspath(__file__))
from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "https://faucetjems.top"
COOKIE = os.path.join(DIR, "cookies.json")

NET = []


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


def on_resp(r):
    u = r.url
    if "adslab.me" in u and ("/api" in u or "captcha" in u):
        body = ""
        try:
            if r.request.method in ("POST", "PUT"):
                body = (r.request.post_data or "")[:300]
        except Exception:
            pass
        txt = ""
        try:
            txt = r.text()[:400]
        except Exception:
            pass
        NET.append("%s %s %s -> %s | req=%s" % (
            r.request.method, r.status, u[:130], txt.replace("\n", " ")[:300],
            body.replace("\n", " ")[:200]))


def on_req(r):
    u = r.url
    if "adslab.me" in u and r.method == "POST" and "/api" in u:
        pass  # sudah dicatat di response


def main():
    coords = [[int(a), int(b)] for a, b in
              (p.split(",") for p in sys.argv[1].split(";"))]
    delay = float(sys.argv[2]) if len(sys.argv) > 2 else 5.0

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
        page.on("response", on_resp)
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
        page.screenshot(path=os.path.join(DIR, "n12_awal.png"),
                        clip={"x": 515, "y": 390, "width": 330,
                              "height": 135}, scale="css")

        for i, (x, y) in enumerate(coords):
            NET.clear()
            log("klik#%d @%d,%d" % (i + 1, x, y))
            page.mouse.move(x, y, steps=6)
            page.wait_for_timeout(500)
            page.mouse.click(x, y)
            page.wait_for_timeout(int(delay * 1000))
            t = str(ev(page, """() => {
              const d = [...document.querySelectorAll('div')]
                .find(e => { const r = e.getBoundingClientRect();
                  return Math.round(r.width) === 300 &&
                         Math.round(r.height) === 100; });
              return (d ? d.innerText.replace(/\\n+/g, '|') : '-');
            }"""))
            log("  teks: %s" % t)
            for n in NET:
                log("  NET %s" % n)
            page.screenshot(path=os.path.join(DIR, "n12_k%d.png" % (i + 1)),
                            clip={"x": 515, "y": 390, "width": 330,
                                  "height": 135}, scale="css")
            if "Suspicious" in t:
                log("SUSPICIOUS")
                break
            if "faucetjems.top" in page.url:
                log("SUKSES")
                break
        page.wait_for_timeout(3000)
        log("url akhir: %s" % page.url[:120])
        b.close()


if __name__ == "__main__":
    main()
