#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_solver7.py - AdsLab solver v7 (expectedLength selalu 3).
- hold -> session-info -> unduh captchaUrl (300x100: strip y0..26, grid y26..100)
- TARGET: selalu 3. Parse instruksi:
  * chr: regex (?<![A-Za-z])([A-Za-z0-9]{1,2})' pada teks strip (tahan
    quote hilang) -> x via mapping posisi item OCR
  * emoji: blob warna (saturated & terang) di strip -> x
  -> gabung urut x
- HURUF grid: binarisasi (putih->hitam di putih) + padding putih -> OCR
  seluruh gambar sekali -> box -> petakan pusat ke komponen; fallback
  per-komponen dgn pad putih 40%
- EMOJI grid: komponen warna -> histogram HSV -> skor vs crop emoji strip
- klik via DOM rect tile (opacity>0.5). --exec | dry-run. annotated.png.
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


def hsv_hist(rgb):
    """histogram H(16)xS(8) dinormalisasi dari crop RGB numpy."""
    import numpy as np
    a = rgb.astype(float) / 255.0
    mx = a.max(axis=2)
    mn = a.min(axis=2)
    diff = mx - mn
    s = np.where(mx > 0, diff / np.maximum(mx, 1e-6), 0)
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    h = np.zeros_like(mx)
    m = diff > 1e-6
    hr = ((g - b) / np.maximum(diff, 1e-6)) % 6
    hg = (b - r) / np.maximum(diff, 1e-6) + 2
    hb = (r - g) / np.maximum(diff, 1e-6) + 4
    h = np.where(m, np.where(mx == r, hr, np.where(mx == g, hg, hb)), 0)
    h = (h % 6) * 60  # derajat
    hi = np.clip((h / 360.0 * 16).astype(int), 0, 15)
    si = np.clip((s * 8).astype(int), 0, 7)
    hist = np.zeros(128)
    np.add.at(hist, (hi * 8 + si).ravel(), 1)
    tot = hist.sum()
    if tot > 0:
        hist /= tot
    return hist


def ocr_pad(eng, dirpath, img, scale=6, pad_frac=0.4):
    """OCR dgn padding putih (hindari glyph sentuh tepi)."""
    from PIL import Image
    import numpy as np
    a = np.asarray(img.convert("L"))
    ph = int(max(a.shape) * pad_frac)
    padded = np.full((a.shape[0] + 2 * ph, a.shape[1] + 2 * ph), 255,
                     dtype="uint8")
    padded[ph:ph + a.shape[0], ph:ph + a.shape[1]] = a
    big = Image.fromarray(padded).resize(
        (padded.shape[1] * scale, padded.shape[0] * scale), Image.LANCZOS)
    tmp = os.path.join(dirpath, "_ocr_tmp.png")
    big.save(tmp)
    try:
        res, _ = eng(tmp)
        return res
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass


def main():
    from rapidocr_onnxruntime import RapidOCR
    from PIL import Image, ImageDraw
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
        mx = arr.max(axis=2)
        mn = arr.min(axis=2)
        colorful = ((mx - mn) > 60) & (mx > 140)
        white = (R > 195) & (G > 195) & (B > 195)
        white_grid = white.copy()
        white_grid[0:26, :] = False
        # ---- komponen huruf ----
        letters = []
        for c in components(white_grid):
            wdt = c["x1"] - c["x0"] + 1
            hgt = c["y1"] - c["y0"] + 1
            if c["area"] < 120 or wdt < 10 or hgt < 10:
                continue
            if wdt > 60 or hgt > 55:
                continue
            if c["area"] / float(wdt * hgt) < 0.25:
                continue
            c["cx"] = (c["x0"] + c["x1"]) / 2.0
            c["cy"] = (c["y0"] + c["y1"]) / 2.0
            c["cell"] = cell_of(c["cx"], c["cy"])
            letters.append(c)
        log("huruf: %s" % [(round(c["cx"]), round(c["cy"]),
                            "%dx%d" % (c["x1"] - c["x0"] + 1,
                                       c["y1"] - c["y0"] + 1),
                            c["cell"]) for c in letters])
        # ---- OCR 1: seluruh grid biner ----
        bin_grid = np.where(white_grid, 0, 255).astype("uint8")
        res_all = ocr_pad(eng, DIR, Image.fromarray(bin_grid), scale=5,
                          pad_frac=0.35)
        grid_texts = []
        for box, txt, score in (res_all or []):
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            # koordinat sudah termasuk pad; pad = 0.35*max(74,300)=105
            pad = 0.35 * max(74, 300)
            cx = (sum(xs) / 4) - pad
            cy = (sum(ys) / 4) - pad
            grid_texts.append({"t": str(txt), "cx": cx, "cy": cy,
                               "s": float(score)})
        log("OCR grid: %s" % [(g["t"], round(g["cx"]), round(g["cy"]),
                               round(g["s"], 2)) for g in grid_texts])
        # petakan teks -> komponen terdekat
        for c in letters:
            c["ocr"] = ""
        for g in grid_texts:
            best, bd = None, 1e9
            for c in letters:
                dd = (c["cx"] - g["cx"]) ** 2 + (c["cy"] - g["cy"]) ** 2
                if dd < bd:
                    bd, best = dd, c
            if best is not None and bd < 40 * 40:
                if len(g["t"]) > len(best.get("ocr", "")):
                    best["ocr"] = g["t"]
        # ---- OCR 2 fallback per komponen (pad putih) ----
        for c in letters:
            if c.get("ocr"):
                continue
            pad = 3
            x0 = max(0, c["x0"] - pad)
            y0 = max(0, c["y0"] - pad)
            x1 = min(300, c["x1"] + 1 + pad)
            y1 = min(100, c["y1"] + 1 + pad)
            sub = np.where(white_grid[y0:y1, x0:x1], 0, 255).astype("uint8")
            res2 = ocr_pad(eng, DIR, Image.fromarray(sub), scale=6,
                           pad_frac=0.5)
            txt = "".join(str(r[1]) for r in (res2 or [])).strip()
            c["ocr"] = txt
            log("  fallback comp@%d,%d -> %r" % (c["cx"], c["cy"], txt))
        for c in letters:
            log("  comp@%d,%d cell=%s OCR=%r" % (c["cx"], c["cy"],
                                                 c["cell"], c["ocr"]))
        # ---- strip: instruksi + target ----
        strip = im.crop((0, 0, 300, 26))
        big = strip.resize((1500, 130), Image.LANCZOS).convert("L")
        tmp = os.path.join(DIR, "_strip.png")
        big.save(tmp)
        try:
            res, _ = eng(tmp)
        finally:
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
        joined = " ".join(i["t"] for i in items)
        log("INSTR: %r" % joined)
        # mapping posisi char -> x
        ranges = []
        pos = 0
        for it in items:
            ranges.append((pos, pos + len(it["t"]), it["x0"], it["x1"]))
            pos += len(it["t"]) + 1
        seq = []
        for m in re.finditer(r"(?<![A-Za-z])([A-Za-z0-9]{1,2})'", joined):
            xc = None
            for s, e, x0, x1 in ranges:
                if s <= m.start() < e:
                    frac = (m.start() - s) / max(1, e - s)
                    xc = x0 + frac * (x1 - x0)
                    break
            if xc is None:
                xc = 150.0
            seq.append((xc, "chr", m.group(1)))
        # blob warna strip (emoji)
        strip_col = colorful.copy()
        strip_col[26:, :] = False
        strip_tmpls = [c for c in components(strip_col) if c["area"] >= 25]
        emoji_boxes = []
        for c in strip_tmpls:
            xc = (c["x0"] + c["x1"]) / 2.0
            seq.append((xc, "emoji", c))
            emoji_boxes.append(c)
            log("strip emoji blob: x[%d..%d] area=%d" % (
                c["x0"], c["x1"], c["area"]))
        seq.sort(key=lambda z: z[0])
        log("target seq: %s" % [(round(x), k,
                                 (v if k == "chr" else "blob"))
                                for x, k, v in seq])
        # ---- komponen warna grid (kandidat emoji) ----
        grid_col = colorful.copy()
        grid_col[0:26, :] = False
        cands = []
        for c in components(grid_col):
            wdt = c["x1"] - c["x0"] + 1
            hgt = c["y1"] - c["y0"] + 1
            if c["area"] < 80 or wdt < 8 or hgt < 8:
                continue
            if wdt > 75 or hgt > 60:
                continue
            c["cx"] = (c["x0"] + c["x1"]) / 2.0
            c["cy"] = (c["y0"] + c["y1"]) / 2.0
            c["cell"] = cell_of(c["cx"], c["cy"])
            c["hist"] = hsv_hist(arr[c["y0"]:c["y1"] + 1,
                                     c["x0"]:c["x1"] + 1])
            cands.append(c)
        log("kandidat warna grid: %s" % [(round(c["cx"]), round(c["cy"]),
                                          c["cell"], c["area"])
                                         for c in cands])
        # histogram emoji strip
        tmpl_hists = []
        for tc in emoji_boxes:
            crop = arr[tc["y0"]:tc["y1"] + 1, tc["x0"]:tc["x1"] + 1]
            sub_col = colorful[tc["y0"]:tc["y1"] + 1,
                               tc["x0"]:tc["x1"] + 1]
            if sub_col.sum() < 10:
                continue
            tmpl_hists.append(hsv_hist(crop[sub_col]))
        # ---- resolusi 3 target ----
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
                       (len(c["ocr"]) >= 1 and
                            c["ocr"].lower() == val.lower()):
                        if c["area"] > best_s:
                            best, best_s = c, c["area"]
                log("  chr %r -> %s" % (val, best["cell"] if best else None))
                if best:
                    picks.append(best["cell"])
                    used.add(best["cell"])
            else:
                best, best_s = None, -1
                for c in cands:
                    if c["cell"] in used or not tmpl_hists:
                        continue
                    sc = max(float((th * c["hist"]).sum())
                             for th in tmpl_hists)
                    if sc > best_s:
                        best_s, best = sc, c
                log("  emoji -> %s (hist=%.3f)" % (
                    best["cell"] if best else None, best_s))
                if best and best_s > 0.18:
                    picks.append(best["cell"])
                    used.add(best["cell"])
        log("PILIHAN: %s" % picks)
        # ---- annotated ----
        ann = im.resize((900, 300), Image.LANCZOS)
        dr = ImageDraw.Draw(ann)
        for c in letters:
            x0, y0 = c["x0"] * 3, c["y0"] * 3
            dr.rectangle([x0, y0, c["x1"] * 3, c["y1"] * 3],
                         outline=(0, 200, 255), width=2)
            dr.text((x0 + 2, max(0, y0 - 12)), str(c.get("ocr", "?")),
                    fill=(0, 255, 255))
        for c in cands:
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
        # ---- klik ----
        rects = str(ev(page, """() => {
          const els = [...document.querySelectorAll('div.absolute.cursor-pointer')]
            .filter(e => parseFloat(getComputedStyle(e).opacity) > 0.5)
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
        rects.sort(key=lambda z: (round(z[1]), round(z[0])))
        if len(rects) < 6:
            rects = [[533 + c * 97, 433 + r * 38, 97, 38]
                     for r in range(2) for c in range(3)]
        for i, (c, r) in enumerate(picks[:3]):
            idx = r * 3 + c
            if idx >= len(rects):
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
