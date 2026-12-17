#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""crinf_bot.py - auto faucet crinf.net di pc-kasir (klaim rotasi + auto WD).

Alur terverifikasi:
  login  : POST /user/login/ (Turnstile) -> cookie sessionid
  klaim  : POST /faucet/ {csrf, coin_type, created_at, captcha_type,
           cf-turnstile-response} (Turnstile via TRAWL)
  WD     : POST /balance/withdraw/ step1 (password e-sign) -> token email
           -> step2 dgn token (crinf_wd_finish.py --token KODE)
Mode:
  python crinf_bot.py            loop selamanya
  python crinf_bot.py --once 9   satu klaim koin id 9 (DOGE) + diagnostik
  python crinf_bot.py --status   saldo dashboard
Config: cr_config.json | Sesi: cr_session.json | State: cr_state.json
"""
import hashlib
import io
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://crinf.net"
SITEKEY = "0x4AAAAAAA_kn5PzypHnIFPv"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CFG_F = os.path.join(HERE, "cr_config.json")
SESS_F = os.path.join(HERE, "cr_session.json")
STATE_F = os.path.join(HERE, "cr_state.json")
PENDING_F = os.path.join(HERE, "cr_wd_pending.json")
LOG_F = os.path.join(HERE, "cr_bot.log")

COINS = [(1, "BTC"), (2, "BCH"), (3, "DASH"), (4, "LTC"), (5, "PIVX"),
         (6, "BTX"), (7, "DGB"), (8, "ZEC"), (9, "DOGE"), (10, "TRX")]
VAR2SYM = {"bitcoin": "BTC", "bitcoin_cash": "BCH", "dash": "DASH",
           "litecoin": "LTC", "dgb": "DGB", "zec": "ZEC", "doge": "DOGE",
           "trx": "TRX"}

CFG = json.load(open(CFG_F))
EMAIL = CFG["email"]
PW = CFG["password"]
FP_EMAIL = CFG.get("faucetpay_email", EMAIL)
CLAIM_MIN = int(CFG.get("claim_minutes", 5))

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


def _cookies(hdrs):
    try:
        vals = hdrs.get_all("Set-Cookie") or []
    except Exception:
        vals = []
    if not vals and hasattr(hdrs, "items"):
        vals = [v for k, v in hdrs.items() if k.lower() == "set-cookie"]
    for v in vals:
        m = re.match(r"([^=]+)=([^;]*)", v)
        if m:
            JAR[m.group(1)] = m.group(2)


def req(method, path, data=None, referer=None, ajax=False, timeout=90):
    url = path if path.startswith("http") else BASE + path
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    r = urllib.request.Request(url, data=body, method=method)
    r.add_header("User-Agent", UA)
    if JAR:
        r.add_header("Cookie", "; ".join("%s=%s" % kv for kv in JAR.items()))
    if body:
        r.add_header("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
        r.add_header("Accept", "application/json, text/html, */*; q=0.01")
    if ajax:
        r.add_header("X-Requested-With", "XMLHttpRequest")
    if referer:
        r.add_header("Referer", referer)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            _cookies(resp.headers)
            return resp.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        _cookies(e.headers)
        return e.code, raw


def save_session():
    try:
        json.dump(JAR, open(SESS_F, "w"))
    except Exception:
        pass


def clean(html):
    t = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def load_state():
    try:
        return json.load(open(STATE_F))
    except Exception:
        return {"paid": 0, "errors": 0, "next_ready": {}, "last": ""}


def save_state(s):
    try:
        json.dump(s, open(STATE_F, "w"), indent=1)
    except Exception:
        pass


def telegram(msg):
    tok = CFG.get("telegram_token")
    chat = CFG.get("telegram_chat")
    if not tok or not chat:
        return
    try:
        data = urllib.parse.urlencode(
            {"chat_id": chat, "text": msg, "parse_mode": "HTML"}).encode()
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


def logged_in(html):
    return bool(re.search(r'href="/user/logout/"', html))


def ensure_login():
    st, html = req("GET", "/faucet/")
    if logged_in(html):
        return html
    log("belum login -> login")
    st, page = req("GET", "/?login=true&ref=36114")
    m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)
    if not m:
        log("login: csrf tak ada")
        return None
    import trawl_captcha as tc
    tok = tc.solve_turnstile(BASE + "/?login=true&ref=36114",
                             sitekey=SITEKEY, timeout=120, tag="crbot")
    if not tok:
        log("login: turnstile gagal: " + tc.LAST_ERROR)
        return None
    st, body = req("POST", "/user/login/", {
        "csrfmiddlewaretoken": m.group(1), "email": EMAIL, "password": PW,
        "captcha_type": "cf-turnstile", "cf-turnstile-response": tok,
    }, referer=BASE + "/?login=true&ref=36114", ajax=True)
    log("POST /user/login/ -> %s %s" % (st, body[:160]))
    save_session()
    st, html = req("GET", "/faucet/")
    return html if logged_in(html) else None


def parse_faucet(html):
    m = re.search(r"<form[^>]*claim-main-form[^>]*>(.*?)</form>", html, re.S)
    seg = m.group(1) if m else ""
    csrfm = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', seg)
    cans = re.findall(r'can_claim\s*=\s*"([^"]*)"', html)
    can = [c for c in cans if c][-1] if cans else ""
    values = {}
    for vid, val, sym in re.findall(
            r'value="(\d+)"\s+claim-value="([0-9.]+)">(\w+)<', html):
        values[int(vid)] = (sym, float(val))
    t = clean(html)
    lm = re.search(r"LAST FIVE CLAIMS\s*(.*?)\s*CONDITIONS", t)
    last5 = lm.group(1)[:300] if lm else ""
    cd = re.search(r"CLAIM AGAIN IN\s*([0-9]{2}:[0-9]{2}:[0-9]{2}:[0-9]{2})", t)
    return {"csrf": csrfm.group(1) if csrfm else "", "can_claim": can,
            "values": values, "last5": last5,
            "countdown": cd.group(1) if cd else ""}


def created_at_now():
    d = time.localtime()
    return "%d-%d-%d %d:%d:%d" % (d.tm_year, d.tm_mon, d.tm_mday,
                                  d.tm_hour, d.tm_min, d.tm_sec)


def countdown_secs(cd):
    """'HH:MM:SS:FF' -> detik (FF = frame/centisec, diabaikan). 0 = bebas."""
    try:
        p = [int(x) for x in (cd or "").split(":")]
        if len(p) >= 3:
            if len(p) == 4:
                return p[0] * 3600 + p[1] * 60 + p[2]
            return p[0] * 3600 + p[1] * 60 + p[2]
    except Exception:
        pass
    return 0


def top_claim_line(text):
    """baris teratas tabel klaim (dipakai deteksi perubahan = klaim baru)."""
    for ln in (text or "").splitlines():
        s = ln.strip()
        if s and re.search(r"[0-9]+\.[0-9]{4,}", s):
            return s[:80]
    return (text or "")[:80]


def claim_once(coin_id, html):
    info = parse_faucet(html)
    sym, expect = info["values"].get(coin_id, ("?", 0))
    # Pola Greasyfork: klaim HANYA saat countdown server habis.
    cd = countdown_secs(info.get("countdown", ""))
    if cd > 0:
        log("klaim %s: server cooldown %ss -> tunda (tanpa captcha)" % (sym, cd))
        return False, info, False
    prev_top = top_claim_line(info.get("last5", ""))
    import trawl_captcha as tc
    tok = None
    for attempt in range(3):
        tok = tc.solve_turnstile(BASE + "/faucet/", sitekey=SITEKEY,
                                 timeout=120, tag="crclaim")
        if tok:
            break
        log("klaim %s: turnstile percobaan %d gagal: %s" % (sym, attempt + 1, tc.LAST_ERROR))
        time.sleep(15)
    if not tok:
        log("klaim %s: turnstile gagal (%s)" % (sym, tc.LAST_ERROR))
        return False, info, False
    st, body = req("POST", "/faucet/", {
        "csrfmiddlewaretoken": info["csrf"],
        "coin_type": str(coin_id),
        "created_at": created_at_now(),
        "captcha_type": "cf-turnstile",
        "cf-turnstile-response": tok,
    }, referer=BASE + "/faucet/")
    save_session()
    t = clean(body)
    lm = re.search(r"LAST FIVE CLAIMS\s*(.*?)\s*CONDITIONS", t)
    last5 = lm.group(1)[:300] if lm else t[:300]
    log("klaim %s http=%s | last5: %s" % (sym, st, last5[:220]))
    # sukses = baris teratas tabel BERUBAH setelah POST (klaim baru masuk)
    # dan memuat simbol + angka; tabel lama (tanpa perubahan) = server menolak
    new_top = top_claim_line(last5)
    ok = (new_top != prev_top) and (sym in new_top) and \
        bool(re.search(r"[0-9]+\.[0-9]{4,}", new_top))
    if not ok:
        low = t.lower()
        # LIMIT HARIAN (14/12/2026, terverifikasi via POST uji): server menolak
        # dengan "YOU HAVE REACHED YOUR DAILY CLAIM LIMIT" padahal captcha VALID.
        # -> kunci 3 jam, jangan bakar captcha (1 solve / 3 jam maks).
        if re.search(r"daily claim limit|come back tomorrow", low):
            log("  LIMIT HARIAN server -> kunci 10800s (tanpa captcha)")
            return False, body, "limit"
        # aturan user (12 Des 2026): pool/faucet koin KOSONG atau koin sedang
        # tunggu -> JANGAN retry koin yang sama, langsung lanjut koin berikutnya.
        if re.search(r"(insufficient|not enough|out of (funds|money|coins)|"
                     r"no funds|faucet[^.]{0,40}empty|balance[^.]{0,20}empty)",
                     low):
            log("  pool %s KOSONG -> lanjut koin berikutnya" % sym)
            return False, body, True
        # cooldown/koin tak tersedia: baca countdown dari respons POST.
        # Kalau timer jalan -> tunggu (bukan rotasi cepat yang bakar captcha)
        cd2 = re.search(r"CLAIM AGAIN IN\s*([0-9]{2}:[0-9]{2}:[0-9]{2}:[0-9]{2})", t)
        if cd2 and countdown_secs(cd2.group(1)) > 0:
            log("  server cooldown %s -> tunggu timer habis" % cd2.group(1))
            return False, body, False
        for kw in ("wait", "already", "error", "minutes", "seconds"):
            i = low.find(kw)
            if i != -1:
                log("  gagal ctx[%s]: %s" % (kw, t[max(0, i - 120):i + 260]))
                # tanpa countdown terbaca -> anggap menunggu, jangan rotasi
                # cepat (rotasi cepat membakar solve Turnstile percuma)
                return False, body, False
        return False, body, False
    return ok, body, False


def wd_mins(html):
    out = {}
    for var, val in re.findall(r'minimum_(\w+)_withdraw_faucetpay\s*=\s*"([0-9.]+)"', html):
        sym = VAR2SYM.get(var)
        if sym:
            out[sym] = float(val)
    return out


def wd_withdrawable(html):
    t = clean(html)
    i = t.find("WITHDRAWAL CONDITIONS")
    seg = t[i:i + 1600] if i != -1 else t
    out = {}
    for sym, main, wd in re.findall(
            r"\b(BTC|BCH|DASH|LTC|PIVX|BTX|DGB|ZEC|DOGE|TRX)\s+([0-9.]+)\s+([0-9.]+)\s+", seg):
        out[sym] = (float(main), float(wd))
    return out


def wd_step1(sym, coin_id, amount):
    st, page = req("GET", "/balance/withdraw/")
    m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page)
    if not m:
        log("WD %s: csrf tak ada" % sym)
        return
    # alamat tujuan: pakai wallet FaucetPay tersimpan utk koin ini
    # (server menerima ini -> terbukti token dikirim; fallback: email FP)
    dest = FP_EMAIL
    try:
        stw, pw_ = req("GET", "/wallets/faucetpay_wallets/")
        mv = re.search(r'name="faucet_pay_%s_address"[^>]*value="([^"]+)"'
                       % sym.lower(), pw_)
        if not mv:
            mv = re.search(r'value="([^"]+)"[^>]*name="faucet_pay_%s_address"'
                           % sym.lower(), pw_)
        if mv and mv.group(1).strip():
            dest = mv.group(1).strip()
            log("WD %s pakai wallet tersimpan: %s" % (sym, dest))
    except Exception:
        pass
    # presisi penuh (jangan %.8f -> pembulatan ke atas ditolak server)
    amt_s = ("%.12f" % amount).rstrip("0").rstrip(".")
    data = {
        "csrfmiddlewaretoken": m.group(1),
        "withdraw_coin_type": str(coin_id),
        "withdraw_method": "faucet_pay",
        "withdraw_address": dest,
        "amount": amt_s,
        "withdrawal-address": dest,
        "submit": "withdraw_form",
        "token": "",
        "has_token_submit": "false",
        "password": PW,
    }
    st, body = req("POST", "/balance/withdraw/", data,
                   referer=BASE + "/balance/withdraw/", ajax=True)
    save_session()
    log("WD step1 %s %.8f -> http=%s %s" % (sym, amount, st, body[:500]))
    try:
        j = json.loads(body)
    except Exception:
        j = {}
    if j.get("is_token_request"):
        json.dump({"coin": sym, "coin_id": coin_id, "amount": amount,
                   "address": dest, "ts": int(time.time())},
                  open(PENDING_F, "w"), indent=1)
        log("WD %s MENUNGGU TOKEN EMAIL -> jalankan: python crinf_wd_finish.py --token KODE" % sym)
        telegram("💸 <b>crinf.net WD</b> %s %.8f menunggu token email.\n"
                 "Selesaikan: <code>python crinf_wd_finish.py --token KODE</code>" % (sym, amount))
    elif j.get("msg") or j.get("is_token_request") is False:
        log("WD %s LANGSUNG SELESAI: %s" % (sym, j.get("msg", "")))
        telegram("✅ <b>crinf.net WD selesai</b> %s %.8f ke %s" % (sym, amount, dest))
    else:
        log("WD %s respons tak dikenal (cek cr_wd_last.json)" % sym)
        json.dump({"coin": sym, "amount": amount, "resp": body[:2000]},
                  open(os.path.join(HERE, "cr_wd_last.json"), "w"), indent=1)


def wd_exact(html, sym):
    """Nilai withdrawable PRESISI dari JS halaman (var userDgbAmount dst).

    Tabel HTML hanya menampilkan ~8 desimal dan BULAT KE ATAS (1.3554028
    padahal asli 1.355402798402) -> server menolak dengan 'not enough
    withdrawable'. Variabel JS memegang angka penuh.
    """
    # nilai var memuat satuan: var userDgbAmount = "1.355402798402 DGB"
    for name, val in re.findall(
            r'var\s+user(\w+)Amount\s*=\s*"([0-9.]+)', html):
        if name.upper() == sym.upper() or sym.upper() in name.upper():
            try:
                return float(val)
            except Exception:
                pass
    return None


def wd_check():
    # WD tetap boleh jalan walau klaim dibatasi (limit harian) ->
    # dipanggil juga dari cabang limit, jadi jangan tergantung klaim sukses.
    st_state = load_state()
    if time.time() - float(st_state.get("wd_try", 0) or 0) < 1200:
        return
    # pending kedaluwarsa -> buka lagi supaya WD bisa jalan sendiri
    if os.path.exists(PENDING_F):
        try:
            if time.time() - json.load(open(PENDING_F)).get("ts", 0) < 900:
                return
            os.remove(PENDING_F)
            log("pending WD kedaluwarsa -> siap coba lagi")
        except Exception:
            return
    st_state["wd_try"] = time.time()
    save_state(st_state)
    st, page = req("GET", "/balance/withdraw/")
    if not logged_in(page):
        return
    mins = wd_mins(page)
    bals = wd_withdrawable(page)
    idmap = {s: i for i, s in COINS}
    for sym, mn in mins.items():
        main_b, wd_b = bals.get(sym, (0.0, 0.0))
        if wd_b >= mn > 0:
            exact = wd_exact(page, sym)
            if exact is not None and abs(exact - wd_b) > 1e-12:
                log("WD presisi %s: tabel %.8f -> asli %.12f"
                    % (sym, wd_b, exact))
                wd_b = exact
            log("WD layak: %s withdrawable %.12f >= min %.8f"
                % (sym, wd_b, mn))
            wd_step1(sym, idmap[sym], wd_b)
            return


def status():
    html = ensure_login()
    if not html:
        log("status: belum login")
        return 1
    st, dash = req("GET", "/core/dashboard/")
    t = clean(dash)
    i = t.find("Your Balances:")
    log("saldo: %s" % (t[i:i + 700] if i != -1 else t[:700]))
    return 0


def once(coin_id):
    html = ensure_login()
    if not html:
        log("once: belum login")
        return 1
    info = parse_faucet(html)
    log("sebelum: can_claim=%r countdown=%s last5=%s" %
        (info["can_claim"], info["countdown"], info["last5"][:200]))
    ok, body, _dry = claim_once(coin_id, html)
    st, html2 = req("GET", "/faucet/")
    info2 = parse_faucet(html2)
    log("sesudah: can_claim=%r countdown=%s last5=%s" %
        (info2["can_claim"], info2["countdown"], info2["last5"][:200]))
    log("once selesai ok=%s" % ok)
    return 0


def main_loop():
    state = load_state()
    # timer GLOBAL: 1 klaim sukses mengunci semua koin selama claim_minutes
    # (terverifikasi: klaim BTC segera setelah DOGE ditolak server)
    last_ok = float(state.get("last_success_ts", 0) or 0)
    coins = [c for c, _ in COINS]
    idx = int(state.get("next_coin_idx", 0)) % len(coins)
    dry_streak = 0
    while True:
        try:
            now = time.time()
            ready_at = last_ok + CLAIM_MIN * 60 + 15
            if last_ok and now < ready_at:
                time.sleep(max(10, min(ready_at - now, 300)))
                continue
            html = ensure_login()
            if not html:
                log("sesi mati, retry 60s")
                time.sleep(60)
                continue
            # Pola Greasyfork: hormati countdown server dulu (tanpa captcha)
            info = parse_faucet(html)
            cd = countdown_secs(info.get("countdown", ""))
            if cd > 0:
                wait = cd + random.randint(5, 15)
                log("server timer %s -> tunggu %ds (tanpa captcha)" %
                    (info.get("countdown"), wait))
                time.sleep(min(wait, 600))
                continue
            # KUNCI LIMIT (di-set saat POST menolak "daily claim limit")
            lim = float(state.get("limit_until", 0) or 0)
            if now < lim:
                wd_check()   # WD jalan walau klaim dibatasi
                wait = int(lim - now) + 10
                log("limit harian aktif -> tunggu %ds (tanpa captcha)" % wait)
                time.sleep(min(wait, 600))
                continue
            # Flash limit masih nempel di halaman GET? -> hindari solve percuma,
            # tapi maks 3 kali berturut lalu paksa POST verifikasi (flash bisa
            # saja sisa lama sedang server sudah buka lagi).
            if re.search(r"daily claim limit|come back tomorrow", html, re.I):
                probes = int(state.get("limit_probes", 0) or 0)
                if probes < 3:
                    state["limit_probes"] = probes + 1
                    save_state(state)
                    log("limit terlihat di halaman (probe %d/3) -> jeda 1800s"
                        % (probes + 1))
                    time.sleep(1800)
                    continue
                log("limit terlihat 3x -> paksa verifikasi via POST")
                state["limit_probes"] = 0
                save_state(state)
            cid = coins[idx]
            sym = dict(COINS)[cid]
            ok, _, dry = claim_once(cid, html)
            if ok:
                last_ok = time.time()
                dry_streak = 0
                state["paid"] = state.get("paid", 0) + 1
                state["limit_until"] = 0
                state["limit_probes"] = 0
                state["last"] = "%s %s OK" % (time.strftime("%H:%M:%S"), sym)
                idx = (idx + 1) % len(coins)
                state["next_coin_idx"] = idx
                save_state(state)
                wd_check()
            else:
                state["errors"] = state.get("errors", 0) + 1
                state["last"] = "%s %s ERR" % (time.strftime("%H:%M:%S"), sym)
                save_state(state)
                if dry == "limit":
                    # server menolak: limit harian -> kunci 3 jam penuh
                    state["limit_until"] = time.time() + 10800
                    state["limit_probes"] = 0
                    save_state(state)
                    log("kunci limit 10800s (3 jam) -> cek lagi setelahnya")
                    time.sleep(30)
                    continue
                if dry:
                    # pool kering -> rotasi koin berikutnya, tapi JANGAN
                    # membakar captcha: maks 3 koin kering lalu tunggu penuh
                    idx = (idx + 1) % len(coins)
                    state["next_coin_idx"] = idx
                    save_state(state)
                    dry_streak += 1
                    log("pool %s KOSONG -> rotasi ke %s (streak %d)" %
                        (sym, dict(COINS)[coins[idx]], dry_streak))
                    if dry_streak >= 3:
                        log("3x pool kering berturut -> tunggu cooldown penuh")
                        dry_streak = 0
                        time.sleep(CLAIM_MIN * 60)
                    else:
                        time.sleep(30)
                    continue
                dry_streak = 0
                time.sleep(60)
                continue
            state["last_success_ts"] = last_ok
            save_state(state)
            log("status: paid=%d errors=%d last=%s" %
                (state.get("paid", 0), state.get("errors", 0), state["last"]))
        except Exception as e:
            import traceback
            traceback.print_exc()
            log("EXCEPTION loop: %s (retry 60s)" % e)
            try:
                state["last_success_ts"] = last_ok
                save_state(state)
            except Exception:
                pass
            time.sleep(60)


if __name__ == "__main__":
    args = sys.argv[1:]
    try:
        if "--status" in args:
            sys.exit(status())
        elif "--once" in args:
            sys.exit(once(int(args[args.index("--once") + 1])))
        else:
            main_loop()
    except Exception as e:
        import traceback
        traceback.print_exc()
        log("EXCEPTION fatal: %s" % e)
        sys.exit(99)
