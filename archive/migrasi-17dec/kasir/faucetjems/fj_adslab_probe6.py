#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe6.py - hold -> load challenge -> screenshot + instruksi +
daftar gif. Hasil disimpan di folder bot."""
import json
import os
import sys
import time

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


def ev(page, expr, t=8000):
    try:
        return page.evaluate(expr)
    except Exception as e:
        return "ERR:%s" % str(e)[:160]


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

        # rekam request ke c2.adslab.me (gif challenge)
        page.on("request", lambda r: log("REQ %s" % r.url[:140])
                if "adslab" in r.url and (".gif" in r.url or
                                          ".json" in r.url or
                                          "captcha" in r.url) else None)
        page.on("response", lambda r: log("RES %s %s" % (r.status, r.url[:140]))
                if "adslab" in r.url and (".gif" in r.url or
                                          ".json" in r.url or
                                          "captcha" in r.url) else None)

        page.goto(BASE + "/", wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(3500)
        ev(page, "() => { const f = document.querySelector('#claim-form');"
                 " if (f) f.requestSubmit(); return 'ok'; }")
        for i in range(20):
            page.wait_for_timeout(3000)
            if "adslab.me" in page.url:
                break
        page.wait_for_timeout(5000)
        for k in range(3):
            ev(page, """() => {
              const c = [...document.querySelectorAll('button,[role=button],a')]
                .find(b => /^(agree|disagree|accept|got it)/i
                  .test((b.innerText||'').trim()));
              if (c) c.click();
              return 'ok';
            }""")
            page.wait_for_timeout(3000)
            t = str(ev(page, "() => document.body.innerText.slice(0,250)"))
            if "HUMAN VERIFY" in t:
                break
        page.wait_for_timeout(3000)

        # instruksi awal
        log("instruksi awal: %s" % str(ev(page,
            "() => { const h=[...document.querySelectorAll('h2')]"
            ".find(e=>/HUMAN/i.test(e.textContent));"
            " const p=h&&h.parentElement;"
            " return p?p.innerText.replace(/\\n+/g,' | ').slice(0,300):'?'; }")))

        # hold 8s untuk memuat challenge
        page.mouse.move(679, 454, steps=6)
        page.wait_for_timeout(300)
        page.mouse.down()
        page.wait_for_timeout(8000)
        page.mouse.up()
        page.wait_for_timeout(3000)

        # instruksi sesudah hold
        log("instruksi sesudah: %s" % str(ev(page,
            "() => { const h=[...document.querySelectorAll('h2')]"
            ".find(e=>/HUMAN/i.test(e.textContent));"
            " const p=h&&h.parentElement;"
            " return p?p.innerText.replace(/\\n+/g,' | ')"
            ".slice(0,400):'?'; }")))

        # elemen container challenge (300x100)
        box = ev(page, """() => {
          const d = [...document.querySelectorAll('div')]
            .find(e => { const r = e.getBoundingClientRect();
              return Math.round(r.width) === 300 &&
                     Math.round(r.height) === 100; });
          if (!d) return 'tidak ada';
          const r = d.getBoundingClientRect();
          return JSON.stringify({x: r.x, y: r.y, w: r.width, h: r.height});
        }""")
        log("box: %s" % box)
        try:
            bx = json.loads(box)
        except Exception:
            bx = {"x": 533, "y": 404, "w": 300, "h": 100}

        # gif aktif (teratas / terlihat)
        gifs = ev(page, """() => JSON.stringify([...document.querySelectorAll(
            'img[src*="adslab"]')].map(i => {
            const r = i.getBoundingClientRect();
            return {src: i.src.slice(0,130),
                    op: getComputedStyle(i).opacity,
                    disp: getComputedStyle(i).display,
                    z: getComputedStyle(i).zIndex,
                    vis: r.width > 0 && r.height > 0,
                    x: Math.round(r.x), y: Math.round(r.y)}; }))""")
        log("gifs: %s" % str(gifs)[:1500])

        # screenshot container (2x supaya jelas)
        shot = os.path.join(DIR, "adslab_chal.png")
        try:
            page.screenshot(path=shot, clip={
                "x": bx["x"] - 4, "y": bx["y"] - 40,
                "width": bx["w"] + 8, "height": bx["h"] + 60},
                scale="css")
            log("screenshot: %s" % shot)
        except Exception as e:
            log("screenshot gagal: %s" % str(e)[:120])

        # screenshot penuh juga
        try:
            page.screenshot(path=os.path.join(DIR, "adslab_full.png"),
                            full_page=False)
            log("full ok")
        except Exception as e:
            log("full gagal: %s" % str(e)[:100])

        # rekam klik berikutnya (kita klik tengah grid) + respons jaringan
        page.wait_for_timeout(1000)
        log("klik tengah grid...")
        page.mouse.click(bx["x"] + bx["w"] / 2, bx["y"] + bx["h"] / 2)
        page.wait_for_timeout(6000)
        log("setelah klik: %s" % str(ev(page,
            "() => { const h=[...document.querySelectorAll('h2')]"
            ".find(e=>/HUMAN/i.test(e.textContent));"
            " const p=h&&h.parentElement;"
            " return p?p.innerText.replace(/\\n+/g,' | ')"
            ".slice(0,400):'?'; }")))
        try:
            page.screenshot(path=os.path.join(DIR, "adslab_after.png"))
            log("after ok")
        except Exception:
            pass
        log("url: %s" % page.url[:130])
        b.close()


if __name__ == "__main__":
    main()
