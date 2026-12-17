#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_probe15.py - AdsLab: rekam response adslab.me selama hold (cari data
challenge JSON) + dump React fiber props dari tile/widget. Tanpa klik."""
import json
import os
import sys
import time

DIR = os.path.dirname(os.path.abspath(__file__))
from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "https://faucetjems.top"
COOKIE = os.path.join(DIR, "cookies.json")
CAPS = []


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


def on_resp(r):
    u = r.url
    if "adslab.me" in u and ("/api/" in u or "captcha" in u) and \
       "cdn-cgi" not in u:
        txt = ""
        try:
            txt = r.text()[:12000] if "session-info" in u else r.text()[:2500]
        except Exception:
            pass
        req = ""
        try:
            req = (r.request.post_data or "")[:600]
        except Exception:
            pass
        CAPS.append({"st": r.status, "m": r.request.method, "u": u[:170],
                     "req": req, "txt": txt if "session-info" not in u
                     else ""})
        if "session-info" in u:
            try:
                with open(os.path.join(DIR, "p15_session.json"), "w",
                          encoding="utf-8") as f:
                    f.write(txt)
            except Exception:
                pass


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
    return "We value your privacy" not in str(
        ev(page, "() => document.body.innerText.slice(0,4000)"))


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
        page.on("response", on_resp)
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
                log("grid siap: " + wt)
                break
            log("att %d wt=%r" % (att, wt[:90]))
        if not ok:
            log("grid tak tampil")
            b.close()
            return
        # 1) React fiber props dari tile & pembungkus
        log("FIBER: " + str(ev(page, """() => {
          const out = [];
          const seen = new Set();
          const els = [...document.querySelectorAll('div.absolute.cursor-pointer')];
          for (const el of els.slice(0, 8)) {
            const key = Object.keys(el).find(k =>
              k.startsWith('__reactFiber$') || k.startsWith('__reactProps$'));
            if (!key) { out.push('no-fiber'); continue; }
            let f = el[key], depth = 0, props = null;
            while (f && depth < 14) {
              if (f.memoizedProps && typeof f.memoizedProps === 'object') {
                const s = JSON.stringify(f.memoizedProps);
                if (s && s.length > 4 && !s.includes('"children"')) {
                  if (s.length > 60) { props = s; break; }
                }
              }
              f = f.return; depth++;
            }
            out.push(props ? props.slice(0, 600) : 'none');
          }
          return JSON.stringify(out);
        }""")))
        # 2) response yang terekam
        log("RESPS(%d):" % len(CAPS))
        for c in CAPS[:20]:
            log("  %s %s %s :: REQ %s :: %s" % (
                c["st"], c["m"], c["u"], c["req"][:200].replace("\n", " "),
                c["txt"][:600].replace("\n", " ")))
        # 3) window props penting
        log("WIN: " + str(ev(page, """() => JSON.stringify({
          keys: Object.keys(window).filter(k => /challenge|captcha|grid|task|adslab/i.test(k)),
          ls: Object.keys(localStorage).slice(0, 20)
        })""")))
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
