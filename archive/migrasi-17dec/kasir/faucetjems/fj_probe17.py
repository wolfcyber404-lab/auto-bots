#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_probe17.py - petakan rect DOM tile vs koordinat gambar captcha.
Simpan: img_rect, tile rects (opacity), screenshot widget, tiap tile.
Untuk tahu apakah glyph menyilang batas sel / koordinat mana yang benar.
"""
import json
import os
import sys
import time
import urllib.request

DIR = os.path.dirname(os.path.abspath(__file__))

from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "https://faucetjems.top"
COOKIE = os.path.join(DIR, "cookies.json")


def log(m):
    line = time.strftime("%H:%M:%S") + " " + m
    print(line, flush=True)
    try:
        with open(os.path.join(DIR, "fj_adslab.log"), "a",
                  encoding="utf-8", errors="replace") as f:
            f.write(line + "\n")
    except Exception:
        pass


def ev(page, expr):
    try:
        return page.evaluate(expr)
    except Exception as e:
        return "ERR:%s" % str(e)[:200]


def close_privacy(page):
    for attempt in range(3):
        t = str(ev(page, "() => document.body.innerText.slice(0,4000)"))
        if "We value your privacy" not in t:
            return True
        for f in page.frames:
            try:
                loc = f.locator("button:has-text('AGREE')").last
                if loc.count() and loc.is_visible():
                    loc.click(timeout=3000)
                    page.wait_for_timeout(1200)
                    break
            except Exception:
                pass
        page.wait_for_timeout(1500)
    return False


def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=False, args=[
            "--no-sandbox", "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage", "--disable-gpu",
            "--dns-result-order=ipv4first"])
        ctx = b.new_context(viewport={"width": 1366, "height": 768},
                            locale="en-US",
                            storage_state=COOKIE if os.path.isfile(COOKIE)
                            else None)
        page = ctx.new_page()
        page.goto(BASE + "/", wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(3500)
        ev(page, "() => { const f = document.querySelector('#claim-form');"
                 " if (f) f.requestSubmit(); return 'ok'; }")
        for i in range(20):
            page.wait_for_timeout(3000)
            if "adslab.me" in page.url:
                break
        page.wait_for_timeout(6000)
        close_privacy(page)
        ok = False
        for att in range(6):
            close_privacy(page)
            page.mouse.move(660 + att * 8, 450, steps=8)
            page.mouse.down()
            page.wait_for_timeout(9500)
            page.mouse.up()
            page.wait_for_timeout(4000)
            wt = str(ev(page, """() => {
              const el = [...document.querySelectorAll('div,h2,h3')].find(e =>
                (e.innerText||'').includes('HUMAN VERIFY'));
              return el ? (el.innerText||'').replace(/\\n+/g,' | ')
                               .slice(0,300) : '';
            }"""))
            if "hold the click" not in wt and "Reset" in wt:
                ok = True
                log("grid siap (att %d)" % att)
                break
            log("att %d" % att)
        if not ok:
            log("grid tak tampil")
            b.close()
            return

        # ---- rect widget (img captcha) ----
        imginfo = str(ev(page, """() => {
          const imgs = [...document.querySelectorAll('img')].map(e => {
            const r = e.getBoundingClientRect();
            return {src:(e.src||'').slice(0,120), x:r.x, y:r.y,
                    w:r.width, h:r.height, nw:e.naturalWidth,
                    nh:e.naturalHeight};
          });
          return JSON.stringify(imgs);
        }"""))
        log("IMGS: %s" % imginfo[:900])

        # ---- rect tile ----
        tiles = str(ev(page, """() => {
          const els = [...document.querySelectorAll('div.absolute.cursor-pointer')]
            .map(e => {
              const r = e.getBoundingClientRect();
              const cs = getComputedStyle(e);
              return {x:r.x, y:r.y, w:r.width, h:r.height,
                      op:parseFloat(cs.opacity),
                      bg:(cs.backgroundImage||'').slice(0,80),
                      html:(e.innerHTML||'').slice(0,120)};
            });
          return JSON.stringify(els);
        }"""))
        log("TILES: %s" % tiles[:1500])

        # ---- session-info ----
        info = str(ev(page, """async () => {
          const t = window.location.href.split('token=')[1].split('&')[0];
          const r = await fetch('/api/v1/captcha/session-info?token=' + t,
                                {credentials: 'same-origin'});
          return JSON.stringify(await r.json());
        }"""))
        d = json.loads(info)
        log("elementsMap: %s" % json.dumps(d.get("elementsMap"))[:800])
        data = urllib.request.urlopen(urllib.request.Request(
            d["captchaUrl"], headers={"User-Agent": "Mozilla/5.0"}),
            timeout=30).read()
        cap = os.path.join(DIR, "cap_live.png")
        open(cap, "wb").write(data)
        log("captchaUrl=%s bytes=%d" % (d["captchaUrl"], len(data)))

        # ---- screenshot widget (img terkait captcha) ----
        try:
            el = page.locator("img[src*='adslab'], img[src*='captcha']").first
            if el.count() == 0:
                # pakai img pertama dgn naturalWidth 300
                el = page.locator("img").first
            el.screenshot(path=os.path.join(DIR, "widget.png"))
            log("widget.png tersimpan")
        except Exception as e:
            log("widget screenshot gagal: %s" % str(e)[:150])
        # screenshot penuh (untuk referensi)
        try:
            page.screenshot(path=os.path.join(DIR, "full.png"))
            log("full.png tersimpan")
        except Exception:
            pass

        # simpan json mentah
        open(os.path.join(DIR, "p17_map.json"), "w").write(
            json.dumps({"imgs": json.loads(imginfo) if imginfo.startswith("[")
                        else [], "tiles": json.loads(tiles)
                        if tiles.startswith("[") else [],
                        "session": d}, indent=2))
        log("p17_map.json tersimpan")
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
