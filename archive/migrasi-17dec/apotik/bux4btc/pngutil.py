# -*- coding: utf-8 -*-
"""pngutil.py — decode PNG (stdlib murni) + fitur orientasi banner.

Dipakai bux4btc_auto.py untuk menyelesaikan captcha tipe "rotate" dari
mein-ppc.com: server memutar SATU banner iklan, kita tinggal menebak
indeksnya. Tidak butuh Pillow/browser — PNG 8-bit non-interlaced di-
decode langsung dengan zlib (kasus umum untuk banner iklan).

Fitur yang dipakai (semua tanpa ML):
  aspect  = lebar/tinggi bbox konten  -> banner yang dirotasi 90° jadi
            sempit-vertikal (aspect jauh di bawah 1)
  dom     = sudut tepi dominan        -> rotasi 90° bikin tepi panjang
            berubah jadi vertikal
  tilt    = kemiringan kecil (±25°)   -> rotasi beberapa derajat
"""
import struct
import zlib

# --------------------------------------------------------------------------
# decoder PNG
# --------------------------------------------------------------------------


def _png_rgb(path):
    d = open(path, "rb").read()
    if d[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("bukan file PNG")
    pos, idat, plte = 8, b"", None
    w = h = bd = ct = inter = None
    while pos + 8 <= len(d):
        ln, typ = struct.unpack(">I4s", d[pos:pos + 8])
        chunk = d[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            w, h, bd, ct, _comp, _filt, inter = struct.unpack(">IIBBBBB", chunk)
        elif typ == b"PLTE":
            plte = chunk
        elif typ == b"IDAT":
            idat += chunk
        elif typ == b"IEND":
            break
    if w is None:
        raise ValueError("IHDR hilang")
    if inter != 0:
        raise ValueError("PNG interlaced tidak didukung")
    if bd != 8:
        raise ValueError("bit depth %s tidak didukung" % bd)
    chmap = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
    if ct not in chmap:
        raise ValueError("color type %s tidak didukung" % ct)
    ch = chmap[ct]
    raw = zlib.decompress(idat)
    stride = w * ch
    buf = bytearray(h * stride)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        f = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if f == 1:
            for i in range(ch, stride):
                line[i] = (line[i] + line[i - ch]) & 255
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                a = line[i - ch] if i >= ch else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif f == 4:
            for i in range(stride):
                a = line[i - ch] if i >= ch else 0
                b = prev[i]
                c = prev[i - ch] if i >= ch else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                if pa <= pb and pa <= pc:
                    pr = a
                elif pb <= pc:
                    pr = b
                else:
                    pr = c
                line[i] = (line[i] + pr) & 255
        elif f != 0:
            raise ValueError("filter %s tidak dikenal" % f)
        buf[y * stride:(y + 1) * stride] = line
        prev = line

    n = w * h
    if ct == 2:
        return w, h, bytes(buf)
    rgb = bytearray(n * 3)
    if ct == 6:
        for i in range(n):
            rgb[i * 3:i * 3 + 3] = buf[i * 4:i * 4 + 3]
    elif ct == 0:
        for i in range(n):
            g = buf[i]
            rgb[i * 3] = rgb[i * 3 + 1] = rgb[i * 3 + 2] = g
    elif ct == 4:
        for i in range(n):
            g = buf[i * 2]
            rgb[i * 3] = rgb[i * 3 + 1] = rgb[i * 3 + 2] = g
    elif ct == 3:
        if not plte:
            raise ValueError("PNG palette tanpa PLTE")
        for i in range(n):
            j = buf[i] * 3
            rgb[i * 3:i * 3 + 3] = plte[j:j + 3]
    return w, h, bytes(rgb)


def load_rgb(path):
    """-> (w, h, bytes RGB). Coba Pillow dulu, fallback decoder stdlib."""
    try:
        from PIL import Image  # noqa: PLC0415
        im = Image.open(path).convert("RGB")
        return im.size[0], im.size[1], im.tobytes()
    except Exception:
        return _png_rgb(path)


# --------------------------------------------------------------------------
# fitur orientasi
# --------------------------------------------------------------------------

MAX_DIM = 300          # gambar dibeser ke <= 300 px supaya cepat
DEG_BINS = 180         # histogram sudut tepi, 1° per bin


def _downscale(w, h, rgb, maxdim=MAX_DIM):
    if max(w, h) <= maxdim:
        return w, h, rgb
    s = max(w, h) / float(maxdim)
    nw, nh = max(1, int(w / s)), max(1, int(h / s))
    out = bytearray(nw * nh * 3)
    for y in range(nh):
        sy = min(h - 1, int(y * s))
        for x in range(nw):
            sx = min(w - 1, int(x * s))
            si = (sy * w + sx) * 3
            di = (y * nw + x) * 3
            out[di:di + 3] = rgb[si:si + 3]
    return nw, nh, bytes(out)


def _gray(w, h, rgb):
    g = [0.0] * (w * h)
    for i in range(w * h):
        j = i * 3
        g[i] = 0.299 * rgb[j] + 0.587 * rgb[j + 1] + 0.114 * rgb[j + 2]
    return g


def _content_bbox(w, h, rgb):
    """bbox konten + warna latar (median 4 sisi)."""
    # warna latar = median piksel sepanjang 4 tepi
    samples = []
    for x in range(w):
        samples.append((rgb[x * 3], rgb[x * 3 + 1], rgb[x * 3 + 2]))
        i = ((h - 1) * w + x) * 3
        samples.append((rgb[i], rgb[i + 1], rgb[i + 2]))
    for y in range(h):
        i = (y * w) * 3
        samples.append((rgb[i], rgb[i + 1], rgb[i + 2]))
        i = (y * w + w - 1) * 3
        samples.append((rgb[i], rgb[i + 1], rgb[i + 2]))
    samples.sort()
    bg = samples[len(samples) // 2]

    minx, miny, maxx, maxy = w, h, -1, -1
    fill = 0
    for y in range(h):
        base = y * w * 3
        for x in range(w):
            i = base + x * 3
            if (abs(rgb[i] - bg[0]) + abs(rgb[i + 1] - bg[1]) +
                    abs(rgb[i + 2] - bg[2])) > 40:
                fill += 1
                if x < minx:
                    minx = x
                if x > maxx:
                    maxx = x
                if y < miny:
                    miny = y
                if y > maxy:
                    maxy = y
    if maxx < 0:
        return dict(fill=0.0, bw=0, bh=0, aspect=0.0)
    bw, bh = maxx - minx + 1, maxy - miny + 1
    return dict(fill=fill / float(w * h), bw=bw, bh=bh,
                aspect=bw / float(max(bh, 1)))


def _edge_angles(w, h, gray):
    """Histogram arah tepi (derajat, rentang -90..90) berbobot gradien."""
    mags, angs = [], []
    for y in range(1, h - 1):
        row = y * w
        for x in range(1, w - 1):
            i = row + x
            gx = gray[i + 1] - gray[i - 1]
            gy = gray[i + w] - gray[i - w]
            m = (gx * gx + gy * gy) ** 0.5
            if m <= 0:
                continue
            mags.append(m)
            # arah tepi = gradien - 90 derajat
            import math
            a = math.degrees(math.atan2(gy, gx)) - 90.0
            a = (a + 90.0) % 180.0 - 90.0
            angs.append(a)
    if not mags:
        return 0.0, 0.0, []
    order = sorted(range(len(mags)), key=lambda k: mags[k], reverse=True)
    keep = order[:max(20, len(order) // 50)]      # top 2%
    hist = [0.0] * DEG_BINS
    for k in keep:
        a = angs[k]
        b = int((a + 90.0)) % DEG_BINS
        hist[b] += mags[k]
    # haluskan 5 bin
    sm = []
    for i in range(DEG_BINS):
        s = 0.0
        for d in range(-2, 3):
            s += hist[(i + d) % DEG_BINS]
        sm.append(s / 5.0)
    top = max(range(DEG_BINS), key=lambda i: sm[i])
    dom = top - 90.0 + 0.5
    mean = sum(sm) / DEG_BINS
    strength = sm[top] / (mean + 1e-9)
    return dom, strength, sm


def _small_tilt(w, h, gray, span=25.0, step=0.5):
    """Sudut koreksi yang membuat tepi horizontal paling tajam.

    Mengukur energi gradien vertikal (garis horizontal) setelah gambar
    diputar -/+ span. Puncaknya = kemiringan asli teks/tepi banner.
    """
    import math
    best_th, best_v = 0.0, -1.0
    # rotasi piksel bilinear (cukup kasar — yang penting relatif)
    cx, cy = w / 2.0, h / 2.0
    n = int(span / step)
    for k in range(-n, n + 1):
        th = k * step
        rad = math.radians(th)
        ca, sa = math.cos(rad), math.sin(rad)
        tot, cnt = 0.0, 0
        prev_row = None
        # sampel baris demi baris (setiap 2 px) agar cepat
        for y in range(8, h - 8, 2):
            rowsum, used = 0.0, 0
            for x in range(8, w - 8, 4):
                sx = ca * (x - cx) - sa * (y - cy) + cx
                sy = sa * (x - cx) + ca * (y - cy) + cy
                ix, iy = int(sx), int(sy)
                if 0 <= ix < w and 0 <= iy < h:
                    rowsum += gray[iy * w + ix]
                    used += 1
            if used:
                if prev_row is not None:
                    tot += abs(rowsum / used - prev_row)
                    cnt += 1
                prev_row = rowsum / used
        v = tot / max(cnt, 1)
        if v > best_v:
            best_v, best_th = v, th
    return -best_th


def features(path):
    """-> dict(fill, bw, bh, aspect, dom, str, tilt) — gagal -> dict(err=..)."""
    try:
        w, h, rgb = load_rgb(path)
        w, h, rgb = _downscale(w, h, rgb)
        gray = _gray(w, h, rgb)
        bb = _content_bbox(w, h, rgb)
        dom, strength, _ = _edge_angles(w, h, gray)
        tilt = _small_tilt(w, h, gray)
        bb.update(dom=dom, str=strength, tilt=tilt, w=w, h=h)
        return bb
    except Exception as e:                       # noqa: BLE001
        return {"err": "%s: %s" % (type(e).__name__, e)}


def rank(paths):
    """Urutkan gambar dari yang paling mungkin dirotasi server.

    -> list of (skor, indeks) terurut menurun.
    """
    rows = []
    for i, p in enumerate(paths):
        rows.append((i, features(p)))

    tilts = [f.get("tilt", 0.0) for _, f in rows if "tilt" in f]
    med = sorted(tilts)[len(tilts) // 2] if tilts else 0.0

    scored = []
    for i, f in rows:
        if "err" in f:
            scored.append((0.0, i))
            continue
        s = 0.0
        asp = f.get("aspect") or 0.0
        # (1) bbox sempit-vertikal -> banner dirotasi 90°
        if 0 < asp < 0.85:
            s += 2.0 + (0.85 - asp) * 3.0
        # (2) tepi dominan vertikal dengan kekuatan besar
        if abs(abs(f.get("dom", 0.0)) - 90.0) <= 12 and f.get("str", 0) >= 12:
            s += 1.5
        # (3) kemiringan kecil yang menyimpang dari kelompok
        dev = abs(f.get("tilt", 0.0) - med)
        if dev >= 0.5:
            s += min(dev, 3.0)
        scored.append((s, i))
    scored.sort(key=lambda t: (-t[0], t[1]))
    return scored


if __name__ == "__main__":
    import sys
    for s, i in rank(sys.argv[1:]):
        print("idx=%d skor=%.2f" % (i, s))
