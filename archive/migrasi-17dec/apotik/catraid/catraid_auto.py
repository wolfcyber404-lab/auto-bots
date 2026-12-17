#!/usr/bin/env python3
"""CatRaid — auto all (catraid.com)

Otomatisasi penuh AFK battle, tanpa CLI — semua konfigurasi di bawah:
  1. collect   — kumpulkan Peti Perang saat stored >= COLLECT_MIN (+XP 25%)
  2. recruit   — 50% CAT baru -> rekrut hero tier tertinggi yang terjangkau,
                 50% sisanya ditabung menuju minimum WD 100 000 CAT
  3. quests    — klaim quest yang sudah siap (tombol Terima / name=gq)
  4. booster   — aktifkan elixir boost saat boost habis (boost_left == 0)
  5. bonus     — bonus iklan berjenjang: klik tiap langkah -> tunggu -> klaim
  6. auto-WD   — saat saldo >= WD_MIN, tarik ke FaucetPay BEP20 yang sudah
                 tersimpan di akun (alamat hanya bisa diganti sekali)

Token selalu diambil dari halaman segar tiap ronde (key 32hex / @secury 64hex
/ key booster 24hex) — token lama ditolak server.

Jalankan: python3 catraid_auto.py   (restart terus oleh run-forever.sh)
"""

import json
import math
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# ------------------------------------------------------------- config ------
# Cookie sesi dari Secret CATRAID_COOKIE (repo public — tidak boleh di kode);
# di mesin lokal: env kosong -> dibaca dari cookie.txt di samping file ini.
COOKIE = os.environ.get("CATRAID_COOKIE", "").strip()
COOKIE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cookie.txt")

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

BASE = "https://catraid.com"
POLL_SEC = 60            # jeda antar ronde cek state
COLLECT_MIN = 25         # kumpulkan Peti Perang kalau stored >= ini (CAT)
RECRUIT_RATIO = 0.50     # 50% CAT baru -> rekrut hero, 50% -> tabung
QUEST_EVERY = 1          # cek halaman quest tiap N ronde
REQ_PAUSE = 1.0          # jeda antar POST aksi (detik)
AD_STEP_WAIT = 4.0       # server hitung 3 dtk per langkah iklan -> tunggu 4 dtk
RATE_BACKOFF = 30        # tidur saat kena error jaringan/rate
AUTH_COOLDOWN = 300      # tidur saat sesi mati sebelum coba lagi (detik)

# Harga hero per tier (fallback kalau parsing data-cost dari halaman gagal)
PRICES = {1: 1, 2: 25, 3: 750, 4: 15000, 5: 250000, 6: 1000000,
          7: 7500000, 8: 50000000, 9: 100000000, 10: 250000000,
          11: 500000000, 12: 1000000000}

# Auto-withdraw: saldo >= WD_MIN CAT -> kirim ke alamat FaucetPay BEP20 di
# bawah. Alamat sudah tersimpan di akun (data-payout-wallet-label); server
# hanya mengizinkan ganti alamat sekali dan butuh wallet_password.
AUTO_WD = True
WD_MIN = 100000          # minimum penarikan (CAT) — sama dengan min di form
WD_ADDRESS = "0xA565Ec5876EcA2CE4aFFD6206eEEcE6102cdaCE3"
WD_COOLDOWN = 600        # jeda minimal antar percobaan WD (detik)

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(HERE, "auto.log")

COOKIE_VAL = ""


# --------------------------------------------------------------- util ------
def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass


class AuthLost(Exception):
    pass


def load_cookie():
    if COOKIE:
        return COOKIE
    try:
        with open(COOKIE_FILE) as f:
            c = f.read().strip()
        if c.lower().startswith("cookie:"):
            c = c.split(":", 1)[1].strip()
        return c
    except OSError:
        return ""


def attrs(tag):
    """Parse atribut HTML (double/single quote) -> dict."""
    out = {}
    for k, v in re.findall(r'([:@\w-]+)\s*=\s*"([^"]*)"', tag):
        out[k] = v
    for k, v in re.findall(r"([:@\w-]+)\s*=\s*'([^']*)'", tag):
        out.setdefault(k, v)
    return out


# ------------------------------------------- transport TRAWL (13/12/2026) --
# curl_cffi (semua fingerprint) ditolak Cloudflare catraid.com -> 403
# "Just a moment". Browser TRAWL (engine wafmeow) lolos 200, jadi semua
# request dipompa lewat sync XHR di dalam sesi browser TRAWL.
_TR = {"sid": None, "tc": None, "fail": 0}


def _trawl_ready():
    if _TR["fail"] >= 3:
        return False
    if _TR["sid"]:
        return True
    try:
        if r"C:\Users\sshuser" not in sys.path:
            sys.path.insert(0, r"C:\Users\sshuser")
        import trawl_captcha as tc
    except Exception as e:
        log(f"[TRAWL] modul tak ada: {str(e)[:120]}")
        _TR["fail"] = 3
        return False
    sid = "catraid-%d" % os.getpid()
    if not tc._new_session(sid):
        log("[TRAWL] session gagal dibuat")
        _TR["fail"] += 1
        return False
    # set cookie sesi bot dulu supaya halaman tampil login (bukan form login)
    cks = []
    for kv in load_cookie().split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            cks.append({"name": k.strip(), "value": v.strip(),
                        "domain": "catraid.com", "path": "/"})
    c, _r = tc._scrape(sid, BASE + "/user/battle", solve=False,
                       cookies=cks, max_timeout_ms=60000)
    if c != 200:
        tc._drop(sid)
        log(f"[TRAWL] buka halaman gagal (http {c})")
        _TR["fail"] += 1
        return False
    _TR["sid"], _TR["tc"] = sid, tc
    log("[TRAWL] transport aktif (browser lolos Cloudflare)")
    return True


def _trawl_reset():
    sid, tc = _TR.get("sid"), _TR.get("tc")
    _TR["sid"] = _TR["tc"] = None
    if sid and tc:
        try:
            tc._drop(sid)
        except Exception:
            pass


def trawl_http(path, data=None, ajax=False, timeout=30):
    """GET/POST via sync XHR di browser TRAWL -> (teks, url) atau None."""
    for _attempt in (1, 2):          # sesi kedaluwarsa -> bikin baru, ulangi
        if not _trawl_ready():
            return None
        tc, sid = _TR["tc"], _TR["sid"]
        url = BASE + path
        method = "POST" if data is not None else "GET"
        hdrs = {"Accept": "*/*"}
        if ajax:
            hdrs["X-Requested-With"] = "XMLHttpRequest"
        body_js = "null"
        if data is not None:
            hdrs["Content-Type"] = \
                "application/x-www-form-urlencoded; charset=UTF-8"
            body_js = json.dumps(urllib.parse.urlencode(data))
        hdr_js = "".join("x.setRequestHeader(%s,%s);" % (json.dumps(k),
                                                         json.dumps(v))
                         for k, v in hdrs.items())
        js = ("(()=>{try{const x=new XMLHttpRequest();x.open(%s,%s,false);"
              "%sx.send(%s);"
              "return x.status+'\\n'+(x.responseURL||'')+'\\n'+x.responseText;"
              "}catch(e){return 'ERR:'+e;}})()"
              % (json.dumps(method), json.dumps(url), hdr_js, body_js))
        try:
            v = tc._ev(sid, js, timeout=max(25, int(timeout) + 15))
        except Exception as e:
            log(f"[TRAWL] eval error: {str(e)[:120]}")
            _trawl_reset()
            continue
        dead = (not isinstance(v, str) or v.startswith("ERR:")
                or "Session not found" in v)
        if dead:
            log(f"[TRAWL] sesi mati/kendala: {str(v)[:120]}")
            _trawl_reset()
            continue
        parts = v.split("\n", 2)
        if len(parts) != 3:
            log(f"[TRAWL] respons tak terbaca: {v[:120]!r}")
            return None
        try:
            code = int(parts[0])
        except ValueError:
            return None
        txt = parts[2]
        final = parts[1] or url
        if code in (401, 403) or code >= 500:
            log(f"[TRAWL] {method} {path} -> HTTP {code}")
            return None
        return txt, final
    return None


def http(path, data=None, ajax=False, timeout=30):
    """GET/POST <BASE><path>. data=None -> GET. Return (teks, url_akhir)."""
    headers = {"User-Agent": UA, "Cookie": COOKIE_VAL, "Accept": "*/*"}
    if ajax:
        headers["X-Requested-With"] = "XMLHttpRequest"
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    method = "POST" if data is not None else "GET"
    # --- jalur utama: curl_cffi (TLS impersonasi Firefox) — lolos
    # Cloudflare "Just a moment" yang memblokir urllib biasa (13/12/2026)
    try:
        from curl_cffi import requests as cfreq
    except ImportError:
        cfreq = None
    if cfreq is not None:
        r = cfreq.request(method, BASE + path, data=body, headers=headers,
                          timeout=timeout, impersonate="firefox133",
                          allow_redirects=True)
        if r.status_code in (401, 403):
            alt = trawl_http(path, data, ajax, timeout)   # lolos Cloudflare
            if alt:
                return alt
            raise AuthLost(f"HTTP {r.status_code}")
        if 300 <= r.status_code < 400:
            return r.text, r.url
        if r.status_code >= 400:
            raise RuntimeError(
                f"{path}: HTTP {r.status_code} — {r.text[:160]!r}")
        return r.text, r.url
    req = urllib.request.Request(BASE + path, data=body, headers=headers,
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace"), r.geturl()
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        # 303 tanpa Location (atau redirect tak diikuti) -> anggap hasil POST
        if e.code in (301, 302, 303, 307, 308):
            return raw, ""
        if e.code in (401, 403):
            alt = trawl_http(path, data, ajax, timeout)   # lolos Cloudflare
            if alt:
                return alt
            raise AuthLost(f"HTTP {e.code}")
        raise RuntimeError(f"{path}: HTTP {e.code} — {raw[:160]!r}")


def check_auth(txt, url):
    if url and "/login" in url:
        raise AuthLost("dialihkan ke login — cookie mati")
    if 'type="password"' in txt and "data-gx-live" not in txt:
        raise AuthLost("halaman login ter-render — cookie mati")


def get_state():
    txt, url = http("/user/battle?state=1")
    if not txt.lstrip().startswith("{"):
        raise AuthLost("state bukan JSON — sesi habis")
    d = json.loads(txt)
    if not isinstance(d, dict):
        raise AuthLost("state tidak dikenal")
    return d


def money_of(st):
    m = st.get("money")
    if isinstance(m, (int, float)):
        return float(m)
    b = str(st.get("balance") or "0").replace(" ", "").replace("\xa0", "")
    try:
        return float(b)
    except ValueError:
        return 0.0


def page_key(html):
    """Key 32hex yang dipakai form collect & rekrut (satu per muatan halaman)."""
    m = re.search(r'name="key"\s+value="([0-9a-f]{32})"', html)
    return m.group(1) if m else None


# ----------------------------------------------------------- aksi-aksi -----
def do_collect(html, key, noted):
    if not key:
        return
    try:
        txt, _ = http("/user/battle",
                      data={"key": key, "sub_collect": "1", "ajax": "1"},
                      ajax=True)
        r = json.loads(txt)
    except Exception as e:
        log(f"[kumpul] gagal: {e}")
        return
    if r.get("ok"):
        log(f"[kumpul] {r.get('message')}")
    elif noted.get("collect:err") != str(r.get("message")):
        noted["collect:err"] = str(r.get("message"))
        log(f"[kumpul] server menolak: {r.get('message')}")


def hero_prices(html):
    """{tier: harga} dari data-cr-buy/data-cost di halaman battle."""
    prices = {}
    for m in re.finditer(r'data-cr-buy="(\d+)"[\s\S]{0,600}?data-cost="(\d+)"',
                         html):
        prices[int(m.group(1))] = int(m.group(2))
    return prices or dict(PRICES)


def do_recruit(html, key, pool_amt, money, noted):
    """Beli hero tier tertinggi yang terjangkau dari `pool_amt` (belanja pool).

    Return biaya yang keluar (0 kalau tidak beli)."""
    if not key or pool_amt < 1:
        return 0.0
    prices = hero_prices(html)
    budget = min(pool_amt, money)
    tier = price = None
    for t in sorted(prices, reverse=True):
        if prices[t] <= budget:
            tier, price = t, prices[t]
            break
    if tier is None:
        return 0.0
    qty = int(budget // price)
    if qty < 1:
        return 0.0
    cost = qty * price
    try:
        txt, _ = http("/user/battle",
                      data={"key": key, "type": str(tier), "qty": str(qty),
                            "sub_person": "1", "ajax": "1"},
                      ajax=True)
        r = json.loads(txt)
    except Exception as e:
        log(f"[rekrut] gagal: {e}")
        return 0.0
    if r.get("ok"):
        log(f"[rekrut] {r.get('message')} (-{cost} CAT)")
        return float(cost)
    if noted.get("recruit:err") != str(r.get("message")):
        noted["recruit:err"] = str(r.get("message"))
        log(f"[rekrut] server menolak: {r.get('message')}")
    return 0.0


def do_quests(noted):
    try:
        txt, url = http("/user/tasks")
    except Exception as e:
        log(f"[quest] gagal: {e}")
        return
    check_auth(txt, url)
    found = 0
    for m in re.finditer(r'<form[^>]*>([\s\S]*?)</form>', txt):
        body = m.group(1)
        if 'name="gq"' not in body:
            continue
        gq = re.search(r'name="gq"\s+value="([^"]+)"', body)
        sec = re.search(r'name="@secury"\s+value="([0-9a-f]{64})"', body)
        if not (gq and sec):
            continue
        found += 1
        try:
            http("/user/tasks", data={"@secury": sec.group(1),
                                      "gq": gq.group(1)})
            log(f"[quest] klaim '{gq.group(1)}' dikirim")
        except Exception as e:
            log(f"[quest] '{gq.group(1)}' gagal: {e}")
        time.sleep(REQ_PAUSE)
    if not found and noted.get("quests:none") != "1":
        noted["quests:none"] = "1"
        log("[quest] tidak ada quest yang bisa diklaim sekarang")


def do_booster(state, noted):
    if (state.get("boost_left") or 0) > 0:
        return
    try:
        txt, url = http("/user/boosters")
    except Exception as e:
        log(f"[boost] gagal: {e}")
        return
    check_auth(txt, url)
    for m in re.finditer(r'<form([^>]*)>([\s\S]*?)</form>', txt):
        fattrs, body = m.group(1), m.group(2)
        if 'name="drink"' not in body:
            continue
        cls = attrs(fattrs).get("class", "")
        if "lock" in cls.split():
            continue
        btn = re.search(r'<button[^>]*name="drink"\s+value="([^"]+)"[^>]*>',
                        body)
        if not btn or "disabled" in btn.group(0):
            continue
        key = re.search(r'name="key"\s+value="([0-9a-f]{24})"', body)
        if not key:
            continue
        try:
            http("/user/boosters", data={"key": key.group(1),
                                         "drink": btn.group(1)})
            log(f"[boost] elixir {btn.group(1)} diaktifkan (boost habis)")
        except Exception as e:
            log(f"[boost] gagal: {e}")
        return
    if noted.get("boost:none") != "1":
        noted["boost:none"] = "1"
        log("[boost] boost habis tapi tidak ada elixir yang bisa diaktifkan")


def _ad_frame(seg):
    """(ad_size, ad_host) dari iframe langkah iklan pertama di segmen."""
    for im in re.finditer(r"<iframe([^>]*)>", seg):
        a = attrs(im.group(1))
        w, h = a.get("width"), a.get("height")
        src = a.get("src", "")
        if not src and a.get("data-sizes"):
            try:
                sizes = json.loads(a["data-sizes"].replace("&quot;", '"')
                                   .replace("&amp;", "&"))
                prefer = a.get("data-prefer")
                src = sizes.get(prefer) or next(iter(sizes.values()))
            except Exception:
                src = ""
        if not (w and h and src):
            continue
        host = urllib.parse.urlparse(src).netloc
        if host:
            return f"{w}x{h}", host
    return None


def do_bonus(noted):
    # cooldown server disimpan di noted supaya tidak fetch tiap ronde
    ready_at = noted.get("bonus:ready_at", 0)
    if time.time() < ready_at:
        return
    try:
        txt, url = http("/user/bonus")
    except Exception as e:
        log(f"[bonus] gagal: {e}")
        return
    check_auth(txt, url)
    lm = re.search(r'data-bonus-left="(\d+)"', txt)
    left = int(lm.group(1)) if lm else 0
    if left > 0:
        noted["bonus:ready_at"] = time.time() + left
        if noted.get("bonus:cd") != left // 60:
            noted["bonus:cd"] = left // 60
            log(f"[bonus] cooldown {left // 3600}j {(left % 3600) // 60}m — "
                f"klaim berikutnya nanti")
        return
    noted.pop("bonus:cd", None)
    km = re.search(r'data-db-pop[^>]*data-key="([0-9a-f]{24})"', txt)
    if not km:
        if noted.get("bonus:nokey") != "1":
            noted["bonus:nokey"] = "1"
            log("[bonus] popup bonus tidak tersedia sekarang")
        return
    noted.pop("bonus:nokey", None)
    key = km.group(1)

    # langkah iklan: posisi awal tiap [data-gate-ad]
    steps = []
    marks = [m.end() for m in re.finditer(r'data-gate-ad="\d+"', txt)]
    for i, start in enumerate(marks):
        end = marks[i + 1] - 14 if i + 1 < len(marks) else len(txt)
        steps.append(txt[start:end])
    if not steps:
        if noted.get("bonus:nogate") != "1":
            noted["bonus:nogate"] = "1"
            log("[bonus] tidak ada gerbang iklan — coba klaim langsung")
        try:
            r = json.loads(http("/user/bonus", data={"key": key,
                                                     "act": "claim"})[0])
            if r.get("ok"):
                log(f"[bonus] {r.get('message')} +{r.get('coins')} CAT")
                noted["bonus:ready_at"] = time.time() + 9000
        except Exception as e:
            log(f"[bonus] klaim gagal: {e}")
        return
    noted.pop("bonus:nogate", None)

    for i, seg in enumerate(steps, 1):
        ad = _ad_frame(seg)
        if not ad:
            log(f"[bonus] langkah {i}/{len(steps)} tanpa iframe iklan — batal")
            return
        ad_size, ad_host = ad
        try:
            txt2, _ = http("/user/bonus",
                           data={"key": key, "act": "click",
                                 "ad_size": ad_size, "ad_host": ad_host})
            r = json.loads(txt2)
        except Exception as e:
            log(f"[bonus] klik langkah {i} gagal: {e}")
            return
        if not r.get("ok"):
            log(f"[bonus] klik langkah {i} ditolak: "
                f"{r.get('message') or r}")
            return
        wait = max(AD_STEP_WAIT, float(r.get("left") or 0) + 1)
        log(f"[bonus] iklan {i}/{len(steps)} ({ad_size} @{ad_host}) — "
            f"tunggu {wait:.0f}s")
        time.sleep(wait)

    try:
        txt2, _ = http("/user/bonus", data={"key": key, "act": "claim"})
        r = json.loads(txt2)
    except Exception as e:
        log(f"[bonus] klaim gagal: {e}")
        return
    if r.get("ok"):
        log(f"[bonus] {r.get('message')} +{r.get('coins')} CAT")
        noted["bonus:ready_at"] = time.time() + 9000  # ~2.5j, JS reload nol
    else:
        log(f"[bonus] klaim ditolak: {r.get('message') or r}")


def do_wd(state, noted):
    if not AUTO_WD or not WD_ADDRESS:
        return
    money = money_of(state)
    if money < WD_MIN:
        return
    last = noted.get("wd:at", 0)
    if time.time() - last < WD_COOLDOWN:
        return
    noted["wd:at"] = time.time()
    try:
        txt, url = http("/user/payout/faucetpay")
    except Exception as e:
        log(f"[WD] gagal ambil halaman: {e}")
        return
    check_auth(txt, url)

    form = None
    for m in re.finditer(r"<form[^>]*>([\s\S]*?)</form>", txt):
        if 'name="sum"' in m.group(1) and "@secury" in m.group(1):
            form = m.group(1)
            break
    if not form:
        log("[WD] form penarikan tidak ditemukan")
        return

    # input jumlah (value/min/max) + data-rate
    box = re.search(r"<div[^>]*data-wd-amt-box[^>]*>", txt)
    ba = attrs(box.group(0)) if box else {}
    inp = re.search(r"<input[^>]*data-wd-amt[^>]*>", txt)
    ia = attrs(inp.group(0)) if inp else {}
    rate = int(ba.get("data-rate") or 1000000)
    mn = int(float(ia.get("min") or WD_MIN))
    mx = int(float(ia.get("max") or 0)) or None

    # tombol request hanya dirender server saat saldo >= min
    go = re.search(r"<(?:button|input)([^>]*data-payout-request[^>]*)>", txt)
    if not go:
        if noted.get("wd:nobtn") != "1":
            noted["wd:nobtn"] = "1"
            log(f"[WD] saldo {money:.0f} >= {WD_MIN} tapi tombol tarik "
                f"belum dirender server — coba lagi nanti")
        return
    noted.pop("wd:nobtn", None)
    ga = attrs(go.group(1))

    coins = int(math.floor(money))
    if mx:
        coins = min(coins, mx)
    if coins < mn:
        return

    # hidden inputs dalam form -> ikut dikirim browser
    data = {}
    for im in re.finditer(r"<input[^>]*>", form):
        a = attrs(im.group(0))
        if a.get("type") == "hidden" and a.get("name"):
            data[a["name"]] = a.get("value", "")
    data["sum"] = f"{math.floor(min(coins, mx or coins) / rate * 10000) / 10000:.4f}"
    purse = data.get("purse") or WD_ADDRESS
    if purse != WD_ADDRESS:
        log(f"[WD] catatan: purse form {purse} != config {WD_ADDRESS} — "
            f"pakai alamat form (yang tersimpan di akun)")
    data["purse"] = purse
    if ga.get("name"):
        data[ga["name"]] = ga.get("value", "1")

    try:
        txt2, url2 = http("/user/payout/faucetpay", data=data)
    except Exception as e:
        log(f"[WD] kirim gagal: {e}")
        return
    # sukses: redirect + saldo turun di halaman hasil
    bm = re.search(r'data-gx-live="balance">([\d ]+)<', txt2)
    after = None
    if bm:
        try:
            after = float(bm.group(1).replace(" ", "").replace("\xa0", ""))
        except ValueError:
            pass
    if after is not None and after < money - 0.5:
        # format "CAT <jumlah> ->" supaya notify.py merangkumnya ke Telegram
        log(f"[WD] 💸 CAT {coins} -> FaucetPay (saldo {money:.0f} -> "
            f"{after:.0f} CAT, ~${data['sum']}) -> {purse}")
    elif after is None:
        log(f"[WD] terkirim {coins} CAT (=${data['sum']}) -> {purse} — "
            f"hasil tak terbaca, cek saldo ronde berikutnya")
    else:
        log(f"[WD] tampaknya gagal (saldo tetap {after:.0f}) — "
            f"server: {re.sub(r'<[^>]+>', ' ', txt2)[:160]!r}")


# --------------------------------------------------------------- main ------
# ── PARALEL PER TUGAS (13/12/2026) ─────────────────────────────────────
def side_loop(noted):
    """Quest + booster + bonus di thread sendiri.

    Klaim/kumpulkan/rekrut + auto-WD tetap di thread utama (urutan wajib:
    klaim dulu, WD terakhir) — misi berat (nunggu iklan) tak menahan
    klaim.
    """
    log("[thread] side mulai (quest/booster/bonus, thread sendiri)")
    round_no = 0
    while True:
        round_no += 1
        try:
            st = get_state()
            if round_no % QUEST_EVERY == 0:
                do_quests(noted)
            do_booster(st, noted)
            do_bonus(noted)
        except AuthLost as e:
            log(f"[AUTH side] {e} — jeda {AUTH_COOLDOWN}s")
            time.sleep(AUTH_COOLDOWN)
            continue
        except Exception as e:
            log(f"[ERROR side] {e}")
            time.sleep(RATE_BACKOFF)
            continue
        time.sleep(POLL_SEC)


def main():
    global COOKIE_VAL
    COOKIE_VAL = load_cookie()
    if not COOKIE_VAL:
        log("cookie kosong — isi cookie.txt atau COOKIE di config!")
        sys.exit(1)
    log("=" * 60)
    log("catraid_auto dimulai | akun catraid.com | auto-WD: %s (min %d CAT) | "
        "split %d%% rekrut / %d%% tabung"
        % ("ON" if AUTO_WD else "OFF", WD_MIN,
           int(RECRUIT_RATIO * 100), int((1 - RECRUIT_RATIO) * 100)))
    noted = {}
    pool = {"prev": None, "invest": 0.0, "spent": 0.0}
    saldo_logged = None
    round_no = 0
    # PARALEL (13/12/2026): quest/booster/bonus jalan paralel dgn klaim
    threading.Thread(target=side_loop, args=(noted,),
                     name="cat-side", daemon=True).start()

    while True:
        round_no += 1
        try:
            st = get_state()
            money = money_of(st)

            if saldo_logged is None:
                saldo_logged = money
                log(f"saldo awal: {money:.2f} CAT | dps {st.get('dps')} | "
                    f"harian ~{st.get('daily')} CAT | stored "
                    f"{float(st.get('stored') or 0):.2f} | boost sisa "
                    f"{st.get('boost_left')}s")
            elif abs(money - saldo_logged) >= 0.01:
                log(f"saldo: {saldo_logged:.2f} -> {money:.2f} CAT")
                saldo_logged = money

            # --- pool 50/50: setengah dari CAT BARU masuk pool rekrut ----
            if pool["prev"] is None:
                pool["prev"] = money
            else:
                delta = money - pool["prev"] + pool["spent"]
                if delta > 0:
                    pool["invest"] += delta * RECRUIT_RATIO
                pool["prev"] = money
                pool["spent"] = 0.0

            # --- kumpulkan + rekrut (butuh halaman battle segar) --------
            need_collect = float(st.get("stored") or 0) >= COLLECT_MIN
            need_recruit = pool["invest"] >= 1
            if need_collect or need_recruit:
                txt, url = http("/user/battle")
                check_auth(txt, url)
                key = page_key(txt)
                if not key:
                    raise AuthLost("key 32hex tidak ada di halaman battle")
                if need_collect:
                    do_collect(txt, key, noted)
                if need_recruit:
                    cost = do_recruit(txt, key, pool["invest"], money, noted)
                    if cost:
                        pool["invest"] -= cost
                        pool["spent"] += cost

            # --- quest / booster / bonus / WD --------------------------
            # PARALEL (13/12/2026): quest/booster/bonus di side_loop
            # (thread sendiri); utama fokus klaim + WD terakhir.
            do_wd(st, noted)

        except AuthLost as e:
            log(f"[AUTH] {e} — refresh cookie.txt lalu restart! "
                f"coba lagi dalam {AUTH_COOLDOWN}s")
            time.sleep(AUTH_COOLDOWN)
            continue
        except Exception as e:
            log(f"[ERROR] {e}")
            time.sleep(RATE_BACKOFF)
            continue

        time.sleep(POLL_SEC)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("dihentikan manual")
        sys.exit(0)
