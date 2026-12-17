#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Uji offline fj_solver10 pada gambar captcha tersimpan (tanpa browser).
Pakai: python fj_test_offline.py [gambar.png]"""
import os
import sys

import fj_solver10 as S
from PIL import Image

DIR = os.path.dirname(os.path.abspath(__file__))
IMG = sys.argv[1] if len(sys.argv) > 1 else os.path.join(DIR, "s9_cap_live.png")

from rapidocr_onnxruntime import RapidOCR
eng = RapidOCR()

im = Image.open(IMG).convert("RGB")
res = S.analyze(im, eng, DIR, logfn=print, ann_name="test_annotated.png")
print("TARGETS:", [(k, v) for k, v, _ in res["targets"]])
print("PILIHAN:", res["picks"])
print("=== SELESAI ===")
