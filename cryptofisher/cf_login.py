#!/usr/bin/env python3
"""Auto-login cryptofisher.online -> PHPSESSID segar.

Login server membutuhkan hCaptcha (action=auth_login). Skrip ini membuka
halaman di Chromium, mengklik checkbox hCaptcha, mengirim form, lalu
mencetak PHPSESSID hasil sesi baru.

Pemakaian (CI):
    CF_EMAIL=... CF_PASSWORD=... python3 cf_login.py
    -> stdout baris terakhir:  PHPSESSID=<nilai>
    Exit 0 = dapat cookie, exit 1 = gagal.

Cookie lama TIDAK dihapus: kalau auto-login gagal, workflow memakai cookie
lama dari Secret.
"""
import json
import os
import re
import sys
import time

BASE = "https://cryptofisher.online"
EMAIL = os.environ.get("CF_EMAIL", "").strip()
PASSWORD = os.environ.get("CF_PASSWORD", "").strip()
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()

# rotasi model (kuota free tier 500/hari PER MODEL)
GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
]
GRID_COLS = 10
GRID_ROWS = 8


def log(msg):
    print(f"{time.strftime('%H:%M:%S')}  {msg}", flush=True)


def _overlay_grid(png_bytes):
    """Grid merah + label kuning (baris A.., kolom 1..) di atas screenshot."""
    import io as _io
    from PIL import Image, ImageDraw
    im = Image.open(_io.BytesIO(png_bytes)).convert("RGB")
    W, H = im.size
    cw, ch = W / GRID_COLS, H / GRID_ROWS
    d = ImageDraw.Draw(im)
    for c in range(GRID_COLS + 1):
        d.line([(c * cw, 0), (c * cw, H)], fill=(255, 0, 0), width=1)
    for r in range(GRID_ROWS + 1):
        d.line([(0, r * ch), (W, r * ch)], fill=(255, 0, 0), width=1)
    for r in range(GRID_ROWS):
        for c in range(GRID_COLS):
            x0, y0 = c * cw + 2, r * ch + 2
            d.rectangle([x0, y0, x0 + 26, y0 + 14], fill=(255, 255, 0))
            d.text((x0 + 3, y0 + 2), f"{chr(65 + r)}{c + 1}", fill=(0, 0, 0))
    out = _io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def _ruler_overlay(img_b64):
    """Gambar penggaris persentase di tepi kiri & atas.

    Model sering MENGABAIKAN instruksi satuan (mengirim piksel dgn skala
    sendiri, mis. 841 utk gambar 500px) -> koordinat salah. Dengan penggaris
    ber-label 0..100 di DALAM gambar, model membaca satuan dari citra.
    -> bytes PNG baru (ukuran sama).
    """
    import io as _io
    from PIL import Image, ImageDraw
    im = Image.open(_io.BytesIO(img_b64)).convert("RGB")
    W, H = im.size
    d = ImageDraw.Draw(im)
    step_x, step_y = W / 10.0, H / 10.0
    for i in range(11):
        x = int(i * step_x)
        y = int(i * step_y)
        # teks persentase (kuning, kontras dgn apa pun)
        d.text((min(x + 2, W - 26), 2), f"{i * 10}", fill=(255, 255, 0))
        d.text((2, min(y + 2, H - 12)), f"{i * 10}", fill=(255, 255, 0))
        d.line([(x, 0), (x, 10)], fill=(255, 0, 0), width=2)
        d.line([(0, y), (10, y)], fill=(255, 0, 0), width=2)
    out = _io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()


def _to_pixels(nums, W, H):
    """Normalisasi jawaban model -> piksel dalam batas gambar.

    Model memakai 3 kemungkinan satuan:
      - persentase 0..100  (diminta)
      - piksel asli        (<= W / H)
      - piksel skala salah (mis. 841 utk gambar 500px) -> HINDARI: kalau
        melebihi batas, jangan dijepit ke pojok (klik jadi meleset ke sudut);
        skalakan proporsional ke batas gambar.
    """
    xs = [n[0] for n in nums]
    ys = [n[1] for n in nums]
    if max(xs) <= 100 and max(ys) <= 100:
        # persentase
        return [(min(max(x * W / 100.0, 0), W - 1),
                 min(max(y * H / 100.0, 0), H - 1)) for x, y in nums]
    if max(xs) <= W and max(ys) <= H:
        return [(min(max(x, 0), W - 1), min(max(y, 0), H - 1))
                for x, y in nums]
    # skala salah -> skalakan proporsional (bukan jepit ke pojok)
    sx = W / max(xs) if max(xs) > 0 else 1.0
    sy = H / max(ys) if max(ys) > 0 else 1.0
    s = min(sx, sy, 1.0)
    return [(min(max(x * s, 0), W - 1), min(max(y * s, 0), H - 1))
            for x, y in nums]


def _ask_gemini(prompt, img_b64, mode, logfn):
    """Minta Gemini koordinat PIKSEL langsung (tanpa grid).

    Grid10x8 terlalu kasar: objek ~70px jatuh di antara pusat sel ->
    klik/drag meleset. Piksel presisi.

    mode='click' -> [[x,y], ...] pusat objek yang harus diklik
    mode='drag'  -> [[(sx,sy),(dx,dy)], ...] pasangan sumber->tujuan
    -> list, atau None kalau gagal total, [] kalau memang kosong.
    """
    import base64 as _b64
    import io as _io
    import urllib.request
    from PIL import Image
    W, H = Image.open(_io.BytesIO(img_b64)).size

    # KOORDINAT: baca dari PENGGARIS ber-label 0..100 di tepi gambar.
    if mode == "drag":
        task = (
            "This is a DRAG-AND-DROP challenge. There are TWO solid movable "
            "shapes (in 'Move' boxes) and TWO glowing outlines in the "
            "picture. Match each solid shape to the outline with the SAME "
            "silhouette (compare the arrangement piece by piece). Return "
            "ONLY a JSON array of exactly two pairs "
            "[[[src_x,src_y],[dst_x,dst_y]], [[src_x,src_y],[dst_x,dst_y]]] "
            "where src = CENTER of a solid shape, dst = CENTER of its "
            "matching outline.")
    else:
        task = (
            "This is a SELECT/CLICK challenge. Click EVERY object that "
            "matches the instruction (one or several). Return ONLY a JSON "
            "array of the CENTER of each matching object. If none match, "
            "return [].")
    text = (
        'Instruction: "%s". A yellow PERCENTAGE RULER (0,10,20 .. 100) is '
        "drawn along the TOP edge (x axis, left=0 right=100) and the LEFT "
        "edge (y axis, top=0 bottom=100) of this image, with red tick marks. "
        "Read coordinates OFF THAT RULER: x = percent from top ruler, "
        "y = percent from left ruler. Answer ONLY a JSON array of numbers "
        "between 0 and 100 with one decimal, e.g. [[35.5,62.0]]. "
        "No explanation, no markdown. %s" % (prompt, task))
    # kirim gambar DENGAN penggaris supaya satuan tak bisa diabaikan
    try:
        img_send = _ruler_overlay(img_b64)
    except Exception as e:
        logfn(f"overlay penggaris gagal: {e}")
        img_send = img_b64

    last_err = None
    # putaran ulang: 503/429 gangguan sementara sering terjadi -> coba lagi
    for rnd in range(4):
        if rnd:
            logfn(f"Gemini putaran ulang {rnd}/3 (503/timeout?) — tunggu 15s")
            time.sleep(15)
        for model in GEMINI_MODELS:
            url = ("https://generativelanguage.googleapis.com/v1beta/models/"
                   f"{model}:generateContent?key={GEMINI_KEY}")
            body = {
                "contents": [{"parts": [
                    {"text": text},
                    {"inline_data": {"mime_type": "image/png",
                                     "data": _b64.b64encode(img_send).decode()}},
                ]}],
                "generationConfig": {"temperature": 0, "maxOutputTokens": 400},
            }
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    data = json.loads(r.read())
                # parts bisa berupa teks berpikir dulu -> gabung SEMUA teks
                txt = " ".join(
                    pt.get("text", "")
                    for pt in data["candidates"][0]["content"].get("parts", [])
                    if pt.get("text"))
                pairs_raw = re.findall(
                    r"(\d{1,4}(?:\.\d+)?)\s*,\s*(\d{1,4}(?:\.\d+)?)", txt)
                nums = [(float(a), float(b)) for a, b in pairs_raw]
                if nums:
                    nums = _to_pixels(nums, W, H)
                    logfn(f"  (gambar {W}x{H}, {len(pairs_raw)} titik)")
                if mode == "drag":
                    if len(nums) >= 2:
                        pairs = [(nums[i], nums[i + 1])
                                 for i in range(0, len(nums) - 1, 2)]
                        logfn(f"Gemini ({mode}/{model}): {pairs}")
                        return pairs
                else:
                    if nums:
                        logfn(f"Gemini ({mode}/{model}): {nums}")
                        return nums
                    if "[]" in txt:
                        logfn("Gemini: tidak ada objek cocok")
                        return []
                last_err = f"tak terbaca: {txt[:180]!r}"
                logfn(f"Gemini balas tak terbaca ({model}): {txt[:220]!r}")
            except Exception as e:
                last_err = f"{model}: {str(e)[:150]}"
                logfn(f"Gemini gagal -> {last_err}")
                time.sleep(2)
    logfn(f"semua model Gemini gagal: {last_err}")
    return None


def _is_drag(prompt):
    """Deteksi tipe challenge dari teks prompt.

    Terbukti bervariasi tiap ronde:
      - "Drag the TWO shapes to their matching outlines"  -> drag
      - "Put the correct piece in the missing spot"       -> drag
      - "Select the item related to sports and games"     -> klik
    """
    p = (prompt or "").lower()
    if re.search(r"\b(select|click|choose|find|tap|identify)\b", p):
        return False
    if re.search(r"\b(drag|put|move|piece|outline|missing)\b", p):
        return True
    return "drag" in p


def solve_challenge(page, logfn):
    """Selesaikan challenge hCaptcha (drag ATAUPUN klik-pilih).

    Tipe bervariasi tiap ronde -> deteksi dari teks prompt.
    -> bool sukses.
    """
    if not GEMINI_KEY:
        logfn("GEMINI_API_KEY kosong — challenge tak bisa diselesaikan")
        return False
    cf = page.frame_locator("iframe[src*='frame=challenge']")
    # canvas baru muncul beberapa detik sesudah iframe kelihatan -> tunggu
    # sabar (dulu timeout 5s sering keburu sebelum challenge selesai gambar).
    cv = cf.locator("canvas").first
    shot = bb = None
    for _ in range(12):
        try:
            if cv.is_visible(timeout=1500):
                bb = cv.bounding_box(timeout=3000)
                shot = cv.screenshot(timeout=6000)
                break
        except Exception:
            pass
        page.wait_for_timeout(1500)
    if not bb or not shot:
        logfn("canvas challenge tak terlihat (screenshot gagal)")
        return False
    try:
        prompt = cf.locator(".challenge-prompt, h2").first.inner_text(
            timeout=3000).strip()
    except Exception:
        prompt = ""
    logfn(f"prompt: {prompt[:90]}")

    # skala gambar -> koordinat halaman (DPR bisa beda)
    import io as _io
    from PIL import Image
    iw, ih = Image.open(_io.BytesIO(shot)).size

    def to_page(px, py):
        return (bb["x"] + px * bb["width"] / iw,
                bb["y"] + py * bb["height"] / ih)

    if _is_drag(prompt):
        pairs = _ask_gemini(prompt, shot, "drag", logfn)
        if not pairs:
            return False
        for src, dst in list(pairs)[:2]:
            sx, sy = to_page(*src)
            dx, dy = to_page(*dst)
            logfn(f"drag ({int(src[0])},{int(src[1])}) -> "
                  f"({int(dst[0])},{int(dst[1])})")
            try:
                page.mouse.move(sx, sy)
                page.wait_for_timeout(350)
                page.mouse.down()
                page.wait_for_timeout(250)
                for i in range(1, 9):
                    page.mouse.move(sx + (dx - sx) * i / 8,
                                    sy + (dy - sy) * i / 8)
                    page.wait_for_timeout(80)
                page.wait_for_timeout(300)
                page.mouse.up()
            except Exception as e:
                logfn(f"drag gagal: {str(e)[:90]}")
                return False
            page.wait_for_timeout(800)
    else:
        pts = _ask_gemini(prompt, shot, "click", logfn)
        if pts is None:
            return False
        if not pts:
            try:
                cf.locator(".skip").first.click(timeout=5000)
                logfn("klik Skip (tak ada objek cocok)")
            except Exception:
                pass
            page.wait_for_timeout(2000)
            return True
        # gabungkan titik yang sangat berdekatan (1 objek = 1 klik)
        picks = []
        for px, py in pts:
            x, y = to_page(px, py)
            if not any(abs(x - qx) < 60 and abs(y - qy) < 60
                       for qx, qy in picks):
                picks.append((x, y))
        for x, y in picks[:6]:
            logfn(f"klik ({int(x - bb['x'])},{int(y - bb['y'])})")
            page.mouse.click(x, y)
            page.wait_for_timeout(450)
    # submit — baca teks dulu: kalau "Skip", seleksi tak ter-register
    try:
        btn = cf.locator(".button-submit")
        if btn.count():
            txt = (btn.first.inner_text(timeout=3000) or "").strip()
            logfn(f"tombol submit: {txt!r}")
            btn.first.click(timeout=5000)
            logfn("tombol submit diklik")
    except Exception as e:
        logfn(f"submit gagal: {str(e)[:80]}")
    page.wait_for_timeout(2500)
    return True


def _find_chrome():
    """Cari binary Chromium/Chrome yang tersedia."""
    import glob
    cands = []
    for pat in (
        os.environ.get("CHROME_PATH", ""),
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
        "/root/.cache/ms-playwright/chromium-*/chrome-linux*/chrome",
        "/root/.cache/ms-playwright/chromium-*/chrome-linux/chrome",
    ):
        if pat:
            cands.extend(glob.glob(pat))
    for c in cands:
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def solve_captcha(page, timeout=300):
    """Klik checkbox hCaptcha; kalau challenge gambar muncul, solve pakai
    Gemini. -> bool."""
    # tunggu iframe hCaptcha muncul
    try:
        page.wait_for_selector("iframe[src*='hcaptcha.com']", timeout=15000)
    except Exception:
        log("iframe hCaptcha tidak muncul")
        return False

    deadline = time.time() + timeout
    clicked = False
    challenges = 0
    MAX_CHALLENGES = 5
    while time.time() < deadline:
        # token sudah ada?
        val = page.evaluate(
            "() => { const t = document.querySelector("
            "'textarea[name=\"h-captcha-response\"], "
            "input[name=\"h-captcha-response\"]');"
            " return t ? t.value : ''; }")
        if val:
            log(f"hCaptcha token terbit ({len(val)} char)")
            return True

        # challenge panel (gambar) BENAR-BENAR tampil? (iframe bframe selalu
        # ada di DOM tapi tersembunyi -> cek visibilitas, bukan keberadaan)
        try:
            chal = page.locator("iframe[title*='hCaptcha challenge']")
            if chal.count() and chal.first.is_visible():
                if challenges < MAX_CHALLENGES:
                    challenges += 1
                    log(f"challenge gambar tampil (percobaan "
                        f"{challenges}/{MAX_CHALLENGES})")
                    if solve_challenge(page, log):
                        clicked = False  # checkbox diklik ulang sesudah verify
                    continue
                else:
                    log(f"challenge melebihi {MAX_CHALLENGES} percobaan")
                    return False
        except Exception:
            pass

        if not clicked:
            try:
                # iframe checkbox = URL mengandung #frame=checkbox
                # (title-nya "Widget containing checkbox for hCaptcha security
                # challenge" — juga mengandung kata "challenge"!)
                cb = (page.frame_locator(
                          "iframe[src*='frame=checkbox']")
                      .locator("#checkbox, .checkbox"))
                cb.first.click(timeout=5000)
                clicked = True
                log("checkbox hCaptcha diklik")
            except Exception as e:
                log(f"klik checkbox: {str(e)[:100]}")
        time.sleep(1)
    log(f"token hCaptcha tidak terbit dalam {timeout}s")
    return False


def main():
    if not EMAIL or not PASSWORD:
        log("CF_EMAIL / CF_PASSWORD kosong")
        return 1

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        log("playwright belum terpasang (pip install playwright)")
        return 1

    chrome = _find_chrome()
    log(f"chrome: {chrome or 'bawaan playwright'}")

    with sync_playwright() as pw:
        kw = {"headless": True}
        if chrome:
            kw["executable_path"] = chrome
        try:
            browser = pw.chromium.launch(
                **kw,
                args=["--no-sandbox", "--disable-blink-features=AutomationControlled",
                      "--enable-unsafe-swiftshader"],
                ignore_default_args=["--enable-automation"],
            )
        except Exception as e:
            log(f"launch gagal: {e}")
            return 1
        ctx = browser.new_context(
            viewport={"width": 1366, "height": 768},
            locale="en-US",
            timezone_id="UTC",
            user_agent=("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"),
        )
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
            "window.chrome=window.chrome||{runtime:{}};")
        page = ctx.new_page()
        try:
            page.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
            # buka modal Sign In
            page.click("button:has-text('Sign In')", timeout=20000)
            page.wait_for_selector("#authEmail", timeout=10000)
            page.fill("#authEmail", EMAIL)
            page.fill("#authPassword", PASSWORD)
            log("form login terisi")

            if not solve_captcha(page):
                browser.close()
                return 1

            # submit
            page.click("#authSubmitBtn", timeout=10000)
            # server: success -> location.reload()
            try:
                page.wait_for_load_state("domcontentloaded", timeout=20000)
            except Exception:
                pass
            time.sleep(2)

            # baca pesan error kalau ada (alert -> dialog)
            cookies = ctx.cookies(BASE)
            phpsess = next((c["value"] for c in cookies
                            if c["name"] == "PHPSESSID"), "")
            if not phpsess:
                log("PHPSESSID tidak ada setelah submit")
                browser.close()
                return 1

            # verifikasi ke server
            import urllib.request
            req = urllib.request.Request(
                BASE + "/ajax.php?action=get_state",
                headers={"X-Requested-With": "XMLHttpRequest",
                         "Referer": BASE + "/",
                         "Cookie": f"PHPSESSID={phpsess}",
                         "User-Agent": page.user_agent})
            try:
                body = urllib.request.urlopen(req, timeout=30).read().decode()
                ok = json.loads(body).get("success", False)
            except Exception as e:
                log(f"verifikasi gagal: {e}")
                ok = False
            if not ok:
                log("get_state gagal dengan cookie baru")
                browser.close()
                return 1

            log("LOGIN OK — cookie baru terverifikasi")
            print(f"PHPSESSID={phpsess}")
            browser.close()
            return 0
        except Exception as e:
            log(f"error: {str(e)[:200]}")
            browser.close()
            return 1


if __name__ == "__main__":
    sys.exit(main())
