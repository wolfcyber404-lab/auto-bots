#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diag_login.py — Diagnostic login buxy.top dari IP GitHub Actions.
===============================================================
Tujuan: melihat MENGAPA Turnstile tidak selesai di runner:
  - apakah iframe challenges.cloudflare.com muncul?
  - apakah widget menampilkan error / stuck?
  - ada request widget yang gagal? (requestfailed)
  - ada error di console? (Turnstile error code dsb.)
  - satu kali klik checkbox lalu DIBIARKAN (bukan diklik berulang)

Jalankan: python diag_login.py   (env BUXY_EMAIL/BUXY_PASSWORD wajib)
Output: log stdout + screenshot turnstile_diag.png
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import buxy_auto as B  # reuse config (env diisi workflow)
import refresh_cookie as RC  # launch() khusus Windows (tanpa Xvfb)


def dump(pg, tag):
    print(f"--- dump: {tag} @ {time.strftime('%H:%M:%S')} ---", flush=True)
    print("url:", pg.url, flush=True)
    try:
        print("frames:", json.dumps([f.url for f in pg.frames], indent=1),
              flush=True)
    except Exception as e:
        print("frames err:", e, flush=True)
    try:
        st = pg.evaluate(
            "()=>{const e=document.querySelector('.captcha_ts');"
            "if(!e) return {exists:false};"
            "return {exists:true, token:(e.dataset.tsToken||''),"
            " cls:(e.className||''), txt:(e.innerText||'').slice(0,300),"
            " html:(e.outerHTML||'').slice(0,700)};}"
        )
        print("captcha_ts:", json.dumps(st, ensure_ascii=False), flush=True)
    except Exception as e:
        print("captcha_ts err:", e, flush=True)
    try:
        ifr = pg.evaluate(
            "()=>[...document.querySelectorAll('iframe')].map(f=>({"
            "src:(f.src||'').slice(0,140), title:f.title,"
            " w:f.offsetWidth, h:f.offsetHeight}))"
        )
        print("iframes:", json.dumps(ifr, indent=1), flush=True)
    except Exception as e:
        print("iframes err:", e, flush=True)
    try:
        err = pg.evaluate(
            "()=>[...document.querySelectorAll("
            "'.error,.alert,#error,.text-danger,[id*=error]')]"
            ".map(e=>(e.innerText||'').trim()).filter(Boolean).slice(0,5)"
        )
        print("elemen error:", json.dumps(err, ensure_ascii=False), flush=True)
    except Exception as e:
        print("elemen error err:", e, flush=True)


def try_cookies(pg, ctx):
    """Jalur cookie: muat BUXY_COOKIES (storage_state) lalu cek login.

    Tujuan: melewati Turnstile sama sekali di GitHub (IP datacenter tidak
    bisa menyelesaikan challenge). Return True kalau sudah login.
    """
    raw = os.environ.get("BUXY_COOKIES", "").strip()
    if not raw:
        print("BUXY_COOKIES tidak diset — lewati jalur cookie", flush=True)
        return False
    try:
        data = json.loads(raw)
        cookies = data.get("cookies") if isinstance(data, dict) else data
        ctx.add_cookies(cookies)
        print(f"cookie dimuat: {len(cookies)} buah", flush=True)
    except Exception as e:
        print("muat cookie gagal:", e, flush=True)
        return False
    try:
        pg.goto("https://buxy.top/", wait_until="domcontentloaded",
                timeout=60000)
        pg.wait_for_timeout(4000)
        ok = B.is_logged_in(pg)
        print(f"COOKIE LOGIN: {'SUKSES' if ok else 'GAGAL'} url={pg.url}",
              flush=True)
        if not ok:
            pg.goto("https://buxy.top/channels", wait_until="domcontentloaded",
                    timeout=45000)
            pg.wait_for_timeout(3500)
            ok = B.is_logged_in(pg)
            print(f"COOKIE LOGIN (/channels): "
                  f"{'SUKSES' if ok else 'GAGAL'}", flush=True)
    except Exception as e:
        print("cek cookie login gagal:", e, flush=True)
        return False
    return ok


def try_widget_click(pg):
    """Klik checkbox Turnstile seakurat mungkin. Return jumlah klik.

    Pelajaran v2: bounding_box('.captcha_ts') pertama jatuh di (0,0) 40x108
    (elemen non-visibel) — klik di situ MELESET & menutup modal.
    v4: pakai container .captcha_ts yang terlihat di modal (lebar & x>=150),
    fallback koordinat hasil analisis screenshot (610,490), lalu force-click.
    """
    n = 0
    # modal login harus terbuka dulu
    try:
        login_vis = pg.locator("#login").is_visible()
    except Exception:
        login_vis = False
    if not login_vis:
        print(">>> modal login TERTUTUP — buka lagi", flush=True)
        try:
            pg.evaluate("()=>get_open_block_acc(2)")
            pg.wait_for_timeout(2500)
            pg.fill("#login", B.EMAIL)
            pg.fill("#pas", B.PASSWORD)
            pg.click("#login_btn")
            pg.wait_for_timeout(6000)
        except Exception as e:
            print("reopen err:", e, flush=True)
            return 0

    # semua elemen .captcha_ts (bisa lebih dari satu — aktif ada di modal)
    boxes = []
    try:
        n_all = pg.locator(".captcha_ts").count()
        for k in range(n_all):
            b = pg.locator(".captcha_ts").nth(k).bounding_box()
            print(f"   captcha_ts[{k}] box={b}", flush=True)
            boxes.append(b)
    except Exception as e:
        print("   captcha_ts scan err:", e, flush=True)

    # target klik: container widget yang terlihat di modal (lebar & di kanan);
    # kalau tidak ada, pakai koordinat hasil analisis screenshot (610,490)
    target = None
    for b in boxes:
        if b and b["width"] >= 120 and b["x"] >= 150:
            target = (b["x"] + 30, b["y"] + b["height"] / 2)
            break
    if target is None:
        target = (610, 490)     # posisi checkbox "I'm not a robot" (screenshot)
    pg.mouse.click(*target)
    print(f">>> klik checkbox di ({target[0]:.0f},{target[1]:.0f})",
          flush=True)
    n += 1

    if n == 0:      # fallback: klik paksa di dalam frame Turnstile
        try:
            for f in pg.frames:
                if "challenges.cloudflare.com" in (f.url or ""):
                    f.locator("body").click(position={"x": 30, "y": 30},
                                            force=True, timeout=5000)
                    print(">>> force-click di dalam frame Turnstile",
                          flush=True)
                    n += 1
                    break
        except Exception as e:
            print("force click err:", e, flush=True)
    return n


def main():
    if not B.EMAIL or not B.PASSWORD:
        print("BUXY_EMAIL/BUXY_PASSWORD kosong", flush=True)
        return 2
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        br, ctx = RC.launch(p)
        pg = ctx.new_page()

        # --- jalur utama: cookie sesi (lewati Turnstile) ---
        if try_cookies(pg, ctx):
            dump(pg, "cookie login OK")
            try:
                pg.screenshot(path="turnstile_diag.png", full_page=True)
                print("screenshot: turnstile_diag.png", flush=True)
            except Exception as e:
                print("screenshot err:", e, flush=True)
            br.close()
            print("== diagnostic selesai: COOKIES OK ==", flush=True)
            return 0
        print("== jalur cookie gagal/tidak ada — lanjut Turnstile ==",
              flush=True)

        # tangkap console error + request gagal (widget script diblokir?)
        pg.on("console", lambda m: (
            print(f"[console:{m.type}] {m.text[:300]}", flush=True)
            if m.type in ("error", "warning") else None))
        pg.on("requestfailed", lambda r: (
            print(f"[requestfailed] {r.url[:160]} :: "
                  f"{r.failure}", flush=True)
            if "cloudflare" in r.url or "challenges" in r.url else None))

        print("== buka buxy.top ==", flush=True)
        # probe DNS: brunhild harus punya A record (diperbaiki via /etc/hosts
        # di workflow — hostname itu IPv6-only, runner GitHub IPv4-only)
        import socket
        for h in ("brunhild.challenges.cloudflare.com",
                  "challenges.cloudflare.com"):
            try:
                ip = socket.getaddrinfo(h, 443, socket.AF_INET)[0][4][0]
                print(f"DNS {h} -> {ip} (IPv4 OK)", flush=True)
            except Exception as e:
                print(f"DNS {h} IPv4: GAGAL — {e}", flush=True)

        pg.goto("https://buxy.top/", wait_until="domcontentloaded",
                timeout=60000)
        pg.wait_for_timeout(3000)
        pg.evaluate("()=>get_open_block_acc(2)")
        pg.wait_for_timeout(2000)
        dump(pg, "halaman login")

        pg.fill("#login", B.EMAIL)
        pg.fill("#pas", B.PASSWORD)
        pg.click("#login_btn")
        print("== #login_btn diklik ==", flush=True)

        clicked = 0
        for i in range(1, 15):           # ~70 detik observasi
            pg.wait_for_timeout(5000)
            try:
                tok = pg.evaluate(
                    "()=>{const e=document.querySelector('.captcha_ts');"
                    "return e?(e.dataset.tsToken||''):''}")
            except Exception as e:
                tok = ""
                print("token err:", e, flush=True)
            print(f"[{i * 5:3d}s] token={tok!r} url={pg.url}", flush=True)
            if tok or "/channels" in pg.url:
                break
            # detik ke-10, 30 & 50: klik checkbox seakurat mungkin
            if i in (2, 6, 10):
                if i == 2:
                    dump(pg, "sebelum klik checkbox")
                clicked += try_widget_click(pg)
            if i in (6, 10, 14):
                dump(pg, f"observasi {i * 5}s")
        print(f"total klik widget: {clicked}", flush=True)

        dump(pg, "akhir")
        try:
            pg.screenshot(path="turnstile_diag.png", full_page=True)
            print("screenshot: turnstile_diag.png", flush=True)
        except Exception as e:
            print("screenshot err:", e, flush=True)

        # kalau token ada, lanjutkan login penuh sampai bukti berhasil
        try:
            tok = pg.evaluate(
                "()=>{const e=document.querySelector('.captcha_ts');"
                "return e?(e.dataset.tsToken||''):''}")
            if tok:
                pg.evaluate("()=>check_captcha_c('')")
                pg.click("#login_btn")
                for _ in range(20):
                    if "/channels" in pg.url or B.is_logged_in(pg):
                        print("LOGIN SUKSES via token", flush=True)
                        break
                    pg.wait_for_timeout(500)
                print("url akhir:", pg.url, flush=True)
        except Exception as e:
            print("lanjut login err:", e, flush=True)

        br.close()
    print("== diagnostic selesai ==", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
