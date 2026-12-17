#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ss_bot.py — SpaceShooter auto-ALL (PC kasir).

Bagian:
  1. Faucet 8 koin  — hCaptcha gratis via TRAWL (APOTIK:8191, cookies login ikut).
  2. Shortlink      — klik /links/go/<id>/<coin>, jalan ke provider, walker
                      generik (timer + tombol Continue), sukses = kembali ke
                      spaceshooter.net.
  3. Surf/PTC       — klik iklan (popup), tunggu, deteksi kembali; bitcotasks
                      sering 400 -> ditoleransi + jeda 30 menit bila gagal beruntun.
  4. Daily Coupon   — redeem kode (FEYENERGY dsb) + hCaptcha TRAWL.
  5. Mining         — hire paket bila Energy >= 10000.

Chrome dijalankan sendiri (detached, CDP 9224, profile tetap) supaya task
scheduled mandiri. Log: C:\\Users\\botkasir\\spaceshooter\\ss_bot.log
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("TRAWL_API", "http://192.168.1.33:8191")

from playwright.sync_api import sync_playwright  # noqa: E402

DIR = os.path.dirname(os.path.abspath(__file__))
LOG_F = os.path.join(DIR, "ss_bot.log")
STATE_F = os.path.join(DIR, "ss_state.json")
NOTIFY_F = os.path.join(DIR, "ss_notify.json")
BASE = "https://spaceshooter.net"
PORT = 9224
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PROFILE = os.path.join(DIR, "chrome-profile")
COINS = ["pepe", "sol", "pol", "doge", "dgb", "fey", "ltc", "usdt"]
TG_TOKEN = "REDACTED_TG_TOKEN"
TG_CHAT = "945249881"
POPUPS = []           # daftar popup global (didengar sekali saat koneksi)


def log(msg):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    try:
        with open(LOG_F, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def notify(msg, force=False):
    """Notifikasi Telegram — event-driven, throttle 60 detik (force = lewati)."""
    try:
        now = time.time()
        nf = {"last": 0}
        try:
            nf = json.load(open(NOTIFY_F))
        except Exception:
            pass
        if not force and now - nf.get("last", 0) < 60:
            return
        nf["last"] = now
        json.dump(nf, open(NOTIFY_F, "w"))
        url = "https://api.telegram.org/bot%s/sendMessage" % TG_TOKEN
        data = {"chat_id": TG_CHAT, "text": msg, "parse_mode": "HTML",
                "disable_web_page_preview": "true"}
        sent = False
        try:  # requests: abaikan proxy registry (trust_env=False)
            import requests
            try:
                requests.packages.urllib3.disable_warnings()
            except Exception:
                pass
            try:
                r = requests.post(url, data=data, timeout=20, trust_env=False)
                sent = r.ok
            except Exception:
                sent = False
            if not sent:  # MITM lokal -> abaikan sertifikat
                try:
                    r = requests.post(url, data=data, timeout=20,
                                      trust_env=False, verify=False)
                    sent = r.ok
                except Exception:
                    sent = False
        except Exception:
            pass
        if not sent:  # fallback urllib tanpa proxy + abaikan MITM lokal
            import ssl
            ctx = ssl._create_unverified_context()
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}),
                urllib.request.HTTPSHandler(context=ctx))
            body = urllib.parse.urlencode(data).encode()
            req = urllib.request.Request(url, data=body)
            opener.open(req, timeout=20).read()
            sent = True
        if sent:
            log("telegram terkirim: %s" % msg[:60])
    except Exception as e:
        log("telegram gagal: %s" % str(e)[:100])


def load_state():
    try:
        return json.load(open(STATE_F))
    except Exception:
        return {"paid": 0, "faucet": {}, "ptc": 0, "short": 0, "coupon": "",
                "hires": 0, "errors": 0, "ptc_block_until": 0}


_SLOCK = threading.Lock()   # st dibagi antar thread -> simpan terkunci


def save_state(st):
    with _SLOCK:
        try:
            json.dump(st, open(STATE_F, "w"), indent=1)
        except Exception:
            pass


# ------------------------------------------------------------- chrome life
def chrome_up():
    try:
        urllib.request.urlopen("http://127.0.0.1:%d/json/version" % PORT, timeout=3).read()
        return True
    except Exception:
        pass
    subprocess.Popen([CHROME, "--remote-debugging-port=%d" % PORT,
                      "--user-data-dir=" + PROFILE, "--no-first-run",
                      "--no-default-browser-check",
                      "--disable-background-timer-throttling",
                      "--disable-renderer-backgrounding",
                      "--window-size=1366,900", "about:blank"],
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(30):
        time.sleep(2)
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/json/version" % PORT, timeout=3).read()
            return True
        except Exception:
            continue
    return False


def wait_ok(page, tries=25):
    for _ in range(tries):
        page.wait_for_timeout(2000)
        t = page.title() or ""
        if t and not any(k in t.lower() for k in
                         ("moment", "verifikasi", "checking", "tunggu", "loading")):
            return True
    return False


def ctx_cookies(ctx, host="spaceshooter.net"):
    out = []
    for c in ctx.cookies():
        if host in c.get("domain", ""):
            out.append({"name": c["name"], "value": c["value"],
                        "domain": c.get("domain", "." + host),
                        "path": c.get("path", "/")})
    return out


def hcaptcha_token(url, ctx, tag):
    """Token hCaptcha GRATIS via TRAWL (cookie config statis saja).

    Cookie runtime Chrome (termasuk cf_clearance lama terikat-IP kasir)
    TIDAK dikirim — clearance basi membuat CF menolak terus di egress APOTIK.
    """
    try:
        import trawl_captcha as tc
    except Exception as e:
        log("trawl_captcha tak ada: %s" % e)
        return None
    ck = []
    try:
        cfg = json.load(open(os.path.join(DIR, "ss_config.json")))
        for kv in cfg["cookie"].split("; "):
            if "=" in kv:
                k, v = kv.split("=", 1)
                ck.append({"name": k, "value": v,
                           "domain": ".spaceshooter.net", "path": "/"})
    except Exception as e:
        log("config cookie gagal: %s" % str(e)[:80])
    t0 = time.time()
    tok = tc.solve_hcaptcha(url, timeout=180, tag=tag, attempts=3,
                            cookies=ck)
    log("hcaptcha %s -> %s (%.0fs) %s" % (
        tag, (len(tok) if tok else "GAGAL"), time.time() - t0,
        tc.LAST_ERROR[:120]))
    return tok


# --------------------------------------------------------------- sections
def do_faucet(page, ctx, st):
    for coin in COINS:
        try:
            url = BASE + "/faucet/" + coin
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            if not wait_ok(page):
                log("%s: halaman tak termuat/CF" % coin)
                continue
            page.wait_for_timeout(2000)
            info = page.evaluate("""() => {
              const f = document.querySelector('form[action*="faucet/verify"]');
              const b = f ? f.querySelector('button') : null;
              const body = (document.body.innerText||'').replace(/\\s+/g,' ');
              return JSON.stringify({
                form: !!f,
                btn: b ? (b.disabled?'dis':'en') + ':' + (b.innerText||'').slice(0,20) : 'none',
                wait: (body.match(/Please wait (\\d+):(\\d+)/)||[]).slice(1,3).join(':'),
                text: body.slice(0, 400) });
            }""")
            d = json.loads(info)
            if not d["form"]:
                log("%s: form hilang (login mati?) text=%s" % (coin, d["text"][:150]))
                continue
            if d["wait"]:
                log("%s: cooldown %s" % (coin, d["wait"]))
                continue
            tok = hcaptcha_token(url, ctx, "ss" + coin)
            if not tok:
                log("%s: token hCaptcha gagal — lewati" % coin)
                continue
            page.evaluate("""(tok) => {
              document.querySelectorAll('textarea[name="h-captcha-response"], textarea[name="g-recaptcha-response"]')
                .forEach(e => { e.value = tok; e.dispatchEvent(new Event('input', {bubbles:true})); });
            }""", tok)
            state = "none"
            for _ in range(40):
                page.wait_for_timeout(1000)
                state = page.evaluate("""() => {
                  const b = document.querySelector('form[action*="faucet/verify"] button');
                  return b ? (b.disabled ? 'dis' : 'en') : 'none';
                }""")
                if state == "en":
                    break
            if state != "en":
                log("%s: tombol klaim tak aktif (%s)" % (coin, state))
                continue
            page.evaluate("""() => {
              const b = document.querySelector('form[action*="faucet/verify"] button');
              if (b) b.click();
            }""")
            page.wait_for_timeout(8000)
            try:
                page.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                pass
            after = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,700)")
            m = re.search(r"(success|claimed|berhasil|sent|received|earn)", after, re.I)
            if m:
                st["faucet"][coin] = st["faucet"].get(coin, 0) + 1
                st["paid"] = st.get("paid", 0) + 1
                save_state(st)
                log("%s: OK (%s) total=%s" % (coin, m.group(1), st["paid"]))
            else:
                log("%s: hasil tak dikenal: %s" % (coin, after[:250]))
                st["errors"] = st.get("errors", 0) + 1
                save_state(st)
            page.wait_for_timeout(10000)
        except Exception as e:
            log("faucet %s EXC: %s" % (coin, str(e)[:180]))
            st["errors"] = st.get("errors", 0) + 1
            save_state(st)


def do_shortlinks(page, ctx, st, per_round=2):
    """Klik shortlink -> tab baru jalan provider -> walker generik -> kembali = sukses."""
    try:
        page.goto(BASE + "/links/ltc", wait_until="domcontentloaded", timeout=60000)
        if not wait_ok(page):
            log("shortlink: halaman gagal")
            return
        page.wait_for_timeout(2500)
        hrefs = page.evaluate(
            "() => Array.from(document.querySelectorAll('a.btn_sl')).slice(0, %d).map(a => a.href)"
            % per_round)
        if not hrefs:
            log("shortlink: tak ada tautan tersedia")
            return
        for href in hrefs:
            pg2 = None
            try:
                POPUPS.clear()
                with page.expect_popup(timeout=12000) as pi:
                    page.evaluate("(h) => { const a = Array.from(document.querySelectorAll('a.btn_sl')).find(x => x.href === h); if (a) a.click(); }", href)
                pg2 = pi.value
            except Exception:
                # fallback: buka langsung di tab baru
                try:
                    pg2 = ctx.new_page()
                    pg2.goto(href, wait_until="domcontentloaded", timeout=45000)
                except Exception as e:
                    log("shortlink buka gagal: %s" % str(e)[:120])
                    continue
            provider = ""
            back = False
            for i in range(40):            # maks ~120 detik
                pg2.wait_for_timeout(3000)
                u = pg2.url or ""
                if "spaceshooter.net" in u:
                    back = True
                    break
                if u and "spaceshooter" not in u and not u.startswith("about:") and not provider:
                    provider = u.split("//", 1)[-1].split("/", 1)[0]
                if i % 3 == 2:
                    try:
                        pg2.evaluate("""() => {
                          const c = Array.from(document.querySelectorAll('button, a.btn, input[type=submit], a'))
                            .find(b => /continue|next|skip|go to|proceed/i.test(
                              (b.innerText || b.value || '').trim()));
                          if (c) c.click();
                          return c ? (c.innerText||c.value||'').trim().slice(0,30) : '';
                        }""")
                    except Exception:
                        pass
            if back:
                st["short"] = st.get("short", 0) + 1
                save_state(st)
                log("shortlink OK (%s) total=%s" % (provider, st["short"]))
            else:
                log("shortlink gagal: %s" % (pg2.url or "")[:120])
                st["errors"] = st.get("errors", 0) + 1
                save_state(st)
            try:
                pg2.close()
            except Exception:
                pass
            page.wait_for_timeout(2000)
    except Exception as e:
        log("shortlink EXC: %s" % str(e)[:180])


def do_ptc(page, ctx, st, per_round=2):
    if time.time() < st.get("ptc_block_until", 0):
        return
    try:
        page.goto(BASE + "/ptc/ltc", wait_until="domcontentloaded", timeout=60000)
        if not wait_ok(page):
            log("ptc: halaman gagal")
            return
        page.wait_for_timeout(2500)
        n = page.evaluate("() => document.querySelectorAll('a.btn_ptc').length")
        if not n:
            log("ptc: tak ada iklan")
            return
        fail = 0
        ok = 0
        for _ in range(min(per_round, n)):
            pg2 = None
            try:
                with page.expect_popup(timeout=15000) as pi:
                    page.evaluate("() => { const a = document.querySelector('a.btn_ptc'); if (a) a.click(); }")
                pg2 = pi.value
            except Exception as e:
                fail += 1
                log("ptc tanpa popup: %s" % str(e)[:100])
                continue
            back = False
            for i in range(25):
                pg2.wait_for_timeout(3000)
                u = pg2.url or ""
                if "spaceshooter.net" in u and i > 0:
                    back = True
                    break
                if i % 5 == 4:
                    try:
                        txt = pg2.evaluate("() => (document.body.innerText||'').slice(0,150)") or ""
                    except Exception:
                        txt = ""
                    if "Bad Request" in txt or "Invalid token" in txt:
                        break
            if back:
                ok += 1
                st["ptc"] = st.get("ptc", 0) + 1
                save_state(st)
            else:
                fail += 1
                log("ptc gagal: %s" % (pg2.url or "")[:110])
            try:
                pg2.close()
            except Exception:
                pass
            page.wait_for_timeout(2000)
        if ok:
            log("ptc OK +%d total=%s" % (ok, st.get("ptc")))
        if fail and not ok:
            st["ptc_block_until"] = time.time() + 1800
            save_state(st)
            log("ptc gagal beruntun — jeda 30 menit")
    except Exception as e:
        log("ptc EXC: %s" % str(e)[:160])


def do_coupon(page, ctx, st):
    """Redeem kode kupon harian (hCaptcha via TRAWL)."""
    today = time.strftime("%Y-%m-%d")
    if st.get("coupon") == today:
        return
    for code in ["FEYENERGY"]:
        try:
            url = BASE + "/coupon"
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            if not wait_ok(page):
                continue
            page.wait_for_timeout(2000)
            tok = hcaptcha_token(url, ctx, "cpn")
            if not tok:
                log("coupon: token gagal")
                continue
            ok = page.evaluate("""(d) => {
              const f = document.querySelector('form[action*="coupon/redeem"]');
              if (!f) return 'no-form';
              const c = f.querySelector('input[name="code"]');
              if (c) c.value = d.code;
              f.querySelectorAll('textarea[name="h-captcha-response"], textarea[name="g-recaptcha-response"]')
                .forEach(e => { e.value = d.tok; });
              const b = f.querySelector('button[type=submit], input[type=submit]');
              if (b) b.click();
              return 'sent';
            }""", {"code": code, "tok": tok})
            page.wait_for_timeout(7000)
            after = page.evaluate("() => (document.body.innerText||'').replace(/\\s+/g,' ').slice(0,500)")
            log("coupon %s -> %s | %s" % (code, ok, after[:220]))
            if re.search(r"success|selamat|berhasil|redeemed|added", after, re.I):
                st["coupon"] = today
                save_state(st)
                notify("🎟 <b>spaceshooter</b> coupon %s REDEEM!" % code, force=True)
                return
            if re.search(r"invalid|expired|salah", after, re.I):
                st["coupon"] = today      # kode basi — jangan coba ulang hari ini
                save_state(st)
                return
        except Exception as e:
            log("coupon EXC: %s" % str(e)[:160])


def do_mining(page, st):
    try:
        page.goto(BASE + "/miner", wait_until="domcontentloaded", timeout=60000)
        if not wait_ok(page):
            return
        page.wait_for_timeout(2000)
        info = page.evaluate("""() => {
          const b = (document.body.innerText||'').replace(/\\s+/g,' ');
          const m = b.match(/Current Energy\\s*([\\d.,]+)/) || b.match(/Total Energy\\s*:\\s*([\\d.,]+)/);
          return m ? m[1].replace(/[.,]/g, '') : '0';
        }""")
        energy = int(info or 0)
        log("mining: energy=%d" % energy)
        if energy >= 10000:
            res = page.evaluate("""async () => {
              const f = document.querySelector('form[action*="/miner/hire/"]');
              if (!f) return 'no-form';
              const fd = new FormData(f);
              try {
                const r = await fetch(f.action, {method: 'POST', body: fd, credentials: 'include'});
                const t = await r.text();
                return 'st:' + r.status + ' ' + t.slice(0, 200);
              } catch (e) { return 'err:' + e; }
            }""")
            if isinstance(res, str) and res.startswith("st:"):
                log("mining hire: %s" % res[:220])
                if "200" in res[:10]:
                    st["hires"] = st.get("hires", 0) + 1
                    save_state(st)
            else:
                log("mining hire gagal: %s" % str(res)[:150])
    except Exception as e:
        log("mining EXC: %s" % str(e)[:160])


# ------------------------------------------------------------------ main
def run_round(page, ctx, st, only=None):
    """Jalankan tugas ronde. `only=set(...) -> hanya tugas itu.

    PARALEL (13/12/2026): tiap kelompok tugas jalan di thread + page
    sendiri (bukan antre di belakang faucet/shortlink)."""
    def want(n):
        return only is None or n in only
    if want("faucet"):
        do_faucet(page, ctx, st)
    if want("shortlink"):
        do_shortlinks(page, ctx, st, per_round=2)
    if want("ptc"):
        do_ptc(page, ctx, st, per_round=2)
    if want("coupon"):
        do_coupon(page, ctx, st)
    if want("mining"):
        do_mining(page, st)
    log("ronde selesai: faucet=%s ptc=%s short=%s hires=%s errors=%s" % (
        st.get("faucet"), st.get("ptc"), st.get("short"),
        st.get("hires"), st.get("errors")))


def ensure_session(page, ctx):
    """Pastikan login: kalau logout, suntik cookie dari ss_config.json."""
    try:
        page.goto(BASE + "/dashboard", wait_until="domcontentloaded", timeout=60000)
        if not wait_ok(page):
            return False
        page.wait_for_timeout(2000)
        txt = page.evaluate("() => (document.body.innerText||'').slice(0,600)") or ""
        if "Logout" in txt:
            return True
        log("sesi mati — suntik cookie dari config")
        cfg = json.load(open(os.path.join(DIR, "ss_config.json")))
        ck = []
        for kv in cfg["cookie"].split("; "):
            if "=" in kv:
                k, v = kv.split("=", 1)
                ck.append({"name": k, "value": v, "domain": ".spaceshooter.net", "path": "/"})
        ctx.add_cookies(ck)
        page.goto(BASE + "/dashboard", wait_until="domcontentloaded", timeout=60000)
        wait_ok(page)
        page.wait_for_timeout(2500)
        txt = page.evaluate("() => (document.body.innerText||'').slice(0,600)") or ""
        return "Logout" in txt
    except Exception as e:
        log("ensure_session EXC: %s" % str(e)[:160])
        return False


def _worker(tag, only, st, p):
    """Satu kelompok tugas di thread sendiri: sync_playwright + page
    SENDIRI (Playwright sync API tidak boleh dipakai lintas thread;
    tab juga jangan dibagi — 2 thread di tab sama -> navigasi bentrok)."""
    log("[thread %s] mulai (tugas: %s)" % (tag, ", ".join(only)))
    while True:
        browser = None
        page = None
        try:
            browser = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % PORT)
            ctx = browser.contexts[0]
            page = ctx.new_page()          # tab khusus thread ini
            if not ensure_session(page, ctx):
                log("[thread %s] login gagal — coba lagi 120s" % tag)
                try:
                    page.close()
                except Exception:
                    pass
                time.sleep(120)
                continue
            log("[thread %s] terhubung, sesi OK" % tag)
            while True:
                run_round(page, ctx, st, only=only)
                time.sleep(30)
        except Exception as e:
            log("[thread %s] EXC %s — reconnect 300s" % (tag, str(e)[:200]))
            with _SLOCK:
                st["errors"] = st.get("errors", 0) + 1
            save_state(st)
            # tutup tab sendiri; browser.close() (perilaku bot lama)
            # mematikan chrome -> chrome_up() hidupkan lagi — thread lain
            # otomatis reconnect setelah 300s.
            try:
                if page:
                    page.close()
            except Exception:
                pass
            try:
                if browser:
                    browser.close()
            except Exception:
                pass
            chrome_up()          # pastikan chrome hidup sebelum reconnect
            time.sleep(300)


def main():
    log("=== ss_bot mulai (SpaceShooter auto-all PARALEL, PC kasir) ===")
    notify("🤖 <b>spaceshooter</b> bot mulai di pc-kasir "
           "(faucet+shortlink+PTC+coupon+mining) — PARALEL 2 thread")
    st = load_state()
    if not chrome_up():
        log("chrome gagal start — retry 60s")
        time.sleep(60)
    # PARALEL (13/12/2026): klaim/shortlink tak saling menunggu.
    # grup utama (faucet+coupon+mining) di thread utama; ptc+shortlink
    # di thread kedua dgn sync_playwright + page sendiri.
    t = threading.Thread(target=_worker, name="ss-ptc", daemon=True,
                         args=("ptc", ["shortlink", "ptc"], st))
    with sync_playwright() as p:
        t.start()
        _worker("main", ["faucet", "coupon", "mining"], st, p)


if __name__ == "__main__":
    main()
