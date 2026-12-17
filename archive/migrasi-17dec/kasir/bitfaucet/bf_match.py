#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bf_match.py - pencocok EmojiProof bitfaucet berbasis fitur wajah (dev).

Deteksi komponen gelap (mata/mulut) -> kelompokkan jadi wajah
(2 mata + 1 mulut) -> fitur: warna isi, bentuk mata/mulut, rasio geometri.
Target diekstrak dgn pipeline sama. Skor = jarak fitur ternormalisasi.
"""
import numpy as np
from PIL import Image
from collections import deque


def feature_mask(rgb):
    """Piksel fitur wajah: goresan gelap ATAU merah jenuh (mata hati).
    Merah-saja dibatasi G<100 agar isi oranye/merah muda tak ikut."""
    a = np.asarray(rgb).astype(int)
    L = 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]
    dark = L < 90
    red = (a[:, :, 0] > 150) & (a[:, :, 1] < 100) & \
          (a[:, :, 0] - a[:, :, 1] > 80) & (a[:, :, 0] - a[:, :, 2] > 30)
    return dark | red


def dark_comps(rgb, thr=90, min_n=6):
    a = np.asarray(rgb).astype(int)
    dark = feature_mask(rgb)
    h, w = dark.shape
    seen = np.zeros_like(dark)
    out = []
    for sy in range(h):
        for sx in range(w):
            if dark[sy, sx] and not seen[sy, sx]:
                q = deque([(sy, sx)])
                seen[sy, sx] = True
                pts = []
                while q:
                    y, x = q.popleft()
                    pts.append((y, x))
                    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < h and 0 <= nx < w and dark[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            q.append((ny, nx))
                if len(pts) >= min_n:
                    ys = [p[0] for p in pts]
                    xs = [p[1] for p in pts]
                    bw = max(xs) - min(xs) + 1
                    bh = max(ys) - min(ys) + 1
                    out.append(dict(n=len(pts), x0=min(xs), x1=max(xs),
                                    y0=min(ys), y1=max(ys),
                                    cx=sum(xs) / len(xs), cy=sum(ys) / len(ys),
                                    w=bw, h=bh, fill=len(pts) / (bw * bh),
                                    pts=pts))
    return out, dark


def raster(c, gw, gh):
    """Raster pola komponen ke grid ternormalisasi (bbox-relatif)."""
    g = np.zeros((gh, gw), dtype=np.float64)
    for (y, x) in c["pts"]:
        gy = int((y - c["y0"]) / max(1, c["h"]) * gh)
        gx = int((x - c["x0"]) / max(1, c["w"]) * gw)
        g[min(gh - 1, gy), min(gw - 1, gx)] = 1.0
    return g


def white_frac(rgb, c, pad=3):
    """Fraksi piksel terang (L>200) di bbox mata diperluas: mata-putih ber pupil."""
    a = np.asarray(rgb).astype(int)
    L = 0.299 * a[:, :, 0] + 0.587 * a[:, :, 1] + 0.114 * a[:, :, 2]
    H, W = L.shape
    x0 = max(0, c["x0"] - pad); x1 = min(W, c["x1"] + pad + 1)
    y0 = max(0, c["y0"] - pad); y1 = min(H, c["y1"] + pad + 1)
    sub = L[y0:y1, x0:x1]
    return float((sub > 200).mean()) if sub.size else 0.0


def is_feature(c):
    return c["w"] >= 3 and c["h"] >= 3 and c["fill"] >= 0.15


def find_faces(rgb):
    comps, dark = dark_comps(rgb)
    feats = [c for c in comps if is_feature(c)]
    faces = []
    used = set()
    # mulut = kandidat dengan pasangan mata di atasnya
    for mi, m in enumerate(feats):
        eyes = []
        for ei, e in enumerate(feats):
            if ei == mi:
                continue
            dy = m["cy"] - e["cy"]
            if 5 <= dy <= 38 and abs(e["cx"] - m["cx"]) <= 30:
                eyes.append((ei, e))
        if len(eyes) < 2:
            continue
        # pilih pasangan mata terbaik: simetris thd cx mulut, y mirip
        best = None
        for a in range(len(eyes)):
            for b in range(a + 1, len(eyes)):
                e1, e2 = eyes[a][1], eyes[b][1]
                if abs(e1["cy"] - e2["cy"]) > 8:
                    continue
                midx = (e1["cx"] + e2["cx"]) / 2
                score = abs(midx - m["cx"]) + abs(e1["cy"] - e2["cy"])
                if best is None or score < best[0]:
                    best = (score, eyes[a][0], eyes[b][0], e1, e2)
        if best is None:
            continue
        _, i1, i2, e1, e2 = best
        if mi in used or i1 in used or i2 in used:
            continue
        used.update([mi, i1, i2])
        ecx = (e1["cx"] + e2["cx"]) / 2
        ecy = (e1["cy"] + e2["cy"]) / 2
        cx = m["cx"]
        cy = (m["cy"] + ecy) / 2
        # warna isi: median piksel non-gelap dlm elips wajah
        span = abs(e2["cx"] - e1["cx"])
        R = max(14.0, span * 0.95, m["w"] * 0.85)
        a = np.asarray(rgb).astype(int)
        H, W = dark.shape
        x0 = max(0, int(cx - R)); x1 = min(W, int(cx + R) + 1)
        y0 = max(0, int(cy - R)); y1 = min(H, int(cy + R) + 1)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        inside = ((xx - cx) / R) ** 2 + ((yy - cy) / R) ** 2 <= 1.0
        sub_dark = dark[y0:y1, x0:x1]
        sel = inside & (~sub_dark)
        if sel.sum() < 20:
            sel = inside
        pix = a[y0:y1, x0:x1][sel]
        med = tuple(float(np.median(pix[:, c])) for c in range(3)) if len(pix) else (0, 0, 0)
        gap = m["cy"] - ecy
        faces.append(dict(
            cx=cx, cy=cy, mouth_c=(m["cx"], m["cy"]), eyes_c=(ecx, ecy),
            color=med,
            eye_w=(e1["w"] + e2["w"]) / 2, eye_h=(e1["h"] + e2["h"]) / 2,
            eye_fill=(e1["fill"] + e2["fill"]) / 2,
            eye_asym=abs(e1["w"] - e2["w"]) + abs(e1["h"] - e2["h"]),
            eye_pat=(raster(e1, 8, 8) + raster(e2, 8, 8)) / 2.0,
            eye_white=(white_frac(rgb, e1) + white_frac(rgb, e2)) / 2.0,
            mouth_pat=raster(m, 16, 10),
            mouth_w=m["w"], mouth_h=m["h"], mouth_fill=m["fill"],
            gap=gap, span=span,
            r_gap_mw=gap / max(1.0, m["w"]),
            r_span_mw=span / max(1.0, m["w"]),
            r_mouth_ar=m["h"] / max(1.0, m["w"]),
            r_eye_ar=((e1["h"] + e2["h"]) / 2) / max(1.0, (e1["w"] + e2["w"]) / 2),
        ))
    return faces


def score_pair(t, f):
    """Jarak fitur (makin kecil makin cocok)."""
    cd = sum((a - b) ** 2 for a, b in zip(t["color"], f["color"])) ** 0.5 / 255.0
    s = 0.0
    s += cd * 3.0
    s += abs(t["r_gap_mw"] - f["r_gap_mw"]) * 1.2
    s += abs(t["r_span_mw"] - f["r_span_mw"]) * 1.2
    s += abs(t["r_mouth_ar"] - f["r_mouth_ar"]) * 1.5
    s += abs(t["mouth_fill"] - f["mouth_fill"]) * 1.0
    s += abs(t["r_eye_ar"] - f["r_eye_ar"]) * 1.0
    s += abs(t["eye_fill"] - f["eye_fill"]) * 0.8
    s += abs(t["mouth_w"] - f["mouth_w"]) / 30.0
    s += abs(t["eye_asym"] - f["eye_asym"]) / 10.0
    # pola piksel ternormalisasi: mulut & mata harus bergaya sama
    s += float(np.abs(t["mouth_pat"] - f["mouth_pat"]).mean()) * 2.2
    s += float(np.abs(t["eye_pat"] - f["eye_pat"]).mean()) * 1.4
    s += abs(t["eye_white"] - f["eye_white"]) * 1.2
    return s, cd


def disc_crop(rgb, face, size=48):
    """Crop lingkaran wajah (segmentasi warna isi) -> (crop_gray, bbox) atau None."""
    a = np.asarray(rgb).astype(int)
    cx, cy = face["cx"], face["cy"]
    R = int(max(30, face["span"] * 1.15, face["mouth_w"] * 1.25))
    x0 = max(0, int(cx - R)); x1 = min(a.shape[1], int(cx + R) + 1)
    y0 = max(0, int(cy - R)); y1 = min(a.shape[0], int(cy + R) + 1)
    col = np.array(face["color"], dtype=float)
    sub = a[y0:y1, x0:x1].astype(float)
    dist = np.sqrt(((sub - col) ** 2).sum(axis=2))
    mask = dist < 70
    h, w = mask.shape
    seen = np.zeros_like(mask)
    best = None
    for sy in range(h):
        for sx in range(w):
            if mask[sy, sx] and not seen[sy, sx]:
                q = deque([(sy, sx)])
                seen[sy, sx] = True
                pts = []
                while q:
                    y, x = q.popleft()
                    pts.append((y, x))
                    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            q.append((ny, nx))
                if best is None or len(pts) > len(best):
                    best = pts
    if not best or len(best) < 100:
        return None
    xs = [p[1] + x0 for p in best]
    ys = [p[0] + y0 for p in best]
    bx0, bx1 = min(xs), max(xs)
    by0, by1 = min(ys), max(ys)
    # pusat & radius dari bbox segmen
    ccx = (bx0 + bx1) / 2.0
    ccy = (by0 + by1) / 2.0
    r = max(6.0, (bx1 - bx0 + 1) / 2.0, (by1 - by0 + 1) / 2.0)
    pad = int(r * 1.12)
    Limg = Image.fromarray(np.asarray(rgb.convert("L")))
    crop = Limg.crop((max(0, int(ccx - pad)), max(0, int(ccy - pad)),
                      int(ccx + pad) + 1, int(ccy + pad) + 1))
    crop = crop.resize((size, size), Image.LANCZOS)
    return np.asarray(crop).astype(np.float64), (ccx, ccy, r)


def disc_ncc(crop_a, crop_b):
    """Masked NCC antar dua crop wajah 48x48 (masker lingkaran tengah)."""
    n = crop_a.shape[0]
    yy, xx = np.mgrid[0:n, 0:n]
    c = (n - 1) / 2.0
    m = ((xx - c) ** 2 + (yy - c) ** 2) <= (n * 0.46) ** 2
    a = crop_a[m]; b = crop_b[m]
    a = a - a.mean(); b = b - b.mean()
    den = (np.sqrt((a ** 2).sum()) * np.sqrt((b ** 2).sum()))
    if den < 1e-9:
        return 0.0
    return float((a * b).sum() / den)


def rank_faces(scene, tgt):
    """Ranking kandidat wajah: skor fitur + pola + rasio ternormalisasi
    diameter lingkaran. Return (ranked, tfaces) ranked=[(score, cd, face, ncc)]"""
    tfaces = find_faces(tgt)
    faces = find_faces(scene)
    if not tfaces or not faces:
        return [], tfaces
    t = tfaces[0]
    tdisc = disc_crop(tgt, t)
    tr = tdisc[1][2] if tdisc else 20.0
    ranked = []
    for f in faces:
        s, cd = score_pair(t, f)
        fdisc = disc_crop(scene, f)
        ncc = -1.0
        if fdisc:
            fr = fdisc[1][2]
            f["disc_center"] = fdisc[1]
            f["disc_r"] = fr
            # rasio ternormalisasi diameter (skala target vs scene beda)
            s += abs(t["mouth_w"] / (2 * tr) - f["mouth_w"] / (2 * fr)) * 3.0
            s += abs(t["mouth_h"] / (2 * tr) - f["mouth_h"] / (2 * fr)) * 3.0
            s += abs(t["gap"] / (2 * tr) - f["gap"] / (2 * fr)) * 2.0
            s += abs(t["span"] / (2 * tr) - f["span"] / (2 * fr)) * 2.0
            s += abs(t["eye_w"] / (2 * tr) - f["eye_w"] / (2 * fr)) * 2.0
            s += abs(t["eye_h"] / (2 * tr) - f["eye_h"] / (2 * fr)) * 2.0
            ncc = disc_ncc(tdisc[0], fdisc[0]) if tdisc else -1.0
            s += max(0.0, 1.0 - ncc) * 1.0  # bobot kecil: NCC noisy
        ranked.append((s, cd, f, ncc))
    ranked.sort(key=lambda z: z[0])
    return ranked, tfaces


def solve(img_path, target_path, verbose=True):
    scene = Image.open(img_path).convert("RGB")
    tgt = Image.open(target_path).convert("RGB")
    tfaces = find_faces(tgt)
    faces = find_faces(scene)
    if verbose:
        print("target faces:", len(tfaces), "scene faces:", len(faces))
    if not tfaces or not faces:
        return None, faces, tfaces
    t = tfaces[0]
    tdisc = disc_crop(tgt, t)
    ranked = []
    for f in faces:
        s, cd = score_pair(t, f)
        ncc = -1.0
        fdisc = disc_crop(scene, f)
        if tdisc and fdisc:
            ncc = disc_ncc(tdisc[0], fdisc[0])
            f["disc_center"] = fdisc[1]
            s = s + (1.0 - ncc) * 4.0
        ranked.append((s, cd, f, ncc))
    ranked.sort(key=lambda z: z[0])
    if verbose:
        print("target feat: color=%s mw=%d mh=%d mfill=%.2f gap/mw=%.2f span/mw=%.2f eye_ar=%.2f" %
              (t["color"], t["mouth_w"], t["mouth_h"], t["mouth_fill"],
               t["r_gap_mw"], t["r_span_mw"], t["r_eye_ar"]))
        for s, cd, f, ncc in ranked:
            dc = f.get("disc_center")
            dcs = (" disc=(%.0f,%.0f,r%.0f)" % dc) if dc else ""
            print("  score=%.3f ncc=%.3f cd=%.3f center=(%.0f,%.0f) color=%s mw=%d mh=%d mfill=%.2f gap/mw=%.2f span/mw=%.2f eye_ar=%.2f%s" %
                  (s, ncc, cd, f["cx"], f["cy"], f["color"], f["mouth_w"], f["mouth_h"],
                   f["mouth_fill"], f["r_gap_mw"], f["r_span_mw"], f["r_eye_ar"], dcs))
    return ranked, faces, tfaces


if __name__ == "__main__":
    import sys
    solve(sys.argv[1], sys.argv[2])
