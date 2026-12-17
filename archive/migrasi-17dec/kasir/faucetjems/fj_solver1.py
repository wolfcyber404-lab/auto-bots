#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_solver1.py - AdsLab solver (DRY RUN): hold -> session-info ->
unduh captchaUrl -> OCR instruksi +6 tile -> tampilkan pilihan.
Tanpa klik tile."""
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


def ocr_image(engine, path, crop=None):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    if crop:
        im = im.crop(crop)
    # perbesar2x untuk akurasi
    im = im.resize((im.width * 2, im.height * 2))
    tmp = path + ".ocr.png"
    im.save(tmp)
    res, _ = engine(tmp)
    out = []
    if res:
        for item in res:
            out.append(str(item[1]))
    try:
        os.remove(tmp)
    except Exception:
        pass
    return " ".join(out).strip()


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
            log("att %d wt=%r" % (att, wt[:70]))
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
        url = d.get("captchaUrl")
        data = urllib.request.urlopen(urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0"}), timeout=30).read()
        cap = os.path.join(DIR, "cap_live.png")
        open(cap, "wb").write(data)
        log("captcha: %s (%d byte)" % (url.split("/")[-1], len(data)))
        # OCR instruksi (bar atas y0..24)
        instr = ocr_image(eng, cap, crop=(0, 0, 300, 26))
        log("OCR instruksi: %r" % instr)
        targets = re.findall(r"'([^']+)'", instr)
        log("targets: %s" % targets)
        # OCR tiap tile nyata
        tiles = [e for e in d.get("elementsMap", [])
                 if e.get("css", {}).get("opacity") is None]
        order = {}
        for e in tiles:
            left = e["css"].get("left", "0%")
            top = e["css"].get("top", "0%")
            c = int(round(float(left.replace("%", "")) / 33.333))
            r = int(round(float(top.replace("%", "")) / 50.0))
            order[(c, r)] = e
        results = {}
        for (c, r), e in sorted(order.items()):
            crop = (c * 100, 26 + r * 37, (c + 1) * 100, 26 + (r + 1) * 37)
            t = ocr_image(eng, cap, crop=crop)
            results[(c, r)] = t
            log("tile(%d,%d) OCR=%r" % (c, r, t))
        b.close()
        # pilihan kering
        log("PILIHAN: instruksi=%s" % targets)
        for tg in targets:
            cocok = [k for k, v in results.items() if tg in v]
            log("  target %r -> tile %s" % (tg, cocok))


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
