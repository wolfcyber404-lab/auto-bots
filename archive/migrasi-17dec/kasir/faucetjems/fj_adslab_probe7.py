#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe7.py - dump elemen teks di grid challenge AdsLab
(cek apakah glyph DOM atau gambar), tanpa klik dulu."""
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
        page.wait_for_timeout(2500)

        # hold untuk load challenge
        page.mouse.move(679, 454, steps=6)
        page.wait_for_timeout(300)
        page.mouse.down()
        page.wait_for_timeout(8000)
        page.mouse.up()
        page.wait_for_timeout(4000)

        # instruksi
        ins = ev(page, """() => {
          const all = [...document.querySelectorAll('*')];
          const h = all.find(e => e.children.length === 0 &&
            /click|then/i.test(e.textContent||''));
          return h ? h.textContent.trim().slice(0,200) : 'tidak ada';
        }""")
        log("instruksi: %s" % ins)

        # semua elemen teks di dalam kotak challenge (529..829 x, 404..504 y)
        dump = ev(page, """() => {
          const out = [];
          const walk = document.createTreeWalker(
            document.body, NodeFilter.SHOW_TEXT);
          while (walk.nextNode()) {
            const n = walk.currentNode;
            const s = (n.textContent||'').trim();
            if (!s || s.length > 6) continue;
            const r = document.createRange();
            r.selectNodeContents(n);
            const b = r.getBoundingClientRect();
            if (b.width < 4 || b.height < 4) continue;
            if (b.x < 520 || b.x > 840 || b.y < 395 || b.y > 515) continue;
            const el = n.parentElement;
            const cs = getComputedStyle(el);
            out.push({t: s, x: Math.round(b.x), y: Math.round(b.y),
                      w: Math.round(b.width), h: Math.round(b.height),
                      fs: cs.fontSize, fw: cs.fontWeight,
                      col: cs.color, tag: el.tagName.toLowerCase(),
                      cls: String(el.className||'').slice(0,50)});
          }
          return JSON.stringify(out);
        }""")
        log("teks di grid: %s" % str(dump)[:2500])

        # semua elemen (img/div) di grid + pointer-events
        imgs = ev(page, """() => {
          const out = [];
          const all = document.querySelectorAll('div,span,img,canvas,svg');
          for (const e of all) {
            const r = e.getBoundingClientRect();
            if (r.x < 525 || r.x > 835 || r.y < 400 || r.y > 510) continue;
            if (r.width < 10 || r.height < 10) continue;
            const cs = getComputedStyle(e);
            out.push({tag: e.tagName.toLowerCase(),
              cls: String(e.className||'').slice(0,55),
              id: e.id||'', x: Math.round(r.x), y: Math.round(r.y),
              w: Math.round(r.width), h: Math.round(r.height),
              pe: cs.pointerEvents, z: cs.zIndex,
              txt: (e.innerText||'').slice(0,30)});
          }
          return JSON.stringify(out.slice(0, 45));
        }""")
        log("elemen grid: %s" % str(imgs)[:3000])

        # klik uji titik tengah (apakah merespons?)
        st0 = ev(page, "() => document.body.innerText.slice(0,200)")
        page.mouse.click(679, 454)
        page.wait_for_timeout(4000)
        st1 = ev(page, "() => document.body.innerText.slice(0,200)")
        log("sebelum: %s" % str(st0).replace("\n", " / "))
        log("sesudah klik tengah: %s" % str(st1).replace("\n", " / "))
        log("url: %s" % page.url[:120])
        b.close()


if __name__ == "__main__":
    main()
