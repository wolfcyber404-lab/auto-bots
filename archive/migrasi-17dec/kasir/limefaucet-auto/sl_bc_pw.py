#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sl_bc_pw.py - BitcoTasks slider puzzle via Playwright + Chrome (input ASLI).

Playwright mouse.* -> CDP Input.dispatchMouseEvent -> isTrusted=true,
jadi handler asli (grab/move/drop/check) jalan penuh + telemetri dibangun
oleh halaman sendiri.

Alur:
  1. buka URL shortlink segar (sl_bc_url.txt)
  2. tunggu timer + widget puzzle (2 img)
  3. hitung celah (numpy template match) -> target px halaman
  4. drag knob closed-loop: baca transform piece, steering proporsional,
     jeda 100-145ms/langkah, jitter -> human-like (np/ps terisi)
  5. tunggu captcha_valid -> klik Continue -> tangkap URL tujuan
"""
import json
import os
import subprocess
import sys
import time

import numpy as np
from PIL import Image
import io
import base64

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BASE = r"C:\Users\botkasir"


def log(*a):
    print(*a, flush=True)


def data_to_img(uri):
    return Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1])))


def find_gap(bg_uri, pc_uri):
    """Cari x asal piece: korelasi Pearson (invarian glow/brightness) pada
    mask interior (buang tepi outline). Puncak sangat tajam (~0.99)."""
    from PIL import ImageFilter
    bg = np.asarray(data_to_img(bg_uri).convert("RGB")).astype(np.float64)
    pc = np.asarray(data_to_img(pc_uri).convert("RGBA")).astype(np.float64)
    H, W, _ = bg.shape
    ph, pw, _ = pc.shape
    a = pc[:, :, 3] > 128
    if int(a.sum()) == 0:
        a = np.ones((ph, pw), bool)
    # interior: erode 3px (buang outline piece)
    am = Image.fromarray((a * 255).astype(np.uint8))
    inner = np.asarray(am.filter(ImageFilter.MinFilter(7))) > 127
    mask = inner if int(inner.sum()) >= 40 else a
    gb = bg[:, :, 0] * .299 + bg[:, :, 1] * .587 + bg[:, :, 2] * .114
    gp = pc[:, :, 0] * .299 + pc[:, :, 1] * .587 + pc[:, :, 2] * .114
    p = gp[mask]
    p = p - p.mean()
    pd = np.sqrt((p * p).sum())
    best, bx = -1.0, 0
    for x in range(0, W - pw + 1):
        b = gb[:, x:x + pw][mask]
        b = b - b.mean()
        d = np.sqrt((b * b).sum())
        if d < 1e-6:
            continue
        r = float((b * p).sum() / (d * pd))
        if r > best:
            best, bx = r, x
    return bx, {"bg": (W, H), "piece": (pw, ph), "pearson": round(best, 3)}


GET_JS = """JSON.stringify((function(){
  var H=document.getElementById('captcha-active')||
         document.getElementById('captcha-holder');
  if(!H) return null;
  var imgs=H.querySelectorAll('img');
  if(imgs.length<2) return null;
  var bg=imgs[0], pc=imgs[1];
  var knob=H.querySelector('hpnlvfbgp');
  if(!knob){ var all=H.querySelectorAll('*');
    for(var i=0;i<all.length;i++)
      if(getComputedStyle(all[i]).cursor==='grab'){knob=all[i];break;} }
  if(!knob) return null;
  var track=knob.parentElement;
  var br=bg.getBoundingClientRect(), kr=knob.getBoundingClientRect(),
        tr=track.getBoundingClientRect(), pr=pc.getBoundingClientRect();
  var k=br.width/(bg.naturalWidth||1);
  var m=/translateX\\((-?[\\d.]+)px\\)/.exec(pc.style.transform||'');
  return {
    bgSrc:bg.src, pcSrc:pc.src, k:k,
    bgData:(function(){try{var c=document.createElement('canvas');
      c.width=bg.naturalWidth;c.height=bg.naturalHeight;
      c.getContext('2d').drawImage(bg,0,0);return c.toDataURL('image/png');
      }catch(e){return ''}})(),
    pcData:(function(){try{var c=document.createElement('canvas');
      c.width=pc.naturalWidth;c.height=pc.naturalHeight;
      c.getContext('2d').drawImage(pc,0,0);return c.toDataURL('image/png');
      }catch(e){return ''}})(),
    bgNat:[bg.naturalWidth,bg.naturalHeight],
    pcNat:[pc.naturalWidth,pc.naturalHeight],
    bgLeft:br.left, bgTop:br.top,
    knob:[kr.left+kr.width/2, kr.top+kr.height/2, kr.width, kr.height],
    track:[tr.left, tr.right, tr.top, tr.bottom],
    mk:track.clientWidth-knob.offsetWidth,
    xInit: m? parseFloat(m[1])/k : 0,
    valid: (typeof captcha_valid!=='undefined')? captcha_valid : null
  };})())"""

CONT_JS = """JSON.stringify({
  valid: (typeof captcha_valid!=='undefined')? captcha_valid : null,
  tok: (function(){var i=document.getElementById('GUDfjV');return i?i.value:''})(),
  status: (function(){var h=document.getElementById('captcha-holder')||
      document.getElementById('captcha-active');
      return h? (h.innerText||'').slice(0,100):''})(),
  url: location.href
})"""


def fresh_url():
    try:
        subprocess.run([sys.executable, os.path.join(BASE, "sl_fresh_urls.py")],
                       cwd=BASE, timeout=180,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        log("fresh gagal:", e)
    try:
        return open(os.path.join(BASE, "sl_bc_url.txt")).read().strip()
    except Exception:
        return ""


def get_info(page):
    raw = page.evaluate(GET_JS)
    if not raw or raw == "null":
        return None
    return json.loads(raw)


def dl_uri(page, url):
    if not url or url.startswith("data:"):
        return url or ""
    try:
        r = page.request.get(url, timeout=30000)
        if r.ok:
            return ("data:image/png;base64,"
                    + base64.b64encode(r.body()).decode())
    except Exception as e:
        log("  dl gagal:", str(e)[:80])
    return ""


def wait_puzzle(page, tries=20):
    for i in range(tries):
        page.wait_for_timeout(2000)
        try:
            n = page.evaluate("""(function(){
                var H=document.getElementById('captcha-active');
                if(!H) return 0;
                var im=H.querySelectorAll('img');
                if(im.length<2) return 0;
                if(!(im[0].naturalWidth>0)) return 0;
                if(!im[0].src) return 0;
                return im.length;})()""")
        except Exception:
            n = 0
        if int(n or 0) >= 2:
            return True
        href = page.url or ""
        body = ""
        try:
            body = page.evaluate("(document.body.innerText||'').slice(0,100)")
        except Exception:
            pass
        if "Invalid Request" in body or "403" in body[:20]:
            log("  403/invalid di halaman")
            return "403"
        if "/start/" in href:
            log("  masih /start, tunggu redirect...")
        if i % 4 == 3:
            log("  tunggu puzzle n=%s body=%r" % (n, body[:70]))
    return False


def drag(page, gap_target, x_init):
    """Closed-loop hemat-evaluate: kalibrasi rasio knob->piece, open-loop
    smoothstep dgn koreksi berkala. Target: <=9 evaluate, durasi3-8 dtk."""
    info = get_info(page)
    if not info:
        log("  widget hilang saat drag")
        return None
    kx, ky, kw, kh = info["knob"]
    mk = info["mk"]
    bg_nat, pc_nat = info["bgNat"], info["pcNat"]
    max_img = bg_nat[0] - pc_nat[0]
    if not (max_img > 0):
        max_img = mk
    target_px = (gap_target - x_init) * info["k"]

    t_start = time.time()
    page.mouse.move(kx, ky)
    page.mouse.down()
    page.wait_for_timeout(80)

    def x_img():
        v = page.evaluate("""(function(){
            var H=document.getElementById('captcha-active')||
                   document.getElementById('captcha-holder');
            var imgs=H.querySelectorAll('img');
            if(imgs.length<2) return -1;
            var m=/translateX\\((-?[\\d.]+)px\\)/.exec(imgs[1].style.transform||'');
            return m? parseFloat(m[1]) : 0;})()""")
        return float(v)

    t0 = time.time()
    x_start = x_img()
    t_eval = time.time() - t0
    if x_start < 0:
        page.mouse.up()
        return {"err": "piece hilang"}
    # kalibrasi: geser knob +60px -> rasio px_piece per px_knob
    pos_x, pos_y = kx, ky
    page.mouse.move(pos_x + 60, pos_y)
    page.wait_for_timeout(150)
    x_cal = x_img()
    ratio = (x_cal - x_start) / 60.0
    if not (0.2 < ratio < 3.0):
        ratio = info["k"]  # fallback
    # knob tujuan (dari posisi awal kalibrasi: kx+60, piece=x_cal)
    knob_target = (kx + 60) + (target_px - x_cal) / ratio
    knob_start = kx + 60
    # clamp ke track
    lo = info["track"][0] + kw / 2
    hi = info["track"][1] - kw / 2
    knob_target = max(lo, min(hi, knob_target))

    N = 24
    n_moves = 0
    aborted = False
    for i in range(1, N + 1):
        e = i / N
        ease = e * e * (3 - 2 * e)
        want = knob_start + (knob_target - knob_start) * ease
        if i % 8 == 0 or i == N:
            xr = x_img()
            if xr < -0.5:
                aborted = True
                break
            want += (target_px - xr) / ratio
        want = max(lo, min(hi, want))
        jx = (np.random.random() - 0.5) * 1.6
        jy = (np.random.random() - 0.5) * 3.0
        page.mouse.move(want + jx, pos_y + jy)
        n_moves += 1
        page.wait_for_timeout(105 + int(np.random.random() * 40))
    # koreksi final (maks3x) - dasarkan pada posisi knob terakhir
    try:
        pos_x = max(lo, min(hi, want))
    except NameError:
        pos_x = knob_start
    err_final = 999
    for _ in range(3):
        err_final = target_px - x_img()
        if abs(err_final) <= 1.0:
            break
        pos_x = max(lo, min(hi, pos_x + (err_final / ratio)))
        page.mouse.move(pos_x, pos_y)
        n_moves += 1
        page.wait_for_timeout(130)
    dur = time.time() - t_start
    page.mouse.up()
    log("  drag: err=%.1f moves=%d dur=%.1fs eval=%.2fs ratio=%.2f"
        % (err_final, n_moves, dur, t_eval, ratio))
    if aborted:
        return {"err": "piece hilang saat drag"}
    return {"err": round(err_final, 1), "moves": n_moves,
            "dur": round(dur, 1)}


def run_once(page, url):
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    r = wait_puzzle(page)
    if r != True:
        return {"err": "puzzle", "detail": r}
    info = get_info(page)
    if not info:
        return {"err": "GET_JS null"}
    bg_uri = info.get("bgData") or ""
    pc_uri = info.get("pcData") or ""
    if not (bg_uri.startswith("data:image") and pc_uri.startswith("data:image")):
        # canvas taint / gagal -> download langsung
        bg_uri = dl_uri(page, info.get("bgSrc") or "")
        pc_uri = dl_uri(page, info.get("pcSrc") or "")
    if not (bg_uri.startswith("data:image") and pc_uri.startswith("data:image")):
        return {"err": "src tak bisa diambil",
                "bg": str(info.get("bgSrc"))[:60],
                "pc": str(info.get("pcSrc"))[:60]}
    x0, ginfo = find_gap(bg_uri, pc_uri)
    log("  gap=%d info=%s xInit=%.1f k=%.2f" % (x0, ginfo,
                                                info["xInit"], info["k"]))
    d = drag(page, x0, info["xInit"])
    if not d:
        return {"err": "drag gagal"}
    # tunggu verifikasi
    ok = False
    try:
        page.wait_for_function(
            "typeof captcha_valid!=='undefined' && captcha_valid===true",
            timeout=15000)
        ok = True
    except Exception:
        ok = False
    st = json.loads(page.evaluate(CONT_JS) or "{}")
    d.update({"valid": st.get("valid"), "status": st.get("status"),
              "tok": bool(st.get("tok"))})
    log("  hasil:", json.dumps(d, ensure_ascii=False)[:300])
    if not ok and not st.get("tok"):
        return d
    # klik Continue
    try:
        page.click("#loolz", timeout=8000)
        log("  Continue diklik")
    except Exception as e:
        log("  klik Continue gagal:", str(e)[:100])
    dest = None
    last = page.url
    for _ in range(20):
        page.wait_for_timeout(1500)
        cur = page.url
        if cur and cur != last:
            log("  pindah:", cur[:110])
            last = cur
            if "bitcotasks.com" not in cur:
                dest = cur
                break
    d["dest"] = dest
    return d


def solve(url, tries=3):
    """Selesaikan shortlink BitcoTasks -> URL tujuan final (atau None).

    Dipakai juga sebagai pustaka oleh trawl_shortlink._bypass_bitcotasks().
    """
    if not url:
        return None
    if not os.path.exists(CHROME):
        log("Chrome tak ada:", CHROME)
        return None
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        log("playwright belum terpasang")
        return None
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=CHROME, headless=True,
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled",
                  "--enable-unsafe-swiftshader", "--dns-result-order=ipv4first"],
            ignore_default_args=["--enable-automation"],
        )
        ctx = browser.new_context(
            viewport={"width": 1366, "height": 768},
            user_agent=UA, locale="en-US",
        )
        page = ctx.new_page()
        # blokir iklan -> halaman enteng, evaluate cepat
        try:
            page.route("**/*bmcdn6.com/**",
                       lambda route: route.abort())
        except Exception:
            pass
        for attempt in range(1, tries + 1):
            log("attempt #%d" % attempt)
            try:
                d = run_once(page, url)
            except Exception as e:
                import traceback
                log("  exception:", str(e)[:300])
                log(traceback.format_exc()[-800:])
                d = {"err": "exception", "detail": str(e)[:200]}
            if d.get("dest"):
                log("DEST:", d["dest"])
                browser.close()
                return d["dest"]
            if d.get("err"):
                log("  err:", d.get("err"), "|", str(d)[:220])
            if d.get("err") == "puzzle" and d.get("detail") == "403":
                url = fresh_url()
                log("  URL segar:", (url or "")[:90])
                if not url:
                    break
                continue
            time.sleep(2)
        # coba URL segar sekali lagi
        url = fresh_url()
        if url:
            log("retry dgn URL segar:", url[:90])
            try:
                d = run_once(page, url)
                if d.get("dest"):
                    log("DEST:", d["dest"])
                    browser.close()
                    return d["dest"]
            except Exception as e:
                log("retry gagal:", str(e)[:200])
        browser.close()
    log("GAGAL")
    return None


def main():
    url = open(os.path.join(BASE, "sl_bc_url.txt")).read().strip()
    log("target:", url[:110])
    dest = solve(url)
    if dest:
        with open(os.path.join(BASE, "sl_bc_result.json"), "w") as f:
            json.dump({"dest": dest}, f, indent=1)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
