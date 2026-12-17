#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe8.py - baca data sel via React props + instruksi lengkap.
Kalau data glyph ada -> langsung klik urutan yang diminta."""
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
        return "ERR:%s" % str(e)[:200]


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

        # hold sampai instruksi muncul (polling)
        page.mouse.move(679, 454, steps=6)
        for att in range(4):
            page.mouse.down()
            page.wait_for_timeout(7000)
            page.mouse.up()
            page.wait_for_timeout(3000)
            ins = str(ev(page, """() => {
              const all = [...document.querySelectorAll('*')];
              const h = all.find(e => e.children.length === 0 &&
                /then/i.test(e.textContent||'') &&
                /click/i.test(e.textContent||''));
              return h ? h.textContent.trim() : '';
            }"""))
            log("hold#%d instruksi: %s" % (att + 1, ins[:200]))
            if ins:
                break
            # kalau ada teks '1'/'2' aja, ulangi
        if not ins:
            log("instruksi tak muncul, lanjut dump saja")

        # dump sel + react props
        dump = ev(page, """() => {
          const out = [];
          const cells = [...document.querySelectorAll(
            'div.absolute.cursor-pointer')];
          for (const c of cells) {
            const r = c.getBoundingClientRect();
            const keys = Object.keys(c);
            const fk = keys.find(k => k.startsWith('__reactProps$'));
            const fk2 = keys.find(k => k.startsWith('__reactFiber$'));
            let props = null, fiber = null;
            try {
              if (fk) props = JSON.parse(JSON.stringify(
                c[fk], (k, v) =>
                  (typeof v === 'function') ? undefined : v));
            } catch (e) { props = 'ERR ' + e; }
            try {
              if (fk2) {
                let f = c[fk2], n = 0, found = null;
                while (f && n++ < 12) {
                  if (f.memoizedProps && f.memoizedProps.cell) {
                    found = f.memoizedProps.cell; break;
                  }
                  if (f.pendingProps && f.pendingProps.cell) {
                    found = f.pendingProps.cell; break;
                  }
                  f = f.return;
                }
                fiber = found ? JSON.parse(JSON.stringify(found)) : null;
              }
            } catch (e) { fiber = 'ERR ' + e; }
            out.push({x: Math.round(r.x), y: Math.round(r.y),
                      w: Math.round(r.width), h: Math.round(r.height),
                      html: c.outerHTML.slice(0, 220),
                      data: [...c.attributes].map(a => a.name + '=' +
                            a.value.slice(0, 60)),
                      props: props, fiber: fiber});
          }
          return JSON.stringify(out);
        }""")
        log("cells: %s" % str(dump)[:4000])

        # instruksi lengkap + HTML
        ins2 = ev(page, """() => {
          const h = [...document.querySelectorAll('*')].find(
            e => e.children.length === 0 && /then/i.test(e.textContent||''));
          return h ? h.outerHTML.slice(0, 600) : 'none';
        }""")
        log("instruksi html: %s" % str(ins2)[:700])

        # cek window variables yang mungkin berisi challenge data
        wv = ev(page, """() => {
          const out = {};
          for (const k of Object.keys(window)) {
            if (/captcha|challenge|grid|cell|answer|token/i.test(k)) {
              try {
                const v = window[k];
                out[k] = (typeof v === 'object' && v !== null)
                  ? JSON.stringify(v).slice(0, 300)
                  : String(v).slice(0, 120);
              } catch (e) { out[k] = 'ERR'; }
            }
          }
          return JSON.stringify(out);
        }""")
        log("window: %s" % str(wv)[:900])
        b.close()


if __name__ == "__main__":
    main()
