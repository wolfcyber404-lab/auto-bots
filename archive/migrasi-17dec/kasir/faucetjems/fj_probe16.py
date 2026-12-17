#!/usr/bin/env python3
# -*-: utf-8 -*-
"""fj_probe16.py - AdsLab: setelah grid siap, ambil session-info ->
unduh captchaUrl -> simpan gambar utama + crop6 tile nyata."""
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
    token = ""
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
        token = page.url.split("token=")[-1].split("&")[0]
        log("token=" + token)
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
                log("grid siap")
                break
            log("att %d" % att)
        if not ok:
            log("grid tak tampil")
            b.close()
            return
        # session-info lewat fetch di halaman (pakai cookies CF)
        info = str(ev(page, """async () => {
          const t = window.location.href.split('token=')[1].split('&')[0];
          const r = await fetch('/api/v1/captcha/session-info?token=' + t,
                                {credentials: 'same-origin'});
          const j = await r.json();
          return JSON.stringify(j);
        }"""))
        log("INFO: " + info[:1800])
        try:
            d = json.loads(info)
        except Exception:
            log("parse gagal")
            b.close()
            return
        # unduh gambar utama +6 tile nyata (posisi css top/left)
        url = d.get("captchaUrl")
        log("captchaUrl: " + str(url))
        if url:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(req, timeout=30).read()
            open(os.path.join(DIR, "p16_captcha.png"), "wb").write(data)
            log("gambar utama tersimpan %d byte" % len(data))
        tiles = [e for e in d.get("elementsMap", [])
                 if e.get("css", {}).get("opacity") is None]
        log("tile nyata: %s" % json.dumps(tiles)[:800])
        # screenshot clip tiap tile (grid 292x92 di 533,408)
        page.screenshot(path=os.path.join(DIR, "p16_grid.png"),
                        clip={"x": 533, "y": 408, "width": 292,
                              "height": 92}, scale="css")
        log("screenshot grid ok")
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
