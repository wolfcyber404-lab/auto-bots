#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bitf_bot.py - auto klaim bitfaucet.net di pc-kasir (TRAWL + EmojiProof).

Arsitektur (terverifikasi parsial):
  login : urllib + fingerprint cookie (bf_session.json) [bitf_login.py]
  klaim : sesi TRAWL scrape /faucet/currency/<coin> (lepas CF), epro di
          dalam browser (pro_new/pro_check via fetch), klik Get Reward.
          Pass berlaku ~280s; claim tiap 10s; 50 klaim/koin lalu refill.
  sesi TRAWL TTL 600s -> scrape ulang tiap ~9 menit.
Jalankan: python bitf_bot.py [coin]   (default ltc)
"""
import base64, hashlib, io, json, os, re, sys, time
import urllib.request, urllib.error, urllib.parse
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = "https://bitfaucet.net"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
EMAIL = "dodykurniawan7590@gmail.com"
SESS_F = os.path.join(HERE, "bf_session.json")
STATE_F = os.path.join(HERE, "bf_state.json")
LOG_F = os.path.join(HERE, "bf_bot.log")
CFG_F = os.path.join(HERE, "bf_config.json")
NOTIFY_F = os.path.join(HERE, "bf_notify.json")
CFG = {}
try:
    CFG = json.load(open(CFG_F))
except Exception:
    CFG = {}
CLAIM_SLEEP = 11

def log(msg):
    line = "%s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    try:
        with open(LOG_F, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

def notify(msg):
    """Telegram event-driven, throttle 60s (anti-flood)."""
    tok = CFG.get("telegram_token")
    chat = CFG.get("telegram_chat")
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
        try:
            r = urllib.request.Request(
                "https://api.telegram.org/bot%s/sendMessage" % tok, data=data)
            urllib.request.urlopen(r, timeout=20).read()
        except Exception:
            import ssl as _ssl
            r = urllib.request.Request(
                "https://api.telegram.org/bot%s/sendMessage" % tok, data=data)
            urllib.request.urlopen(r, timeout=20,
                                   context=_ssl._create_unverified_context()).read()
    except Exception as e:
        log("telegram gagal: %s" % e)


# --- urllib session (login + epro fallback) ---
JAR = {}
try:
    JAR = json.load(open(SESS_F))
except Exception:
    JAR = {}
JAR["uf"] = JAR.get("uf") or hashlib.md5(("bitfaucet-" + EMAIL).encode()).hexdigest()
JAR["utt"] = "Asia/Jakarta"
JAR["ls"] = "en-US,en"

def _ck(hdrs):
    try:
        vals = hdrs.get_all("Set-Cookie") or []
    except Exception:
        vals = []
    for v in vals:
        m = re.match(r"([^=]+)=([^;]*)", v)
        if m:
            JAR[m.group(1)] = m.group(2)

def req(method, path, data=None, ajax=False, referer=None, timeout=60):
    url = path if path.startswith("http") else BASE + path
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    r = urllib.request.Request(url, data=body, method=method)
    r.add_header("User-Agent", UA)
    r.add_header("Accept-Language", "en-US,en;q=0.9")
    if JAR:
        r.add_header("Cookie", "; ".join("%s=%s" % kv for kv in JAR.items()))
    if body:
        r.add_header("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
    if ajax:
        r.add_header("X-Requested-With", "XMLHttpRequest")
        r.add_header("Accept", "application/json, text/javascript, */*; q=0.01")
    if referer:
        r.add_header("Referer", referer)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            _ck(resp.headers)
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        _ck(e.headers)
        return e.code, e.read().decode("utf-8", "replace")

def save_session():
    try:
        json.dump(JAR, open(SESS_F, "w"))
    except Exception:
        pass

def field(html, name):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % re.escape(name), html)
    if not m:
        m = re.search(r'id="%s"[^>]*value="([^"]*)"' % re.escape(name), html)
    return m.group(1) if m else ""

def load_state():
    try:
        return json.load(open(STATE_F))
    except Exception:
        return {"paid": 0, "errors": 0, "last": ""}

def save_state(s):
    try:
        json.dump(s, open(STATE_F, "w"), indent=1)
    except Exception:
        pass

# --- epro (di dalam browser TRAWL) ---
import bf_match

def ev_fetch(tc, sid, url, data=None, timeout=30):
    if data:
        js = """fetch(%s, {method:'POST', credentials:'same-origin',
          headers:{'X-Requested-With':'XMLHttpRequest','Content-Type':'application/x-www-form-urlencoded'},
          body:new URLSearchParams(%s).toString()}).then(r=>r.text())""" % (
            json.dumps(url), json.dumps(data))
    else:
        js = """fetch(%s, {credentials:'same-origin',
          headers:{'X-Requested-With':'XMLHttpRequest'}}).then(r=>r.text())""" % json.dumps(url)
    return tc._ev(sid, js, timeout=timeout)

def solve_epro_browser(tc, sid, ctx, tries=30):
    for t in range(1, tries + 1):
        body = ev_fetch(tc, sid, "/ecaptcha/pro_new?c=%s&_=%d" % (ctx, int(time.time() * 1000)))
        if isinstance(body, str) and "Session not found" in body:
            raise RuntimeError("sessiondead")
        if not isinstance(body, str):
            log("pro_new #%d non-string" % t); time.sleep(3); continue
        try:
            d = json.loads(body)
        except Exception:
            log("pro_new #%d parse gagal" % t); time.sleep(3); continue
        if d.get("locked"):
            log("epro locked %ss" % d["locked"]); time.sleep(min(int(d["locked"]) + 2, 70)); continue
        if d.get("error"):
            time.sleep(3); continue
        scene = Image.open(io.BytesIO(base64.b64decode(d["img"].partition(",")[2]))).convert("RGB")
        tgt = Image.open(io.BytesIO(base64.b64decode(d["target"].partition(",")[2]))).convert("RGB")
        ranked, tfaces = bf_match.rank_faces(scene, tgt)
        if not tfaces or not ranked:
            continue
        s0, cd0, f0, ncc0 = ranked[0]
        margin = (ranked[1][0] - s0) if len(ranked) > 1 else 9.9
        if s0 > 3.9 or margin < 0.8 or cd0 > 0.4:
            continue
        x, y = int(round(f0["cx"])), int(round(f0["cy"]))
        body2 = ev_fetch(tc, sid, "/ecaptcha/pro_check",
                         data={"id": d["id"], "x": str(x), "y": str(y)})
        try:
            r = json.loads(body2) if isinstance(body2, str) else {}
        except Exception:
            r = {}
        ok = bool(r.get("ok") and r.get("pass"))
        log("epro #%d tap(%d,%d) s=%.2f m=%.2f -> ok=%s" % (t, x, y, s0, margin, ok))
        if ok:
            return r["pass"]
        if r.get("locked"):
            time.sleep(min(int(r["locked"]) + 2, 70))
        time.sleep(2)
    return None

def cleanup_old_sessions(tc):
    """Hapus sesi bf-bot-* lama (proses lama mati tanpa _drop)."""
    try:
        c, r = tc._call("GET", "/sessions", timeout=20)
        sess = r.get("sessions", []) if isinstance(r, dict) else []
        for s in sess:
            sid_old = s.get("id", "")
            if sid_old.startswith("bf-bot-"):
                tc._drop(sid_old)
                log("sesi lama dibersihkan: %s" % sid_old)
    except Exception as e:
        log("cleanup sesi gagal: %s" % e)


def main():
    coin = (sys.argv[1] if len(sys.argv) > 1 else "ltc").lower()
    state = load_state()
    import trawl_captcha as tc
    cleanup_old_sessions(tc)
    while True:
        sid = None
        try:
            cookies = [{"name": k, "value": v, "domain": "bitfaucet.net", "path": "/"}
                       for k, v in JAR.items()]
            for attempt in range(3):
                sid = "bf-bot-%d-%d" % (int(time.time()) % 100000, attempt)
                if not tc._new_session(sid):
                    time.sleep(5); continue
                c, r = tc._scrape(sid, BASE + "/faucet/currency/%s" % coin, solve=True,
                                  cookies=cookies, max_timeout_ms=90000)
                # harvest cookie rotasi dari browser (bf_session berubah)
                try:
                    ck = r.get("cookies") if isinstance(r, dict) else None
                    items = []
                    if isinstance(ck, dict):
                        items = list(ck.items())
                    elif isinstance(ck, list):
                        items = [(x.get("name"), x.get("value")) for x in ck if isinstance(x, dict)]
                    for k, v in items:
                        if k and v:
                            JAR[k] = v
                    if items:
                        save_session()
                except Exception:
                    pass
                title = tc._ev(sid, "document.title", timeout=20)
                if isinstance(title, str) and "Bitfaucet" in title:
                    break
                tc._drop(sid); sid = None; time.sleep(5)
            if not sid:
                log("TRAWL sesi gagal, retry 60s")
                state["errors"] = state.get("errors", 0) + 1; save_state(state)
                time.sleep(60); continue
            session_end = time.time() + 540
            pass_val = None
            pass_at = 0
            # tunggu FingerprintJS siap (cookie uf) agar interceptor submit jalan
            for _ in range(15):
                ck = tc._ev(sid, "document.cookie", timeout=15)
                if isinstance(ck, str) and "uf=" in ck:
                    break
                time.sleep(2)
            prev_count = None
            try:
                t0txt = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,1500)", timeout=20) or ""
                m0 = re.search(r"Faucet claims\s*([0-9]+)\s*/\s*50", t0txt)
                if m0:
                    prev_count = int(m0.group(1))
                log("sesi mulai, claims awal=%s" % prev_count)
                notify("🤖 <b>bitfaucet</b> sesi baru aktif (claims awal=%s)" % prev_count)
            except Exception:
                pass
            while time.time() < session_end:
                # tunggu fingerprint siap
                if not pass_val or time.time() - pass_at > 240:
                    # pastikan form ada (setelah reload paska-klaim)
                    has = tc._ev(sid, "!!document.querySelector('input[name=\"epro_pass\"]')", timeout=15)
                    if not has:
                        time.sleep(3); continue
                    pass_val = solve_epro_browser(tc, sid, "faucet")
                    if not pass_val:
                        log("epro gagal siklus ini")
                        break
                    pass_at = time.time()
                js = """(() => {
                  const p = document.querySelector('input[name="epro_pass"]');
                  const f = document.querySelector('form[action*="/faucet/verify/"]');
                  const b = f ? f.querySelector('button[type="submit"],input[type="submit"],button:not([type])') : null;
                  if (!p || !f || !b) return 'NOTFOUND';
                  p.value = '%s';
                  b.click();
                  return 'CLICKED';
                })()""" % pass_val
                res = "NOTFOUND"
                for _try in range(3):
                    res = tc._ev(sid, js, timeout=30)
                    if isinstance(res, str) and "Session not found" in res:
                        raise RuntimeError("sessiondead")
                    if res == "CLICKED":
                        break
                    time.sleep(4)
                if res != "CLICKED":
                    log("klik gagal: %s" % res)
                    time.sleep(5); continue
                click_t = time.time()
                # polling hasil: banner Success! bisa hilang cepat; fallback
                # hitungan "Faucet claims N/50" yang bertambah
                succ = None
                cnt = prev_count
                txt = ""
                for _p in range(10):
                    time.sleep(1.5)
                    txt = tc._ev(sid, "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,1500)", timeout=20) or ""
                    if "Session not found" in str(txt):
                        raise RuntimeError("sessiondead")
                    sm = re.search(r"Success!\s*([0-9.]+)\s*(\w+)", txt)
                    if sm:
                        succ = sm
                        break
                    if "Failed!" in txt:
                        break
                    cm = re.search(r"Faucet claims\s*([0-9]+)\s*/\s*50", txt)
                    if cm and prev_count is not None and int(cm.group(1)) > prev_count:
                        succ = ("count", cm.group(1))
                        cnt = int(cm.group(1))
                        break
                m = re.search(r"Faucet claims\s*([0-9]+)\s*/\s*50", txt or "")
                if m:
                    cnt = int(m.group(1))
                if succ:
                    prev_count = cnt
                    state["paid"] = state.get("paid", 0) + 1
                    amt = ("%s %s" % (succ.group(1), succ.group(2))) if hasattr(succ, "group") and getattr(succ, "lastindex", None) == 2 else "?"
                    state["last"] = "%s %s OK %s claims=%s" % (
                        time.strftime("%H:%M:%S"), coin.upper(), amt, cnt)
                    log("status: paid=%d errors=%d last=%s" %
                        (state["paid"], state.get("errors", 0), state["last"]))
                    save_state(state)
                    if cnt is not None and cnt >= 50:
                        log("REFILL: 50 klaim habis - jeda 30 menit (refill YouTube/shortlink belum otomatis)")
                        notify("⏸️ <b>bitfaucet</b> batch 50 klaim habis — refill shortlink belum otomatis, jeda 30mnt")
                        time.sleep(1800)
                        raise RuntimeError("refill")
                else:
                    log("klaim belum tercatat: %s" % (txt or "")[:240])
                    if m:
                        prev_count = int(m.group(1))
                    if "Failed!" in (txt or ""):
                        pass_val = None  # pass ditolak -> epro baru
                    state["errors"] = state.get("errors", 0) + 1
                    state["last"] = "%s %s ERR" % (time.strftime("%H:%M:%S"), coin.upper())
                    save_state(state)
                remain = 12 - (time.time() - click_t)
                if remain > 0:
                    time.sleep(remain)
        except RuntimeError as e:
            if str(e) == "refill":
                log("refill pause selesai, mulai sesi baru")
                time.sleep(60)
            elif str(e) == "sessiondead":
                log("sesi TRAWL mati/evicted -> buat sesi baru")
                notify("⚠️ <b>bitfaucet</b> sesi TRAWL mati — buat sesi baru")
                time.sleep(10)
            else:
                log("RuntimeError: %s" % e); time.sleep(60)
        except Exception as e:
            import traceback
            traceback.print_exc()
            log("EXCEPTION: %s (retry 60s)" % e)
            time.sleep(60)
        finally:
            if sid:
                try: tc._drop(sid)
                except Exception: pass

if __name__ == "__main__":
    main()
