#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""imgmatch.py - pencocok gambar target-vs-opsi (captcha pilih gambar).

Skor = NCC grayscale multi-scale (resize opsi ke ukuran target + sebaliknya)
+ korelasi histogram warna. Return daftar (skor, index) terurut desc.
"""
import io

import numpy as np
from PIL import Image


def _gray(img):
    return np.asarray(img.convert("L")).astype(np.float64)


def _ncc(a, b):
    a = a.ravel(); b = b.ravel()
    a = a - a.mean(); b = b - b.mean()
    den = np.sqrt((a ** 2).sum()) * np.sqrt((b ** 2).sum())
    if den < 1e-9:
        return 0.0
    return float((a * b).sum() / den)


def _hist(img):
    a = np.asarray(img.convert("RGB")).astype(np.float64)
    h = []
    for c in range(3):
        hist, _ = np.histogram(a[:, :, c], bins=16, range=(0, 256), density=True)
        h.append(hist)
    return np.concatenate(h)


def _fg_crop(img, size=96):
    """Crop ke bbox karakter (piksel beda dari warna latar tepi), resize."""
    a = np.asarray(img.convert("RGB")).astype(np.float64)
    h, w = a.shape[:2]
    border = np.concatenate([
        a[0, :, :], a[-1, :, :], a[:, 0, :], a[:, -1, :]], axis=0)
    bg = np.median(border, axis=0)
    dist = np.sqrt(((a - bg) ** 2).sum(axis=2))
    mask = dist > 28
    ys, xs = np.where(mask)
    if len(xs) < 50:
        return img.convert("RGB").resize((size, size), Image.LANCZOS), mask
    x0, x1 = xs.min(), xs.max()
    y0, y1 = ys.min(), ys.max()
    pad = int(0.06 * max(x1 - x0, y1 - y0)) + 2
    x0 = max(0, x0 - pad); y0 = max(0, y0 - pad)
    x1 = min(w - 1, x1 + pad); y1 = min(h - 1, y1 + pad)
    crop = Image.fromarray(a[y0:y1 + 1, x0:x1 + 1].astype(np.uint8))
    return crop.resize((size, size), Image.LANCZOS), mask


def _fg_hist(img):
    a = np.asarray(img.convert("RGB")).astype(np.float64)
    h, w = a.shape[:2]
    border = np.concatenate([
        a[0, :, :], a[-1, :, :], a[:, 0, :], a[:, -1, :]], axis=0)
    bg = np.median(border, axis=0)
    dist = np.sqrt(((a - bg) ** 2).sum(axis=2))
    px = a[dist > 28]
    if len(px) < 50:
        px = a.reshape(-1, 3)
    out = []
    for c in range(3):
        hist, _ = np.histogram(px[:, c], bins=16, range=(0, 256), density=True)
        out.append(hist)
    return np.concatenate(out)


def match2(target_img, option_imgs):
    """Pencocok karakter: crop bbox karakter + NCC masked + hist fg."""
    tcrop, _ = _fg_crop(target_img.convert("RGB"))
    th = _fg_hist(target_img.convert("RGB"))
    tg = _gray(tcrop)
    out = []
    for i, opt in enumerate(option_imgs):
        o = opt.convert("RGB")
        ocrop, _ = _fg_crop(o)
        n = _ncc(tg, _gray(ocrop))
        oh = _fg_hist(o)
        hc = float(np.corrcoef(th, oh)[0, 1]) if np.std(oh) > 0 else 0.0
        # aspect bbox karakter
        def aspect(im):
            a = np.asarray(im).astype(np.float64)
            border = np.concatenate([a[0, :, :], a[-1, :, :], a[:, 0, :], a[:, -1, :]], axis=0)
            bg = np.median(border, axis=0)
            m = np.sqrt(((a - bg) ** 2).sum(axis=2)) > 28
            ys, xs = np.where(m)
            return (xs.max() - xs.min() + 1) / max(1, ys.max() - ys.min() + 1)
        ar = 1.0 - min(1.0, abs(aspect(target_img.convert("RGB")) - aspect(o)))
        score = n * 0.5 + max(hc, 0.0) * 0.35 + ar * 0.15
        out.append((score, i, n, hc))
    out.sort(reverse=True)
    return out


def match(target_img, option_imgs):
    """target_img/option_imgs: PIL Image. Return [(score, idx)] desc."""
    tg = target_img.convert("RGB")
    th = _hist(tg)
    out = []
    for i, opt in enumerate(option_imgs):
        o = opt.convert("RGB")
        # NCC opsi diresize ke ukuran target (+ varian skala 0.8)
        n1 = _ncc(_gray(tg), _gray(o.resize(tg.size, Image.LANCZOS)))
        sw = max(8, int(tg.size[0] * 0.8))
        sh = max(8, int(tg.size[1] * 0.8))
        n2 = _ncc(_gray(tg.resize((sw, sh), Image.LANCZOS)),
                  _gray(o.resize((sw, sh), Image.LANCZOS)))
        oh = _hist(o.resize(tg.size, Image.LANCZOS))
        hc = float(np.corrcoef(th, oh)[0, 1]) if np.std(oh) > 0 else 0.0
        score = max(n1, n2) * 0.75 + max(hc, 0.0) * 0.25
        out.append((score, i, n1, hc))
    out.sort(reverse=True)
    return out


def _head_crop(img, size=64, frac=0.42):
    """Crop area kepala: 42% atas bbox karakter."""
    a = np.asarray(img.convert("RGB")).astype(np.float64)
    border = np.concatenate([a[0, :, :], a[-1, :, :], a[:, 0, :], a[:, -1, :]], axis=0)
    bg = np.median(border, axis=0)
    mask = np.sqrt(((a - bg) ** 2).sum(axis=2)) > 28
    ys, xs = np.where(mask)
    if len(xs) < 50:
        return img.convert("RGB").resize((size, size), Image.LANCZOS)
    y0, y1 = ys.min(), ys.max()
    x0, x1 = xs.min(), xs.max()
    yh = y0 + int((y1 - y0 + 1) * frac)
    crop = Image.fromarray(a[y0:yh + 1, x0:x1 + 1].astype(np.uint8))
    return crop.resize((size, size), Image.LANCZOS)


def match3(target_img, option_imgs):
    """Kombinasi: hist kepala (identitas warna) + NCC kepala + hist/NCC badan."""
    t = target_img.convert("RGB")
    thead_img = _head_crop(t)
    thead = _gray(thead_img)
    th_head = _fg_hist(thead_img)
    th = _fg_hist(t)
    tbd, _ = _fg_crop(t)
    tg = _gray(tbd)
    out = []
    for i, opt in enumerate(option_imgs):
        o = opt.convert("RGB")
        ohead_img = _head_crop(o)
        hn = _ncc(thead, _gray(ohead_img))
        hh = float(np.corrcoef(th_head, _fg_hist(ohead_img))[0, 1])
        oh = _fg_hist(o)
        hc = float(np.corrcoef(th, oh)[0, 1]) if np.std(oh) > 0 else 0.0
        oc, _ = _fg_crop(o)
        bn = _ncc(tg, _gray(oc))
        score = hh * 0.45 + hn * 0.25 + max(hc, 0.0) * 0.15 + bn * 0.15
        out.append((score, i, hn, hc))
    out.sort(reverse=True)
    return out


def load(b):
    return Image.open(io.BytesIO(b)).convert("RGB")
