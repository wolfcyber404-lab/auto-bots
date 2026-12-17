#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_solver5.py - AdsLab solver v5 (komponen-based).
- hold -> session-info -> unduh captchaUrl (300x100: strip instruksi y0..26,
  grid y26..100; sel = kolom x/100, baris y<63)
- huruf: komponen piksel putih (area/w/h filter) -> crop ketat -> invert ->
  OCR per komponen -> petakan pusat ke sel
- emoji: komponen kuning di strip = template; komponen kuning di grid =
  kandidat; cocokkan via IoU mask 32x32
- urutan target: gabung quote + emoji bbox, urut x
- klik via DOM rect tile asli (opacity>0.5), gerak manusiawi
Mode: --exec | dry-run. Selalu simpan annotated.png.
"""
import json
import os
import re
import sys
import time
import urllib.request

DIR = os.path.dirname(os.path.abspath(__file__))
EXEC = "--exec" in sys.argv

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


def components(mask):
    """label connected components sederhana (BFS), return list bbox+area."""
    import numpy as np
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    out = []
    ys, xs = np.nonzero(mask)
    for sy, sx in zip(ys, xs):
        if seen[sy, sx]:
            continue
        stack = [(sy, sx)]
        seen[sy, sx] = True
        miny = maxy = sy
        minx = maxx = sx
        area = 0
        while stack:
            y, x = stack.pop()
            area += 1
            if y < miny: miny = y
            if y > maxy: maxy = y
            if x < minx: minx = x
            if x > maxx: maxx = x
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < h and 0 <= nx < w and \
                       mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        out.append({"x0": minx, "x1": maxx, "y0": miny, "y1": maxy,
                    "area": area})
    return out


def cell_of(cx, cy):
    if cy < 26:
        return None
    return (min(2, int(cx // 100)), 0 if cy < 63 else 1)


def iou_mask(a, b):
    import numpy as np
    from PIL import Image
    ia = Image.fromarray((a * 255).astype("uint8")).resize((32, 32))
    ib = Image.fromarray((b * 255).astype("uint8")).resize((32, 32))
    ma = np.asarray(ia) > 127
    mb = np.asarray(ib) > 127
    inter = int((ma & mb).sum())
    union = int((ma | mb).sum())
    return inter / max(1, union)


def main():
    from rapidocr_onnxruntime import RapidOCR
    from PIL import Image
    import numpy as np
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
        im = Image.open(cap).convert("RGB")
        arr = np.asarray(im).astype(int)
        R, G, B = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        white = (R > 195) & (G > 195) & (B > 195)
        yellow = (R > 170) & (G > 120) & (B < 110)
        # buang area strip dari mask grid utk komponen grid
        white_grid = white.copy()
        white_grid[0:26, :] = False
        yellow_grid = yellow.copy()
        yellow_grid[0:26, :] = False
        # ---- komponen huruf ----
        letters = []
        for c in components(white_grid):
            wdt = c["x1"] - c["x0"] + 1
            hgt = c["y1"] - c["y0"] + 1
            if c["area"] < 120 or wdt < 10 or hgt < 10:
                continue
            if wdt > 60 or hgt > 55:
                continue
            fill = c["area"] / float(wdt * hgt)
            if fill < 0.25:
                continue
            c["cx"] = (c["x0"] + c["x1"]) / 2.0
            c["cy"] = (c["y0"] + c["y1"]) / 2.0
            c["cell"] = cell_of(c["cx"], c["cy"])
            letters.append(c)
        log("komponen huruf: %s" % [(round(c["cx"]), round(c["cy"]),
                                     "%dx%d" % (c["x1"] - c["x0"] + 1,
                                                c["y1"] - c["y0"] + 1),
                                     c["cell"]) for c in letters])
        # OCR ketat per komponen (invert, 5x)
        for c in letters:
            pad = 4
            crop = im.crop((max(0, c["x0"] - pad), max(0, c["y0"] - pad),
                            min(300, c["x1"] + 1 + pad),
                            min(100, c["y1"] + 1 + pad)))
            crop = crop.resize((crop.width * 5, crop.height * 5),
                              Image.LANCZOS)
            crop = Image.eval(crop, lambda v: 255 - v)  # invert
            tmp = cap + ".lc.png"
            crop.save(tmp)
            res, _ = eng(tmp)
            txt = "".join(str(r[1]) for r in res) if res else ""
            try:
                os.remove(tmp)
            except Exception:
                pass
            c["ocr"] = txt.strip()
            log("  comp@%d,%d cell=%s OCR=%r" % (c["cx"], c["cy"],
                                                 c["cell"], c["ocr"]))
        # ---- komponen kuning (bulan) ----
        moons = []
        for c in components(yellow_grid):
            wdt = c["x1"] - c["x0"] + 1
            hgt = c["y1"] - c["y0"] + 1
            if c["area"] < 70 or wdt < 8 or hgt < 8:
                continue
            if wdt > 70 or hgt > 55:
                continue
            c["cx"] = (c["x0"] + c["x1"]) / 2.0
            c["cy"] = (c["y0"] + c["y1"]) / 2.0
            c["cell"] = cell_of(c["cx"], c["cy"])
            c["mask"] = yellow_grid[c["y0"]:c["y1"] + 1,
                                    c["x0"]:c["x1"] + 1]
            moons.append(c)
        log("komponen bulan: %s" % [(round(c["cx"]), round(c["cy"]),
                                     "%dx%d" % (c["x1"] - c["x0"] + 1,
                                                c["y1"] - c["y0"] + 1),
                                     c["cell"], c["area"]) for c in moons])
        # template emoji dari strip: komponen kuning terkanan di y<26
        strip_y = yellow.copy()
        strip_y[26:, :] = False
        tmpl_boxes = [c for c in components(strip_y) if c["area"] >= 30]
        tmpl_box = max(tmpl_boxes, key=lambda c: c["x0"]) if tmpl_boxes \
            else None
        tmpl_mask = None
        if tmpl_box:
            tmpl_mask = yellow[tmpl_box["y0"]:tmpl_box["y1"] + 1,
                               tmpl_box["x0"]:tmpl_box["x1"] + 1]
            log("template emoji strip: x[%d..%d] y[%d..%d] area=%d" % (
                tmpl_box["x0"], tmpl_box["x1"], tmpl_box["y0"],
                tmpl_box["y1"], tmpl_box["area"]))
        # ---- instruksi OCR ----
        strip = im.crop((0, 0, 300, 26)).resize((1500, 130), Image.LANCZOS)
        tmp = cap + ".st.png"
        strip.save(tmp)
        res, _ = eng(tmp)
        try:
            os.remove(tmp)
        except Exception:
            pass
        items = []
        for box, txt, score in (res or []):
            xs = [p[0] / 5.0 for p in box]
            ys = [p[1] / 5.0 for p in box]
            items.append({"t": str(txt), "x0": min(xs), "x1": max(xs)})
        items.sort(key=lambda z: z["x0"])
        instr = " ".join(i["t"] for i in items)
        log("INSTR: %r" % instr)
        # target sequence: quote per item + emoji (x-center tmpl)
        seq = []
        for it in items:
            n = len(it["t"]) or 1
            for m in re.finditer(r"'([^']+)'", it["t"]):
                xc = it["x0"] + (m.start() + m.end()) / 2.0 / n * \
                    (it["x1"] - it["x0"])
                seq.append((xc, "chr", m.group(1)))
        if tmpl_box:
            seq.append(((tmpl_box["x0"] + tmpl_box["x1"]) / 2.0,
                        "emoji", None))
        seq.sort(key=lambda z: z[0])
        log("target seq: %s" % [(round(x), k, v) for x, k, v in seq])
        # ---- resolusi target -> sel ----
        picks = []
        used = set()
        for xc, kind, val in seq:
            if len(picks) >= 3:
                break
            if kind == "chr":
                best, best_s = None, -1
                for c in letters:
                    if c["cell"] in used or not c.get("ocr"):
                        continue
                    if val.lower() == c["ocr"].lower() or \
                       val.lower() in c["ocr"].lower():
                        sc = c["area"]
                        if sc > best_s:
                            best, best_s = c, sc
                log("  chr %r -> %s" % (val, best["cell"] if best else None))
                if best:
                    picks.append(best["cell"])
                    used.add(best["cell"])
            else:
                best, best_s = None, -1
                for c in moons:
                    if c["cell"] in used or tmpl_mask is None:
                        continue
                    s = iou_mask(tmpl_mask, c["mask"])
                    if s > best_s:
                        best_s, best = s, c
                log("  emoji -> %s (iou=%.3f)" % (
                    best["cell"] if best else None, best_s))
                if best and best_s > 0.12:
                    picks.append(best["cell"])
                    used.add(best["cell"])
        log("PILIHAN: %s" % picks)
        # ---- annotated ----
        from PIL import ImageDraw
        ann = im.resize((900, 300), Image.LANCZOS)
        dr = ImageDraw.Draw(ann)
        for c in letters:
            x0, y0 = c["x0"] * 3, c["y0"] * 3
            dr.rectangle([x0, y0, c["x1"] * 3, c["y1"] * 3],
                         outline=(0, 200, 255), width=2)
            dr.text((x0 + 2, max(0, y0 - 12)), str(c.get("ocr", "?")),
                    fill=(0, 255, 255))
        for c in moons:
            x0, y0 = c["x0"] * 3, c["y0"] * 3
            dr.rectangle([x0, y0, c["x1"] * 3, c["y1"] * 3],
                         outline=(255, 0, 255), width=2)
        for i, (cc, rr) in enumerate(picks):
            x0, y0 = cc * 300, 78 + rr * 111
            dr.rectangle([x0, y0, x0 + 300, y0 + 111],
                         outline=(0, 255, 0), width=4)
            dr.text((x0 + 6, y0 + 6), "#%d" % (i + 1), fill=(0, 255, 0))
        ann.save(os.path.join(DIR, "annotated.png"))
        log("annotated tersimpan")
        if len(picks) < 3:
            log("kurang dari 3 -> batal%s" % ("" if EXEC else " (dry-run)"))
            b.close()
            return
        if not EXEC:
            log("dry-run OK (jalankan dgn --exec utk klik)")
            b.close()
            return
        # ---- klik via DOM rect tile asli ----
        rects = str(ev(page, """() => {
          const els = [...document.querySelectorAll('div.absolute.cursor-pointer')]
            .filter(e => {
              const st = getComputedStyle(e);
              return parseFloat(st.opacity) > 0.5;
            })
            .map(e => {
              const r = e.getBoundingClientRect();
              return [r.x, r.y, r.width, r.height];
            });
          return JSON.stringify(els);
        }"""))
        try:
            rects = json.loads(rects)
        except Exception:
            rects = []
        log("tile rects: %s" % rects)
        # urutkan by (top, left) -> index r*3+c
        rects.sort(key=lambda z: (round(z[1]), round(z[0])))
        if len(rects) < 6:
            log("rect tile < 6 -> pakai koordinat tetap")
            rects = [[533 + c * 97, 433 + r * 38, 97, 38]
                     for r in range(2) for c in range(3)]
        for i, (c, r) in enumerate(picks[:3]):
            idx = r * 3 + c
            if idx >= len(rects):
                log("idx %d tak ada" % idx)
                break
            x, y, w, h = rects[idx]
            tx = x + w / 2 + (i * 3) - 3
            ty = y + h / 2 + (i * 2) - 2
            page.mouse.move(tx - 70, ty + 45, steps=10)
            page.wait_for_timeout(320)
            page.mouse.move(tx, ty, steps=12)
            page.wait_for_timeout(420 + i * 200)
            page.mouse.click(tx, ty)
            log("klik#%d cell(%d,%d) @%.0f,%.0f" % (i + 1, c, r, tx, ty))
            page.wait_for_timeout(1500 + i * 350)
            wt = str(ev(page, """() => document.body.innerText
                .replace(/\\n+/g,' | ').slice(0,300)"""))
            log("  status: %r" % wt[:180])
            if "Suspicious" in wt:
                log("SUSPICIOUS -> gagal")
                break
        page.wait_for_timeout(6000)
        log("url akhir: %s" % page.url[:140])
        try:
            page.goto(BASE + "/", wait_until="domcontentloaded",
                      timeout=25000)
            page.wait_for_timeout(4500)
            t = str(ev(page, "() => document.body.innerText.slice(0,600)"))
            log("setelah kembali: %r" % t[:450])
        except Exception as e:
            log("kembali: %s" % str(e)[:100])
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
