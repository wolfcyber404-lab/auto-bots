#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_solver3.py - AdsLab solver final.
- hold -> session-info -> unduh captchaUrl
- OCR seluruh gambar (RapidOCR) -> teks + bbox
- target huruf/angka: quote pertama di instruksi -> tile dgn teks cocok
- target emoji: bbox dari celah teks instruksi -> template-match (edge NCC)
- klik3 tile urut dgn gerak manusiawi
Mode: --exec (klik nyata) | default dry-run.
"""
import json
import os
import re
import sys
import time
import urllib.request

DIR = os.path.dirname(os.path.abspath(__file__))
EXEC = "--exec" in sys.argv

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


def tile_center(c, r):
    """pusat tile dalam koordinat halaman (grid widget 533,408)."""
    return (533 + c * 97 + 48, 408 + 25 + r * 37 + 18)


def main():
    from rapidocr_onnxruntime import RapidOCR
    from PIL import Image
    import numpy as np
    eng = RapidOCR()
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
        info = str(ev(page, """async () => {
          const t = window.location.href.split('token=')[1].split('&')[0];
          const r = await fetch('/api/v1/captcha/session-info?token=' + t,
                                {credentials: 'same-origin'});
          return JSON.stringify(await r.json());
        }"""))
        d = json.loads(info)
        data = urllib.request.urlopen(urllib.request.Request(
            d["captchaUrl"], headers={"User-Agent": "Mozilla/5.0"}),
            timeout=30).read()
        cap = os.path.join(DIR, "cap_live.png")
        open(cap, "wb").write(data)

        # ---------- OCR ----------
        im = Image.open(cap).convert("RGB")
        big = im.resize((im.width * 3, im.height * 3), Image.LANCZOS)
        tmp = cap + ".big.png"
        big.save(tmp)
        res, _ = eng(tmp)
        items = []
        for box, txt, score in (res or []):
            xs = [p[0] / 3 for p in box]
            ys = [p[1] / 3 for p in box]
            items.append({"t": str(txt), "cx": sum(xs) / 4,
                          "cy": sum(ys) / 4, "x0": min(xs), "x1": max(xs),
                          "w": max(xs) - min(xs), "h": max(ys) - min(ys),
                          "s": float(score)})
        instr_items = [it for it in items if it["cy"] < 26]
        instr = " ".join(it["t"] for it in sorted(instr_items,
                                                  key=lambda z: z["x0"]))
        log("OCR instruksi: %r" % instr)
        targets = re.findall(r"'([^']+)'", instr)
        log("targets quote: %s" % targets)

        # ---------- peta tile ----------
        def tile_of(x, y):
            if y < 26 or y > 100 or x < 0 or x >= 300:
                return None
            return (min(2, int(x // 100)), 0 if y < 63 else 1)

        per_tile = {}
        for it in items:
            if it["cy"] < 26:
                continue
            tl = tile_of(it["cx"], it["cy"])
            if tl:
                per_tile.setdefault(tl, []).append(it)
        for k in sorted(per_tile):
            log("tile %s: %s" % (k, [(i["t"], round(i["w"] * i["h"]))
                                     for i in per_tile[k]]))

        # ---------- pilihan ----------
        picks = []
        # 1) target huruf/angka (bukan emoji) dari quote
        letter_tgts = [t for t in targets if t.isalnum() and len(t) <= 2]
        for tg in letter_tgts:
            best, best_a = None, -1
            for k, its in per_tile.items():
                for i in its:
                    if tg in i["t"] and i["w"] * i["h"] > best_a:
                        best, best_a = k, i["w"] * i["h"]
            if best:
                picks.append(best)
                log("target %r -> %s (area %.0f)" % (tg, best, best_a))
        # 2) target emoji via gap analysis + template match
        if len(picks) < 3:
            # bbox emoji: celah antar item instruksi
            its = sorted(instr_items, key=lambda z: z["x0"])
            gaps = []
            for a, bb in zip(its, its[1:]):
                if bb["x0"] - a["x1"] > 6:
                    gaps.append((a["x1"], bb["x0"]))
            log("gaps: %s" % [(round(a), round(b)) for a, b in gaps])
            for (gx0, gx1) in gaps:
                tpl = im.crop((int(gx0), 0, int(gx1), 24))
                scores = {}
                arr_t = np.asarray(tpl.convert("L"), dtype=float)
                for c in range(3):
                    for r in range(2):
                        reg = im.crop((c * 100, 26 + r * 37,
                                       (c + 1) * 100, 26 + (r + 1) * 37))
                        reg = reg.resize((80, 60))
                        tpl_r = tpl.resize((80, 60))
                        a1 = np.asarray(reg.convert("L"), dtype=float)
                        a2 = np.asarray(tpl_r.convert("L"), dtype=float)
                        # edge correlation (gradient x/y digabung)
                        def edges(a):
                            gx = np.abs(np.diff(a, axis=1))[:-1, :]
                            gy = np.abs(np.diff(a, axis=0))[:, :-1]
                            e = gx + gy
                            return e - e.mean()
                        e1, e2 = edges(a1), edges(a2)
                        denom = (np.sqrt((e1 ** 2).sum()) *
                                 np.sqrt((e2 ** 2).sum()) + 1e-6)
                        scores[(c, r)] = float((e1 * e2).sum() / denom)
                best = max(scores, key=scores.get)
                log("emoji gap %.0f-%.0f -> best %s score=%.3f (%s)" % (
                    gx0, gx1, best, scores[best],
                    ["%.2f" % scores[k] for k in sorted(scores)]))
                if scores[best] > 0.15 and best not in picks:
                    picks.append(best)
        log("PILIHAN: %s" % picks)
        if len(picks) < 3:
            log("pilihan kurang dari3 -> batal%s" % (
                "" if EXEC else " (dry-run)"))
            b.close()
            return
        if not EXEC:
            log("dry-run selesai (tambah --exec utk klik)")
            b.close()
            return
        # ---------- klik ----------
        for i, (c, r) in enumerate(picks[:3]):
            x, y = tile_center(c, r)
            x += (i * 3) - 3
            y += (i * 2) - 2
            page.mouse.move(x - 60, y + 40, steps=10)
            page.wait_for_timeout(350)
            page.mouse.move(x, y, steps=12)
            page.wait_for_timeout(450 + i * 180)
            page.mouse.click(x, y)
            log("klik#%d tile(%d,%d) @%d,%d" % (i + 1, c, r, x, y))
            page.wait_for_timeout(1400 + i * 300)
            wt = str(ev(page, """() => {
              const el = [...document.querySelectorAll('div,h2,h3')].find(e =>
                (e.innerText||'').includes('HUMAN VERIFY') ||
                (e.innerText||'').includes('AdsLab Captcha'));
              return el ? (el.innerText||'').replace(/\\n+/g,' | ')
                               .slice(0,220) : '';
            }"""))
            log("  status: %r" % wt[:160])
            if "Suspicious" in wt:
                log("SUSPICIOUS -> gagal")
                break
        page.wait_for_timeout(5000)
        log("url akhir: %s" % page.url[:120])
        try:
            back = page.goto(BASE + "/", wait_until="domcontentloaded",
                             timeout=25000)
            page.wait_for_timeout(3500)
            t = str(ev(page, "() => document.body.innerText.slice(0,600)"))
            log("setelah kembali: %r" % t[:400])
        except Exception as e:
            log("kembali gagal: %s" % str(e)[:100])
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
