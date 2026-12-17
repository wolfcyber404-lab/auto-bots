#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_adslab_probe15.py - solve AdsLab dengan gerakan mouse MANUSIAWI
(kurva Bezier + jitter + jeda acak + micro-correction), tunggu solve.txt.
Usage: python fj_adslab_probe15.py [timeout_tunggu=300]"""
import json
import math
import os
import random
import sys
import time

DIR = os.path.dirname(os.path.abspath(__file__))
from playwright.sync_api import sync_playwright  # noqa: E402

BASE = "https://faucetjems.top"
COOKIE = os.path.join(DIR, "cookies.json")
SOLVE = os.path.join(DIR, "solve.txt")
READY = os.path.join(DIR, "solve_ready.png")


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


def active_cells(page):
    v = ev(page, """() => {
      const out = [];
      const cells = [...document.querySelectorAll(
        'div.absolute.cursor-pointer')];
      for (const c of cells) {
        const r = c.getBoundingClientRect();
        const cs = getComputedStyle(c);
        if (r.width < 50 || r.height < 20) continue;
        if (parseFloat(cs.opacity) < 0.5 || parseInt(cs.zIndex || 0) < 0)
          continue;
        out.push({x: Math.round(r.x), y: Math.round(r.y),
                  w: Math.round(r.width), h: Math.round(r.height)});
      }
      const seen = {};
      return JSON.stringify(out.filter(o => {
        const k = o.x + ',' + o.y;
        if (seen[k]) return false;
        seen[k] = 1; return true;
      }));
    }""")
    try:
        return json.loads(v)
    except Exception:
        return []


def box_text(page):
    return str(ev(page, """() => {
      const d = [...document.querySelectorAll('div')]
        .find(e => { const r = e.getBoundingClientRect();
          return Math.round(r.width) === 300 &&
                 Math.round(r.height) === 100; });
      return (d ? d.innerText.replace(/\\n+/g, '|') : '-');
    }"""))


def bez(p0, p1, p2, t):
    x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
    y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
    return x, y


def human_move(page, x0, y0, x1, y1, dur=None):
    """Pindah cursor dengan kurva Bezier + jitter, durasi acak."""
    if dur is None:
        dur = random.uniform(0.55, 1.25)
    # kontrol: titik tengah digeser acak (lintasan melengkung)
    mx = (x0 + x1) / 2 + random.uniform(-70, 70)
    my = (y0 + y1) / 2 + random.uniform(-55, 55)
    steps = max(14, int(dur * 60))
    prev = (x0, y0)
    for i in range(steps):
        t = i / (steps - 1)
        # ease-in-out alami
        te = t * t * (3 - 2 * t)
        x, y = bez((x0, y0), (mx, my), (x1, y1), te)
        # jitter kecil (tangan gemetar)
        jx = random.uniform(-1.1, 1.1)
        jy = random.uniform(-1.1, 1.1)
        page.mouse.move(x + jx, y + jy)
        # kadang maju tidak rata
        if random.random() < 0.12:
            page.wait_for_timeout(random.uniform(15, 55))
        prev = (x, y)
    # micro-correction dekat target
    page.mouse.move(x1 + random.uniform(-4, 4),
                    y1 + random.uniform(-4, 4), steps=3)
    page.wait_for_timeout(random.uniform(60, 220))
    page.mouse.move(x1, y1, steps=2)


def human_click(page, x, y):
    """Klik dengan tekan-tahan alami + sedikit geser saat menekan."""
    page.mouse.move(x + random.uniform(-3, 3),
                    y + random.uniform(-3, 3), steps=3)
    page.wait_for_timeout(random.uniform(80, 260))
    page.mouse.down()
    page.wait_for_timeout(random.uniform(45, 130))
    page.mouse.up()
    page.wait_for_timeout(random.uniform(30, 90))


def wander(page, cx, cy, n=3):
    """Gerakan acak di sekitar kotak (manusia membaca dulu)."""
    for _ in range(n):
        x = cx + random.uniform(-160, 160)
        y = cy + random.uniform(-60, 60)
        human_move(page, page.mouse._x if hasattr(page.mouse, "_x") else cx,
                   page.mouse._y if hasattr(page.mouse, "_y") else cy,
                   x, y, dur=random.uniform(0.4, 0.9))
        page.wait_for_timeout(random.uniform(120, 500))


def main():
    wait_max = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    random.seed()
    try:
        os.remove(SOLVE)
    except OSError:
        pass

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
        # gerakan acak alami di halaman sebelum claim
        human_move(page, 700, 300, random.randint(400, 900),
                   random.randint(250, 500))
        page.wait_for_timeout(random.uniform(300, 800))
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

        # hold dengan sedikit gerakan (bukan diam total) - HANYA kalau
        # challenge belum tampil (kalau sel sudah ada, hold = klik palsu!)
        page.mouse.move(679, 454, steps=10)
        if len(active_cells(page)) < 4:
            page.wait_for_timeout(400)
            page.mouse.down()
            for _ in range(6):
                page.wait_for_timeout(random.randint(900, 1600))
                page.mouse.move(679 + random.uniform(-5, 5),
                                454 + random.uniform(-4, 4), steps=3)
            page.mouse.up()
            page.wait_for_timeout(3500)

        cells = []
        for att in range(3):
            if len(active_cells(page)) >= 4:
                break
            page.mouse.down()
            page.wait_for_timeout(8000)
            page.mouse.up()
            page.wait_for_timeout(4000)
            cells = active_cells(page)
            if len(cells) >= 4:
                break
        if len(cells) < 4:
            log("challenge tak tampil; teks=%s url=%s body=%s" % (
                box_text(page), page.url[:110],
                str(ev(page, "() => document.body.innerText.slice(0,400)"))
                .replace("\n", " | ")[:400]))
            b.close()
            return
        log("cells: %s" % json.dumps(cells))
        # simpan teks instruksi + status via DOM (tanpa perlu vision)
        try:
            ins = ev(page, """() => {
              const els = [...document.querySelectorAll('div,span,p,h1,h2,h3')];
              const hit = els.find(e => e.children.length <= 3 &&
                /click\\s+big\\s+ones|click\\s+the|then/i.test(
                  e.textContent || ''));
              const box = [...document.querySelectorAll('div')].find(e => {
                const r = e.getBoundingClientRect();
                return Math.round(r.width) === 300 &&
                       Math.round(r.height) === 100; });
              return JSON.stringify({
                ins: hit ? hit.textContent.trim().slice(0, 300) : '',
                box: box ? box.innerText.replace(/\\n+/g, '|') : '',
                body: document.body.innerText.replace(/\\n+/g, ' | ')
                       .slice(0, 500)});
            }""")
            with open(os.path.join(DIR, "solve_ins.txt"), "w",
                      encoding="utf-8") as f:
                f.write(str(ins))
            log("instruksi: %s" % str(ins)[:400])
        except Exception as e:
            log("ins gagal: %s" % str(e)[:100])
        try:
            page.screenshot(path=READY, clip={"x": 515, "y": 390,
                                              "width": 330, "height": 135},
                            scale="css")
            log("screenshot: %s" % READY)
        except Exception as e:
            log("shot gagal: %s" % str(e)[:80])

        # tunggu solve.txt
        got = None
        t0 = time.time()
        while time.time() - t0 < wait_max:
            if os.path.isfile(SOLVE):
                try:
                    raw = open(SOLVE, encoding="utf-8").read().strip()
                    got = [[int(a), int(b)] for a, b in
                           (p.split(",") for p in raw.split(";") if "," in p)]
                    if len(got) >= 3:
                        break
                except Exception as e:
                    log("solve.txt rusak: %s" % str(e)[:80])
                got = None
            page.wait_for_timeout(3000)
        if not got:
            log("TUNGGU HABIS (%ds)" % wait_max)
            b.close()
            return
        log("solusi: %s" % got)

        # posisi cursor sekarang (approx): pindah-pindah dulu (membaca)
        cur = [683, 458]
        wander(page, 679, 470, n=random.randint(2, 3))
        for i, (x, y) in enumerate(got[:3]):
            # target + jitter di dalam sel (tak meleset ke glyph)
            tx = x + random.uniform(-8, 8)
            ty = y + random.uniform(-5, 5)
            log("klik#%d -> %d,%d" % (i + 1, tx, ty))
            human_move(page, cur[0], cur[1], tx, ty)
            page.wait_for_timeout(random.uniform(350, 1100))
            human_click(page, tx, ty)
            cur = [tx, ty]
            page.wait_for_timeout(random.uniform(1600, 3400))
            t = box_text(page)
            log("  teks: %s" % t)
            if "Suspicious" in t:
                log("SUSPICIOUS")
                break
            if "faucetjems.top" in page.url:
                log("SUKSES - kembali faucetjems")
                break
            # jeda baca instruksi berikutnya
            if i < 2:
                wander(page, 679, 460, n=1)
        try:
            page.screenshot(path=os.path.join(DIR, "solve_after.png"),
                            clip={"x": 515, "y": 390, "width": 330,
                                  "height": 135}, scale="css")
        except Exception:
            pass
        for i in range(8):
            page.wait_for_timeout(2000)
            if "faucetjems.top" in page.url:
                break
        log("url akhir: %s" % page.url[:130])
        log("teks akhir: %s" % box_text(page))
        b.close()


if __name__ == "__main__":
    main()
