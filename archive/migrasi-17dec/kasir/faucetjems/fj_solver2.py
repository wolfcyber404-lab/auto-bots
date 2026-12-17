#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_solver2.py - AdsLab solver v2 (DRY RUN): OCR seluruh gambar + bbox ->
peta teks per tile; target emoji via template-match dari bar instruksi.
Tampilkan pilihan + skor. Tanpa klik."""
import json
import os
import re
import sys
import time
import urllib.request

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
    for attempt in range(3):
        t = str(ev(page, "() => document.body.innerText.slice(0,4000)"))
        if "We value your privacy" not in t:
            return True
        for f in page.frames:
            try:
                loc = f.locator("button:has-text('AGREE')").last
                if loc.count() and loc.is_visible():
                    loc.click(timeout=3000)
                    page.wait_for_timeout(1200)
                    break
            except Exception:
                pass
        page.wait_for_timeout(1500)
    return False


def tile_of(x, y):
    """koordinat gambar300x100 -> (c, r) atau None (di luar area isi)."""
    if y < 26 or y > 100 or x < 0 or x > 300:
        return None
    c = min(2, int(x // 100))
    r = 0 if y < 63 else 1
    return (c, r)


def main():
    from rapidocr_onnxruntime import RapidOCR
    eng = RapidOCR()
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
        close_privacy(page)
        ok = False
        for att in range(6):
            close_privacy(page)
            page.mouse.move(660 + att * 8, 450, steps=8)
            page.mouse.down()
            page.wait_for_timeout(9500)
            page.mouse.up()
            page.wait_for_timeout(4000)
            wt = str(ev(page, """() => {
              const el = [...document.querySelectorAll('div,h2,h3')].find(e =>
                (e.innerText||'').includes('HUMAN VERIFY'));
              return el ? (el.innerText||'').replace(/\\n+/g,' | ')
                               .slice(0,300) : '';
            }"""))
            if "hold the click" not in wt and "Reset" in wt:
                ok = True
                log("grid siap (att %d)" % att)
                break
            log("att %d" % att)
        if not ok:
            log("grid tak tampil")
            b.close()
            return
        info = str(ev(page, """async () => {
          const t = window.location.href.split('token=')[1].split('&')[0];
          const r = await fetch('/api/v1/captcha/session-info?token=' + t,
                                {credentials: 'same-origin'});
          return JSON.stringify(await r.json());
        }"""))
        d = json.loads(info)
        data = urllib.request.urlopen(urllib.request.Request(
            d["captchaUrl"], headers={"User-Agent": "Mozilla/5.0"}),
            timeout=30).read()
        cap = os.path.join(DIR, "cap_live.png")
        open(cap, "wb").write(data)
        from PIL import Image
        import numpy as np
        im = Image.open(cap).convert("RGB")
        im2 = im.resize((im.width * 3, im.height * 3), Image.LANCZOS)
        tmp = cap + ".big.png"
        im2.save(tmp)
        res, _ = eng(tmp)
        items = []
        if res:
            for box, txt, score in res:
                xs = [p[0] / 3 for p in box]
                ys = [p[1] / 3 for p in box]
                cx, cy = sum(xs) / 4, sum(ys) / 4
                items.append((str(txt), round(cx, 1), round(cy, 1),
                              round(max(xs) - min(xs), 1),
                              round(max(ys) - min(ys), 1), round(score, 2)))
        log("OCR items:")
        for it in items:
            log("  %r @%.0f,%.0f %sx%s s=%s" % it)
        # instruksi = teks dengan cy < 26
        instr = " ".join(t for t, x, y, w, h, s in items if y < 26)
        log("INSTRUKSI: %r" % instr)
        targets = re.findall(r"'([^']+)'", instr)
        n = instr.count("'") // 2
        log("targets quote: %s (jumlah kutip/2=%d)" % (targets, n))
        # peta tile: teks dengan pusat di area isi
        per_tile = {}
        for t, x, y, w, h, s in items:
            tl = tile_of(x, y)
            if tl is None or y < 26:
                continue
            per_tile.setdefault(tl, []).append((t, w * h, s))
        for k in sorted(per_tile):
            log("tile %s: %s" % (k, per_tile[k]))
        # target emoji: ambil bbox kata terakhir instruksi (setelah 'then')
        log("PILIHAN awal: %s" % targets)
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
