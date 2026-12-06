#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""diag_login2.py — kenapa login gagal setelah Turnstile token terbit (PC).

Fokus: setelah submit akhir, tampilkan TEKS HALAMAN (body.innerText) +
status form, sehingga pesan error situs (salah password / akun / dsb.) terlihat.
Jalankan: python diag_login2.py  (env BUXY_EMAIL/BUXY_PASSWORD wajib)
"""
import json
import os
import sys
import time

# console Windows cp1252 tidak bisa encode emoji/huruf unicode -> paksa utf-8
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buxy_auto as B          # noqa: E402
import refresh_cookie as RC    # noqa: E402  launch() Windows


def text_of(pg, n=1500):
    try:
        return pg.evaluate("()=>(document.body.innerText||'').slice(0,%d)" % n)
    except Exception as e:
        return "<err %s>" % e


def state(pg):
    try:
        return pg.evaluate(
            "()=>({url:location.href,"
            " login:(document.querySelector('#login')||{}).value||'',"
            " tok:(document.querySelector('.captcha_ts')||{}).dataset"
            " ? (document.querySelector('.captcha_ts').dataset.tsToken||'') : ''})"
        )
    except Exception as e:
        return {"err": str(e)}


def main():
    if not B.EMAIL or not B.PASSWORD:
        print("BUXY_EMAIL/BUXY_PASSWORD kosong")
        return 2
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        br, ctx = RC.launch(p)
        pg = ctx.new_page()
        pg.goto("https://buxy.top/", wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(3000)
        pg.evaluate("()=>get_open_block_acc(2)")
        pg.wait_for_timeout(2500)
        pg.fill("#login", B.EMAIL)
        pg.fill("#pas", B.PASSWORD)
        pg.click("#login_btn")
        pg.wait_for_timeout(6000)
        print("[setelah klik 1] state:", json.dumps(state(pg)), flush=True)
        print("[teks]", text_of(pg), flush=True)

        if not B.solve_turnstile(pg, 150):
            print("turnstle tidak selesai")
            br.close()
            return 1
        print("[turnstile] token terbit", flush=True)

        pg.evaluate("()=>check_captcha_c('')")
        secret = ""
        for _ in range(40):
            secret = pg.evaluate(
                "()=>{const e=document.getElementById('hidden_secret_captcha_key');"
                "return e?e.value:''}")
            if secret:
                break
            pg.wait_for_timeout(500)
        print("[secret]", bool(secret), flush=True)

        # kirim form + pantau respons jaringan
        resp = {}
        def on_resp(r):
            if "login" in r.url or "auth" in r.url or "check" in r.url:
                try:
                    resp[r.url[:120]] = (r.status, r.text()[:300])
                except Exception:
                    resp[r.url[:120]] = (r.status, "?")
        pg.on("response", on_resp)

        pg.click("#login_btn")
        for i in range(60):
            pg.wait_for_timeout(500)
            st = state(pg)
            if "/channels" in st.get("url", "") or B.is_logged_in(pg):
                print("LOGIN SUKSES!", st, flush=True)
                break
        else:
            print("[GAGAL] state akhir:", json.dumps(state(pg)), flush=True)
            print("[respons jaringan]", json.dumps(resp, ensure_ascii=False)[:900], flush=True)
            print("=== TEKS HALAMAN ===", flush=True)
            print(text_of(pg, 2500), flush=True)
            try:
                pg.screenshot(path=os.path.join(HERE, "login_fail.png"), full_page=True)
                print("screenshot: login_fail.png", flush=True)
            except Exception as e:
                print("screenshot err:", e, flush=True)
        br.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
