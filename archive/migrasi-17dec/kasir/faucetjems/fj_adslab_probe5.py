#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe5.py - dump struktur HUMAN VERIFY + elementFromPoint."""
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

        page.wait_for_timeout(4000)

        # 1) cari elemen pembungkus HUMAN VERIFY
        wrap = ev(page, """() => {
          const all = [...document.querySelectorAll('*')];
          const h = all.find(e => e.children.length === 0 &&
            /HUMAN VERIFY/i.test(e.textContent||''));
          if (!h) return 'tidak ada';
          let p = h;
          for (let i = 0; i < 6 && p.parentElement; i++) p = p.parentElement;
          return p.outerHTML.slice(0, 3500);
        }""")
        log("WRAP: %s" % str(wrap)[:3500])

        # 2) elementFromPoint di tengah area captcha + sekitarnya
        pts = ev(page, """() => {
          const out = [];
          for (const [x, y] of [[679,454],[679,440],[679,470],
                                [660,454],[700,454],[679,420],
                                [679,500],[500,300],[679,380]]) {
            const e = document.elementFromPoint(x, y);
            if (e) out.push([x, y, e.tagName.toLowerCase(),
              (e.id||''), String(e.className||'').slice(0,60),
              (e.getAttribute('src')||'').slice(0,80)]);
          }
          return JSON.stringify(out);
        }""")
        log("POINTS: %s" % str(pts)[:1200])

        # 3) semua elemen visible di area tengah (400..950 x, 250..650 y)
        vis = ev(page, """() => {
          const out = [];
          const all = document.querySelectorAll(
            'img,canvas,svg,div,button,a,video,iframe,span');
          for (const e of all) {
            const r = e.getBoundingClientRect();
            if (r.width < 8 || r.height < 8) continue;
            if (r.x < 350 || r.x > 1000 || r.y < 200 || r.y > 700) continue;
            out.push([e.tagName.toLowerCase(), (e.id||''),
              String(e.className||'').slice(0,50),
              Math.round(r.x), Math.round(r.y),
              Math.round(r.width), Math.round(r.height),
              (e.getAttribute('src')||'').slice(0,70)]);
          }
          return JSON.stringify(out.slice(0, 40));
        }""")
        log("VISIBLE: %s" % str(vis)[:2500])

        # 4) rekam event pointer pada window 6 detik (tanpa klik)
        ev(page, """() => {
          window.__ev = [];
          for (const t of ['pointerdown','mousedown','touchstart']) {
            window.addEventListener(t, e => {
              window.__ev.push(t + '@' +
                Math.round(e.clientX||0) + ',' + Math.round(e.clientY||0));
            }, true);
          }
          return 'pasang';
        }""")
        page.mouse.move(679, 454, steps=6)
        page.mouse.down()
        page.wait_for_timeout(6000)
        page.mouse.up()
        page.wait_for_timeout(1500)
        log("EVENTS: %s" % ev(page, "() => JSON.stringify(window.__ev)"))
        t = str(ev(page, "() => document.body.innerText.slice(0,300)"))
        log("teks sesudah: %s" % t.replace("\n", " / "))

        b.close()


if __name__ == "__main__":
    main()
