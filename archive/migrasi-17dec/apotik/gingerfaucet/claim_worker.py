#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Claim worker — browser Chromium + hCaptcha + Gemini vision.

Dipanggil dari gingerfaucet_auto.py: claim_loop(CFG, _state, _stop, log)

Catatan MODE LENGKAP HEMAT: sakelar fitur (claim/ptc/daily/youtube/game/
upgrade/shortlink/offerwall) ada di gingerfaucet_auto.py (dict MODE).
File ini hanya mesin klaim — interval siklusnya tetap CLAIM_INTERVAL dari
config.env (default 60s), tidak ditambah thread/browser baru.
"""
import base64
import glob
import json
import os
import random
import re
import subprocess
import time

import requests

# --------------------------------------------------------------------------
# Environment
# --------------------------------------------------------------------------
def _ensure_node_env():
    if os.environ.get("PLAYWRIGHT_NODEJS_PATH"):
        return
    import shutil
    for cand in ("/data/data/com.termux/files/usr/bin/node",
                 shutil.which("node")):
        if cand and os.path.exists(cand):
            os.environ["PLAYWRIGHT_NODEJS_PATH"] = cand
            return


def _find_chrome():
    """Cari executable browser. Linux: chromium Playwright.
    Windows: chromium Playwright (AppData) -> Chrome -> Edge -> default."""
    if os.name == "nt":
        import glob as _g
        pats = [
            os.path.expandvars(
                r"%LOCALAPPDATA%\ms-playwright\chromium-*\chrome-win\chrome.exe"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ]
        for p in pats:
            hits = sorted(_g.glob(p))
            if hits:
                return hits[-1]
        return None  # biarkan Playwright pakai browser bundled-nya
    hits = sorted(glob.glob(os.path.expanduser(
        "~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome")))
    if hits:
        return hits[-1]
    raise RuntimeError("chromium tidak ditemukan — jalankan "
                       "`python -m playwright install chromium`")


def _display_alive():
    """Cek apakah X server :99 benar-benar hidup (socket-nya ada)."""
    return os.path.exists("/tmp/.X11-unix/X99")


def _ensure_display(log):
    if os.name == "nt":
        return None  # Windows: tidak ada Xvfb, headed langsung jalan
    if os.environ.get("DISPLAY") and _display_alive():
        return None
    # DISPLAY ter-set tapi Xvfb mati (atau belum ada) -> bersihkan lock basi
    if not _display_alive():
        try:
            os.unlink("/tmp/.X99-lock")
        except FileNotFoundError:
            pass
    xvfb = subprocess.Popen(
        ["Xvfb", ":99", "-screen", "0", "1366x768x24", "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.environ["DISPLAY"] = ":99"
    time.sleep(1.5)
    log(f"Xvfb :99 dipasang (pid {xvfb.pid})")
    return xvfb


STEALTH = r"""
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
window.chrome = window.chrome || {runtime: {}, loadTimes: function(){}, csi: function(){}};
Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
Object.defineProperty(navigator, 'platform', {get: () => 'Win32'});
"""

# --------------------------------------------------------------------------
# Gemini
# --------------------------------------------------------------------------
GEMINI_MODEL = "gemini-3.5-flash-lite"
BASE_DEBUG = "/tmp/gf_dbg"
os.makedirs(BASE_DEBUG, exist_ok=True)

# --------------------------------------------------------------------------
# Rate limiter Gemini (adaptif)
# --------------------------------------------------------------------------
# Bukti dari run 1 jam di Actions: menit dengan <4 panggilan nyaris tak
# pernah kena 429, menit dengan >=6 panggilan gagal rata-rata 8x.
# Karena itu panggilan dijeda minimal GEMINI_GAP_MIN, dan saat kena 429
# jeda dilipatgandakan supaya kuota punya waktu pulih — bukan dipaksa
# terus yang justru memperparah (gagal -> balasan cepat -> makin banyak
# panggilan -> makin banyak gagal).
GEMINI_GAP_MIN = 18.0     # detik minimum antar panggilan (~3,3/menit)
GEMINI_GAP_MAX = 90.0     # detik maksimum saat 429 berturut-turut
_G = {"last": 0.0, "gap": GEMINI_GAP_MIN, "fails": 0}


def _gemini_call(url, body, log, timeout=60):
    """POST ke Gemini dengan jeda adaptif. Return Response atau None."""
    wait = _G["gap"] - (time.time() - _G["last"])
    if wait > 0:
        time.sleep(wait)
    _G["last"] = time.time()
    try:
        r = requests.post(url, json=body, timeout=timeout)
    except requests.RequestException as e:
        log(f"Gemini error jaringan: {e}")
        return None
    if r.status_code == 200:
        if _G["fails"]:
            log(f"Gemini pulih setelah {_G['fails']}x HTTP 429")
        _G["fails"] = 0
        _G["gap"] = max(GEMINI_GAP_MIN, _G["gap"] * 0.9)
        return r
    if r.status_code == 429:
        _G["fails"] += 1
        _G["gap"] = min(GEMINI_GAP_MAX, _G["gap"] * 1.7 + 12)
        log(f"Gemini HTTP 429 (ke-{_G['fails']} berturut) — "
            f"jeda berikutnya {_G['gap']:.0f}s")
        return None
    log(f"Gemini HTTP {r.status_code}: {r.text[:200]}")
    return None


def _gemini_throttled():
    """True bila Gemini menolak 429 berturut-turut — hentikan challenge."""
    return _G["fails"] >= 3


def gemini_pick_tiles(api_key, prompt, img_b64, n_tiles, log):
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{GEMINI_MODEL}:generateContent?key={api_key}")
    body = {
        "contents": [{
            "parts": [
                {"text": (
                    "This is an hCaptcha image challenge with a "
                    f"{n_tiles}-tile grid (row-major, top-left is index 0). "
                    f'The instruction text is: "{prompt}". '
                    "Look at the tiles and return ONLY a JSON array of the "
                    "indexes (0 based) of tiles that match the instruction. "
                    "If none match, return []. No explanation, no markdown."
                )},
                {"inline_data": {"mime_type": "image/png", "data": img_b64}},
            ]
        }],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 256},
    }
    r = _gemini_call(url, body, log, timeout=60)
    if r is None:
        return None
    try:
        txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, ValueError) as e:
        log(f"Gemini respons tak terduga: {e}")
        return None
    m = re.search(r"\[[\d,\s]*\]", txt)
    if not m:
        log(f"Gemini output tak terbaca: {txt[:150]}")
        return None
    try:
        return sorted(set(json.loads(m.group(0))))
    except ValueError:
        return None

def gemini_pick_coords(api_key, prompt, img_b64, log):
    """Challenge canvas: minta pusat [x,y] piksel tiap objek yang cocok."""
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{GEMINI_MODEL}:generateContent?key={api_key}")
    body = {
        "contents": [{
            "parts": [
                {"text": (
                    "This is an hCaptcha challenge image. "
                    f'The instruction text is: "{prompt}". '
                    "The instruction may reference an EXAMPLE object that "
                    "is also visible in this picture (often near the top). "
                    "Find every object in the picture that matches the "
                    "instruction (compare with the example if present). "
                    "Return ONLY a JSON array of [x,y] pixel coordinates "
                    "of the CENTER of each matching object (origin = "
                    "top-left corner of the image). If none match, "
                    "return []. No explanation, no markdown."
                )},
                {"inline_data": {"mime_type": "image/png", "data": img_b64}},
            ]
        }],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 512},
    }
    r = _gemini_call(url, body, log, timeout=60)
    if r is None:
        return None
    try:
        txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, ValueError) as e:
        log(f"Gemini respons tak terduga: {e}")
        return None
    s, e2 = txt.find("["), txt.rfind("]")
    if s == -1 or e2 <= s:
        log(f"Gemini output tak terbaca: {txt[:300]!r}")
        return None
    try:
        v = json.loads(txt[s:e2 + 1])
    except ValueError:
        log(f"Gemini JSON gagal: {txt[:300]!r}")
        return None
    pts = []
    for it in v:
        if isinstance(it, (list, tuple)) and len(it) >= 2:
            try:
                pts.append((int(it[0]), int(it[1])))
            except (TypeError, ValueError):
                pass
    if not pts:
        log(f"Gemini balas kosong: {txt[:300]!r}")
    return pts

GRID_COLS = 10
GRID_ROWS = 8


def _overlay_grid(png_bytes):
    """Gambar grid merah + label kuning (baris A.., kolis 1..) di atas gambar."""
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
            label = f"{chr(65 + r)}{c + 1}"
            x0, y0 = c * cw + 2, r * ch + 2
            d.rectangle([x0, y0, x0 + 26, y0 + 14],
                        fill=(255, 255, 0))
            d.text((x0 + 3, y0 + 2), label, fill=(0, 0, 0))
    out = _io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def gemini_pick_cells(api_key, prompt, img_b64, log):
    """Minta Gemini pilih label sel grid yang memuat objek cocok.

    Return list of (col_idx, row_idx) 0-based, atau None kalau gagal.
    """
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{GEMINI_MODEL}:generateContent?key={api_key}")
    body = {
        "contents": [{
            "parts": [
                {"text": (
                    f'Instruction: "{prompt}". '
                    "A red grid with yellow cell labels is overlaid on this "
                    "hCaptcha image: rows are lettered A-H from top to "
                    "bottom, columns numbered 1-10 from left to right. "
                    "The instruction may reference an EXAMPLE object that "
                    "is also visible in the picture (often near the top). "
                    "Find every object that matches the instruction "
                    "(compare with the example if present). Return ONLY a "
                    "JSON array of the cell labels whose CENTER lies on a "
                    "matching object, e.g. [\"C3\",\"F7\"]. If none match, "
                    "return []. No explanation, no markdown."
                )},
                {"inline_data": {"mime_type": "image/png", "data": img_b64}},
            ]
        }],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 300},
    }
    r = _gemini_call(url, body, log, timeout=90)
    if r is None:
        return None
    try:
        txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, ValueError) as e:
        log(f"Gemini respons tak terduga: {e}")
        return None
    cells = []
    for m in re.finditer(r"\b([A-Ha-h])\s*(\d{1,2})\b", txt):
        row = ord(m.group(1).upper()) - 65
        col = int(m.group(2)) - 1
        if 0 <= row < GRID_ROWS and 0 <= col < GRID_COLS:
            cells.append((col, row))
    if not cells:
        log(f"Gemini sel tak terbaca: {txt[:300]!r}")
        return None
    return sorted(set(cells))


def _cluster_cells(cells):
    """Kelompokkan sel yang bersebelahan (4-neighbor).

    1 objek besar sering menempati 2x2 sel; klik semua pusat sel = klik
    salah di luar objek. Klik 1 titik pusat per klaster = 1 klik/objek.
    Return list of (min_c, min_r, max_c, max_r).
    """
    rest = set(cells)
    out = []
    while rest:
        seed = rest.pop()
        stack, comp = [seed], [seed]
        while stack:
            c, r = stack.pop()
            for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c + dc, r + dr)
                if n in rest:
                    rest.remove(n)
                    stack.append(n)
                    comp.append(n)
        cs = [p[0] for p in comp]
        rs = [p[1] for p in comp]
        out.append((min(cs), min(rs), max(cs), max(rs)))
    return out


def _cluster_center(box, w_css, h_css):
    """Pusat CSS dari bounding box klaster (dalam sel)."""
    c0, r0, c1, r1 = box
    cw = w_css / GRID_COLS
    ch = h_css / GRID_ROWS
    x = (c0 + c1 + 1) / 2 * cw
    y = (r0 + r1 + 1) / 2 * ch
    return x, y

def gemini_pick_drag(api_key, prompt, img_b64, log):
    """Drag challenge: return (src_cell, dst_cell) sebagai (col,row) 0-based.

    Instruksi drag selalu berpasangan: objek yang digerakkan -> tujuan.
    """
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{GEMINI_MODEL}:generateContent?key={api_key}")
    body = {
        "contents": [{
            "parts": [
                {"text": (
                    f'This is a drag-and-drop hCaptcha challenge. '
                    f'Instruction: "{prompt}". '
                    "A red grid with yellow cell labels is overlaid on the "
                    "image: rows lettered A-H top to bottom, columns 1-10 "
                    "left to right. Identify the object that must be "
                    "DRAGGED (the source) and the destination it must be "
                    "dropped onto. Return ONLY a JSON array of exactly two "
                    "cell labels [SOURCE, DESTINATION], e.g. [\"C3\",\"F7\"]. "
                    "No explanation, no markdown."
                )},
                {"inline_data": {"mime_type": "image/png", "data": img_b64}},
            ]
        }],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 200},
    }
    r = _gemini_call(url, body, log, timeout=90)
    if r is None:
        return None
    try:
        txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, ValueError) as e:
        log(f"Gemini respons tak terduga: {e}")
        return None
    cells = []
    for m in re.finditer(r"\b([A-Ha-h])\s*(\d{1,2})\b", txt):
        row = ord(m.group(1).upper()) - 65
        col = int(m.group(2)) - 1
        if 0 <= row < GRID_ROWS and 0 <= col < GRID_COLS:
            cells.append((col, row))
    if len(cells) < 2:
        log(f"Gemini drag tak terbaca: {txt[:300]!r}")
        return None
    return (cells[0], cells[1]), cells


# --------------------------------------------------------------------------
# Claim via browser
# --------------------------------------------------------------------------
class Claimer:
    def __init__(self, cfg, log):
        self.cfg = cfg
        self.log = log
        self.session_cookie = cfg["FAAS_SESSION"]
        self.last_amount = None
        self._xvfb = None
        self._pw = None
        self._browser = None
        self._ctx = None
        self._page = None

    # ---- lifecycle ------------------------------------------------------
    def start(self):
        _ensure_node_env()
        self._xvfb = _ensure_display(self.log)
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._launch()

    def _launch(self):
        exe = _find_chrome()
        self._browser = self._pw.chromium.launch(
            executable_path=exe,
            headless=False,
            args=["--no-sandbox",
                  "--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        self._ctx = self._browser.new_context(
            viewport={"width": 1366, "height": 768},
            locale="en-US",
            timezone_id="Asia/Jakarta",
            user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/133.0.0.0 Safari/537.36"),
        )
        self._ctx.add_init_script(STEALTH)
        self._ctx.add_cookies([{
            "name": "faas_session", "value": self.session_cookie,
            "domain": "gingerfaucet.site", "path": "/",
        }])
        self._page = self._ctx.new_page()

    def stop(self):
        for obj in ("_browser", "_ctx"):
            try:
                if getattr(self, obj):
                    getattr(self, obj).close()
            except Exception:
                pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        try:
            if self._xvfb:
                self._xvfb.terminate()
                # tunggu socket benar-benar hilang (maks 4 dtk) supaya
                # _ensure_display tahu X-nya mati dan start ulang
                for _ in range(20):
                    if not _display_alive():
                        break
                    time.sleep(0.2)
        except Exception:
            pass
        self._xvfb = None

    def relaunch(self):
        self.log("Relaunch browser...")
        try:
            self.stop()
        except Exception:
            pass
        time.sleep(2)
        self.start()

    # ---- helpers --------------------------------------------------------
    def _widget_frame(self, page):
        return page.frame_locator(
            "iframe[title='Widget containing checkbox for hCaptcha security challenge']")

    def _challenge_frame(self, page):
        return page.frame_locator("iframe[title='hCaptcha challenge']")

    def _read_token(self, page):
        try:
            vals = page.eval_on_selector_all(
                "textarea[name=h-captcha-response], input[name=h-captcha-response]",
                "els => els.map(e => e.value)")
            for v in vals:
                if v:
                    return v
        except Exception:
            pass
        return ""

    # ---- challenge solving ----------------------------------------------
    def _inject_token(self, page, tok):
        """Suntik token hCaptcha (hasil TRAWL) ke input yang dibaca form."""
        try:
            page.evaluate(
                """(t) => {
                  let el = document.querySelector('[name=h-captcha-response]');
                  if (!el) {
                    el = document.createElement('textarea');
                    el.name = 'h-captcha-response';
                    el.style.display = 'none';
                    document.body.appendChild(el);
                  }
                  el.value = t;
                  el.dispatchEvent(new Event('input', {bubbles: true}));
                  el.dispatchEvent(new Event('change', {bubbles: true}));
                  return el.value;
                }""", tok)
            return self._read_token(page) == tok
        except Exception:
            return False

    def _trawl_hcaptcha(self, log):
        """Jalur GRATIS & UTAMA: token hCaptcha dibuat TRAWL (port 8191).

        TRAWL membuka gingerfaucet.site sendiri, klik checkbox dan
        menyelesaikan challenge gambar dengan vision Gemini -> token
        terikat sitekey+hostname+IP sehingga sah disuntik ke halaman ini.
        -> token | \"\""""
        import os
        import sys
        here = os.path.dirname(os.path.abspath(__file__))
        for root in (os.path.dirname(here), r"C:\Users\sshuser"):
            if root and os.path.isfile(os.path.join(root, "trawl_captcha.py")):
                if root not in sys.path:
                    sys.path.insert(0, root)
                break
        try:
            import trawl_captcha as tc
        except Exception as e:
            log(f"trawl_captcha tak bisa diimpor: {e}")
            return ""
        log("TRAWL: minta token hCaptcha (gratis)...")
        try:
            # Cookie sesi login ikut dikirim: widget hCaptcha Gingerfaucet
            # hanya render untuk sesi login (terverifikasi: tanpa cookie
            # TRAWL dapat halaman 15657 byte tanpa widget).
            tok = tc.solve_hcaptcha(
                "https://gingerfaucet.site/",
                prep=None, attempts=2, tag="ging",
                cookies=[{"name": "faas_session",
                          "value": self.session_cookie,
                          "domain": "gingerfaucet.site",
                          "path": "/"}])
        except Exception as e:
            log(f"TRAWL error: {type(e).__name__}: {e}")
            return ""
        if not tok:
            log(f"TRAWL gagal: {tc.LAST_ERROR or 'tanpa token'}")
        return tok or ""

    def _solve_challenge(self, page, log):
        """Hadapi challenge (DOM grid ATAU canvas) sampai token."""
        cf = self._challenge_frame(page)
        api_key = self.cfg.get("GEMINI_API_KEY", "")
        for rnd in range(1, 11):
            if _gemini_throttled():
                log(f"Round {rnd:02d}: Gemini dibatasi HTTP 429 berturut — "
                    "berhenti dari challenge ini dulu")
                break
            # tunggu: DOM grid siap ATAU canvas muncul
            kind = None
            for _ in range(25):
                page.wait_for_timeout(1000)
                tok = self._read_token(page)
                if tok:
                    return tok
                try:
                    if cf.locator(".task-grid").count() and \
                       cf.locator(".task").count() >= 4:
                        kind = "dom"
                        break
                    if cf.locator("canvas[role=img]").count():
                        kind = "canvas"
                        break
                except Exception:
                    pass

            if kind is None:
                self._debug_fail(page, cf, rnd, log)
                try:
                    if cf.locator(".skip").count():
                        log("Tak ada konten -> Skip")
                        cf.locator(".skip").first.click(timeout=5000)
                        continue
                except Exception:
                    pass
                continue

            # baca prompt
            prompt = ""
            for sel in (".challenge-prompt", "h2"):
                try:
                    if cf.locator(sel).count():
                        prompt = cf.locator(sel).first.inner_text(
                            timeout=3000).strip()
                        if prompt:
                            break
                except Exception:
                    pass

            if kind == "canvas":
                if re.search(r"\bdrag\b", prompt, re.I):
                    ok = self._solve_drag(page, cf, api_key, prompt,
                                          rnd, log)
                else:
                    ok = self._solve_canvas(page, cf, api_key, prompt,
                                            rnd, log)
                if ok is not True:
                    continue
            else:
                if not self._solve_dom(page, cf, api_key, prompt, rnd, log):
                    continue

            # tunggu hasil: token / challenge baru
            for _ in range(20):
                page.wait_for_timeout(1000)
                tok = self._read_token(page)
                if tok:
                    log(f"Round {rnd:02d}: TOKEN didapat ({len(tok)} char)")
                    return tok
        return self._read_token(page)

    # ---- jalur 1: DOM grid (.task) ------------------------------------
    def _solve_dom(self, page, cf, api_key, prompt, rnd, log):
        try:
            shot = cf.locator(".task-grid").screenshot(timeout=8000)
        except Exception as e:
            log(f"Round {rnd:02d}: screenshot grid gagal: {e}")
            return False
        n_tiles = cf.locator(".task").count()
        picks = None
        if api_key:
            picks = gemini_pick_tiles(api_key, prompt,
                                      base64.b64encode(shot).decode(),
                                      n_tiles, log)
        if picks is None:
            log(f"Round {rnd:02d}: Gemini gagal untuk '{prompt[:60]}'")
            return False
        picks = [i for i in picks if 0 <= i < n_tiles]
        log(f"Round {rnd:02d} [dom]: '{prompt[:70]}' -> tile {picks}")
        if not picks:
            try:
                cf.locator(".skip").first.click(timeout=5000)
            except Exception:
                pass
            return False
        clicked = 0
        for i in picks:
            try:
                tile = cf.locator(f'.task[aria-label="Challenge Image {i+1}"]')
                if tile.count():
                    tile.first.click(timeout=4000)
                    clicked += 1
                    page.wait_for_timeout(random.randint(120, 320))
            except Exception as e:
                log(f"  tile {i} gagal klik: {str(e)[:80]}")
        if clicked == 0:
            return False
        self._click_verify(page, cf)
        return True

    # ---- jalur 2: canvas (koordinat piksel) ----------------------------
    def _solve_canvas(self, page, cf, api_key, prompt, rnd, log):
        # screenshot seluruh area challenge (termasuk contoh/example)
        canvas = cf.locator("canvas[role=img]").first
        try:
            canvas.scroll_into_view_if_needed(timeout=5000)
            page.wait_for_timeout(500)
            view = cf.locator(".challenge-view")
            tgt = view.first if view.count() else canvas
            bb = tgt.bounding_box()
            shot = tgt.screenshot(timeout=8000)
        except Exception as e:
            log(f"Round {rnd:02d}: screenshot challenge gagal: {e}")
            return False
        if not bb:
            log(f"Round {rnd:02d}: bbox challenge kosong")
            return False
        if not api_key:
            log("Gemini key kosong")
            return False
        # simpan asli untuk diagnosa
        try:
            dbg = os.path.join(BASE_DEBUG,
                               f"canvas_r{rnd}_{int(time.time())}.png")
            with open(dbg, "wb") as fh:
                fh.write(shot)
        except Exception:
            pass
        # overlay grid lalu minta Gemini pilih sel
        try:
            grid_b64 = base64.b64encode(_overlay_grid(shot)).decode()
        except Exception as e:
            log(f"Overlay grid gagal: {e}")
            return False
        cells = gemini_pick_cells(api_key, prompt, grid_b64, log)
        if cells is None:
            log(f"Round {rnd:02d}: Gemini gagal untuk '{prompt[:60]}'")
            return False
        # gabungkan sel bersebelahan -> 1 klik per objek
        w_css, h_css = bb["width"], bb["height"]
        boxes = _cluster_cells(cells)
        pts = [_cluster_center(bx, w_css, h_css) for bx in boxes]
        log(f"Round {rnd:02d} [grid {GRID_COLS}x{GRID_ROWS} "
            f"{int(w_css)}x{int(h_css)}]: '{prompt[:60]}' -> "
            f"sel {[chr(65+r)+str(c+1) for c, r in cells]} "
            f"({len(boxes)} objek)")
        if not pts:
            try:
                cf.locator(".skip").first.click(timeout=5000)
            except Exception:
                pass
            return "skip"
        for x, y in pts:
            page.mouse.click(bb["x"] + x, bb["y"] + y)
            page.wait_for_timeout(random.randint(250, 500))
        self._click_verify(page, cf)
        return True

    def _solve_drag(self, page, cf, api_key, prompt, rnd, log):
        """Drag: tarik objek dari sel sumber ke sel tujuan pakai mouse."""
        canvas = cf.locator("canvas[role=img]").first
        try:
            canvas.scroll_into_view_if_needed(timeout=5000)
            page.wait_for_timeout(500)
            view = cf.locator(".challenge-view")
            tgt = view.first if view.count() else canvas
            bb = tgt.bounding_box()
            shot = tgt.screenshot(timeout=8000)
        except Exception as e:
            log(f"Round {rnd:02d} drag: screenshot gagal: {e}")
            return False
        if not bb:
            return False
        if not api_key:
            log("Gemini key kosong")
            return False
        try:
            dbg = os.path.join(BASE_DEBUG,
                               f"drag_r{rnd}_{int(time.time())}.png")
            with open(dbg, "wb") as fh:
                fh.write(shot)
        except Exception:
            pass
        try:
            grid_b64 = base64.b64encode(_overlay_grid(shot)).decode()
        except Exception as e:
            log(f"Overlay grid gagal: {e}")
            return False
        drag_ret = gemini_pick_drag(api_key, prompt, grid_b64, log)
        pair, cells_all = drag_ret if drag_ret else (None, [])
        if pair is None:
            log(f"Round {rnd:02d} drag: Gemini gagal -> Skip")
            try:
                cf.locator(".skip").first.click(timeout=5000)
            except Exception:
                pass
            return "skip"
        # klasterkan sel src & dst (objek bisa menempati >1 sel)
        src_cells, dst_cells = [pair[0]], [pair[1]]
        for c, r in cells_all:
            if abs(c - pair[0][0]) + abs(r - pair[0][1]) <= 1:
                src_cells.append((c, r))
            elif abs(c - pair[1][0]) + abs(r - pair[1][1]) <= 1:
                dst_cells.append((c, r))
        w_css, h_css = bb["width"], bb["height"]
        sbox = _cluster_cells(src_cells)[0]
        dbox = _cluster_cells(dst_cells)[0]
        cx, cy = _cluster_center(sbox, w_css, h_css)
        sx, sy = bb["x"] + cx, bb["y"] + cy
        cx, cy = _cluster_center(dbox, w_css, h_css)
        dx, dy = bb["x"] + cx, bb["y"] + cy
        log(f"Round {rnd:02d} [drag {int(w_css)}x{int(h_css)}]: "
            f"'{prompt[:60]}' -> "
            f"{chr(65+sbox[1])}{sbox[0]+1} => {chr(65+dbox[1])}{dbox[0]+1}")
        try:
            page.mouse.move(sx, sy)
            page.wait_for_timeout(random.randint(250, 450))
            page.mouse.down()
            page.wait_for_timeout(random.randint(150, 300))
            steps = 6
            for i in range(1, steps + 1):
                page.mouse.move(sx + (dx - sx) * i / steps,
                                sy + (dy - sy) * i / steps)
                page.wait_for_timeout(random.randint(50, 110))
            page.wait_for_timeout(random.randint(120, 260))
            page.mouse.up()
        except Exception as e:
            log(f"Round {rnd:02d} drag gagal: {str(e)[:100]}")
            return False
        page.wait_for_timeout(random.randint(600, 1200))
        self._click_verify(page, cf)
        return True

    def _click_verify(self, page, cf):
        page.wait_for_timeout(random.randint(400, 900))
        try:
            btn = cf.locator(".button-submit")
            if btn.count():
                btn.first.click(timeout=5000)
        except Exception as e:
            log(f"Verify gagal: {str(e)[:80]}")

    # ---- debug kegagalan ------------------------------------------------
    def _debug_fail(self, page, cf, rnd, log):
        try:
            n_grid = cf.locator(".task-grid").count()
            n_task = cf.locator(".task").count()
            n_canvas = cf.locator("canvas[role=img]").count()
            n_skip = cf.locator(".skip").count()
            head = ""
            for sel in (".challenge-prompt", "h2", ".challenge-header"):
                if cf.locator(sel).count():
                    head = cf.locator(sel).first.inner_text(
                        timeout=2000).strip()
                    if head:
                        break
            vis = "n/a"
            try:
                vis = str(page.locator(
                    "iframe[title='hCaptcha challenge']").is_visible())
            except Exception:
                pass
            dbg = os.path.join(BASE_DEBUG, f"fail_r{rnd}_{int(time.time())}.png")
            page.screenshot(path=dbg)
            try:
                raw = cf.locator("body").inner_html(timeout=3000)
                clean = re.sub(r"<script.*?</script>", "", raw, flags=re.S)
                with open(dbg.replace(".png", ".html"), "w",
                          encoding="utf-8") as fh:
                    fh.write(clean)
            except Exception:
                pass
            log(f"Round {rnd:02d} DEBUG: grid={n_grid} task={n_task} "
                f"canvas={n_canvas} skip={n_skip} vis={vis} "
                f"head='{head[:60]}'")
        except Exception as e:
            log(f"Round {rnd:02d} DEBUG gagal: {e}")

    def attempt(self, log):
        page = self._page
        page.goto("https://gingerfaucet.site/", timeout=45000)
        page.wait_for_timeout(random.randint(2500, 4000))

        # status siap?
        body = page.inner_text("body")
        if "Ready" not in body and "NEXT CLAIM" in body:
            m = re.search(r"(\d+)\s*(second|minute)", body, re.I)
            log(f"Belum Ready ({m.group(0) if m else 'cooldown?'})")
            return "cooldown"

        # jalur GRATIS & UTAMA: TRAWL menyelesaikan hCaptcha di mesin
        # terpisah, token disuntik ke halaman ini (hemat kuota Gemini).
        trawl_tok = self._trawl_hcaptcha(log)
        if trawl_tok:
            if self._inject_token(page, trawl_tok):
                log(f"Token TRAWL disuntik ({len(trawl_tok)} char)")
            else:
                log("Token TRAWL ada tapi gagal disuntik")
                trawl_tok = ""

        # klik checkbox (hanya bila token belum ada dari TRAWL)
        if not trawl_tok:
            try:
                box = self._widget_frame(page).locator("#checkbox")
                if not box.count():
                    log("Widget checkbox tidak ada")
                    return "error"
                # gerakkan mouse dulu supaya terlihat natural
                bb = page.locator(
                    "iframe[title='Widget containing checkbox for hCaptcha security challenge']"
                ).bounding_box()
                if bb:
                    cx, cy = bb["x"] + 25, bb["y"] + bb["height"] / 2
                    for i in range(8):
                        page.mouse.move(200 + (cx - 200) * i / 8,
                                        500 + (cy - 500) * i / 8)
                        page.wait_for_timeout(random.randint(20, 45))
                    page.wait_for_timeout(random.randint(300, 700))
                    page.mouse.click(cx, cy)
                else:
                    box.first.click(timeout=15000, delay=60)
            except Exception as e:
                log(f"Klik checkbox gagal: {str(e)[:120]}")
                return "error"

        # poll: token atau challenge
        token = ""
        challenged = False
        for _ in range(20):
            page.wait_for_timeout(1500)
            token = self._read_token(page)
            if token:
                break
            try:
                if page.locator("iframe[title='hCaptcha challenge']").is_visible():
                    challenged = True
                    break
            except Exception:
                pass

        if not token and challenged:
            log("Challenge muncul → solve dengan Gemini")
            token = self._solve_challenge(page, log)

        if not token:
            log("Token kosong setelah solve")
            return "error"

        # submit claim
        try:
            with page.expect_response(
                    lambda r: r.url.rstrip("/").endswith("/claim"),
                    timeout=30000) as ri:
                page.click("#claim-form button[type=submit]")
            resp = ri.value
            txt = resp.text()
            log(f"Claim HTTP {resp.status}: {txt[:250]}")
            try:
                data = resp.json()
                if data.get("success") is True or data.get("paid") is True:
                    self.last_amount = data.get("amount")
                    return "paid"
                if "interval" in str(data).lower() or "cooldown" in str(data).lower():
                    return "cooldown"
            except ValueError:
                if re.search(r"success|paid|claimed", txt, re.I):
                    m_amt = re.search(r'"amount"\s*:\s*"([\d.]+)"', txt)
                    self.last_amount = m_amt.group(1) if m_amt else None
                    return "paid"
            return "error"
        except Exception as e:
            log(f"Submit claim gagal: {str(e)[:150]}")
            return "error"


# --------------------------------------------------------------------------
# Loop utama
# --------------------------------------------------------------------------
def claim_loop(cfg, _state, _stop, log):
    claimer = Claimer(cfg, log)
    try:
        claimer.start()
    except Exception as e:
        log(f"Browser gagal start: {e}")
        return

    interval = int(cfg.get("CLAIM_INTERVAL", "60") or 60)
    failures = 0

    while not _stop.is_set():
        cycle_t0 = time.time()
        try:
            result = claimer.attempt(log)
        except Exception as e:
            log(f"Attempt error: {str(e)[:200]}")
            result = "error"
            try:
                claimer.relaunch()
            except Exception as e2:
                log(f"Relaunch gagal: {e2}")
                _stop.wait(20)
                continue

        if result == "paid":
            _state["claims"] = _state.get("claims", 0) + 1
            failures = 0
            amt = getattr(claimer, "last_amount", None)
            extra = f" +{amt} LTC" if amt else ""
            log(f"SUDAH MASUK KE FAUCETPAY #{_state['claims']}{extra}")
        elif result == "error":
            failures += 1
            _state["claim_errors"] = _state.get("claim_errors", 0) + 1
            if failures >= 3:
                log(f"{failures} error berturut → relaunch browser")
                failures = 0
                try:
                    claimer.relaunch()
                except Exception as e2:
                    log(f"Relaunch gagal: {e2}")

        # tunggu interval (kurangi waktu yang sudah terpakai)
        used = time.time() - cycle_t0
        wait = max(5.0, interval - used + random.uniform(2, 8))
        log(f"Menunggu {wait:.0f}s (balance={_state.get('balance')}, "
            f"claims={_state.get('claims', 0)})")
        _stop.wait(wait)

    try:
        claimer.stop()
    except Exception:
        pass
    log("Claim loop berhenti.")
