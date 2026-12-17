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


def _mark_banned(reason):
    """Tulis /tmp/banned.txt -> .github/ban_off.py menghapus bot ini dari
    GitHub (notifikasi + workflow & folder dihapus + rantai dihentikan)."""
    try:
        if not os.path.exists("/tmp/banned.txt"):
            with open("/tmp/banned.txt", "w", encoding="utf-8") as f:
                f.write("cryptofisher.yml|" + str(reason)[:200])
    except OSError:
        pass
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36")
EMAIL = os.environ.get("CF_EMAIL", "").strip()
PASSWORD = os.environ.get("CF_PASSWORD", "").strip()
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()


def _load_gemini_keys():
    """Daftar key Gemini — kuota free-tier HARIAN itu PER KEY/PROJECT:
    N key = N x kuota (mis. 20-500/hari per model per key).

    Sumber (di luar repo, aman dari commit):
      - env GEMINI_API_KEY / GEMINI_KEYS (pisah koma)
      - C:\\Users\\fo\\.secrets\\gemini.keys  (satu key per baris, # = komentar)
      - ~/.secrets/gemini.keys
      - D:\\bots\\cryptoearns\\gemini.key (key lama, dipakai bersama)
    """
    keys = []
    for src in (os.environ.get("GEMINI_API_KEY", "").strip(),
                os.environ.get("GEMINI_KEYS", "").strip()):
        keys += [k.strip() for k in src.split(",") if k.strip()]
    for p in (r"C:\Users\fo\.secrets\gemini.keys",
              os.path.expanduser(r"~\.secrets\gemini.keys"),
              r"D:\bots\cryptoearns\gemini.key"):
        try:
            with open(p, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#"):
                        keys.append(line)
        except Exception:
            pass
    out, seen = [], set()
    for k in keys:
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


GEMINI_KEYS = _load_gemini_keys()
if not GEMINI_KEYS and GEMINI_KEY:
    GEMINI_KEYS = [GEMINI_KEY]
GEMINI_KEY = GEMINI_KEYS[0] if GEMINI_KEYS else ""  # kompatibilitas kode lama
_KEY429 = set()      # key kena 429 -> dilewati (kuota harian key itu habis)
_KEY_ROT = [0]


def _next_gemini_key():
    """Rotasi antar key; skip yang sedang 429. -> key atau None (tak ada key)."""
    if not GEMINI_KEYS:
        return None
    good = [k for k in GEMINI_KEYS if k not in _KEY429] or GEMINI_KEYS
    k = good[_KEY_ROT[0] % len(good)]
    _KEY_ROT[0] += 1
    return k


def _gemini_key_failed(key):
    """Tandai key kena 429. -> True kalau SEMUA key sudah 429
    (lalu reset setnya: kemungkinan 429 per-menit, bukan harian)."""
    if key:
        _KEY429.add(key)
    if GEMINI_KEYS and len(_KEY429) >= len(GEMINI_KEYS):
        _KEY429.clear()
        return True
    return False

# rotasi model (kuota free tier 500/hari PER MODEL)
# lite DULU: cepat & jarang kena 429; model kuat hanya cadangan (sering
# 429/503 — memakainya duluan bikin tiap panggilan lambat puluhan detik).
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
    line = f"{time.strftime('%H:%M:%S')}  {msg}"
    print(line, flush=True)
    try:  # tee ke file supaya bisa dipantau live (stdout ditangkap pc_run)
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "cf_login_live.log"), "a",
                  encoding="utf-8", errors="replace") as f:
            f.write(line + "\n")
    except Exception:
        pass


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
    if not nums:
        return []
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


def _edge_filter(nums, W, H):
    """Buang titik yang menempel di tepi gambar (mode click saja).

    Penggaris persentase digambar DI ATAS citra pada tepi atas & kiri
    (tick merah + label kuning) -> model sering "mendeteksi" artefak itu
    sebagai objek. Titik di tepi bawah/kanan juga bukan pusat objek
    valid: bukti log run 47311864948 — klik (66,469) pada gambar
    500x471 (tepi bawah) -> tombol tetap 'Skip', klik tak terdaftar.
    -> list titik yang lolos (boleh kosong).
    """
    return [(x, y) for x, y in nums
            if 26 <= x <= W - 8 and 16 <= y <= H - 8]


# penanda "jawaban tak terbaca" -> coba model berikutnya dalam rotasi
UNREADABLE = object()

_NUMWORDS = {"two": 2, "both": 2, "three": 3, "four": 4, "five": 5,
             "six": 6, "seven": 7, "eight": 8, "nine": 9}


def _expected_count(prompt):
    """Jumlah jawaban yang diminta teks prompt, kalau disebut eksplisit.

    "Click the 2 ARROWS..." -> 2 ; "Which three animals..." -> 3 ;
    "Click on the TWO loops" -> 2 ; "Click it" -> 1.
    -> None kalau tak disebut (mis. "click them all" bebas).
    Dipakai supaya verify tak memilih 6 padahal cuma 2 yang diminta.
    """
    p = (prompt or "").lower()
    m = re.search(r"\b(two|three|four|five|six|seven|eight|nine|both|\d+)\b",
                  p)
    if m:
        w = m.group(1)
        if w.isdigit():
            return max(1, min(int(w), 9))
        return _NUMWORDS.get(w)
    if re.search(r"\bclick it\b", p):
        return 1
    return None


def _pct_text(prompt, task, fmt=None):
    """Teks prompt ber-penggaris persentase (satuan dibaca dari citra)."""
    if fmt is None:
        fmt = ("Answer ONLY a JSON array of numbers between 0 and 100 with "
               "one decimal, e.g. [[35.5,62.0]].")
    return (
        'Instruction: "%s". A yellow PERCENTAGE RULER (0,10,20 .. 100) is '
        "drawn along the TOP edge (x axis, left=0 right=100) and the LEFT "
        "edge (y axis, top=0 bottom=100) of this image, with red tick marks. "
        "Read coordinates OFF THAT RULER: x = percent from top ruler, "
        "y = percent from left ruler. %s No explanation, no markdown. %s"
        % (prompt, fmt, task))


# throttle global: free tier hanya ~15 request/menit -> tanpa jeda,
# solver dua-stage (deteksi + verify tiap ronde) langsung dibombardir 429.
_GEMINI_LAST = [0.0]
GEMINI_MIN_GAP = 6.0  # detik minimal antar panggilan (~10/menit).
                      # claim_worker gingerfaucet (key sama) memakai ~3,3
                      # menit -> total ~13,3/menit, aman di bawah 15 RPM.

# 429 BERTURUT-TURUT lintas panggilan. Kuota free tier itu HARIAN (reset
# ~08:00 UTC) -> kalau semua model sudah 429 belasan kali, menunggu di
# dalam attempt ini percuma; berhenti cepat supaya attempt ulang berikutnya
# (sesi baru) tidak ikut membakar sisa waktu & kuota.
_Q429 = {"n": 0}
Q429_GIVE_UP = 10


def _q429_reset():
    _Q429["n"] = 0


def _q429_bump(err):
    """Catat 429; -> True kalau sudah waktunya menyerah."""
    if "429" in str(err):
        _Q429["n"] += 1
        return _Q429["n"] >= Q429_GIVE_UP
    return False


def _gemini_throttle():
    dt = time.time() - _GEMINI_LAST[0]
    if dt < GEMINI_MIN_GAP:
        time.sleep(GEMINI_MIN_GAP - dt)
    _GEMINI_LAST[0] = time.time()


def _gemini_call(text, img_b64, logfn, parse, tag="gemini", tokens=400,
                 rounds=3):
    """Rotasi model Gemini + retry (503/429/timeout sering).

    parse(txt) -> UNREADABLE (coba model berikutnya) ATAU hasil apa pun
    (langsung dikembalikan; boleh [] / set() kosong).
    -> hasil parse, atau None kalau semua model gagal.
    """
    import base64 as _b64
    import urllib.request
    last_err = None
    for rnd in range(rounds):
        if rnd:
            logfn(f"{tag} putaran ulang {rnd}/{rounds - 1} — tunggu 15s")
            time.sleep(15)
        for model in GEMINI_MODELS:
            key = _next_gemini_key() or GEMINI_KEY
            url = ("https://generativelanguage.googleapis.com/v1beta/models/"
                   f"{model}:generateContent?key={key}")
            body = {
                "contents": [{"parts": [
                    {"text": text},
                    {"inline_data": {"mime_type": "image/png",
                                     "data": _b64.b64encode(img_b64).decode()}},
                ]}],
                "generationConfig": {"temperature": 0,
                                     "maxOutputTokens": tokens},
            }
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"})
            _gemini_throttle()
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    data = json.loads(r.read())
                # parts bisa berupa teks berpikir dulu -> gabung SEMUA teks
                txt = " ".join(
                    pt.get("text", "")
                    for pt in data["candidates"][0]["content"].get("parts", [])
                    if pt.get("text"))
                res = parse(txt)
                if res is not UNREADABLE:
                    _q429_reset()
                    return res
                last_err = f"tak terbaca: {txt[:180]!r}"
                logfn(f"{tag} balas tak terbaca ({model}): {txt[:220]!r}")
            except Exception as e:
                last_err = f"{model}: {str(e)[:150]}"
                logfn(f"{tag} gagal -> {last_err}")
                if "429" in str(e):
                    all_bad = _gemini_key_failed(key)
                    if len(GEMINI_KEYS) > 1 and not all_bad:
                        # multi-key: kuota key ini habis -> lanjut key/model
                        # berikutnya (jangan menyerah ke OR dulu)
                        time.sleep(2)
                        continue
                if _q429_bump(e):
                    # kuota harian habis -> jangan buang 15s x putaran lagi;
                    # langsung jatuh ke OpenRouter (gratis)
                    logfn(f"{tag} menyerah: {Q429_GIVE_UP}x429 berturut "
                          "(kuota harian habis) -> OpenRouter")
                    txt2 = _or_vision(text, img_b64, logfn, tag="OR")
                    if txt2:
                        res = parse(txt2)
                        if res is not UNREADABLE:
                            return res
                    return None
                # 429 = kuota per-menit habis -> jeda panjang, jangan
                # langsung tembak model berikutnya (pasti ikut 429)
                time.sleep(12 if "429" in str(e) else 2)
    logfn(f"{tag} semua model gagal: {last_err}")
    txt2 = _or_vision(text, img_b64, logfn, tag="OR")
    if txt2:
        res = parse(txt2)
        if res is not UNREADABLE:
            return res
    return None


# ===========================================================================
# Fallback vision GRATIS via OpenRouter (key di .secrets / env — JANGAN
# commit ke repo). Dipakai saat Gemini 429/ habis kuota harian.
# Teruji 16/12: nvidia nemotron VL :free balas 200 dengan gambar.
# ===========================================================================
OR_MODELS = [
    "nvidia/nemotron-3.5-super-vl:free",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
]


def _or_key():
    k = os.environ.get("OPENROUTER_KEY", "").strip()
    if k:
        return k
    for p in (r"C:\Users\fo\.secrets\openrouter.key",
              os.path.expanduser(r"~\.secrets\openrouter.key")):
        try:
            k = open(p, encoding="utf-8").read().strip()
            if k:
                return k
        except Exception:
            pass
    return ""


def _or_vision(text, img_b64, logfn, tag="OR", tokens=900):
    """Kirim gambar+prompt ke model vision :free OpenRouter.
    -> teks balasan pertama yang tak kosong, atau None."""
    import base64 as _b64
    import urllib.request
    key = _or_key()
    if not key:
        logfn("OpenRouter: key tidak ditemukan (env/file .secrets)")
        return None
    b64 = _b64.b64encode(img_b64).decode()
    last = None
    for rnd in range(2):
        if rnd:
            time.sleep(8)
        for model in OR_MODELS:
            body = json.dumps({
                "model": model,
                "max_tokens": tokens,
                "reasoning": {"effort": "low"},
                "messages": [{"role": "user", "content": [
                    {"type": "image_url",
                     "image_url": {"url": "data:image/png;base64," + b64}},
                    {"type": "text", "text": text}]}]}).encode()
            req = urllib.request.Request(
                "https://openrouter.ai/api/v1/chat/completions", data=body,
                headers={"Content-Type": "application/json",
                         "Authorization": "Bearer " + key})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = json.loads(r.read())
                ch = (data.get("choices") or [{}])[0]
                msg = ch.get("message") or {}
                txt = (msg.get("content") or "").strip()
                if not txt:
                    # model reasoning: jawaban akhir kadang di reasoning
                    txt = (msg.get("reasoning") or "").strip()
                if txt:
                    logfn(f"{tag} balas ({model}): {txt[:150]!r}")
                    return txt
                last = "kosong"
                logfn(f"{tag} balas kosong ({model})")
            except Exception as e:
                last = f"{model}: {str(e)[:140]}"
                logfn(f"{tag} gagal -> {last}")
                time.sleep(3)
    logfn(f"{tag} semua model gagal: {last}")
    return None


# ===========================================================================
# Rantai fallback solver BERBAYAR (dipakai saat Gemini 429 / challenge habis):
#   AnySolver -> multibot.in -> gagal.
# Halaman login membaca document.querySelector('[name="h-captcha-response"]')
# saat submit -> token dari solver cukup disuntik ke textarea itu.
# ===========================================================================
ANYSOLVER_KEY = os.environ.get("ANYSOLVER_KEY", "").strip()
MULTIBOT_KEY = os.environ.get("MULTIBOT_KEY", "").strip()
HCAPTCHA_SITEKEY = "b6fc55b6-7668-4a7c-be36-58644d3c5c52"
_EXT_STATE = {"tried": False}


def _http_json(url, payload=None, data=None, headers=None, timeout=30):
    """POST JSON (payload) atau form (data) -> dict. urllib saja (tanpa
    requests) supaya jalan di CI tanpa dependensi tambahan."""
    import urllib.request
    import urllib.parse
    hdr = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        hdr.update(headers)
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        hdr["Content-Type"] = "application/json"
    elif data is not None:
        body = urllib.parse.urlencode(data).encode()
        hdr["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=hdr)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    try:
        return json.loads(raw)
    except Exception:
        return {"_raw": raw[:300]}


def _multipart(fields):
    """Bangun body multipart/form-data (untuk in.php multibot)."""
    import uuid
    b = "----cf" + uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(("--%s\r\nContent-Disposition: form-data; "
                      "name=\"%s\"\r\n\r\n%s\r\n" % (b, k, v)).encode())
    parts.append(("--%s--\r\n" % b).encode())
    return b"".join(parts), "multipart/form-data; boundary=%s" % b


def _anysolver_solve(logfn):
    """AnySolver PopularCaptchaTokenProxyLess -> token atau None."""
    if not ANYSOLVER_KEY:
        logfn("anysolver: key kosong — lewati")
        return None
    logfn("anysolver: kirim task hCaptcha (proxyless)...")
    try:
        r = _http_json("https://api.anysolver.com/createTask", payload={
            "clientKey": ANYSOLVER_KEY,
            "task": {"type": "PopularCaptchaTokenProxyLess",
                     "websiteURL": BASE + "/",
                     "websiteKey": HCAPTCHA_SITEKEY,
                     "userAgent": UA},
        })
    except Exception as e:
        logfn(f"anysolver createTask gagal: {str(e)[:160]}")
        return None
    if r.get("errorId") or not r.get("taskId"):
        logfn(f"anysolver createTask ditolak: {str(r)[:200]}")
        return None
    tid = r["taskId"]
    logfn(f"anysolver task {tid} — polling...")
    for _ in range(60):            # maks ~120 detik
        time.sleep(2)
        try:
            r = _http_json("https://api.anysolver.com/getTaskResult",
                           payload={"clientKey": ANYSOLVER_KEY, "taskId": tid})
        except Exception as e:
            logfn(f"anysolver poll gagal: {str(e)[:120]}")
            continue
        st = str(r.get("status", "")).lower()
        if st == "ready":
            sol = r.get("solution") or {}
            tok = (sol.get("token") or sol.get("gRecaptchaResponse")
                   or sol.get("hcaptchaResponse") or "")
            if tok:
                logfn(f"anysolver SELESAI ({len(tok)} char)")
                return tok
            logfn(f"anysolver ready tapi token kosong: {str(sol)[:160]}")
            return None
        if st == "failed" or r.get("errorId"):
            logfn(f"anysolver gagal: {str(r)[:200]}")
            return None
    logfn("anysolver timeout 120s")
    return None


def _multibot_solve(logfn):
    """multibot.in in.php/res.php (metode hcaptcha) -> token atau None."""
    if not MULTIBOT_KEY:
        logfn("multibot: key kosong — lewati")
        return None
    import urllib.request
    import uuid
    logfn("multibot: kirim task hCaptcha...")
    fields = {"key": MULTIBOT_KEY, "method": "hcaptcha",
              "sitekey": HCAPTCHA_SITEKEY, "pageurl": BASE + "/",
              "json": "1", "userAgent": UA}
    body, ctype = _multipart(fields)
    req = urllib.request.Request(
        "https://api.multibot.in/in.php", data=body,
        headers={"Content-Type": ctype, "User-Agent": UA,
                 "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            r = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as e:
        logfn(f"multibot in.php gagal: {str(e)[:160]}")
        return None
    if str(r.get("status")) != "1":
        logfn(f"multibot in.php ditolak: {str(r)[:200]}")
        return None
    tid = str(r.get("request", ""))
    logfn(f"multibot task {tid} — polling...")
    for _ in range(60):            # maks ~120 detik
        time.sleep(2)
        try:
            r = _http_json("https://api.multibot.in/res.php", data={
                "key": MULTIBOT_KEY, "action": "get", "id": tid, "json": "1"})
        except Exception as e:
            logfn(f"multibot poll gagal: {str(e)[:120]}")
            continue
        if str(r.get("status")) == "1":
            tok = str(r.get("request", ""))
            if tok and not tok.startswith("ERROR"):
                logfn(f"multibot SELESAI ({len(tok)} char)")
                return tok
            logfn(f"multibot result aneh: {tok[:160]}")
            return None
        reqst = str(r.get("request", ""))
        if reqst and reqst not in ("CAPCHA_NOT_READY", "NOT_READY"):
            logfn(f"multibot gagal: {reqst[:160]}")
            return None
    logfn("multibot timeout 120s")
    return None


def _inject_token(page, token):
    """Suntik token ke textarea [name=h-captcha-response] yang dibaca
    handleAuth() saat submit -> bool."""
    try:
        val = page.evaluate(
            """(tok) => {
              let el = document.querySelector('[name="h-captcha-response"]');
              if (!el) {
                el = document.createElement('textarea');
                el.name = 'h-captcha-response';
                el.style.display = 'none';
                document.body.appendChild(el);
              }
              el.value = tok;
              el.dispatchEvent(new Event('input', {bubbles: true}));
              el.dispatchEvent(new Event('change', {bubbles: true}));
              return el.value;
            }""", token)
        return val == token
    except Exception as e:
        log(f"suntik token gagal: {str(e)[:150]}")
        return False


def _trawl_module():
    """Import trawl_captcha (solver GRATIS di TRAWL lokal :8191). -> module|None."""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [os.path.dirname(here), os.path.dirname(os.path.dirname(here)),
                  r"C:\Users\sshuser"]
    for root in candidates:
        if root and os.path.isfile(os.path.join(root, "trawl_captcha.py")):
            if root not in sys.path:
                sys.path.insert(0, root)
            break
    try:
        import trawl_captcha
        return trawl_captcha
    except Exception as e:
        log(f"trawl_captcha tak bisa diimpor: {e}")
        return None


def _trawl_solve(page):
    """Jalur UTAMA & GRATIS: token hCaptcha dibuat TRAWL (port 8191).

    TRAWL membuka cryptofisher.online sendiri, membuka modal login
    (openAuth) lewat eval, lalu menyelesaikan checkbox + challenge gambar
    dengan vision Gemini. Token terikat sitekey+hostname+IP -> sah disuntik
    ke halaman bot ini. -> bool"""
    tc = _trawl_module()
    if tc is None:
        return False
    log("TRAWL: minta token hCaptcha (gratis)...")
    try:
        tok = tc.solve_hcaptcha(
            BASE + "/", prep="openAuth('login')", attempts=2, tag="cf")
    except Exception as e:
        log(f"TRAWL error: {type(e).__name__}: {e}")
        return False
    if not tok:
        log(f"TRAWL gagal: {tc.LAST_ERROR or 'tanpa token'}")
        return False
    if _inject_token(page, tok):
        log(f"token TRAWL terpasang ({len(tok)} char)")
        return True
    log("token TRAWL ada tapi gagal disuntik")
    return False


def _external_solve(page):
    """Rantai berbayar: AnySolver -> multibot. Dipanggil SEKALI per sesi
    (state) supaya gagal berulang tak membakar saldo. -> bool."""
    # jalur GRATIS dicoba dulu, setiap kali (tak membakar saldo)
    if _trawl_solve(page):
        return True
    if _EXT_STATE["tried"]:
        return False
    _EXT_STATE["tried"] = True
    log("fallback berbayar aktif (TRAWL gagal) -> anysolver -> multibot")
    for name, fn in (("anysolver", _anysolver_solve),
                     ("multibot", _multibot_solve)):
        try:
            tok = fn(log)
        except Exception as e:
            log(f"{name} error tak terduga: {type(e).__name__}: {e}")
            tok = None
        if tok:
            if _inject_token(page, tok):
                log(f"token {name} terpasang — lanjut submit")
                return True
            log(f"token {name} ada tapi gagal disuntik")
    log("semua solver berbayar gagal")
    return False


def _mark_overlay(img_b64, marks, mode):
    """Gambar penanda bernomor di atas kandidat (untuk verifikasi).

    click -> lingkaran merah + angka kuning di tiap kandidat
    drag  -> panah merah (src -> dst) + angka di pangkal panah
    -> bytes PNG baru.
    """
    import io as _io
    from PIL import Image, ImageDraw
    try:
        from PIL import ImageFont
        font = ImageFont.load_default(size=22)
    except Exception:
        font = None
    im = Image.open(_io.BytesIO(img_b64)).convert("RGB")
    d = ImageDraw.Draw(im)
    if mode == "drag":
        for i, (src, dst) in enumerate(marks, 1):
            sx, sy = src
            dx, dy = dst
            d.line([(sx, sy), (dx, dy)], fill=(255, 0, 0), width=4)
            d.ellipse([sx - 7, sy - 7, sx + 7, sy + 7], fill=(255, 0, 0))
            d.ellipse([dx - 9, dy - 9, dx + 9, dy + 9],
                      outline=(255, 0, 0), width=3)
            d.text((sx + 10, sy - 26), str(i), fill=(255, 255, 0), font=font)
    else:
        for i, (px, py) in enumerate(marks, 1):
            r = 18
            d.ellipse([px - r, py - r, px + r, py + r],
                      outline=(255, 0, 0), width=4)
            d.text((px + r + 3, py - r - 4), str(i),
                   fill=(255, 255, 0), font=font)
    out = _io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()


def _ask_verify(prompt, img_b64, marks, mode, logfn, expect=None):
    """TAHAP 2 (klik): gambar penanda bernomor -> model memilih mana yang
    cocok dengan instruksi. Jauh lebih akurat daripada minta koordinat
    langsung (koordinat + semantik dalam 1 panggilan sering meleset).

    expect = jumlah jawaban yang diminta prompt (kalau diketahui) ->
    model dipaksa memilih tepat sebanyak itu (mencegah pilih 6 saat
    diminta 2).

    -> set() index 1-based yang BENAR (kosong = tak ada yang benar),
       atau None kalau verifikasi gagal total (pemanggil pakai fallback).
    """
    marked = _mark_overlay(img_b64, marks, mode)
    n = len(marks)
    if mode == "drag":
        q = ("Each red ARROW drags a solid shape to an outline. An arrow is "
             "CORRECT only if the shape's silhouette EXACTLY matches that "
             "outline (same piece arrangement), not just roughly similar.")
    else:
        q = ("Each red CIRCLE with a yellow number marks a candidate object.")
    if expect:
        cnt = ("The instruction requires EXACTLY %d correct answers — "
               "return exactly %d numbers." % (expect, expect))
    else:
        cnt = "Return [] if none are correct."
    text = (
        'Instruction: "%s". %s Check EVERY marked candidate against the '
        "instruction. Return ONLY a JSON array of the numbers of the marks "
        "that are CORRECT, e.g. [1,3]. Omit every wrong mark. %s "
        "No explanation, no markdown." % (prompt, q, cnt))

    def parse(txt):
        m = re.search(r"\[([0-9,\s]*)\]", txt)
        if m is None:
            return UNREADABLE
        return {int(x) for x in re.findall(r"\d+", m.group(1))
                if 1 <= int(x) <= n}

    idx = _gemini_call(text, marked, logfn, parse, tag="verify", tokens=100)
    if idx is not None:
        logfn(f"verify: benar {sorted(idx) or '[]'} dari {n} kandidat")
    return idx


def _ask_detect(prompt, img_b64, mode, logfn):
    """TAHAP 1 — deteksi lokasi objek TANPA tugas semantik.

    "tentukan koordinat + pilih yang cocok" dalam satu panggilan sering
    meleset; memecah jadi deteksi -> pilih (bernomor) jauh lebih akurat.

    mode='click' -> [[x,y], ...] pusat semua objek terlihat
    mode='drag'  -> ([shapes], [outlines]) tuple dua list pusat objek
    -> None gagal total, [] / ([],[]) kalau memang kosong.
    """
    import io as _io
    from PIL import Image
    W, H = Image.open(_io.BytesIO(img_b64)).size
    if mode == "drag":
        task = (
            "This image contains solid movable shapes (in 'Move' boxes) and "
            "glowing outlines. Return ONLY a JSON object "
            '{"shapes":[[x,y],...],"outlines":[[x,y],...]} giving the CENTER '
            "of every shape and every outline.")
        fmt = ('Answer ONLY a JSON object like '
               '{"shapes":[[12.5,30.1],[55.0,61.2]],'
               '"outlines":[[20.0,44.4]]} with percents having one decimal.')
    else:
        task = (
            "This image contains a set of separate picture tiles/objects — "
            "usually 6 to 9 of them. Return ONLY a JSON array with the "
            "CENTER of EVERY single one: do not omit any, do not merge "
            "neighboring objects, e.g. [[12.5,30.1],[55.0,61.2]].")
        fmt = None
    text = _pct_text(prompt, task, fmt)
    try:
        img = _ruler_overlay(img_b64)
    except Exception as e:
        logfn(f"overlay penggaris gagal: {e}")
        img = img_b64

    def parse(txt):
        if mode == "drag":
            m = re.search(r"\{.*\}", txt, re.S)
            if m is None:
                return UNREADABLE if "[]" not in txt else ([], [])
            try:
                obj = json.loads(m.group(0))
                sh = _to_pixels([(float(a), float(b)) for a, b in
                                 re.findall(PAIR, str(obj.get("shapes", [])))],
                                W, H)
                ol = _to_pixels([(float(a), float(b)) for a, b in
                                 re.findall(PAIR, str(obj.get("outlines",
                                                              [])))], W, H)
            except Exception:
                return UNREADABLE
            return (sh, ol)
        pairs_raw = re.findall(PAIR, txt)
        if pairs_raw:
            nums = _to_pixels([(float(a), float(b)) for a, b in pairs_raw],
                              W, H)
            kept = _edge_filter(nums, W, H)
            if len(kept) < len(nums):
                logfn(f"  buang {len(nums) - len(kept)} titik di tepi "
                      "(penggaris/artefak)")
            logfn(f"deteksi {len(kept)} objek (gambar {W}x{H})")
            return kept
        if "[]" in txt:
            logfn("deteksi: tak ada objek")
            return []
        return UNREADABLE

    return _gemini_call(text, img, logfn, parse, tag=f"deteksi({mode})")


PAIR = r"(\d{1,4}(?:\.\d+)?)\s*,\s*(\d{1,4}(?:\.\d+)?)"


def _ask_match(prompt, img_b64, shapes, outlines, logfn):
    """TAHAP 2 (drag): gambar penanda (merah=bentuk, biru=outline) ->
    model memasangkan pasangan yang siluetnya sama.

    -> [(src, dst), ...] koordinat piksel, [] kalau tak ada pasangan,
       None kalau gagal total.
    """
    import io as _io
    from PIL import Image, ImageDraw
    try:
        from PIL import ImageFont
        font = ImageFont.load_default(size=22)
    except Exception:
        font = None
    im = Image.open(_io.BytesIO(img_b64)).convert("RGB")
    d = ImageDraw.Draw(im)
    for i, (x, y) in enumerate(shapes, 1):
        d.ellipse([x - 17, y - 17, x + 17, y + 17],
                  outline=(255, 0, 0), width=4)
        d.text((x + 20, y - 24), str(i), fill=(255, 255, 0), font=font)
    for j, (x, y) in enumerate(outlines, 1):
        d.rectangle([x - 17, y - 17, x + 17, y + 17],
                    outline=(0, 128, 255), width=4)
        d.text((x + 20, y + 6), str(j), fill=(255, 255, 0), font=font)
    out = _io.BytesIO()
    im.save(out, format="PNG")
    marked = out.getvalue()

    text = (
        'Instruction: "%s". RED circles with numbers mark the solid movable '
        "shapes; BLUE squares with numbers mark the glowing outlines. "
        "Pair each solid shape with the outline having the EXACTLY SAME "
        "silhouette (same piece arrangement). Return ONLY a JSON array of "
        "pairs [[red_number,blue_number],...], e.g. [[1,2],[2,1]]. "
        "No explanation, no markdown." % prompt)

    def parse(txt):
        m = re.search(r"\[\s*\[\s*\d+\s*,\s*\d+.*?\]", txt, re.S)
        if m is None:
            if re.search(r"\[\s*\]", txt):
                return []
            return UNREADABLE
        prs = [(int(a), int(b)) for a, b in
               re.findall(r"(\d+)\s*,\s*(\d+)", m.group(0))
               if 1 <= int(a) <= len(shapes) and 1 <= int(b) <= len(outlines)]
        return [(shapes[a - 1], outlines[b - 1]) for a, b in prs]

    pairs = _gemini_call(text, marked, logfn, parse, tag="pasangan",
                         tokens=120)
    if pairs is not None:
        logfn(f"pasangan bentuk->outline: {len(pairs)}")
    return pairs


def _hcap_prompt(prompt, mode):
    """Bangun teks prompt challenge hCaptcha (dipakai Gemini & OpenRouter)."""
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
    return (
        'Instruction: "%s". A yellow PERCENTAGE RULER (0,10,20 .. 100) is '
        "drawn along the TOP edge (x axis, left=0 right=100) and the LEFT "
        "edge (y axis, top=0 bottom=100) of this image, with red tick marks. "
        "Read coordinates OFF THAT RULER: x = percent from top ruler, "
        "y = percent from left ruler. Answer ONLY a JSON array of numbers "
        "between 0 and 100 with one decimal, e.g. [[35.5,62.0]]. "
        "No explanation, no markdown. %s" % (prompt, task))


def _ask_openrouter(prompt, img_b64, mode, logfn):
    """Fallback vision GRATIS via OpenRouter (model :free) — dipanggil saat
    Gemini 429/habis. Parse IDENTIK dengan _ask_gemini."""
    import io as _io
    from PIL import Image
    W, H = Image.open(_io.BytesIO(img_b64)).size
    text = _hcap_prompt(prompt, mode)
    try:
        img_send = _ruler_overlay(img_b64)
    except Exception as e:
        logfn(f"overlay penggaris gagal: {e}")
        img_send = img_b64
    txt = _or_vision(text, img_send, logfn, tag="OR")
    if not txt:
        return None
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
            logfn(f"OR ({mode}): {pairs}")
            return pairs
    else:
        if nums:
            kept = _edge_filter(nums, W, H)
            logfn(f"OR ({mode}): {kept}")
            return kept
        if "[]" in txt:
            logfn("OR: tidak ada objek cocok")
            return []
    logfn(f"OR balas tak terbaca: {txt[:200]!r}")
    return None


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
    text = _hcap_prompt(prompt, mode)
    # kirim gambar DENGAN penggaris supaya satuan tak bisa diabaikan
    try:
        img_send = _ruler_overlay(img_b64)
    except Exception as e:
        logfn(f"overlay penggaris gagal: {e}")
        img_send = img_b64

    last_err = None
    # Kuota harian Gemini habis (counter 429) -> langsung OpenRouter dulu,
    # jangan bakar 4 putaran penuh x 12s tiap challenge.
    if _Q429["n"] >= Q429_GIVE_UP:
        logfn("Gemini kuota habis -> coba OpenRouter dulu")
        r = _ask_openrouter(prompt, img_b64, mode, logfn)
        if r is not None:
            return r
    # putaran ulang: 503/429 gangguan sementara sering terjadi -> coba lagi
    for rnd in range(4):
        if rnd:
            logfn(f"Gemini putaran ulang {rnd}/3 (503/timeout?) — tunggu 15s")
            time.sleep(15)
        for model in GEMINI_MODELS:
            key = _next_gemini_key() or GEMINI_KEY
            url = ("https://generativelanguage.googleapis.com/v1beta/models/"
                   f"{model}:generateContent?key={key}")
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
            _gemini_throttle()  # JANGAN ditembak tanpa jeda: inilah
            try:                # penyebab banjir 429 yang menghabiskan
                with urllib.request.urlopen(req, timeout=90) as r:  # kuota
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
                        _q429_reset()
                        return pairs
                else:
                    if nums:
                        kept = _edge_filter(nums, W, H)
                        if len(kept) < len(nums):
                            logfn(f"  buang {len(nums) - len(kept)} titik "
                                  "di tepi (penggaris/artefak)")
                        logfn(f"Gemini ({mode}/{model}): {kept}")
                        _q429_reset()
                        return kept  # boleh [] -> pemanggil klik Skip
                    if "[]" in txt:
                        logfn("Gemini: tidak ada objek cocok")
                        _q429_reset()
                        return []
                last_err = f"tak terbaca: {txt[:180]!r}"
                logfn(f"Gemini balas tak terbaca ({model}): {txt[:220]!r}")
            except Exception as e:
                last_err = f"{model}: {str(e)[:150]}"
                logfn(f"Gemini gagal -> {last_err}")
                if "429" in str(e):
                    all_bad = _gemini_key_failed(key)
                    if len(GEMINI_KEYS) > 1 and not all_bad:
                        # multi-key: kuota key ini habis -> lanjut key/model
                        # berikutnya (jangan menyerah ke OR dulu)
                        time.sleep(2)
                        continue
                if _q429_bump(e):
                    # kuota harian habis -> jangan bakar 4 putaran penuh;
                    # langsung jatuh ke OpenRouter (gratis)
                    logfn(f"Gemini menyerah: {Q429_GIVE_UP}x429 berturut "
                          "(kuota harian habis) -> OpenRouter")
                    return _ask_openrouter(prompt, img_b64, mode, logfn)
                # 429 = kuota per-menit habis -> jeda panjang (bukan 2s:
                # tembak lagi dalam 2s dijamin 429 lagi & kuota makin habis)
                time.sleep(12 if "429" in str(e) else 2)
    logfn(f"semua model Gemini gagal: {last_err}")
    # jatuh ke OpenRouter (gratis) sebelum menyerah total
    return _ask_openrouter(prompt, img_b64, mode, logfn)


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


def _canvas_js(frame):
    """Cadangan kalau screenshot Playwright gagal: baca canvas langsung
    dari dalam frame via toDataURL -> (bb halaman, bytes_png) / None."""
    import base64 as _b64
    try:
        data = frame.evaluate(
            "() => { const c = document.querySelector('canvas');"
            " if (!c) return null;"
            " const r = c.getBoundingClientRect();"
            " if (r.width < 40 || r.height < 40) return null;"
            " if (r.width > 900) return null;"  # canvas lebar penuh = bukan
            " return {png: c.toDataURL('image/png'),"  # milik hCaptcha
            "         x: r.x, y: r.y, w: r.width, h: r.height}; }")
    except Exception:
        return None
    if not data or not data.get("png") or not data.get("w"):
        return None
    try:
        raw = _b64.b64decode(data["png"].split(",", 1)[-1])
    except Exception:
        return None
    if len(raw) < 1200:  # canvas kosong / belum digambar
        return None
    ox = oy = 0.0
    try:
        # posisi iframe challenge terhadap halaman utama
        fe = frame.frame_element().bounding_box()
        if fe:
            ox, oy = fe["x"], fe["y"]
    except Exception:
        pass
    return ({"x": ox + data["x"], "y": oy + data["y"],
             "width": data["w"], "height": data["h"]}, raw)


def _log_frames(page, logfn):
    """Diagnostik saat canvas tak ditemukan: frame mana saja yang ada."""
    try:
        for i, fr in enumerate(page.frames):
            try:
                n = fr.locator("canvas").count()
            except Exception:
                n = "?"
            logfn(f"  frame[{i}] canvas={n} {(fr.url or '')[:80]}")
        for fr in page.frames:
            u = (fr.url or "").lower()
            if "challenge" in u or "bframe" in u:
                try:
                    h = fr.evaluate("() => document.body ? "
                                    "document.body.innerHTML.slice(0,240)"
                                    " : ''")
                    logfn(f"  challenge html: {h}")
                except Exception:
                    pass
    except Exception:
        pass


def _find_canvas(page, logfn, wait_s=20):
    """Cari canvas challenge hCaptcha di SEMUA frame halaman.

    hCaptcha berganti struktur (src iframe lama 'frame=challenge' bisa tak
    cocok, canvas bisa pindah ke iframe bersarang) -> jangan andalkan satu
    selector; pindai page.frames, dan kalau screenshot gagal baca canvas
    via JS. Canvas halaman lain (grafik situs, lebar penuh 1366px) harus
    DITOLAK: canvas hCaptcha selalu kecil (<=700px). -> (frame, bb, shot)
    ATAU (None, None, None).
    """
    deadline = time.time() + wait_s
    while True:
        # frame hCaptcha dulu, lalu frame lain; dalam tiap kelompok,
        # canvas kecil (milik challenge) didahulukan
        def _prio(fr):
            u = (fr.url or "").lower()
            hc = 0 if any(k in u for k in
                          ("hcaptcha", "challenge", "bframe")) else 1
            return hc
        cands = sorted(page.frames, key=_prio)
        # kumpulkan (prio, ukuran, frame, locator) dulu supaya canvas
        # hCaptcha tak terlewati hanya karena urutan frame
        found = []
        for fr in cands:
            try:
                cvl = fr.locator("canvas")
                n = cvl.count()
            except Exception:
                continue
            for i in range(min(n, 4)):
                try:
                    cv = cvl.nth(i)
                    if not cv.is_visible(timeout=300):
                        continue
                    bb = cv.bounding_box(timeout=2000)
                    if not bb:
                        continue
                    found.append((_prio(fr), bb["width"], fr, cv, bb))
                except Exception:
                    continue
        # canvas hCaptcha: dari frame hcaptcha & tak lebar penuh
        pick = None
        for prio, w, fr, cv, bb in found:
            if prio == 0 and w <= 700:
                pick = (fr, cv, bb)
                break
        if pick is None:
            for prio, w, fr, cv, bb in found:
                if w <= 700:  # frame tak dikenal tapi ukuran wajar
                    pick = (fr, cv, bb)
                    break
        if pick is None and found and (deadline - time.time()) < 4:
            # opsi terakhir: canvas apa pun (lebar penuh) — hanya saat
            # hampir habis waktu, supaya tetap ada cadangan
            prio, w, fr, cv, bb = found[0]
            pick = (fr, cv, bb)
            logfn(f"pakai canvas lebar {int(w)}px (cadangan)")
        if pick:
            fr, cv, bb = pick
            try:
                shot = cv.screenshot(timeout=6000)
            except Exception:
                shot = None
            if shot:
                return fr, bb, shot
            js = _canvas_js(fr)  # screenshot gagal -> baca via JS
            if js:
                return fr, js[0], js[1]
        if time.time() >= deadline:
            break
        page.wait_for_timeout(1000)
    _log_frames(page, logfn)
    return None, None, None


def _loc_any(page, cf, selector):
    """Cari locator lintas frame: dulu di frame tempat canvas (cf), kalau
    tak ada pindai SEMUA frame (struktur hCaptcha bisa bersarang)."""
    try:
        loc = cf.locator(selector)
        if loc.count():
            return loc
    except Exception:
        pass
    for fr in page.frames:
        try:
            loc = fr.locator(selector)
            if loc.count():
                return loc
        except Exception:
            continue
    return None


def solve_challenge(page, logfn):
    """Selesaikan challenge hCaptcha (drag ATAUPUN klik-pilih).

    Tipe bervariasi tiap ronde -> deteksi dari teks prompt.
    -> bool sukses.
    """
    if not GEMINI_KEYS and not _or_key():
        logfn("Tidak ada key Gemini/OpenRouter — challenge tak bisa diselesaikan")
        return False
    # canvas baru muncul beberapa detik sesudah iframe kelihatan -> tunggu
    # sabar (dulu timeout 5s sering keburu sebelum challenge selesai gambar).
    cf, bb, shot = _find_canvas(page, logfn, wait_s=20)
    if cf is None or not bb or not shot:
        logfn("canvas challenge tak terlihat (screenshot gagal)")
        return False
    try:
        pl = _loc_any(page, cf, ".challenge-prompt, h2")
        prompt = (pl.first.inner_text(timeout=3000) if pl else "").strip()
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
        # tahap 1: deteksi lokasi bentuk & outline (tanpa semantik)
        det = _ask_detect(prompt, shot, "drag", logfn)
        pairs = None
        if det is None:
            logfn("deteksi gagal -> one-shot langsung")
            pairs = _ask_gemini(prompt, shot, "drag", logfn)
        elif det[0] and det[1]:
            # tahap 2: pasangkan bernomor (merah=bentuk, biru=outline)
            pairs = _ask_match(prompt, shot, det[0], det[1], logfn)
            if pairs is None:
                logfn("pencocokan gagal -> one-shot langsung")
                pairs = _ask_gemini(prompt, shot, "drag", logfn)
        else:
            logfn("bentuk/outline tak terdeteksi -> one-shot langsung")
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
        # tahap 1: deteksi pusat SEMUA objek (tanpa semantik)
        objs = _ask_detect(prompt, shot, "click", logfn)
        exp = _expected_count(prompt)
        pts = None
        if objs is None:
            logfn("deteksi gagal -> one-shot langsung")
            pts = _ask_gemini(prompt, shot, "click", logfn)
        elif not objs:
            pts = []  # memang tak ada objek -> Skip
        else:
            # tahap 2: pilih bernomor mana yang cocok instruksi
            ver = _ask_verify(prompt, shot, objs, "click", logfn,
                              expect=exp)
            if ver is None:
                logfn("verifikasi gagal -> one-shot langsung")
                pts = _ask_gemini(prompt, shot, "click", logfn)
            else:
                pts = [objs[i - 1] for i in sorted(ver)]
                # verify memilih NOL padahal ada kandidat -> sering salah
                # (bukti run 47311864948: 6/10 ronde verify [] dengan
                # 1-3 kandidat -> Skip buta -> gagal). Jangan langsung
                # Skip: minta one-shot dulu; one-shot bilang [] juga ->
                # baru yakin memang tak ada yang cocok.
                # Atau jumlah tak sesuai eksplisit prompt (mis. diminta 2
                # tapi verify pilih 6) -> minta jawaban langsung sekali.
                alt_needed = (not pts) or bool(exp and len(pts) != exp)
                if alt_needed:
                    if not pts:
                        logfn("verify [] padahal ada kandidat "
                              "-> one-shot dulu")
                    else:
                        logfn(f"jumlah pilihan {len(pts)} != {exp} "
                              "-> one-shot")
                    alt = _ask_gemini(prompt, shot, "click", logfn)
                    if alt:
                        pts = alt
                    elif alt is None and not pts:
                        pts = None  # one-shot gagal -> ulangi ronde ini
                if pts is not None:
                    logfn(f"tahap-2 memilih {len(pts)}/{len(objs)} objek")
        if pts is None:
            return False
        if not pts:
            try:
                sl = _loc_any(page, cf, ".skip")
                if sl:
                    sl.first.click(timeout=5000)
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
        btn = _loc_any(page, cf, ".button-submit")
        if btn and btn.count():
            txt = (btn.first.inner_text(timeout=3000) or "").strip()
            logfn(f"tombol submit: {txt!r}")
            btn.first.click(timeout=5000)
            logfn("tombol submit diklik")
        else:
            logfn("tombol submit tak ditemukan")
    except Exception as e:
        logfn(f"submit gagal: {str(e)[:80]}")
    page.wait_for_timeout(2500)
    return True


def _find_chrome():
    """Cari binary Chromium/Chrome/Edge yang tersedia (Linux & Windows)."""
    import glob
    cands = []
    win_pats = [
        # Chrome DULU: Edge headless gagal render cryptofisher.online
        # (tombol Sign In tak muncul + reload timeout, 9 Des 01:1x).
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(
            r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.expandvars(
            r"%PROGRAMFILES%\Microsoft\Edge\Application\msedge.exe"),
    ]
    for pat in (
        os.environ.get("CHROME_PATH", ""),
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
        "/root/.cache/ms-playwright/chromium-*/chrome-linux*/chrome",
        "/root/.cache/ms-playwright/chromium-*/chrome-linux/chrome",
    ) + tuple(win_pats):
        if pat:
            cands.extend(glob.glob(pat))
    for c in cands:
        if os.path.isfile(c) and (os.name == "nt" or os.access(c, os.X_OK)):
            return c
    return None


def solve_captcha(page, timeout=500):
    """Klik checkbox hCaptcha; kalau challenge gambar muncul, solve pakai
    Gemini. -> bool."""
    # tunggu iframe hCaptcha muncul
    try:
        page.wait_for_selector("iframe[src*='hcaptcha.com']", timeout=15000)
    except Exception:
        log("iframe hCaptcha tidak muncul")
        return False

    # Jalur GRATIS & UTAMA: TRAWL (port 8191) menyelesaikan sendiri —
    # membuka modal login, klik checkbox, jawab challenge pakai vision.
    # Token disuntik ke halaman ini. Dicoba SEBELUM loop Gemini supaya
    # kuota harian tidak terbakar percuma.
    if _trawl_solve(page):
        return True

    deadline = time.time() + timeout
    clicked = False
    challenges = 0
    #18 (dulu10): bukti run47311864948 kehabisan10 percobaan padahal
    # beberapa ronde hampir benar; ronde rata-rata ~18s ->18 ~=324s,
    # masih di bawah timeout500s.
    MAX_CHALLENGES = 18
    while time.time() < deadline:
        # kuota Gemini harian habis -> solve tak mungkin lagi; berhenti
        # cepat supaya attempt ulang berikutnya dapat sisa waktu penuh.
        # TAPI coba dulu rantai berbayar: anysolver -> multibot.
        if _Q429["n"] >= Q429_GIVE_UP:
            log(f"kuota Gemini habis ({_Q429['n']}x429) -> fallback berbayar")
            if _external_solve(page):
                return True
            log("fallback berbayar gagal — solve dihentikan")
            return False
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
                    # jangan biarkan exception diam-diam membakar ronde:
                    # log dulu supaya bug cepat terlihat
                    try:
                        ok = solve_challenge(page, log)
                    except Exception as e:
                        log(f"solve_challenge error: "
                            f"{type(e).__name__}: {e}")
                        ok = False
                    if ok:
                        clicked = False  # checkbox diklik ulang sesudah verify
                    continue
                else:
                    log(f"challenge melebihi {MAX_CHALLENGES} percobaan"
                        " -> fallback berbayar")
                    if _external_solve(page):
                        return True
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
    log(f"token hCaptcha tidak terbit dalam {timeout}s -> fallback berbayar")
    if _external_solve(page):
        return True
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

    # --- mode CDP (pola ss_bot): launch playwright (pipe) sering HANG di
    # bawah Task Scheduler walau chrome terbukti bisa start (16:02,16:20,
    # 17:35, 17:47 -> timeout600s, launched pid mati sebelum connect).
    # Jadi: start chrome mandiri via Start-Process -> connect_over_cdp.
    CDP_PORT = int(os.environ.get("CF_CDP_PORT", "9225"))

    def _cdp_ready(port):
        import urllib.request
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/json/version", timeout=5) as r:
                return r.status == 200
        except Exception:
            return False

    def _ensure_chrome(port):
        if _cdp_ready(port):
            log(f"chrome CDP :{port} sudah hidup")
            return True
        if not chrome:
            return False
        import subprocess
        profile = os.path.join(os.environ.get("TEMP", os.path.expanduser("~")),
                               "cf_cdp_profile")
        args = [chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--enable-unsafe-swiftshader",
                "--disable-blink-features=AutomationControlled",
                "--dns-result-order=ipv4first",
                f"--remote-debugging-port={port}",
                f"--user-data-dir={profile}",
                "about:blank"]
        try:
            subprocess.Popen(
                args,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=(0x00000008 | 0x08000000)
                if os.name == "nt" else 0)
        except Exception as e:
            log(f"start chrome gagal: {e}")
            return False
        for i in range(45):  # mesin berat -> beri waktu sampai90s
            if _cdp_ready(port):
                log(f"chrome CDP :{port} siap ({i * 2 + 2}s)")
                return True
            time.sleep(2)
        log(f"chrome CDP :{port} tidak siap dalam90s")
        return False

    def _connect(pw_):
        return pw_.chromium.connect_over_cdp(
            f"http://127.0.0.1:{CDP_PORT}", timeout=60000)

    with sync_playwright() as pw:
        kw = {"headless": True}
        if chrome:
            kw["executable_path"] = chrome
        elif os.name == "nt":
            # Playwright bawaan belum tentu terunduh di Windows -> pakai
            # Edge sistem (channel msedge) yang selalu ada.
            kw = {"headless": True, "channel": "msedge"}
            log("pakai channel msedge (Edge sistem)")
        last_err = None
        browser = None
        if chrome:
            # jalur utama: CDP
            for att in range(3):
                try:
                    if not _ensure_chrome(CDP_PORT):
                        raise RuntimeError("chrome tidak bisa start")
                    browser = _connect(pw)
                    log(f"terhubung CDP :{CDP_PORT}")
                    break
                except Exception as e:
                    last_err = e
                    log(f"CDP gagal (percobaan {att + 1}/3): {e}")
                    time.sleep(15)
        if browser is None and chrome:
            # fallback: launch pipe lama (dulu pernah jalan di sesi SSH)
            log("CDP gagal -> fallback launch pipe")
        if browser is None:
            # RAM sempit (Kryptex+trawl+bot) bisa bikin Chrome start >180s
            # (ukur 11:27 & 13:41 gagal) -> timeout panjang +3 percobaan
            for att in range(3):
                try:
                    browser = pw.chromium.launch(
                        **kw,
                        timeout=600000,
                        args=["--no-sandbox",
                              "--disable-blink-features=AutomationControlled",
                              "--enable-unsafe-swiftshader",
                              "--disable-dev-shm-usage",
                              "--disable-gpu",
                              # cryptofisher.online via IPv6 sering lambat/timeout
                              # (goto 60s habis, 9 Des 01:53) -> pakai IPv4 dulu
                              "--dns-result-order=ipv4first"],
                        ignore_default_args=["--enable-automation"],
                    )
                    break
                except Exception as e:
                    last_err = e
                    log(f"launch gagal (percobaan {att + 1}/3): {e}")
                    time.sleep(20)
        if browser is None:
            log(f"launch gagal: {last_err}")
            return 1
        ctx = browser.new_context(
            viewport={"width": 1366, "height": 768},
            locale="en-US",
            timezone_id="UTC",
            user_agent=UA,
        )
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
            "window.chrome=window.chrome||{runtime:{}};")
        page = ctx.new_page()
        try:
            # goto bisa timeout saat jaringan sibuk (terukur 90s habis padahal
            # normal ~10-23s) -> coba3 kali
            for g in range(3):
                try:
                    page.goto(BASE + "/", wait_until="domcontentloaded",
                              timeout=120000)
                    break
                except Exception as ge:
                    log("goto retry %d/3: %s" % (g + 1, str(ge)[:90]))
                    time.sleep(5)
            else:
                raise RuntimeError("goto gagal 3x")
            # buka modal Sign In — halaman kadang lambat render (20 dtk tidak
            # cukup, terukur 6 Des 03:57) -> tunggu selector benar-benar
            # muncul (count() instan = tidak menunggu) + reload kalau gagal
            sign_in = ["button:has-text('Sign In')",
                       "a:has-text('Sign In')",
                       "text=Sign In"]
            opened = False
            for attempt in range(3):
                for sel in sign_in:
                    try:
                        page.wait_for_selector(sel, state="visible",
                                               timeout=45000)
                        page.click(sel, timeout=8000)
                        opened = True
                        break
                    except Exception:
                        continue
                if opened:
                    break
                # jejak: halaman seperti apa yang sebenarnya dimuat
                try:
                    txt = page.locator("body").inner_text(timeout=20000)[:220]
                    log("isi halaman(%d): %s" % (
                        attempt + 1, txt.replace("\n", " / ")))
                except Exception as je:
                    log("isi halaman gagal baca: %s" % str(je)[:80])
                log(f"tombol Sign In belum ada (percobaan {attempt + 1}/3) -> reload")
                try:
                    page.reload(wait_until="domcontentloaded", timeout=120000)
                except Exception as re_:
                    log("reload: %s" % str(re_)[:90])
                page.wait_for_timeout(3000)
            if not opened:
                # jejak: halaman seperti apa yang sebenarnya dimuat
                try:
                    txt = page.locator("body").inner_text(timeout=20000)[:300]
                    log("isi halaman: %s" % txt.replace("\n", " / "))
                except Exception:
                    pass
                log("tombol Sign In tidak ditemukan setelah reload")
                browser.close()
                return 1
            page.wait_for_selector("#authEmail", timeout=30000)
            page.fill("#authEmail", EMAIL)
            page.fill("#authPassword", PASSWORD)
            log("form login terisi")

            if not solve_captcha(page):
                browser.close()
                return 1

            # submit — tombol kadang tertutup/ter-disable sehingga klik Playwright
            # timeout (terukur 6 Des 04:15) -> fallback: Enter + JS click
            submitted = False
            for how in ("click", "enter", "js"):
                try:
                    if how == "click":
                        page.click("#authSubmitBtn", timeout=8000)
                    elif how == "enter":
                        page.press("#authPassword", "Enter", timeout=8000)
                    else:
                        page.eval_on_selector(
                            "#authSubmitBtn", "b => b.click()")
                    submitted = True
                    break
                except Exception as e:
                    log(f"submit via {how} gagal: {str(e)[:90]}")
            if not submitted:
                log("semua cara submit gagal")
                browser.close()
                return 1
            # server: success -> location.reload()
            try:
                page.wait_for_load_state("domcontentloaded", timeout=20000)
            except Exception:
                pass
            time.sleep(2)

            # akun kena banned? halaman login menampilkan pesan error akun
            try:
                vis = page.locator("body").inner_text(timeout=20000).lower()
            except Exception:
                vis = ""
            if "banned" in vis or "suspended" in vis:
                _mark_banned("halaman login menampilkan banned/suspended")
                log("AKUN BANNED — terdeteksi di halaman login")
                browser.close()
                return 1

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
                         "User-Agent": UA})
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
