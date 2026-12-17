#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe3.py - solve 'hold the click on the fingerprint'.

Alur: submit -> adslab -> consent -> HUMAN VERIFY ->
cari elemen fingerprint -> tekan-tahan -> poll hasil -> tunggu kembali.
"""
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
        return "ERR:%s" % str(e)[:140]


def snap(page, tag):
    info = ev(page, """() => JSON.stringify({
      url: location.href.slice(0, 140),
      txt: (document.body ? document.body.innerText : '')
        .slice(0, 500).replace(/\\n+/g, ' / '),
      token: ((document.querySelector(
        '#claim-form input[name=captcha_token]') || {}).value || '').length
    })""")
    log("%s %s" % (tag, str(info)[:900]))


def find_fingerprint(page):
    """Kandidat elemen fingerprint: kembalikan list {x,y,w,h,sel}."""
    js = """() => {
      const out = [];
      const sel = (e) => {
        let s = e.tagName.toLowerCase();
        if (e.id) s += '#' + e.id;
        else if (e.className && typeof e.className === 'string')
          s += '.' + e.className.trim().split(/\\s+/).slice(0,2).join('.');
        return s;
      };
      const all = document.querySelectorAll(
        'img, svg, canvas, div, span, button, i, path, use, [class], [id]');
      for (const e of all) {
        const key = ((e.id||'') + ' ' + (e.className||'') + ' ' +
                     (e.getAttribute('src')||'') + ' ' +
                     (e.getAttribute('alt')||'') + ' ' +
                     (e.getAttribute('aria-label')||'')).toLowerCase();
        if (/finger|print|hold|press|human|verify|touch/.test(key)) {
          const r = e.getBoundingClientRect();
          if (r.width >= 8 && r.height >= 8 && r.width < 600) {
            out.push({sel: sel(e), x: Math.round(r.x + r.width/2),
                      y: Math.round(r.y + r.height/2),
                      w: Math.round(r.width), h: Math.round(r.height)});
          }
        }
      }
      // kalau tak ada yang cocok, cari elemen 'kecil di tengah' pada area captcha
      if (!out.length) {
        const cands = [...document.querySelectorAll('canvas, svg, img')]
          .map(e => { const r = e.getBoundingClientRect();
            return {sel: sel(e), x: Math.round(r.x + r.width/2),
                    y: Math.round(r.y + r.height/2),
                    w: Math.round(r.width), h: Math.round(r.height)}; })
          .filter(o => o.w >= 24 && o.h >= 24 && o.w <= 400);
        return JSON.stringify(cands.slice(0, 15));
      }
      return JSON.stringify(out.slice(0, 15));
    }"""
    v = ev(page, js, t=10000)
    try:
        return json.loads(v)
    except Exception:
        log("find gagal: %s" % str(v)[:200])
        return []


def hold_click(page, x, y, hold_ms=6000):
    """Tekan-tahan mouse di (x,y). Kembalikan keterangan."""
    try:
        page.mouse.move(x, y, steps=8)
        page.wait_for_timeout(300)
        page.mouse.down()
        # sambil menahan, pantau perubahan
        t0 = time.time()
        changed = None
        while (time.time() - t0) * 1000 < hold_ms:
            page.wait_for_timeout(500)
            txt = ev(page, "() => (document.body&&document.body.innerText||'')"
                            ".slice(0,300)")
            if txt and "hold the click" not in str(txt).lower():
                changed = str(txt)[:200]
                break
        page.mouse.up()
        return changed or "tahan %dms selesai (teks tak berubah)" % hold_ms
    except Exception as e:
        try:
            page.mouse.up()
        except Exception:
            pass
        return "ERR %s" % str(e)[:140]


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
        log("url: %s" % page.url[:140])
        page.wait_for_timeout(5000)

        # consent (bisa DISAGREE/AGREE)
        for k in range(3):
            r = ev(page, """() => {
              const c = [...document.querySelectorAll(
                'button,[role=button],a')]
                .find(b => /^(agree|disagree|accept|got it)/i
                  .test((b.innerText||'').trim()));
              if (c) { c.click(); return 'klik ' +
                (c.innerText||'').trim().slice(0,30); }
              return 'tidak ada';
            }""")
            log("consent: %s" % r)
            page.wait_for_timeout(3000)
            if "HUMAN VERIFY" in str(
                    ev(page, "() => document.body.innerText.slice(0,300)")):
                break

        page.wait_for_timeout(2000)
        snap(page, "verify")

        # cari fingerprint (mungkin muncul pelan-pelan — tunggu & poll)
        fp = []
        for i in range(8):
            fp = find_fingerprint(page)
            if fp:
                break
            log("fingerprint belum ada, tunggu...")
            page.wait_for_timeout(3000)
        log("kandidat: %s" % json.dumps(fp)[:900])

        # coba tahan klik tiap kandidat
        for c in (fp if isinstance(fp, list) else []):
            log("hold %s @%d,%d (%dx%d)" % (
                c.get("sel"), c.get("x", 0), c.get("y", 0),
                c.get("w", 0), c.get("h", 0)))
            r = hold_click(page, c["x"], c["y"], hold_ms=7000)
            log("hasil hold: %s" % r)
            page.wait_for_timeout(2500)
            snap(page, "setelah-hold")
            if "faucetjems.top" in page.url:
                break
            if r and "berubah" not in str(r) and "ERR" not in str(r):
                # teks berubah -> mungkin selesai, tunggu navigasi
                for i in range(10):
                    page.wait_for_timeout(2000)
                    if "faucetjems.top" in page.url:
                        break
                if "faucetjems.top" in page.url:
                    break

        # poll kembali ke faucetjems (auto-redirect setelah solve)
        for i in range(15):
            page.wait_for_timeout(2000)
            if "faucetjems.top" in page.url:
                break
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
