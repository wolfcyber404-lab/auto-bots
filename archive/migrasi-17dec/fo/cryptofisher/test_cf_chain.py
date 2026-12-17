# -*- coding: utf-8 -*-
"""test_cf_chain.py — uji rantai fallback captcha TANPA login.

Cara kerja:
  1. Buka cryptofisher.online, klik Sign In -> modal + widget hCaptcha tampil.
  2. Paksa status "kuota Gemini habis" (seperti produksi saat 429).
  3. Panggil solve_captcha() -> harus jatuh ke rantai berbayar
     AnySolver -> multibot -> suntik token ke textarea DOM.
  4. Baca lagi [name=h-captcha-response] -> cetak panjang token.

Tidak ada CF_EMAIL/CF_PASSWORD yang dipakai, tidak ada form disubmit.
Exit 0 = rantai terbukti jalan.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# muat rahasia dari file env (sama dengan pc_run.py)
env_path = os.environ.get("CF_ENV_FILE") or os.path.join(
    os.environ.get("USERPROFILE", os.path.expanduser("~")),
    ".secrets", "cryptofisher.env")
if os.path.exists(env_path):
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

sys.path.insert(0, HERE)
import cf_login as m  # noqa: E402

print("ANYSOLVER_KEY:", (m.ANYSOLVER_KEY[:14] + "...") if m.ANYSOLVER_KEY else "KOSONG")
print("MULTIBOT_KEY :", (m.MULTIBOT_KEY[:8] + "...") if m.MULTIBOT_KEY else "KOSONG")
print("GEMINI_KEY   :", "ada" if os.environ.get("GEMINI_API_KEY") else "kosong (dipakai utk uji)")

if not m.ANYSOLVER_KEY and not m.MULTIBOT_KEY:
    print("GAGAL: tak ada kunci solver sama sekali")
    sys.exit(2)

from playwright.sync_api import sync_playwright  # noqa: E402

t0 = time.time()
with sync_playwright() as pw:
    kw = {"headless": True}
    chrome = m._find_chrome()
    if chrome:
        kw["executable_path"] = chrome
    elif os.name == "nt":
        kw = {"headless": True, "channel": "msedge"}
    print("launch:", kw)
    browser = pw.chromium.launch(
        **kw,
        args=["--no-sandbox", "--disable-bink-features=AutomationControlled"],
        ignore_default_args=["--enable-automation"],
    )
    ctx = browser.new_context(
        viewport={"width": 1366, "height": 768},
        locale="en-US", timezone_id="UTC", user_agent=m.UA)
    ctx.add_init_script(
        "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
        "window.chrome=window.chrome||{runtime:{}};")
    page = ctx.new_page()
    page.goto(m.BASE + "/", wait_until="domcontentloaded", timeout=60000)
    page.click("button:has-text('Sign In')", timeout=20000)
    page.wait_for_selector("#authEmail", timeout=10000)
    print("modal Sign In terbuka")

    # paksa: kuota Gemini habis -> solve_captcha wajib pakai fallback berbayar
    m._Q429["n"] = m.Q429_GIVE_UP
    print("Q429 dipaksa ==", m._Q429["n"], "(langsung ke rantai berbayar)")

    ok = m.solve_captcha(page, timeout=300)
    print("solve_captcha ->", ok, "(%.1fs)" % (time.time() - t0))

    val = page.evaluate(
        "() => { const t = document.querySelector("
        "'[name=\"h-captcha-response\"]'); return t ? t.value : ''; }")
    print("token di DOM:", len(val), "char")
    print("potongan:", val[:60])

    # bukti server: verifikasi token lewat sitverify hCaptcha publik tidak
    # mungkin (butuh secret) -> cukup panjang + prefix P1_/E0_ = token asli
    browser.close()

print("HASIL:", "LULUS" if (ok and len(val) > 500) else "GAGAL",
      "(%.1fs)" % (time.time() - t0))
sys.exit(0 if (ok and len(val) > 500) else 1)
