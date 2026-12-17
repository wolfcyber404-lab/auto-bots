#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""os_bot.py - auto orespark.com di frontoffice.

Strategi profit maksimal:
  1. Bonus chest: 20x/hari x 0.5 Ore (ad-gate 2s + captcha match) -> ~10 Ore/hari
  2. Collect nest tiap ~5 jam (basket 6 jam; perlu >=0.1 Ore) -> saldo withdrawable
  3. Daily route Day1 (11.5 Gold) bila belum diambil
  4. Auto-WD: FaucetPay min $0.1 bila withdrawable mencapai ambang
Notifikasi Telegram event-driven (throttle 60s).
Jalankan: python os_bot.py
"""
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
import urllib.parse
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = "https://orespark.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CFG_F = os.path.join(HERE, "os_config.json")
SESS_F = os.path.join(HERE, "os_session.json")
STATE_F = os.path.join(HERE, "os_state.json")
LOG_F = os.path.join(HERE, "os_bot.log")
NOTIFY_F = os.path.join(HERE, "os_notify.json")

CFG = js#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""os_bot.py - auto orespark.com di frontoffice.

Strategi profit maksimal:
  1. Bonus chest: 20x/hari x 0.5 Ore (ad-gate 2s + captcha match) -> ~10 Ore/hari
  2. Collect nest tiap ~5 jam (basket 6 jam; perlu >=0.1 Ore) -> saldo withdrawable
  3. Daily route Day1 (11.5 Gold) bila belum diambil
  4. Auto-WD: FaucetPay min $0.1 bila withdrawable mencapai ambang
Notifikasi Telegram event-driven (throttle 60s).
Jalankan: python os_bot.py
"""
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
import urllib.parse
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = "https://orespark.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CFG_F = os.path.join(HERE, "os_config.json")
SESS_F = os.path.join(HERE, "os_session.json")
STATE_F = os.path.join(HERE, "os_state.json")
LOG_F = os.path.join(HERE, "os_bot.log")
NOTIFY_F = os.path.join(HERE, "os_notify.json")

CFG = json.load(open(CFG_F))
EMAIL = CFG["email"]
PW = CFG["password"]
FP_ADDR = CFG.get("faucetpay_email", EMAIL)
WD_MIN_USD = float(CFG.get("wd_min_usd", 0.1))

JAR = {}
try:
    JAR = json.load(open(SESS_F))
except Exception:
    JAR = {}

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

def _ck(hdrs):
    try:
        vals = hdrs.get_all("Set-Cookie") or []
    except Exception:
        vals = []
    for v in vals:
        m = re.match(r"([^=]+)=([^;]*)", v)
        if m:
            JAR[m.group(1)] = m.group(2)

class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None
OP_NR = urllib.request.build_opener(NoRedir)

# Transport utama: curl_cffi firefox133 (lolos CF "Just a moment" yang
# memblokir urllib bawaan - terverifikasi 14/12/2026: urllib=403 challenge,
# curl_cffi firefox133=200 halaman login). None=belum dicek.
_CURL = {"ok": None}


class _Hdrs(dict):
    """Meniru API hdrs urllib (get/get_all) utk respons curl_cffi."""
    def get_all(self, k, default=None):
        v = self.get(k)
        if v is None:
            return default
        return v if isinstance(v, list) else [v]


def _open_curl(meth, url, body, hdr_d, timeout):
    from curl_cffi import requests as cr
    # JANGAN kirim UA manual: menimpa UA hasil impersonate -> fingerprint
    # tidak konsisten -> CF menantang (terverifikasi 14/12: tanpa UA manual
    # = 200, dengan UA manual = 403 challenge).
    hdr_d = {k: v for k, v in hdr_d.items()
             if k.lower() not in ("user-agent",)}
    r = cr.request(meth, url, data=body, headers=hdr_d, timeout=timeout,
                   allow_redirects=False, impersonate="firefox133")
    h = _Hdrs()
    try:
        locs = r.headers.get_list("Location") or []
        if locs:
            h["Location"] = locs[0] if len(locs) == 1 else locs
    except Exception:
        pass
    try:
        sc = r.headers.get_list("Set-Cookie") or []
        if sc:
            h["Set-Cookie"] = sc
    except Exception:
        pass
    return r.status_code, h, r.content, url


def req(method, path, data=None, referer=None, noredirect=False, timeout=60):
    """Request dgn redirect MANUAL + transport curl_cffi (lolos CF).

    Redirect handler bawaan urllib mengikuti 302 di dalam opener sehingga
    Set-Cookie pada hop antara (mis. PHPSESSID baru saat login, atribut
    Partitioned) HILANG -> sesi tak pernah terbentuk. Dengan mengikuti
    redirect sendiri, JAR diperbarui tiap hop seperti http.client.
    """
    url = path if path.startswith("http") else BASE + path
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    meth = method
    hops = 0
    while True:
        hdr_d = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
        if JAR:
            hdr_d["Cookie"] = "; ".join("%s=%s" % kv for kv in JAR.items())
        if body:
            hdr_d["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
        if referer:
            hdr_d["Referer"] = referer
        code = hdrs = raw = loc = None
        if _CURL["ok"] is not False:
            try:
                code, hdrs, raw, loc = _open_curl(meth, url, body, hdr_d, timeout)
                _CURL["ok"] = True
            except Exception as e:
                log("curl_cffi gagal (%s) -> fallback urllib" % str(e)[:80])
                _CURL["ok"] = False
        if code is None:
            r = urllib.request.Request(url, data=body, method=meth)
            for k, v in hdr_d.items():
                r.add_header(k, v)
            try:
                with OP_NR.open(r, timeout=timeout) as resp:
                    code, hdrs, raw, loc = resp.status, resp.headers, resp.read(), resp.geturl()
            except urllib.error.HTTPError as e:
                code, hdrs, raw, loc = e.code, e.headers, e.read(), e.geturl()
        _ck(hdrs)
        if noredirect or code not in (301, 302, 303, 307, 308) or hops >= 10:
            return code, loc, raw
        location = hdrs.get("Location")
        if not location:
            return code, loc, raw
        url = urllib.parse.urljoin(url, location)
        if code in (301, 302, 303):
            meth, body = "GET", None
        hops += 1

def save_session():
    try:
        json.dump(JAR, open(SESS_F, "w"))
    except Exception:
        pass

def load_state():
    try:
        return json.load(open(STATE_F))
    except Exception:
        return {"chests": 0, "errors": 0, "last": "", "last_collect": 0, "last_wd": 0}

def save_state(s):
    try:
        json.dump(s, open(STATE_F, "w"), indent=1)
    except Exception:
        pass

def clean(html):
    t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def field(html, name):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % re.escape(name), html)
    return m.group(1) if m else ""

def fetch_img(u):
    full = u if u.startswith("http") else BASE + (u if u.startswith("/") else "/" + u)
    s2, _, b2 = req("GET", full)
    return Image.open(io.BytesIO(b2)).convert("RGB")

def is_logged_in():
    # Halaman bonus guest memuat "Sign in to open" & tanpa "Logout";
    # sesi login sungguhan memuat "Logout" + data-reward-gate.
    st, url, raw = req("GET", "/user/bonus")
    h = raw.decode("utf-8", "replace")
    if "Logout" in h:
        return True
    return ("/user/game" in url) and ("Nest" in h) and ("Collect" in h) \
        and ("Logout" in h)

def ensure_login():
    if JAR and is_logged_in():
        return True
    log("sesi mati -> login ulang")
    notify("🔄 <b>orespark</b> sesi mati — login ulang…")
    import imgmatch
    for attempt in range(1, 7):
        JAR.clear()
        st, url, raw = req("GET", "/i/558")
        html = raw.decode("utf-8", "replace")
        csrf = field(html, "csrf")
        cid = field(html, "captcha_id")
        tm = re.search(r'Pick this one\s*<img[^>]*src="([^"]+)"', html)
        opts = re.findall(r'name="captcha_choice" value="([^"]+)"[^>]*><img src="([^"]+)"', html)
        if not tm or not opts:
            cf = "Just a moment" in html
            log("login a%d: GET %s len=%d parse gagal%s" % (
                attempt, st, len(html), " (CF CHALLENGE)" if cf else ""))
            time.sleep(2); continue
        try:
            tgt = fetch_img(tm.group(1).replace("&amp;", "&"))
            opt_imgs = [fetch_img(u.replace("&amp;", "&")) for _, u in opts]
            ranked = imgmatch.match3(tgt, opt_imgs)
            choice = opts[ranked[0][1]][0]
        except Exception as e:
            log("login a%d: img err %s" % (attempt, str(e)[:80]))
            time.sleep(2); continue
        st, url, raw = req("POST", "/#login", {
            "csrf": csrf, "auth_action": "smart",
            "login": EMAIL, "pass": PW,
            "captcha_id": cid, "captcha_choice": choice,
            "agree_terms": "1",
        }, referer=BASE + "/i/558")
        body = raw.decode("utf-8", "replace")
        ok = "Logout" in body
        log("login a%d: POST %s url=%s logout=%s" % (
            attempt, st, (url or "")[-40:], ok))
        if is_logged_in():
            save_session()
            notify("✅ <b>orespark</b> login ulang berhasil")
            return True
        time.sleep(2)
    return False

def solve_captcha(html):
    import imgmatch
    i = html.find("reward_gate_captcha_id")
    seg = html[max(0, i - 2500):i + 3000] if i != -1 else html
    tm = re.search(r'src="([^"]*role=target[^"]*)"', seg)
    opts = re.findall(r'name="reward_gate_captcha_choice" value="([^"]+)"[^>]*><img src="([^"]+)"', seg)
    if not tm or not opts:
        return None
    tgt = fetch_img(tm.group(1).replace("&amp;", "&"))
    opt_imgs = [fetch_img(u.replace("&amp;", "&")) for _, u in opts]
    ranked = imgmatch.match3(tgt, opt_imgs)
    return opts[ranked[0][1]][0]

def gate_info(html):
    i = html.find("data-reward-gate ")
    seg = html[i:i + 300] if i != -1 else ""
    wait = re.search(r'data-wait="([0-9]+)"', seg)
    clicks = re.search(r'data-clicks="([0-9]+)"', seg)
    return (int(wait.group(1)) if wait else 2, int(clicks.group(1)) if clicks else 0)

def chest_once():
    """-> ('ok', sisa) | ('cooldown',) | ('invalid',) | ('err', msg) | ('session',)"""
    st, url, raw = req("GET", "/user/bonus")
    h = raw.decode("utf-8", "replace")
    t = clean(h)
    # sesi mati = halaman guest: ada "Sign in to open" / tanpa "Logout"
    if ("Logout" not in h) or ("Sign in to open" in t):
        return ("session", None)
    mnc = re.search(r"Next chest in\s*([0-9]+):([0-9]{2})", t)
    if mnc:
        return ("cooldown", int(mnc.group(1)) * 60 + int(mnc.group(2)))
    if not field(h, "reward_gate_captcha_id"):
        return ("wait", t[t.find("Starter chest"):t.find("Starter chest") + 160] if "Starter chest" in t else "")
    mleft = re.search(r"([0-9]+) of 20 left today", t)
    left = int(mleft.group(1)) if mleft else None
    if left is not None and left <= 0:
        return ("done", None)
    sec = field(h, "@secury")
    wait, clicks0 = gate_info(h)
    for action in ("start", "click"):
        req("POST", "/user/bonus", {"@secury": sec, "faucet_gate_action": action},
            referer=BASE + "/user/bonus")
        time.sleep(1)
    time.sleep(wait + 2)
    st, url, raw = req("GET", "/user/bonus")
    h = raw.decode("utf-8", "replace")
    sec = field(h, "@secury")
    cid = field(h, "reward_gate_captcha_id")
    choice = solve_captcha(h)
    if not choice:
        try:
            open(os.path.join(HERE, "os_dbg_fail.html"), "w", encoding="utf-8").write(h)
        except Exception:
            pass
        return ("err", "captcha parse gagal")
    st, url, raw = req("POST", "/user/bonus", {
        "@secury": sec, "reward_gate_captcha_id": cid,
        "reward_gate_captcha_choice": choice,
        "faucet_gate_action": "verify",
    }, referer=BASE + "/user/bonus")
    body = raw.decode("utf-8", "replace")
    save_session()
    tb = clean(body)
    mleft = re.search(r"([0-9]+) of 20 left today", tb)
    if mleft and int(mleft.group(1)) < (left if left is not None else 99):
        return ("ok", int(mleft.group(1)))
    if "Next chest in" in tb:
        return ("cooldown", None)
    return ("invalid", tb[:150])

def collect_once():
    st, url, raw = req("GET", "/user/game")
    h = raw.decode("utf-8", "replace")
    sec = field(h, "@secury")
    if not sec:
        return ("err", "no secury")
    st, url, raw = req("POST", "/user/game", {"@secury": sec, "sbor": "1"},
                       referer=BASE + "/user/game")
    body = raw.decode("utf-8", "replace")
    save_session()
    t = clean(body)
    if "Collection unavailable" in t:
        return ("empty", None)
    m = re.search(r"Earn\s*([0-9.,]+)", t)
    return ("ok", m.group(1) if m else "?")

def withdrawable_usd():
    st, url, raw = req("GET", "/user/pay")
    h = raw.decode("utf-8", "replace")
    t = clean(h)
    # "Withdrawable now" diikuti angka USD (elemen terpisah); header
    # "Withdraw 50" adalah label lain - JANGAN pakai fallback itu.
    m = re.search(r"Withdrawable now\s*\$?\s*([0-9][0-9.,]*)", t)
    if m:
        try:
            return float(m.group(1).replace(",", "."))
        except Exception:
            return 0.0
    return 0.0

def wd_once():
    """WD FaucetPay - form di /user/pay (method). Probe field dulu skali."""
    st, url, raw = req("GET", "/user/pay")
    h = raw.decode("utf-8", "replace")
    # cari form wd
    for m in re.finditer(r"<form([^>]*)>(.*?)</form>", h, re.S):
        act = (re.search(r'action="([^"]*)"', m.group(1)) or [None, ""])[1] if re.search(r'action="([^"]*)"', m.group(1)) else ""
        names = re.findall(r'name="([^"]+)"', m.group(2))
        if "faucetpay" in act.lower() or any("amount" in n for n in names):
            log("wd form action=%s fields=%s" % (act, names))
            return ("probe", (act, names))
    return ("none", None)

def main():
    state = load_state()
    log("os_bot mulai | chests=%s" % state.get("chests", 0))
    notify("🤖 <b>orespark</b> bot mulai di frontoffice (chest 20x/hari + collect + auto-WD FaucetPay)")
    while True:
        try:
            if not is_logged_in():
                if not ensure_login():
                    log("login gagal - retry 120s")
                    time.sleep(120); continue
            res, info = chest_once()
            if res == "ok":
                state["chests"] = state.get("chests", 0) + 1
                state["errors"] = state.get("errors", 0)
                state["last"] = "%s chest OK (sisa %s)" % (time.strftime("%H:%M:%S"), info)
                save_state(state)
                log("status: chests=%d last=%s" % (state["chests"], state["last"]))
                time.sleep(60)
                continue
            if res == "done":
                log("chest hari ini habis - jeda 30mnt")
                time.sleep(1800)
                continue
            if res == "cooldown":
                secs = info if isinstance(info, int) else 120
                log("cooldown chest %ds" % secs)
                time.sleep(min(secs + 30, 1800))
                continue
            if res == "session":
                JAR.clear()
                continue
            if res == "wait":
                log("gate belum siap (%s) - tunggu 120s" % info)
                time.sleep(120)
                continue
            # invalid/err
            state["errors"] = state.get("errors", 0) + 1
            state["last"] = "%s ERR %s" % (time.strftime("%H:%M:%S"), info)
            save_state(state)
            log("status: chests=%d errors=%d last=%s" % (state.get("chests", 0), state["errors"], state["last"]))
            if state["errors"] % 5 == 0:
                notify("⚠️ <b>orespark</b> error chest #%d: %s" % (state["errors"], info))
            time.sleep(120)
            # collect berkala di sela error juga
        except Exception as e:
            import traceback
            traceback.print_exc()
            log("EXCEPTION: %s (retry 60s)" % e)
            time.sleep(60)
        # collect tiap ~5 jam + cek WD
        try:
            if time.time() - state.get("last_collect", 0) > 18000:
                cres, cinfo = collect_once()
                state["last_collect"] = time.time()
                save_state(state)
                log("collect -> %s %s" % (cres, cinfo))
                if cres == "ok":
                    notify("🧺 <b>orespark</b> collect nest OK (Earn %s)" % cinfo)
            w = withdrawable_usd()
            if w >= WD_MIN_USD and time.time() - state.get("last_wd", 0) > 86400:
                log("withdrawable $%.4f >= min - probe WD form" % w)
                kind, det = wd_once()
                log("wd probe: %s %s" % (kind, det))
                state["last_wd"] = time.time()
                save_state(state)
        except Exception as e:
            log("collect/wd err: %s" % e)

if __name__ == "__main__":
    main()
-> %s %s" % (cres, cinfo))
                if cres == "ok":
                    notify("🧺 <b>orespark</b> collect nest OK (Earn %s)" % cinfo)
            w = withdrawable_usd()
            if w >= WD_MIN_USD and time.time() - state.get("last_wd", 0) > 86400:
                log("withdrawable $%.4f >= min - probe WD form" % w)
                kind, det = wd_once()
                log("wd probe: %s %s" % (kind, det))
                state["last_wd"] = time.time()
                save_state(state)
        except Exception as e:
            log("collect/wd err: %s" % e)

if __name__ == "__main__":
    main()
