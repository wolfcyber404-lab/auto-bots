#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fj_solver4.py - AdsLab solver v4.
Slot instruksi = quote (huruf) + gap (emoji), urut berdasar x.
Resolve per slot: huruf -> OCR (penuh + per-tile); emoji -> NCC + warna.
Klik sesuai urutan. Mode: --exec | dry-run.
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
        im = Image.open(cap).convert("RGB")

        def ocr_img(img):
            t = cap + ".t.png"
            img.save(t)
            res, _ = eng(t)
            try:
                os.remove(t)
            except Exception:
                pass
            out = []
            for box, txt, score in (res or []):
                xs = [p[0] for p in box]
                ys = [p[1] for p in box]
                sc = img.width / 300.0
                out.append({"t": str(txt),
                            "x0": min(xs) / sc, "x1": max(xs) / sc,
                            "cx": sum(xs) / 4 / sc,
                            "cy": sum(ys) / 4 / sc,
                            "w": (max(xs) - min(xs)) / sc,
                            "h": (max(ys) - min(ys)) / sc,
                            "s": float(score)})
            return out

        # OCR penuh (3x)
        items = ocr_img(im.resize((900, 300), Image.LANCZOS))
        # OCR per-tile (4x) -> tambah
        for c in range(3):
            for r in range(2):
                tile = im.crop((c * 100, 26 + r * 37,
                                (c + 1) * 100, 26 + (r + 1) * 37))
                for it in ocr_img(tile.resize((400, 148), Image.LANCZOS)):
                    it["cx"] = c * 100 + it["cx"] / 4
                    it["cy"] = (26 + r * 37) + it["cy"] / 4
                    it["w"] /= 4
                    it["h"] /= 4
                    items.append(it)
        # dedup kasar
        uniq = []
        for it in sorted(items, key=lambda z: -z["s"]):
            if any(abs(u["cx"] - it["cx"]) < 12 and abs(u["cy"] - it["cy"]) < 8
                   and u["t"] == it["t"] for u in uniq):
                continue
            uniq.append(it)
        items = uniq
        log("OCR semua: %s" % [(i["t"], round(i["cx"]), round(i["cy"]),
                                round(i["w"] * i["h"])) for i in items])

        # slot instruksi: quote + gaps, urut x
        instr_items = sorted([i for i in items if i["cy"] < 26],
                             key=lambda z: z["x0"])
        instr = " ".join(i["t"] for i in instr_items)
        log("INSTR: %r" % instr)
        slots = []  # (x0, kind, value)
        for i, s in enumerate(instr_items):
            for m in re.finditer(r"'([^']+)'", s["t"]):
                slots.append((s["x0"] + m.start() * (s["w"] /
                              max(1, len(s["t"]))), "chr", m.group(1)))
            # gaps: celah setelah item ini
            if i + 1 < len(instr_items):
                gap = instr_items[i + 1]["x0"] - s["x1"]
                if gap > 8:
                    slots.append((s["x1"], "emoji",
                                  (s["x1"], instr_items[i + 1]["x0"])))
        # celah setelah item terakhir (emoji di ujung)
        if instr_items:
            last = instr_items[-1]
            if 300 - last["x1"] > 10:
                slots.append((last["x1"], "emoji", (last["x1"], 300)))
        slots.sort(key=lambda z: z[0])
        log("slots: %s" % [(round(x), k,
                            (v if k == "chr" else (round(v[0]),
                                                   round(v[1]))))
                           for x, k, v in slots])

        def tile_of(x, y):
            if y < 26 or y > 100 or x < 0 or x >= 300:
                return None
            return (min(2, int(x // 100)), 0 if y < 63 else 1)

        # peta OCR per tile
        per_tile = {}
        for it in items:
            if it["cy"] < 26:
                continue
            tl = tile_of(it["cx"], it["cy"])
            if tl:
                per_tile.setdefault(tl, []).append(it)

        # skor warna per tile (kandidat emoji: piksel jenuh & terang)
        import colorsys
        hue_scores = {}
        for c in range(3):
            for r in range(2):
                reg = np.asarray(im.crop((c * 100, 26 + r * 37,
                                          (c + 1) * 100,
                                          26 + (r + 1) * 37)).resize(
                                              (50, 18))) / 255.0
                mx = reg.max(axis=2)
                mn = reg.min(axis=2)
                sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
                frac = float(((sat > 0.45) & (mx > 0.45)).mean())
                hue_scores[(c, r)] = frac
        log("hue frac: %s" % {k: round(v, 3)
                              for k, v in sorted(hue_scores.items())})

        picks = []
        used = set()
        for x0, kind, val in slots:
            if len(picks) >= 3:
                break
            if kind == "chr":
                best, best_a = None, -1
                for k, its in per_tile.items():
                    if k in used:
                        continue
                    for i in its:
                        if val.lower() in i["t"].lower() and \
                           i["w"] * i["h"] > best_a:
                            best, best_a = k, i["w"] * i["h"]
                log("slot chr %r -> %s (area %.0f)" % (val, best,
                                                       best_a or 0))
                if best:
                    picks.append(best)
                    used.add(best)
            else:
                # template match NCC + hue bonus
                gx0, gx1 = val
                tpl = im.crop((int(gx0), 0, int(gx1), 24))
                tpl2 = tpl.resize((80, 60))
                def edges(a):
                    gx = np.abs(np.diff(a, axis=1))[:-1, :]
                    gy = np.abs(np.diff(a, axis=0))[:, :-1]
                    e = gx + gy
                    return e - e.mean()
                e2 = edges(np.asarray(tpl2.convert("L"), dtype=float))
                best, best_s = None, -9
                detail = {}
                for c in range(3):
                    for r in range(2):
                        if (c, r) in used:
                            continue
                        reg = im.crop((c * 100, 26 + r * 37,
                                       (c + 1) * 100,
                                       26 + (r + 1) * 37)).resize((80, 60))
                        e1 = edges(np.asarray(reg.convert("L"),
                                              dtype=float))
                        den = (np.sqrt((e1 ** 2).sum()) *
                               np.sqrt((e2 ** 2).sum()) + 1e-6)
                        ncc = float((e1 * e2).sum() / den)
                        sc = ncc + 0.35 * hue_scores[(c, r)]
                        detail[(c, r)] = (ncc, sc)
                        if sc > best_s:
                            best_s, best = sc, (c, r)
                log("slot emoji %.0f-%.0f -> %s skor=%.3f (%s)" % (
                    gx0, gx1, best, best_s,
                    {k: (round(v[0], 2), round(v[1], 2))
                     for k, v in detail.items()}))
                if best and best_s > 0.10:
                    picks.append(best)
                    used.add(best)
        log("PILIHAN: %s" % picks)
        if len(picks) < 3:
            log("kurang dari3 -> batal%s" % ("" if EXEC else " (dry-run)"))
            b.close()
            return
        if not EXEC:
            log("dry-run OK (jalankan dgn --exec utk klik)")
            b.close()
            return
        for i, (c, r) in enumerate(picks[:3]):
            x, y = tile_center(c, r)
            x += (i * 3) - 3
            y += (i * 2) - 2
            page.mouse.move(x - 70, y + 45, steps=10)
            page.wait_for_timeout(320)
            page.mouse.move(x, y, steps=12)
            page.wait_for_timeout(420 + i * 200)
            page.mouse.click(x, y)
            log("klik#%d tile(%d,%d) @%d,%d" % (i + 1, c, r, x, y))
            page.wait_for_timeout(1500 + i * 350)
            wt = str(ev(page, """() => document.body.innerText
                .replace(/\\n+/g,' | ').slice(0,300)"""))
            log("  status: %r" % wt[:180])
            if "Suspicious" in wt:
                log("SUSPICIOUS -> gagal")
                break
        page.wait_for_timeout(5000)
        log("url akhir: %s" % page.url[:120])
        try:
            page.goto(BASE + "/", wait_until="domcontentloaded",
                      timeout=25000)
            page.wait_for_timeout(4000)
            t = str(ev(page, "() => document.body.innerText.slice(0,500)"))
            log("setelah kembali: %r" % t[:350])
        except Exception as e:
            log("kembali: %s" % str(e)[:100])
        b.close()


if __name__ == "__main__":
    main()
print("=== SELESAI ===")
