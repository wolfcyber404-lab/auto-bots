#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe2.py - ikuti klaim, accept consent, temukan & solve widget."""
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
        return "ERR:%s" % str(e)[:120]


def snap(page, tag):
    info = ev(page, """() => JSON.stringify({
      url: location.href.slice(0, 170),
      title: document.title.slice(0, 60),
      txt: (document.body ? document.body.innerText : '')
        .slice(0, 600).replace(/\\n+/g, ' / '),
      btns: [...document.querySelectorAll('button, [role=button], a.btn, input[type=submit]')]
        .map(b => (b.innerText || b.value || '').trim().slice(0, 50))
        .filter(s => s).slice(0, 20),
      frames: [...document.querySelectorAll('iframe')]
        .map(f => (f.src || '(about:blank)').slice(0, 110))
    })""")
    log("%s %s" % (tag, str(info)[:1400]))


def accept_consent(page):
    """Klik tombol consent yang memblokir widget."""
    pat = ("button, [role=button], a")
    n = ev(page, """() => {
      const cands = [...document.querySelectorAll('button,[role=button],a')]
        .filter(b => /accept|agree|allow|got it|i (agree|accept)|continue|ok/i
          .test((b.innerText||'').trim()));
      let clicked = 0;
      for (const b of cands) {
        const t = (b.innerText||'').trim().slice(0,40);
        try { b.click(); clicked++; } catch(e) {}
        return 'klik: ' + t;   // satu per satu, tunggu render
      }
      return clicked ? ('multi:'+clicked) : 'tidak ada';
    }""")
    log("consent: %s" % n)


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
        # submit -> navigasi adslab
        ev(page, "() => { const f = document.querySelector('#claim-form');"
                 " if (f) f.requestSubmit(); return 'ok'; }")

        # tunggu masuk adslab
        for i in range(20):
            page.wait_for_timeout(3000)
            if "adslab.me" in page.url:
                break
        log("url setelah submit: %s" % page.url[:150])
        page.wait_for_timeout(4000)
        snap(page, "awal")

        # accept consent beberapa kali (bisa berlapis)
        for k in range(4):
            accept_consent(page)
            page.wait_for_timeout(2500)
            snap(page, "consent-%d" % (k + 1))
            u = page.url
            if "faucetjems.top" in u:
                break

        # kalau masih di adslab, cari widget & coba klik
        if "adslab.me" in page.url:
            # dump HTML container captcha
            h = ev(page, """() => {
              const el = document.querySelector(
                '#user_security_check, .captcha, [class*=captcha], '
                + '[id*=captcha], [id*=security], form');
              return el ? el.outerHTML.slice(0, 1500)
                        : ('tidak ada; body-id: ' +
                           [...document.querySelectorAll('[id]')]
                             .map(e=>e.id).slice(0,30).join(','));
            }""")
            log("widget-html: %s" % str(h)[:1500])
            # coba klik checkbox / tombol utama di dalam captcha
            for attempt in range(6):
                r = ev(page, """() => {
                  const sel = [
                    '#checkbox, .checkbox, [class*=check]',
                    'button[type=submit], input[type=submit]',
                    '#user_security_check',
                    'button'
                  ].join(',');
                  const els = [...document.querySelectorAll(sel)];
                  for (const e of els) {
                    const r = e.getBoundingClientRect();
                    if (r.width > 4 && r.height > 4 &&
                        !e.disabled &&
                        /check|verify|submit|continue|solve|start|security/i
                          .test((e.id||'') + ' ' + (e.className||'') + ' ' +
                                (e.innerText||'') + ' ' + (e.value||''))) {
                      e.click();
                      return 'klik ' + (e.id || e.className || e.tagName) +
                             ' :: ' + ((e.innerText||e.value||'').slice(0,40));
                    }
                  }
                  return 'tidak ada tombol layak';
                }""")
                log("klik-%d: %s" % (attempt + 1, r))
                page.wait_for_timeout(4000)
                snap(page, "klik-%d" % (attempt + 1))
                if "faucetjems.top" in page.url:
                    break
                # klik di frame?
                for fr in page.frames:
                    if fr is page.main_frame:
                        continue
                    try:
                        rr = fr.evaluate("""() => {
                          const els = [...document.querySelectorAll(
                            'button, [class*=check], input[type=checkbox]')];
                          for (const e of els) {
                            const r = e.getBoundingClientRect();
                            if (r.width > 4 && r.height > 4) {
                              e.click();
                              return 'frame-klik ' + (e.id||e.className||e.tagName);
                            }
                          }
                          return 'frame: kosong';
                        }""")
                        if rr and "kosong" not in str(rr):
                            log("frame: %s" % rr)
                            page.wait_for_timeout(4000)
                            snap(page, "frame-klik")
                            break
                    except Exception:
                        pass
                if "faucetjems.top" in page.url:
                    break

        # hasil akhir
        page.wait_for_timeout(5000)
        snap(page, "akhir")
        try:
            tok = page.evaluate(
                "() => { const i = document.querySelector("
                "'#claim-form input[name=captcha_token]');"
                " return i ? i.value.length : -1; }")
            log("token length: %s" % tok)
        except Exception as e:
            log("token err %s" % str(e)[:100])
        b.close()


if __name__ == "__main__":
    main()
