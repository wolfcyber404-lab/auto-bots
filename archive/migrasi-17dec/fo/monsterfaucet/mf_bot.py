#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mf_bot.py - auto monsterfaucet.com di frontoffice.

Alur (terverifikasi): login browser TRAWL (monster match) -> sesi browser
tetap hidup utk attack: klik [data-mf-attack] berulang sampai power habis
(+1 power/menit). Sesi TRAWL TTL -> login ulang tiap sesi (~9 mnt) atau
saat halaman menampilkan login/guest.
Strategi profit: habiskan power tiap sesi; kumpulkan papan quest/faucet
energy bila ada (belum otomatis); WD: form /withdraw/submit (MONS) +
alamat FaucetPay di /account/payout (perlu set sekali manual bila kosong).
Notifikasi Telegram: event saja (start, login ulang, error) throttle 60s.
"""
import base64, io, json, os, re, sys, time
import urllib.request, urllib.parse
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trawl_captcha as tc
import imgmatch

BASE = "https://monsterfaucet.com"
CFG_F = os.path.join(HERE, "mf_config.json")
STATE_F = os.path.join(HERE, "mf_state.json")
LOG_F = os.path.join(HERE, "mf_bot.log")
NOTIFY_F = os.path.join(HERE, "mf_notify.json")
CFG = json.load(open(CFG_F))
EMAIL = CFG["email"]
PW = CFG["password"]

def log(msg):
    line = "%s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    try:
        with open(LOG_F, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

def notify(msg):
    tok = CFG.get("telegram_token"); chat = CFG.get("telegram_chat")
    if not tok or not chat:
        return
    try:
        nf = json.load(open(NOTIFY_F))
    except Exception:
        nf = {"last": 0}
    now = time.time()
    if now - nf.get("last", 0) < 60:
        return
    nf["last"] = now
    try:
        json.dump(nf, open(NOTIFY_F, "w"))
    except Exception:
        pass
    try:
        data = urllib.parse.urlencode(
            {"chat_id": chat, "text": msg, "parse_mode": "HTML",
             "disable_web_page_preview": "true"}).encode()
        r = urllib.request.Request(
            "https://api.telegram.org/bot%s/sendMessage" % tok, data=data)
        urllib.request.urlopen(r, timeout=20).read()
    except Exception as e:
        log("telegram gagal: %s" % e)

def load_state():
    try:
        return json.load(open(STATE_F))
    except Exception:
        return {"attacks": 0, "errors": 0, "last": ""}

def save_state(s):
    try:
        json.dump(s, open(STATE_F, "w"), indent=1)
    except Exception:
        pass

def fetch_img_browser(sid, u):
    full = u if u.startswith("http") else BASE + (u if u.startswith("/") else "/" + u)
    js = """fetch(%s, {credentials:'same-origin'}).then(r=>r.blob()).then(b=>new Promise(res=>{
      const fr = new FileReader(); fr.onload = () => res(fr.result); fr.readAsDataURL(b);
    }))""" % json.dumps(full)
    uri = tc._ev(sid, js, timeout=45)
    if not isinstance(uri, str) or not uri.startswith("data:"):
        raise RuntimeError("img gagal: %s" % str(uri)[:150])
    return Image.open(io.BytesIO(base64.b64decode(uri.partition(",")[2]))).convert("RGB")

def body_text(sid, n=700):
    return tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,%d)" % n, timeout=20) or ""

def login(sid):
    c, r = tc._scrape(sid, BASE + "/?ref=5019", solve=True, max_timeout_ms=90000)
    for attempt in range(1, 6):
        data = tc._ev(sid, """(() => {
          const ref = document.querySelector('.mfv-mcap-ref');
          const tiles = Array.from(document.querySelectorAll('[data-mc]')).map(b => ({
            tok: b.getAttribute('data-mc'), src: b.querySelector('img').src }));
          return JSON.stringify({ref: ref ? ref.src : '', tiles});
        })()""", timeout=30)
        try:
            d = json.loads(data)
        except Exception:
            d = {}
        if not d.get("tiles"):
            c, r = tc._scrape(sid, BASE + "/?ref=5019", solve=True, max_timeout_ms=90000)
            continue
        tgt = fetch_img_browser(sid, d["ref"])
        opt_imgs = [fetch_img_browser(sid, t["src"]) for t in d["tiles"]]
        ranked = imgmatch.match3(tgt, opt_imgs)
        choice = d["tiles"][ranked[0][1]]["tok"]
        js = """(() => {
          const form = document.getElementById('loginForm');
          if (!form) return 'NOFORM';
          form.querySelector('[name="email"]').value = %s;
          form.querySelector('[name="password"]').value = %s;
          const tile = form.querySelector('[data-mc="%s"]');
          if (tile) tile.click();
          const choiceEl = form.querySelector('[data-mc-choice]');
          if (choiceEl) choiceEl.value = %s;
          const btn = form.querySelector('button[type="submit"]');
          if (!btn) return 'NOBTN';
          btn.click();
          return 'SUBMITTED';
        })()""" % (json.dumps(EMAIL), json.dumps(PW), choice, json.dumps(choice))
        log("login #%d best tile%d score=%.3f" % (attempt, ranked[0][1], float(ranked[0][0])))
        tc._ev(sid, js, timeout=30)
        time.sleep(5)
        txt = body_text(sid, 500)
        if "dodykurniawan" in txt and "guest_preview" not in txt:
            return True
        c, r = tc._scrape(sid, BASE + "/?ref=5019", solve=True, max_timeout_ms=90000)
    return False

def power_of(txt):
    m = re.search(r"Attack power\s*[0-9]+\s*([0-9]+)\s*/\s*([0-9]+)", txt or "")
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"id=\"v3-power-now\"[^>]*>([0-9]+)<", txt or "")
    return None, None

def attack_loop(sid, state):
    """Klik attack sampai power habis / form hilang. Return (made, power_now)."""
    made = 0
    last_txt = ""
    last_pow = None
    for i in range(80):
        txt = body_text(sid, 900)
        last_txt = txt
        if "guest_preview" in txt:
            return (0, None)
        now, mx = power_of(txt)
        if now is not None:
            last_pow = now
        if now is not None and now <= 0:
            break
        res = tc._ev(sid, """(() => {
          const b = document.querySelector('[data-mf-attack]');
          if (!b) return 'NOBTN';
          b.click();
          return 'CLICKED';
        })()""", timeout=30)
        if res != "CLICKED":
            log("attack klik: %s" % res)
            break
        time.sleep(2.5)
        txt2 = body_text(sid, 900)
        now2, _ = power_of(txt2)
        earnm = re.search(r"Earn\s*([0-9,.]+)", txt2 or "")
        if now2 is not None and (now is None or now2 < now):
            made += 1
        elif now is None:
            made += 1
        last_txt = txt2
    state["attacks"] = state.get("attacks", 0) + made
    state["last"] = "%s attacks+%d %s" % (time.strftime("%H:%M:%S"), made, (last_txt or "")[:80])
    save_state(state)
    log("status: attacks=%d last=%s" % (state["attacks"], state["last"]))
    return (made, last_pow)

def main():
    state = load_state()
    log("mf_bot mulai | attacks=%d" % state.get("attacks", 0))
    notify("🤖 <b>monsterfaucet</b> bot mulai di frontoffice (attack monster → MONS)")
    fails = 0
    while True:
        sid = "mf-bot-%d" % (int(time.time()) % 1000000)
        try:
            # backoff progresif (13/12): login beruntun tiap 60s membuat
            # situs kirim email "ganti password" (deteksi brute-force) —
            # 3x pertama cepat, lalu 10 menit, lalu 30 menit.
            wait = 60 if fails <= 2 else (600 if fails <= 7 else 1800)
            if not tc._new_session(sid):
                fails += 1
                log("sesi gagal dibuat (gagal %d) - retry %ds" % (fails, wait))
                if fails in (4, 9):
                    notify("⚠️ <b>monsterfaucet</b> sesi gagal %d× berturut "
                           "— jeda %ds (hindari email reset password)"
                           % (fails, wait))
                time.sleep(wait); continue
            if not login(sid):
                fails += 1
                state["errors"] = state.get("errors", 0) + 1; save_state(state)
                log("login gagal (gagal %d) - retry %ds" % (fails, wait))
                if fails in (4, 9):
                    notify("⚠️ <b>monsterfaucet</b> login gagal %d× berturut "
                           "— jeda %ds (hindari email reset password)"
                           % (fails, wait))
                time.sleep(wait)
                continue
            fails = 0
            notify("✅ <b>monsterfaucet</b> login OK — mulai serang")
            c, r = tc._scrape(sid, BASE + "/dashboard", solve=True, max_timeout_ms=90000)
            end = time.time() + 300
            while time.time() < end:
                made, pnow = attack_loop(sid, state)
                if pnow == 0:
                    raise RuntimeError("power0")
                if not made:
                    break
                # power refill 1/mnt: tunggu lalu lanjut sampai sesi habis
                time.sleep(55)
            log("sesi selesai, buat sesi baru")
        except RuntimeError as e:
            if str(e) == "power0":
                log("power habis - lepas sesi, tunggu 60s di luar sesi")
                time.sleep(60)
            elif "Session not found" in str(e):
                log("sesi mati/evicted -> sesi baru")
                notify("⚠️ <b>monsterfaucet</b> sesi TRAWL mati — buat sesi baru")
                time.sleep(10)
            else:
                log("RuntimeError: %s" % e); time.sleep(60)
        except Exception as e:
            import traceback
            traceback.print_exc()
            log("EXCEPTION: %s (retry 60s)" % e)
            time.sleep(60)
        finally:
            try:
                tc._drop(sid)
            except Exception:
                pass

if __name__ == "__main__":
    main()
