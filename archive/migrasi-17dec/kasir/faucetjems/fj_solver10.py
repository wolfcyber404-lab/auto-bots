#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_solver10.py - AdsLab solver v10 (perbaikan v9, uji offline lulus).

Hasil uji offline v9 pada s9_cap_live.png GAGAL:
  - chr '9' -> None  (OCR komponen = '39', match v9 ketat/sama persis)
  - emoji skor 0.082 < ambang 0.15 -> PILIHAN cuma 1 dari 3

Perbaikan v10:
  1. match_chr: exact dulu, lalu SUBSTRING ('9' in '39'), pilih OCR terpendek.
  2. Kandidat emoji TIDAK menyertakan komponen yang OCR-nya huruf/angka sukses.
  3. Skor emoji = IoU siluet (bbox-normalisasi) antara TEMPLATE instruksi
     (segmen 'then' ke-3, non-putih, dibersihkan dari kutip/garis bawah)
     dgn siluet KANDIDAT: komponen putih gagal-OCR (wajah emoji putih)
     + komponen colorful. (Pendekatan tinta-per-sel v10a bocor kena
     noise bg ungu -> diganti.)
  4. Ambang: best>=0.12, atau best>=0.08 && best>=1.3*runner-up.

Urutan wajib instruksi: "Click big ones 'X', then 'Y', then 'Z'" (3 target).
--exec = klik, tanpa --exec = dry-run. annotated.png.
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
    line = time.strftime("%H:%M:%S") + " " + str(m)
    # console Windows cp1252 bisa gagal utk hasil OCR CJK -> replace
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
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


def cell_rect(c, r):
    """-> (x0,y0,x1,y1) pixel sel grid (kolom 100px, baris 26..63/63..100)."""
    return (c * 100, 26 if r == 0 else 63, c * 100 + 100, 63 if r == 0 else 100)


def hsv_hist(rgb):
    import numpy as np
    a = rgb.astype(float) / 255.0
    mx = a.max(axis=2)
    mn = a.min(axis=2)
    diff = mx - mn
    s = np.where(mx > 0, diff / np.maximum(mx, 1e-6), 0)
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    m = diff > 1e-6
    hr = ((g - b) / np.maximum(diff, 1e-6)) % 6
    hg = (b - r) / np.maximum(diff, 1e-6) + 2
    hb = (r - g) / np.maximum(diff, 1e-6) + 4
    h = np.where(m, np.where(mx == r, hr, np.where(mx == g, hg, hb)), 0)
    h = (h % 6) * 60
    hi = np.clip((h / 360.0 * 16).astype(int), 0, 15)
    si = np.clip((s * 8).astype(int), 0, 7)
    hist = np.zeros(128)
    np.add.at(hist, (hi * 8 + si).ravel(), 1)
    tot = hist.sum()
    if tot > 0:
        hist /= tot
    return hist


def ink_mask(rgb, dark_max=115, max_sat=0.55):
    """Mask 'tinta' = piksel GELAP + RENDAH saturasi + BUKAN ungu latar.
    - s <= max_sat membuang warna jenuh (bintang kuning, daun hijau,
      maroon); hue ungu 245..325 dibuang walau s-nya rendah (bg ungu
      tua s~0.36 lolos filter saturasi -> wajib dicek hue).
    - putih (huruf/swirl) lolos krn lum tinggi.
    -> tinta grid praktis = kacamata/outline emoji gelap saja."""
    import numpy as np
    a = np.asarray(rgb).astype(int)
    if a.ndim != 3:
        return a < dark_max
    lum = 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]
    mxv = a.max(axis=2)
    mnv = a.min(axis=2)
    diff = mxv - mnv
    s = np.where(mxv > 0, diff / np.maximum(mxv, 1), 0)
    r_, g_, b_ = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    hr = ((g_ - b_) / np.maximum(diff, 1)) % 6
    hg = (b_ - r_) / np.maximum(diff, 1) + 2
    hb = (r_ - g_) / np.maximum(diff, 1) + 4
    h = np.where(mxv == r_, hr, np.where(mxv == g_, hg, hb))
    h = np.where(diff > 1e-6, (h % 6) * 60, 0)
    purple = (h >= 245) & (h <= 325) & (s > 0.15)
    return (lum < dark_max) & (s <= max_sat) & ~purple


def clean_template_ink(ink):
    """Bersihkan mask tinta template instruksi:
    - buang garis bawah strip (y0 >= 23) & goresan tipis (wdt <= 2:
      tanda kutip), lalu ambil grup komponen TERKANAN (emoji di ujung
      instruksi "...then 'EMOJI'"); sisa huruf 'then' di kiri ikut
      terbuang. Fallback: mask mentah bila seleksi kosong."""
    import numpy as np
    comps = components(ink)
    if not comps:
        return ink
    keep = [c for c in comps
            if c["y0"] < 23 and (c["x1"] - c["x0"]) >= 3]
    if not keep:
        return ink
    xmax = max(c["x1"] for c in keep)
    sel = [c for c in keep if c["x1"] >= xmax - 25]
    if not sel:
        return ink
    out = np.zeros_like(ink)
    for c in sel:
        out[c["y0"]:c["y1"] + 1, c["x0"]:c["x1"] + 1] |= \
            ink[c["y0"]:c["y1"] + 1, c["x0"]:c["x1"] + 1]
    return out


def mask_iou_norm(m1, m2, size=32):
    """IoU dua mask: crop ke bbox masing-masing dulu (posisi/ukuran
    template & sel beda -> normalisasi bentuk, bukan posisi), lalu
    resize ke size x size."""
    import numpy as np
    from PIL import Image
    if m1 is None or m2 is None:
        return 0.0
    if int(m1.sum()) < 10 or int(m2.sum()) < 10:
        return 0.0

    def crop_bbox(m):
        ys, xs = np.nonzero(m)
        return m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]

    a = np.asarray(Image.fromarray((crop_bbox(m1) * 255).astype("uint8"))
                   .resize((size, size), Image.BILINEAR)) > 100
    b = np.asarray(Image.fromarray((crop_bbox(m2) * 255).astype("uint8"))
                   .resize((size, size), Image.BILINEAR)) > 100
    inter = int((a & b).sum())
    union = int((a | b).sum())
    return inter / float(union) if union else 0.0


def ocr_pad(eng, dirpath, img, scale=6, pad_frac=0.45):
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
        return res, ph
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass


def parse_segments(joined, ranges):
    """Split per 'then' -> list (x0,x1,teks_segmen). Fallback None."""
    thens = [m.start() for m in re.finditer(r"then", joined, re.I)]
    if len(thens) < 2:
        return None

    def x_at(pos):
        for s, e, x0, x1 in ranges:
            if s <= pos < e:
                frac = (pos - s) / max(1, e - s)
                return x0 + frac * (x1 - x0)
        return None

    bounds = [0, thens[0], thens[1], len(joined)]
    segs = []
    for i in range(3):
        a = bounds[i] + (4 if i > 0 else 0)
        b = bounds[i + 1]
        xa = 0.0
        if i > 0:
            for s, e, x0, x1 in ranges:
                if s <= thens[i - 1] < e:
                    xa = x1
                    break
        xb = x_at(b)
        if xb is None:
            xb = 300.0
        if xb <= xa + 4:
            xb = min(300.0, xa + 40)
        segs.append((xa, xb, joined[a:b]))
    return segs


def match_chr(val, letters, used):
    """Cocokkan huruf target dgn OCR komponen: exact dulu, lalu substring
    (v9 gagal krn OCR '39' tdk sama persis dgn target '9')."""
    v = (val or "").lower()
    if not v:
        return None
    pool = [c for c in letters
            if c.get("ocr") and c["cell"] not in used]
    for c in pool:
        if c["ocr"].lower() == v:
            return c
    sub = [c for c in pool if v in c["ocr"].lower()]
    if sub:
        sub.sort(key=lambda c: (len(c["ocr"]), -c["area"]))
        return sub[0]
    return None


def analyze(im, eng, dirpath, logfn=log, ann_name="annotated.png"):
    """Semua logika grid -> dict(picks, targets, letters, joined).
    picks = list cell (kolom, baris) sesuai urutan instruksi."""
    from PIL import Image, ImageDraw
    import numpy as np

    arr = np.asarray(im).astype(int)
    R, G, B = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    mxv = arr.max(axis=2)
    mnv = arr.min(axis=2)
    colorful = ((mxv - mnv) > 60) & (mxv > 130)
    white = (R > 195) & (G > 195) & (B > 195)
    white_grid = white.copy()
    white_grid[0:26, :] = False

    # ---- komponen huruf ----
    raw = []
    for c in components(white_grid):
        wdt = c["x1"] - c["x0"] + 1
        hgt = c["y1"] - c["y0"] + 1
        if c["area"] < 60 or wdt < 10 or hgt < 10:
            continue
        if wdt > 60 or hgt > 55:
            continue
        if hgt > 42 and c["y0"] < 63 < c["y1"]:
            for py0, py1 in ((c["y0"], 62), (63, c["y1"])):
                if py1 - py0 + 1 < 8:
                    continue
                p = dict(c)
                p["y0"], p["y1"] = py0, py1
                p["area"] = max(1, int(c["area"] *
                                       (py1 - py0 + 1) / float(hgt)))
                raw.append(p)
        else:
            raw.append(c)
    letters = []
    for c in raw:
        wdt = c["x1"] - c["x0"] + 1
        hgt = c["y1"] - c["y0"] + 1
        if c["area"] / float(wdt * hgt) < 0.20:
            continue
        c["cx"] = (c["x0"] + c["x1"]) / 2.0
        c["cy"] = (c["y0"] + c["y1"]) / 2.0
        c["cell"] = cell_of(c["cx"], c["cy"])
        letters.append(c)
    logfn("huruf: %s" % [(round(c["cx"]), round(c["cy"]),
                          "%dx%d" % (c["x1"] - c["x0"] + 1,
                                     c["y1"] - c["y0"] + 1),
                          c["cell"]) for c in letters])
    for c in letters:
        pad = 3
        x0 = max(0, c["x0"] - pad)
        y0 = max(0, c["y0"] - pad)
        x1 = min(300, c["x1"] + 1 + pad)
        y1 = min(100, c["y1"] + 1 + pad)
        sub = np.where(white_grid[y0:y1, x0:x1], 0, 255).astype("uint8")
        res2, _ = ocr_pad(eng, dirpath, Image.fromarray(sub), scale=6)
        txt = "".join(str(r[1]) for r in (res2 or [])).strip()
        c["ocr"] = txt
        logfn("  comp@%d,%d cell=%s OCR=%r" % (c["cx"], c["cy"],
                                               c["cell"], c["ocr"]))

    # ---- strip OCR -> instruksi ----
    strip = im.crop((0, 0, 300, 26))
    strip_np = np.asarray(strip)
    big = strip.resize((1500, 130), Image.LANCZOS).convert("L")
    tmp = os.path.join(dirpath, "_strip.png")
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
    logfn("INSTR: %r" % joined)
    ranges = []
    pos = 0
    for it in items:
        ranges.append((pos, pos + len(it["t"]), it["x0"], it["x1"]))
        pos += len(it["t"]) + 1

    # ---- 3 segmen via 'then' ----
    segs = parse_segments(joined, ranges)
    targets = []
    if segs:
        for xa, xb, txt in segs:
            clean = re.sub(r"(?i)click|big|ones", " ", txt)
            m = re.search(r"[A-Za-z0-9]{1,2}", clean)
            if m:
                targets.append(("chr", m.group(0), (xa, xb)))
            else:
                targets.append(("emoji", None, (xa, xb)))
        logfn("segmen: %s" % [(k, v, (round(a), round(b)))
                              for k, v, (a, b) in targets])
    else:
        logfn("then < 2 -> fallback quote")
        for m in re.finditer(r"(?<![A-Za-z])([A-Za-z0-9]{1,2})'", joined):
            targets.append(("chr", m.group(1), (0, 300)))
        targets = targets[:3]

    # ---- resolusi 3 target urut ----
    def x_at(pos):
        for s, e, x0, x1 in ranges:
            if s <= pos < e:
                frac = (pos - s) / max(1, e - s)
                return x0 + frac * (x1 - x0)
        return None

    def chr_siluet(val, xa, xb):
        """Fallback saat OCR huruf grid kosong: ambil bentuk huruf target
        dari strip instruksi (tinta gelap di bg putih, crop di sekitar
        posisi huruf di joined) lalu IoU vs mask putih tiap kandidat."""
        def x_at_flex(pos):
            x = x_at(pos)
            if x is not None:
                return x
            # pos bisa jatuh di spasi antar item OCR -> pakai item terdekat
            best, bd = None, 1e9
            for s, e, x0, x1 in ranges:
                d = 0 if s <= pos < e else min(abs(pos - s), abs(pos - e))
                if d < bd:
                    bd = d
                    best = x0 if pos < (s + e) / 2.0 else x1
            return best

        # semua kemunculan val di joined; utamakan yang dalam rentang segmen
        # (rentang segmen bisa meleset -> fallback ke yang pertama valid)
        hits = []
        for m2 in re.finditer(re.escape(val), joined, re.I):
            xp = x_at_flex(m2.start())
            if xp is not None and 0 <= xp <= 300:
                hits.append(xp)
        if not hits:
            logfn("  chr %r siluet: tak ada posisi di joined" % val)
            return None
        pos = None
        for xp in hits:
            if xa - 8 <= xp <= xb + 8:
                pos = xp
                break
        if pos is None:
            pos = hits[0]
        cx0 = max(0, int(pos) - 16)
        cx1 = min(300, int(pos) + 17)
        tm = ink_mask(strip_np[0:26, cx0:cx1])
        comps = [c for c in components(tm) if c["area"] >= 12 and
                 (c["y1"] - c["y0"] + 1) >= 5]
        if not comps:
            return None
        comps.sort(key=lambda c: -c["area"])
        t = np.zeros(tm.shape, dtype=bool)
        c0 = comps[0]
        t[c0["y0"]:c0["y1"] + 1, c0["x0"]:c0["x1"] + 1] = \
            tm[c0["y0"]:c0["y1"] + 1, c0["x0"]:c0["x1"] + 1]
        scored = []
        for c in letters:
            if c["cell"] is None or c["cell"] in used:
                continue
            if c["area"] < 40:
                continue
            mask = np.zeros(white_grid.shape, dtype=bool)
            mask[c["y0"]:c["y1"] + 1, c["x0"]:c["x1"] + 1] = \
                white_grid[c["y0"]:c["y1"] + 1, c["x0"]:c["x1"] + 1]
            if int(mask.sum()) < 30:
                continue
            scored.append((mask_iou_norm(t, mask), c["cell"]))
        scored.sort(reverse=True)
        logfn("  chr %r siluet x[%d..%d] skor: %s" % (
            val, cx0, cx1,
            ["%s iou=%.3f" % (cel, iou) for iou, cel in scored]))
        if not scored:
            return None
        best = scored[0]
        second = scored[1] if len(scored) > 1 else None
        ok = best[0] >= 0.30 or (second is not None and
                                 best[0] >= 0.20 and
                                 best[0] >= 1.35 * second[0])
        if not ok:
            logfn("  chr %r siluet GAGAL AMBANG (%.3f)" % (val, best[0]))
            return None
        return best[1]

    picks = []
    used = set()
    for kind, val, (xa, xb) in targets:
        if len(picks) >= 3:
            break
        if kind == "chr":
            best = match_chr(val, letters, used)
            if best:
                picks.append(best["cell"])
                used.add(best["cell"])
                logfn("  chr %r OCR -> %s" % (val, best["cell"]))
            else:
                cell = chr_siluet(val, xa, xb)
                logfn("  chr %r -> %s (siluet)" % (val, cell))
                if cell and cell not in used:
                    picks.append(cell)
                    used.add(cell)
            continue
        # ---- EMOJI: IoU siluet template (non-putih) vs siluet kandidat ----
        # Kandidat = komponen putih gagal-OCR (wajah emoji putih) +
        # komponen colorful. Tinta-sel lama bocor kena noise bg ungu.
        cx0 = int(max(0, xa))
        cx1 = 300
        if cx1 - cx0 < 8:
            cx0 = max(0, cx1 - 40)

        def silhouette(region):
            tnon = ~((region[:, :, 0] > 225) & (region[:, :, 1] > 225) &
                     (region[:, :, 2] > 225))
            return clean_template_ink(tnon)

        tsil = silhouette(strip_np[0:26, cx0:cx1])
        if int(tsil.sum()) < 10:
            cx0 = max(0, cx1 - 40)
            tsil = silhouette(strip_np[0:26, cx0:cx1])
        logfn("template emoji x[%d..%d] siluet=%d" % (
            cx0, cx1, int(tsil.sum())))
        cands = []
        seen_cells = set()
        for c in letters:
            if c.get("ocr") and c["ocr"].isalnum():
                continue
            if c["cell"] is None or c["cell"] in seen_cells:
                continue
            seen_cells.add(c["cell"])
            mask = np.zeros(white_grid.shape, dtype=bool)
            mask[c["y0"]:c["y1"] + 1, c["x0"]:c["x1"] + 1] = \
                white_grid[c["y0"]:c["y1"] + 1, c["x0"]:c["x1"] + 1]
            if int(mask.sum()) >= 30:
                cands.append((c["cell"], mask, "white"))
        grid_col = colorful.copy()
        grid_col[0:26, :] = False
        for c in components(grid_col):
            wdt = c["x1"] - c["x0"] + 1
            hgt = c["y1"] - c["y0"] + 1
            if c["area"] < 60 or wdt > 80 or hgt > 60:
                continue
            cell = cell_of((c["x0"] + c["x1"]) / 2.0,
                           (c["y0"] + c["y1"]) / 2.0)
            if cell is None or cell in seen_cells:
                continue
            seen_cells.add(cell)
            mask = np.zeros(grid_col.shape, dtype=bool)
            mask[c["y0"]:c["y1"] + 1, c["x0"]:c["x1"] + 1] = True
            cands.append((cell, mask, "color"))
        scored = []
        for cell, mask, kind in cands:
            scored.append((mask_iou_norm(tsil, mask), cell, kind))
        scored.sort(reverse=True)
        logfn("  emoji skor: %s" % [
            "%s %s iou=%.3f" % (cel, kd, iou)
            for iou, cel, kd in scored])
        if scored:
            best = scored[0]
            second = scored[1] if len(scored) > 1 else None
            ok = best[0] >= 0.30 or (second is not None and
                                     best[0] >= 0.20 and
                                     best[0] >= 1.35 * second[0])
            logfn("  emoji -> %s (iou=%.3f%s)" % (
                best[1], best[0], "" if ok else " GAGAL AMBANG"))
            if ok and best[1] not in used:
                picks.append(best[1])
                used.add(best[1])

    logfn("PILIHAN: %s" % picks)

    # ---- annotated ----
    try:
        ann = im.resize((900, 300), Image.LANCZOS)
        dr = ImageDraw.Draw(ann)
        for c in letters:
            x0, y0 = c["x0"] * 3, c["y0"] * 3
            dr.rectangle([x0, y0, c["x1"] * 3, c["y1"] * 3],
                         outline=(0, 200, 255), width=2)
            dr.text((x0 + 2, max(0, y0 - 12)), str(c.get("ocr", "?")),
                    fill=(0, 255, 255))
        for i, (cc, rr) in enumerate(picks):
            x0, y0 = cc * 300, 78 + rr * 111
            dr.rectangle([x0, y0, x0 + 300, y0 + 111],
                         outline=(0, 255, 0), width=4)
            dr.text((x0 + 6, y0 + 6), "#%d" % (i + 1), fill=(0, 255, 0))
        ann.save(os.path.join(dirpath, ann_name))
        logfn("annotated: %s" % ann_name)
    except Exception as e:
        logfn("annotated gagal: %s" % str(e)[:80])

    return {"picks": picks, "targets": targets, "letters": letters,
            "joined": joined}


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
        res = analyze(im, eng, DIR)
        picks = res["picks"]
        if len(picks) < 3:
            log("kurang dari 3 -> batal%s" % ("" if EXEC else " (dry-run)"))
            b.close()
            return
        if not EXEC:
            log("dry-run OK (jalankan dgn --exec utk klik)")
            b.close()
            return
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
