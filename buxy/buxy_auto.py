#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
buxy_auto.py — Auto-all untuk https://buxy.top/
=================================================
Konfigurasi di bawah ini saja (TANPA CLI flags).

Yang dilakukan terus-menerus:
  1. Login otomatis (melewati Cloudflare Turnstile).
  2. Klaim bonus harian + bonus aktivitas.
  3. Menonton semua iklan surfing yang tersedia (timer -> Claim).
  4. Cek saldo; kalau sudah >= MIN_PAYOUT -> AUTO WD ke FaucetPay.
     Kode konfirmasi 6 digit dari email dibaca dari CODE_FILE (isi manual).

Kredensial TIDAK ditulis di kode (repo ini public) — diambil dari
environment:
    BUXY_EMAIL, BUXY_PASSWORD, FAUCETPAY_EMAIL
Di GitHub: isi sebagai Secrets. Lokal: export di shell / env.sh sebelum jalan.

Sakelar auto-WD: BUXY_PAYOUT (default "1" = aktif). Workflow GitHub memakai
BUXY_PAYOUT=0 karena kode konfirmasi email harus ditulis manual di mesin
lokal — jadi GitHub hanya mengumpulkan saldo.

Jalankan:  python buxy_auto.py
Stop     : kill run-forever.sh dulu, lalu proses ini (lihat README.md)
"""

import os
import re
import sys
import time
import json
import random
import shutil
import logging
import subprocess
from datetime import datetime

# =========================================================================
#  KONFIGURASI (satu-satunya tempat yang perlu diubah)
# =========================================================================
EMAIL = os.environ.get("BUXY_EMAIL", "").strip()
PASSWORD = os.environ.get("BUXY_PASSWORD", "").strip()

# Alamat / akun FaucetPay yang dipakai untuk penarikan
FAUCETPAY_PURSE = os.environ.get("FAUCETPAY_EMAIL", "").strip()

DISPLAY = ":98"                 # Xvfb sendiri, jangan pakai :97/:99 (milik bot lain)
XVFB_SIZE = "1366x768x24"
# Chrome: BUXY_CHROME > path lokal Termux > chromium bawaan Playwright (None)
_LOCAL_CHROME = ("/root/.cache/ms-playwright/chromium-1255/"
                 "chrome-linux-arm64/chrome")
CHROME = (os.environ.get("BUXY_CHROME", "").strip()
          or (_LOCAL_CHROME if os.path.exists(_LOCAL_CHROME) else None))
NODE = "/usr/bin/node"

MIN_PAYOUT = 10.0               # FaucetPay USDT minimum
PAY_SYST = "14"                 # id sistem pembayaran FaucetPay di buxy.top
PAY_SYST_NAME = "FaucetPay"

# Auto WD aktif secara default; workflow GitHub mematikan (BUXY_PAYOUT=0)
# karena kode konfirmasi 6 digit dari email harus ditulis manual.
AUTO_PAYOUT = os.environ.get("BUXY_PAYOUT", "1").strip().lower() not in (
    "0", "false", "no")

# Cookie sesi (storage_state JSON) — diisi Secret BUXY_COOKIES dari bot
# lokal. Dipakai PERTAMA kali supaya runner tidak perlu menyelesaikan
# Turnstile (IP datacenter GitHub tidak bisa menyelesaikan challenge).
BUXY_COOKIES = os.environ.get("BUXY_COOKIES", "").strip()

CHANNEL_PAGES = [               # halaman yang dipindai mencari iklan surfing
    "/earn-money-here",
    "/freeearning",
    "/subscriptions",
    "/channels",
]

ROUND_SLEEP = 600               # jeda antar ronde (detik) saat iklan habis
CODE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "code.txt")
CODE_WAIT_MAX = 90 * 60         # berapa lama menunggu kode email (detik)
LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "auto.log")

# =========================================================================

os.environ.setdefault("DISPLAY", DISPLAY)
if os.path.exists(NODE):
    os.environ.setdefault("PLAYWRIGHT_NODEJS_PATH", NODE)
elif shutil.which("node"):
    os.environ.setdefault("PLAYWRIGHT_NODEJS_PATH", shutil.which("node"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8"),
              logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("buxy")


# ---------------------------------------------------------------- utils ---
def ensure_display():
    """Pastikan Xvfb benar-benar hidup (dicek lewat socket asli, bukan env)."""
    sock = "/tmp/.X11-unix/X" + DISPLAY.lstrip(":")
    if os.path.exists(sock):
        return True
    subprocess.Popen(
        [shutil.which("Xvfb") or "/usr/bin/Xvfb",
         DISPLAY, "-screen", "0", XVFB_SIZE, "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for _ in range(60):
        if os.path.exists(sock):
            log.info("Xvfb %s hidup", DISPLAY)
            return True
        time.sleep(0.2)
    log.error("Xvfb %s gagal start", DISPLAY)
    return False


def rnd(a, b):
    return random.uniform(a, b)


def parse_num(s):
    if not s:
        return 0.0
    s = re.sub(r"[^\d.,-]", "", str(s)).replace(",", "")
    try:
        return float(s)
    except ValueError:
        return 0.0


# ----------------------------------------------------------- browser ------
def launch_browser(pw):
    ensure_display()
    br = pw.chromium.launch(
        headless=False,
        executable_path=CHROME,
        args=["--no-sandbox", "--disable-dev-shm-usage",
              "--disable-blink-features=AutomationControlled",
              "--window-size=1366,768"],
    )
    ctx = br.new_context(
        viewport={"width": 1366, "height": 768},
        locale="en-US",
        timezone_id="Asia/Jakarta",
    )
    ctx.set_default_timeout(45000)
    return br, ctx


def solve_turnstile(pg, timeout=150):
    """Turnstile butuh satu klik checkbox; token disimpan di data-ts-token."""
    from playwright.sync_api import sync_playwright  # noqa: F401
    end = time.time() + timeout
    clicks = 0
    while time.time() < end:
        tok = pg.evaluate(
            "()=>{const e=document.querySelector('.captcha_ts');"
            "return e?(e.dataset.tsToken||''):''}"
        )
        if tok:
            log.info("Turnstile solved (%d klik)", clicks)
            return tok
        for f in pg.frames:
            if "challenges.cloudflare.com" in (f.url or ""):
                try:
                    f.locator("body").click(position={"x": 30, "y": 30}, timeout=3000)
                    clicks += 1
                except Exception:
                    pass
                break
        pg.wait_for_timeout(2500)
    log.warning("Turnstile tidak selesai dalam %ds", timeout)
    return None


def try_saved_cookies(pg):
    """Jalur cookie: muat BUXY_COOKIES (storage_state) lalu cek login.

    Return True kalau sudah login — Turnstile dilewati sama sekali.
    Dipakai karena IP datacenter GitHub tidak bisa menyelesaikan challenge
    Turnstile (host brunhild.challenges.cloudflare.com IPv6-only + widget
    tidak mau menyelesaikan challenge dari IP tersebut).
    """
    if not BUXY_COOKIES:
        return False
    try:
        data = json.loads(BUXY_COOKIES)
        cookies = data.get("cookies") if isinstance(data, dict) else data
        if not cookies:
            return False
        pg.context.add_cookies(cookies)
        pg.goto("https://buxy.top/channels", wait_until="domcontentloaded",
                timeout=45000)
        pg.wait_for_timeout(3500)
        if is_logged_in(pg):
            log.info("Login sukses via cookie tersimpan (%d cookie)",
                     len(cookies))
            return True
        log.info("cookie tersimpan tidak berlaku — lanjut Turnstile")
    except Exception as e:
        log.warning("muat cookie gagal: %s", e)
    return False


def login(pg):
    if try_saved_cookies(pg):
        return True
    log.info("Login %s ...", EMAIL)
    pg.goto("https://buxy.top/", wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(3000)

    pg.evaluate("()=>get_open_block_acc(2)")
    pg.wait_for_timeout(2500)
    pg.fill("#login", EMAIL)
    pg.fill("#pas", PASSWORD)
    pg.click("#login_btn")
    pg.wait_for_timeout(6000)

    if "/channels" in pg.url or is_logged_in(pg):
        log.info("Login sukses tanpa captcha")
        return True

    if not solve_turnstile(pg, 150):
        return False

    pg.evaluate("()=>check_captcha_c('')")
    secret = ""
    for _ in range(40):
        secret = pg.evaluate(
            "()=>{const e=document.getElementById('hidden_secret_captcha_key');"
            "return e?e.value:''}"
        )
        if secret:
            break
        pg.wait_for_timeout(500)
    if not secret:
        log.error("secret_captcha_key tidak didapat")
        return False

    pg.click("#login_btn")
    for _ in range(50):
        if "/channels" in pg.url or is_logged_in(pg):
            log.info("Login sukses (captcha dilewati)")
            return True
        pg.wait_for_timeout(500)
    log.error("Login gagal, url=%s", pg.url)
    return False


def is_logged_in(pg):
    """Situs menaruh elemen #balance di header hanya untuk user yang login."""
    try:
        return bool(pg.evaluate("()=>!!document.getElementById('balance')"))
    except Exception:
        return False


def ensure_login(pg):
    """Pastikan masih login; kalau sesi habis, login ulang (Turnstile lagi)."""
    if is_logged_in(pg):
        return True
    log.info("Sesi tampak habis — cek ulang ke /channels")
    try:
        pg.goto("https://buxy.top/channels", wait_until="domcontentloaded", timeout=45000)
        pg.wait_for_timeout(3500)
    except Exception:
        pass
    if is_logged_in(pg):
        return True
    return login(pg)


# ------------------------------------------------------------ balance -----
def get_balance(pg):
    try:
        v = pg.evaluate("()=>{const e=document.getElementById('balance');"
                        "return e?e.innerText:''}")
        return parse_num(v)
    except Exception as e:
        log.warning("baca balance gagal: %s", e)
        return 0.0


def refresh_balance(pg):
    try:
        pg.goto("https://buxy.top/channels", wait_until="domcontentloaded", timeout=45000)
        pg.wait_for_timeout(3500)
    except Exception:
        pass
    return get_balance(pg)


# ------------------------------------------------------------- bonus -----
def claim_bonus(pg):
    """Klaim bonus harian + bonus aktivitas di halaman /bonus."""
    try:
        pg.goto("https://buxy.top/bonus", wait_until="domcontentloaded", timeout=45000)
        pg.wait_for_timeout(4500)
    except Exception as e:
        log.warning("buka /bonus gagal: %s", e)
        return

    for sel, name in [("#act_claim", "bonus harian"),
                      ("#act_claim_off", "bonus aktivitas")]:
        try:
            b = pg.locator(sel).first
            if not b.count():
                continue
            # tombol bisa belum ter-render saat halaman baru dibuka
            for _ in range(3):
                if b.is_visible():
                    break
                pg.wait_for_timeout(2500)
            if not b.is_visible():
                log.info("%s: tidak tersedia", name)
                continue
            if b.is_disabled():
                log.info("%s: masih terkunci (belum cukup accrual)", name)
                continue
            before = get_balance(pg)
            b.click()
            pg.wait_for_timeout(6000)
            after = get_balance(pg)
            log.info("%s: diklaim, saldo %.6f -> %.6f", name, before, after)
        except Exception as e:
            log.warning("%s gagal: %s", name, e)
        pg.wait_for_timeout(1500)


# --------------------------------------------------------------- surf -----
# Halaman sistem yang bukan channel (supaya tidak ikut dipindai)
NON_CHANNEL_SLUGS = {
    "channels", "subscriptions", "bonus", "user", "payin", "payout", "history",
    "referrals", "messages", "setting", "settings", "faq", "logout", "login",
    "my_surfing", "my_tasks", "my_ads", "freeearning", "earn-money-here",
    "onlineincome", "purchases", "notifications", "help", "tos", "privacy",
    "my-earnings", "feed", "search", "news", "promo",
}


def discover_channel_pages(pg, limit=40):
    """Ambil slug channel dari /subscriptions dan /channels (link internal)."""
    found = []
    for path in ("/subscriptions", "/channels"):
        try:
            pg.goto("https://buxy.top" + path, wait_until="domcontentloaded", timeout=45000)
            pg.wait_for_timeout(3500)
            # scroll bertahap supaya feed lazy-load ikut terbaca
            for _ in range(5):
                pg.mouse.wheel(0, 5000)
                pg.wait_for_timeout(1600)
            slugs = pg.evaluate(
                "()=>[...new Set([...document.querySelectorAll('a[href]')]"
                ".map(a=>a.getAttribute('href'))"
                ".filter(h=>/^\\/[A-Za-z0-9_-]{2,40}$/.test(h))"
                ".map(h=>h.slice(1)))]"
            )
            for s in slugs:
                if s not in NON_CHANNEL_SLUGS and s not in found:
                    found.append(s)
        except Exception as e:
            log.warning("deteksi channel di %s gagal: %s", path, e)
    log.info("ditemukan %d channel: %s", len(found), ", ".join(found[:limit]))
    return ["/" + s for s in found[:limit]]


VIDEO_FIND_JS = """()=>{
  const out=[];
  document.querySelectorAll('video').forEach((v,i)=>{
    out.push({kind:'video', i:i, src:(v.currentSrc||v.src||'').slice(0,140)});
  });
  document.querySelectorAll('iframe').forEach((f,i)=>{
    const s=(f.src||'');
    if(/youtu|vk\\.com|dailymotion|tiktok|vimeo|ok\\.ru|rutube|streamable/i.test(s))
      out.push({kind:'iframe', i:i, src:s.slice(0,140)});
  });
  document.querySelectorAll('[data-type="video"],[data-post-type="video"],[data-kind="video"],'+
                           '.channel_post_video,.post_video,.video_post,.bl_video')
    .forEach((e,i)=>out.push({kind:'card', i:i, cls:(e.className||'').toString().slice(0,90)}));
  return out.slice(0,12);
}"""


def scan_videos(pg):
    """Cari post video di halaman yang sedang terbuka (defensif: banyak varian)."""
    try:
        return pg.evaluate(VIDEO_FIND_JS)
    except Exception as e:
        log.warning("scan video gagal: %s", e)
        return []


def collect_surf_links(pg, pages=None):
    """Pindai halaman -> (link surfing, halaman yang memuat video)."""
    links = []
    video_pages = []
    for path in (pages or CHANNEL_PAGES):
        try:
            pg.goto("https://buxy.top" + path, wait_until="domcontentloaded", timeout=45000)
            pg.wait_for_timeout(3500)
            pg.mouse.wheel(0, 5000)
            pg.wait_for_timeout(2500)
            got = pg.evaluate(
                "()=>[...document.querySelectorAll('a[href*=\"viewing_channel\"]')]"
                ".map(a=>a.href)"
            )
            vids = scan_videos(pg)
            if got or vids:
                log.info("%s -> surfing=%d video=%d", path, len(got), len(vids))
            links += got
            if vids:
                video_pages.append({"page": path, "items": vids})
        except Exception as e:
            log.warning("pindai %s gagal: %s", path, e)
        pg.wait_for_timeout(600)
    log.info("pindai selesai: %d iklan surfing, %d halaman ber-video",
             len(set(links)), len(video_pages))
    return list(dict.fromkeys(links)), video_pages


FAKE_UNFOCUS_JS = """() => {
  // Halaman iklan new-tab hanya menjalankan timer saat dianggap tidak fokus
  // (nf_sync: document.hidden || !document.hasFocus()).  Playwright/Xvfb tidak
  // pernah mengubah visibilityState, jadi kondisinya disimulasikan.
  try { Object.defineProperty(document, 'hidden', {get: () => true, configurable: true}); } catch (e) {}
  try { document.hasFocus = () => false; } catch (e) {}
  try { document.dispatchEvent(new Event('visibilitychange')); } catch (e) {}
  try { window.dispatchEvent(new Event('blur')); } catch (e) {}
  return {hidden: document.hidden, focus: document.hasFocus()};
}"""


def do_subscribe(ctx, href):
    """Subscribe ke channel lewat tombol .js_subscribe_btn. -> bool.

    Iklan surfing tertentu hanya terbuka kalau sudah subscribe channel-nya
    (halaman gate hanya menampilkan "Subscribe to the channel").
    """
    sp = ctx.new_page()
    try:
        sp.goto("https://buxy.top" + href, wait_until="domcontentloaded", timeout=45000)
        sp.wait_for_timeout(3500)
        b = sp.locator("button.js_subscribe_btn").first
        if not b.count():
            log.info("subscribe %s: tombol tidak ditemukan", href)
            return False
        label = (b.inner_text() or "").strip().lower()
        if "unsubscribe" in label:
            return True                      # sudah subscribe sebelumnya
        if not b.is_visible():
            log.info("subscribe %s: tombol tidak terlihat", href)
            return False
        b.click()
        sp.wait_for_timeout(4500)
        log.info("subscribe %s: diklik (label sesudah: %r)",
                 href, (sp.locator("button.js_subscribe_btn").first.inner_text() or "").strip()
                 if sp.locator("button.js_subscribe_btn").count() else "-")
        return True
    except Exception as e:
        log.warning("subscribe %s gagal: %s", href, e)
        return False
    finally:
        try:
            sp.close()
        except Exception:
            pass


def _try_claim(pg):
    """Kalau tombol Claim sudah terlihat, klik. -> (sukses, jumlah, teks)."""
    b = pg.locator("button:has-text('Claim')").first
    if not (b.count() and b.is_visible()):
        return False, 0.0, ""
    txt = b.inner_text().replace("\n", " ").strip()
    b.click()
    pg.wait_for_timeout(4500)
    m = re.search(r"([\d.,]+)", txt)
    return True, (parse_num(m.group(1)) if m else 0.0), txt


def watch_surf(ctx, url, idx, total):
    """Buka 1 iklan surfing -> (sukses, jumlah).

    Tiga bentuk halaman iklan:
      * gate    — "Subscribe to the channel": subscribe dulu, buka ulang URL
      * new-tab — klik "Open the site": timer 5 dtk jalan saat halaman tidak
                  fokus, lalu tombol Claim muncul
      * biasa   — angka hitung mundur, lalu tombol Claim
    """
    pg = ctx.new_page()
    try:
        pg.goto(url, wait_until="domcontentloaded", timeout=45000)
        pg.wait_for_timeout(1800)

        # ---- (a) terkunci: harus subscribe channel dulu ----
        if "Subscribe to the channel" in (pg.evaluate("()=>document.body.innerText") or ""):
            href = pg.evaluate("""()=>{const a=[...document.querySelectorAll('a')]
                .find(x=>/Back to channel/.test(x.innerText||''));
                return a?a.getAttribute('href'):null}""")
            log.info("surf [%d/%d] terkunci — subscribe dulu ke %s", idx, total, href or "?")
            if not href or not do_subscribe(ctx, href):
                log.info("surf [%d/%d] dilewat (subscribe tidak berhasil)", idx, total)
                return False, 0.0
            pg.goto(url, wait_until="domcontentloaded", timeout=45000)
            pg.wait_for_timeout(2500)
            if "Subscribe to the channel" in (pg.evaluate("()=>document.body.innerText") or ""):
                log.info("surf [%d/%d] masih terkunci setelah subscribe", idx, total)
                return False, 0.0

        # ---- (b) iklan new-tab: timer jalan saat halaman tidak fokus ----
        if pg.locator("a.serf_open_site").count():
            try:
                with ctx.expect_page(timeout=6000) as np:
                    pg.locator("a.serf_open_site").first.click()
                np.value.close()             # tab iklan dibuka lalu ditutup lagi
            except Exception:
                pass                         # tab tidak terbuka — klik tetap terhitung
            pg.evaluate(FAKE_UNFOCUS_JS)
            log.info("surf [%d/%d] new-tab: timer 5 dtk dijalankan", idx, total)
            t0 = time.time()
            while time.time() - t0 < 30:
                done, amt, txt = _try_claim(pg)
                if done:
                    log.info("surf [%d/%d] CLAIM '%s'", idx, total, txt)
                    return True, amt
                pg.wait_for_timeout(1000)
            log.info("surf [%d/%d] new-tab: timer tidak selesai", idx, total)
            return False, 0.0

        # ---- (c) iklan biasa: hitung mundur lalu Claim ----
        deadline = time.time() + 95          # batas total (ad 60 dtk + jeda)
        saw_countdown = False
        idle = 0
        while time.time() < deadline:
            done, amt, txt = _try_claim(pg)
            if done:
                log.info("surf [%d/%d] CLAIM '%s'", idx, total, txt)
                return True, amt

            if not saw_countdown:
                top = pg.evaluate("()=>(document.body.innerText||'').trim().split(/\\n+/)[0]||''")
                if re.fullmatch(r"\d{1,3}", top.strip()):
                    saw_countdown = True
                    log.info("surf [%d/%d] hitung mundur %ss", idx, total, top.strip())

            idle += 1
            # 8 detik tanpa countdown & tanpa Claim -> iklan tidak tersedia
            if idle >= 8 and not saw_countdown:
                txt = pg.evaluate("()=>(document.body.innerText||'').slice(0,160)")
                log.info("surf [%d/%d] dilewat (tidak tersedia): %s",
                         idx, total, txt.replace("\n", " / ")[:120])
                return False, 0.0
            pg.wait_for_timeout(1000)

        log.info("surf [%d/%d] timeout", idx, total)
        return False, 0.0
    except Exception as e:
        log.warning("surf [%d/%d] error: %s", idx, total, e)
        return False, 0.0
    finally:
        try:
            pg.close()
        except Exception:
            pass


_DISCOVER = {"at": 0.0, "pages": []}
DISCOVER_TTL = 1800          # detik — refresh daftar channel tiap 30 menit


def get_scan_pages(pg):
    """Halaman tetap + channel yang ditemukan (di-cache)."""
    if time.time() - _DISCOVER["at"] > DISCOVER_TTL or not _DISCOVER["pages"]:
        try:
            _DISCOVER["pages"] = discover_channel_pages(pg)
            _DISCOVER["at"] = time.time()
        except Exception as e:
            log.warning("deteksi channel gagal: %s", e)
    out = list(CHANNEL_PAGES)
    for p in _DISCOVER["pages"]:
        if p not in out:
            out.append(p)
    return out


def watch_video(ctx, page_url, idx, total):
    """Putar post video di sebuah halaman channel. -> (sukses, jumlah).

    Dua kemungkinan bentuk konten:
      * <video> HTML5  -> diputar langsung di halaman
      * iframe embed   -> dibuka di tab baru selama ±45 detik
    Hadiah dianggap masuk kalau tombol Claim muncul atau saldo naik.
    """
    pg = ctx.new_page()
    try:
        pg.goto("https://buxy.top" + page_url, wait_until="domcontentloaded", timeout=45000)
        pg.wait_for_timeout(3500)
        pg.mouse.wheel(0, 5000)
        pg.wait_for_timeout(2000)
        bal0 = get_balance(pg)

        # ---- (a) <video> HTML5 ----
        n = pg.evaluate("""()=>{let n=0;document.querySelectorAll('video').forEach(v=>{
            try{v.muted=true; v.playsInline=true; v.play(); n++;}catch(e){}});return n;}""")
        if n:
            log.info("video [%d/%d] memutar %d <video> di %s", idx, total, n, page_url)
            for _ in range(75):
                fin = pg.evaluate("""()=>{const v=[...document.querySelectorAll('video')];
                    return v.length>0 && v.every(x=>x.ended || (x.paused && x.currentTime>0));}""")
                b = pg.locator("button:has-text('Claim')").first
                if b.count() and b.is_visible():
                    break
                if fin:
                    break
                pg.wait_for_timeout(2000)

        # ---- (b) iframe embed video ----
        else:
            src = pg.evaluate("""()=>{const f=[...document.querySelectorAll('iframe')]
                .find(x=>/youtu|vk\\.com|dailymotion|tiktok|vimeo|ok\\.ru|rutube|streamable/i.test(x.src||''));
                return f?(f.src||''):'';}""")
            if not src:
                return False, 0.0
            log.info("video [%d/%d] membuka embed %s", idx, total, src[:70])
            pg2 = ctx.new_page()
            try:
                pg2.goto(src, wait_until="domcontentloaded", timeout=45000)
                pg2.wait_for_timeout(45000)
            except Exception as e:
                log.warning("video [%d/%d] embed gagal: %s", idx, total, e)
            finally:
                try:
                    pg2.close()
                except Exception:
                    pass

        # ---- klaim hadiah (jika ada) ----
        for _ in range(15):
            b = pg.locator("button:has-text('Claim')").first
            if b.count() and b.is_visible():
                txt = b.inner_text().replace("\n", " ").strip()
                b.click()
                pg.wait_for_timeout(4500)
                bal1 = get_balance(pg)
                log.info("video [%d/%d] CLAIM '%s' saldo %.6f -> %.6f",
                         idx, total, txt, bal0, bal1)
                m = re.search(r"([\d.,]+)", txt)
                return True, (parse_num(m.group(1)) if m else max(0.0, bal1 - bal0))
            pg.wait_for_timeout(2000)

        bal1 = get_balance(pg)
        if bal1 > bal0 + 1e-9:
            log.info("video [%d/%d] menonton OK, saldo %.6f -> %.6f", idx, total, bal0, bal1)
            return True, bal1 - bal0
        log.info("video [%d/%d] ditonton, belum ada hadiah terdeteksi (%s)",
                 idx, total, page_url)
        return False, 0.0
    except Exception as e:
        log.warning("video [%d/%d] error: %s", idx, total, e)
        return False, 0.0
    finally:
        try:
            pg.close()
        except Exception:
            pass


def do_surf_round(ctx, pg):
    pages = get_scan_pages(pg)
    links, video_pages = collect_surf_links(pg, pages)

    ok = 0
    gained = 0.0

    if links:
        log.info("Menonton %d iklan surfing", len(links))
        for i, u in enumerate(links, 1):
            s, amt = watch_surf(ctx, u, i, len(links))
            if s:
                ok += 1
                gained += amt
            pg.wait_for_timeout(int(rnd(800, 2200)))
    else:
        log.info("Tidak ada iklan surfing tersedia")

    if video_pages:
        log.info("Menonton video di %d halaman", len(video_pages))
        for i, vp in enumerate(video_pages, 1):
            s, amt = watch_video(ctx, vp["page"], i, len(video_pages))
            if s:
                ok += 1
                gained += amt
            pg.wait_for_timeout(int(rnd(800, 2200)))

    return ok, gained


# ------------------------------------------------------------ payout ------
def read_code_file():
    try:
        raw = open(CODE_FILE, "r", encoding="utf-8").read()
    except FileNotFoundError:
        return None
    m = re.search(r"\b(\d{6})\b", raw)
    return m.group(1) if m else None


def wait_for_code():
    log.warning("=" * 62)
    log.warning("WD butuh KODE KONFIRMASI 6 digit dari email %s", EMAIL)
    log.warning("Buka inbox Anda, lalu tulis kodenya ke file:")
    log.warning("    %s", CODE_FILE)
    log.warning("Contoh isi file:  123456")
    log.warning("Script menunggu sampai %d menit.", CODE_WAIT_MAX // 60)
    log.warning("=" * 62)
    end = time.time() + CODE_WAIT_MAX
    while time.time() < end:
        code = read_code_file()
        if code:
            log.info("Kode diterima: %s", code)
            try:
                os.replace(CODE_FILE, CODE_FILE + ".used")
            except Exception:
                pass
            return code
        time.sleep(5)
    log.error("Kode tidak pernah diberikan, WD dibatalkan.")
    return None


def read_toast(pg):
    """Ambil teks notifikasi/toast yang sedang tampil."""
    try:
        return pg.evaluate("""()=>{
          const sels=['.toast','.toasts','.toast_wrap','#toast_wrap','.msg_box',
                      '.pedit_notification','.text_warning'];
          for(const s of sels){
            const e=document.querySelector(s);
            if(e){const t=(e.innerText||'').trim().replace(/\\s+/g,' ');
                  if(t) return t.slice(0,300);}
          }
          return '';}""")
    except Exception:
        return ""


def payout_dry_run(pg):
    """Verifikasi form Withdraw TANPA menekan tombol Withdraw.

    Dipanggil sekali di awal supaya selector (FaucetPay, #pay_syst, #purse,
    #sum_p, tombol All) benar-benar valid sebelum saldo mencukupi.
    """
    try:
        pg.goto("https://buxy.top/payout", wait_until="domcontentloaded", timeout=45000)
        pg.wait_for_timeout(5000)
    except Exception as e:
        log.warning("[dry-run] buka /payout gagal: %s", e)
        return False

    bal = get_balance(pg)
    fp = pg.locator("button:has-text('%s')" % PAY_SYST_NAME).first
    if not fp.count():
        log.error("[dry-run] tombol %s TIDAK ADA — form WD bermasalah", PAY_SYST_NAME)
        return False
    fp.click()
    pg.wait_for_timeout(2500)

    ps = pg.evaluate("()=>{const e=document.getElementById('pay_syst');return e?e.value:''}")
    allb = pg.locator(".container_load button:has-text('All')").first
    all_ok = bool(allb.count() and allb.is_visible())
    if all_ok:
        try:
            allb.click()
            pg.wait_for_timeout(1200)
        except Exception:
            all_ok = False
    try:
        pg.fill("#purse", FAUCETPAY_PURSE)
    except Exception as e:
        log.error("[dry-run] isi #purse gagal: %s", e)
        return False
    pg.wait_for_timeout(600)
    purse = pg.evaluate("()=>{const e=document.getElementById('purse');return e?e.value:''}")
    sumv = pg.evaluate("()=>{const e=document.getElementById('sum_p');return e?e.value:''}")
    wd = pg.locator("button:has-text('Withdraw')").first
    wd_ok = bool(wd.count() and wd.is_visible())

    ok = (ps == PAY_SYST) and (purse == FAUCETPAY_PURSE) and wd_ok
    log.info("[dry-run] payout form: pay_syst=%s (harus %s) | purse=%r | sum=%r | "
             "tombolAll=%s | tombolWithdraw=%s -> %s",
             ps, PAY_SYST, purse, sumv, all_ok, wd_ok, "OK" if ok else "GAGAL")
    if not ok:
        log.error("[dry-run] FORM WD BELUM SIAP — periksa selector sebelum saldo cukup")
    return ok


def do_payout(pg):
    """Auto WD ke FaucetPay. True bila permintaan terkirim/dikonfirmasi."""
    try:
        pg.goto("https://buxy.top/payout", wait_until="domcontentloaded", timeout=45000)
        pg.wait_for_timeout(5000)
    except Exception as e:
        log.warning("buka /payout gagal: %s", e)
        return False

    bal = get_balance(pg)
    log.info("Payout: saldo %.6f (minimum %.0f)", bal, MIN_PAYOUT)
    if bal < MIN_PAYOUT:
        return False

    # 1. pilih sistem FaucetPay
    fp = pg.locator("button:has-text('%s')" % PAY_SYST_NAME).first
    if not fp.count():
        log.error("Tombol %s tidak ditemukan", PAY_SYST_NAME)
        return False
    fp.click()
    pg.wait_for_timeout(2500)
    ps = pg.evaluate("()=>{const e=document.getElementById('pay_syst');return e?e.value:''}")
    log.info("sistem pembayaran -> %s (id=%s)", PAY_SYST_NAME, ps)

    # 2. jumlah: pakai tombol All (nilainya dibakar saat render = saldo saat itu)
    allb = pg.locator(".container_load button:has-text('All')").first
    if allb.count() and allb.is_visible():
        try:
            allb.click()
            pg.wait_for_timeout(1500)
        except Exception:
            pass
    amount = parse_num(pg.evaluate("()=>{const e=document.getElementById('sum_p');return e?e.value:''}"))
    if amount < MIN_PAYOUT:
        amount = bal
        pg.evaluate("""(v)=>{const e=document.getElementById('sum_p');
            if(e){e.value=v; e.dispatchEvent(new Event('input',{bubbles:true}));}}""",
                    ("%.6f" % bal).rstrip("0").rstrip("."))
        pg.wait_for_timeout(800)

    # 3. dompet FaucetPay
    try:
        pg.fill("#purse", FAUCETPAY_PURSE)
    except Exception:
        pg.evaluate("""(v)=>{const e=document.getElementById('purse');
            if(e){e.value=v; e.dispatchEvent(new Event('input',{bubbles:true}));}}""",
                    FAUCETPAY_PURSE)
    pg.wait_for_timeout(800)

    log.info("Withdraw %.6f -> %s (%s)", amount, FAUCETPAY_PURSE, PAY_SYST_NAME)

    # 4. tombol Withdraw
    wd = pg.locator("button:has-text('Withdraw')").first
    if not wd.count():
        log.error("Tombol Withdraw tidak ditemukan")
        return False
    wd.click()
    pg.wait_for_timeout(7000)

    # 5. apakah minta kode konfirmasi email?
    need_code = False
    try:
        modal = pg.locator("#modal_add_9")
        need_code = bool(modal.count() and modal.first.is_visible())
    except Exception:
        pass

    if not need_code:
        bal_mid = get_balance(pg)
        if bal_mid < bal - 1e-9:
            log.info("WD sukses tanpa kode: saldo %.6f -> %.6f", bal, bal_mid)
            return True
        log.warning("WD belum terkonfirmasi (saldo tetap %.6f). Pesan: %s",
                    bal_mid, read_toast(pg) or "(tidak ada toast)")
        return False

    # kode diminta -> pastikan kode dikirim, lalu tunggu dari file
    try:
        rs = pg.locator("#btn_resend_code").first
        if rs.count() and rs.is_visible():
            rs.click()
            pg.wait_for_timeout(4000)
    except Exception:
        pass

    code = wait_for_code()
    if not code:
        return False

    try:
        pg.fill("#code", code)
        pg.wait_for_timeout(800)
        cf = pg.locator("#btn_confirm_verification_payout").first
        if cf.count():
            cf.click()
        else:
            pg.evaluate("()=>confirm_verification_payout()")
        pg.wait_for_timeout(9000)
    except Exception as e:
        log.error("submit kode gagal: %s", e)
        return False

    bal2 = get_balance(pg)
    msg = read_toast(pg)
    if bal2 < bal - 1e-9:
        log.info("WD DIKONFIRMASI: saldo %.6f -> %.6f  %s", bal, bal2, msg)
        return True
    log.warning("kode dikirim tapi saldo belum berubah (%.6f). Pesan: %s", bal2,
                msg or pg.evaluate("()=>document.body.innerText.slice(0,300)").replace("\n", " / "))
    return False


# --------------------------------------------------------------- main -----
def main():
    from playwright.sync_api import sync_playwright

    if not EMAIL or not PASSWORD:
        log.error("BUXY_EMAIL / BUXY_PASSWORD kosong — isi environment dulu "
                  "(GitHub: Settings > Secrets; lokal: export sebelum jalan).")
        sys.exit(2)
    if not FAUCETPAY_PURSE:
        log.error("FAUCETPAY_EMAIL kosong — isi environment dulu.")
        sys.exit(2)

    log.info("=" * 60)
    log.info("buxy_auto dimulai | target WD %s min %.0f | auto-WD: %s",
             PAY_SYST_NAME, MIN_PAYOUT, "AKTIF" if AUTO_PAYOUT else "MATI")
    log.info("=" * 60)

    with sync_playwright() as p:
        br = ctx = None
        pg = None
        dry_done = False
        dry_tries = 0
        while True:
            try:
                if br is None:
                    br, ctx = launch_browser(p)
                    pg = ctx.new_page()
                    if not login(pg):
                        log.error("login gagal, ulangi dalam 60s")
                        try:
                            br.close()
                        except Exception:
                            pass
                        br = ctx = pg = None
                        time.sleep(60)
                        continue
                    log.info("saldo awal: %.6f", get_balance(pg))
                    dry_done = False
                    dry_tries = 0

                # ---------- ronde ----------
                ensure_login(pg)

                # verifikasi form WD (tanpa menekan Withdraw) — maks 3 percobaan
                if AUTO_PAYOUT and not dry_done and dry_tries < 3:
                    dry_tries += 1
                    dry_done = payout_dry_run(pg)
                    ensure_login(pg)

                claim_bonus(pg)

                before = refresh_balance(pg)
                log.info("saldo sebelum surfing: %.6f", before)

                ok, gained = do_surf_round(ctx, pg)
                after = refresh_balance(pg)
                log.info("surf selesai: %d iklan, estimasi +%.6f, saldo %.6f -> %.6f",
                         ok, gained, before, after)

                # ---------- auto WD ----------
                if not AUTO_PAYOUT:
                    pass                      # GitHub mode: kumpulkan saldo saja
                elif after >= MIN_PAYOUT:
                    log.info("Saldo mencukupi! Menjalankan auto WD ke FaucetPay...")
                    do_payout(pg)
                    after = get_balance(pg)
                else:
                    sisa = MIN_PAYOUT - after
                    log.info("Saldo belum cukup, kurang %.6f lagi", sisa)

                if ok == 0:
                    log.info("Iklan habis/ tidak ada yang baru — istirahat %d detik", ROUND_SLEEP)
                    time.sleep(ROUND_SLEEP)
                else:
                    time.sleep(int(rnd(20, 60)))

            except KeyboardInterrupt:
                log.info("Dihentikan user")
                break
            except Exception as e:
                log.error("ronde error: %s", e, exc_info=True)
                try:
                    if br:
                        br.close()
                except Exception:
                    pass
                br = ctx = pg = None
                time.sleep(45)

        try:
            if br:
                br.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
