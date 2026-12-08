#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
takeucoin_auto.py — auto-all https://takeucoin.com/ (profit maksimal -> auto WD)
================================================================================
Config-only (tanpa CLI flags). Semua setting di config.json.

Alur per siklus (urutan disusun agar progres misi ikut terbuka):
  1. login / refresh sesi (emtoken bersifat session-scoped)
  2. klaim energy mission yang sudah "Ready"  (ge_code, contoh: check_in)
  3. faucet  (cooldown 60 mnt)               -> faucet balance
  4. surfing (kalau ada iklan)                -> surfing balance
  5. mining battery on / beli miner termurah  -> block rewards
  6. mainin game selama energy > 0            -> fragments (+2/menang)
  7. redeem: fragments -> keys -> lootbox     -> main/spend coins
  8. tasks (X / Instagram, sekali jalan)      -> spend coins + power bonus
  9. konsolidasi balance:
        faucet   >= 10  -> main
        surfing  >= 10  -> main
        offers   >= 50  -> spend
 10. withdraw main -> FaucetPay (>= 500 coins, gratis)
 11. roulette pakai ticket (kalau ada)

Fakta situs (Des 2026):
  - 1 coin = $0.001 ; 500 coins = 0.00001042 BTC (scc-trg 48010.25)
  - Faucet: 0.54/1.38/3.47/6.94/13.88/34.72 coins, cooldown 60 mnt
  - Vercode bypass: GET /call/api/faucet-vercode/?act=create lalu
    ?act=get&fid=... dengan header Origin: https://jelajahcoin.com
    (tanpa Origin -> 403; akses-allow-origin situs memang jelajahcoin)
  - Game cheat: POST __apps/ug-P1yV4l {game} -> eg_code
                POST __apps/ug-pLy3nD {eg_code, eg_result=target}
                target = GET call/games/data_play/?game=.. -> datas.target.score
                menang tanpa main, +2 fragments, -1 energy
  - Energy TIDAK regen; sumbernya misi harian (check_in +5, dst)
  - 20 fragments = 1 key ; 2 keys = Small Lootbox (pool 25/10/5/2.5/1 coins
    main+spend, mining power, paid battery)
  - Mining: free module + free battery 12 jam ; miner bayar pakai SPEND coins
    (Zel 125 = 350). Block rewards otomatis masuk.
  - emtoken session-scoped: wajib diambil dari halaman dengan cookie jar yang
    sama, kalau tidak -> ["Error: Unique Token"]

Jalankan:  ./run.sh          (atau python takeucoin_auto.py)
"""
import json
import os
import re
import random
import sys
import time

import requests

try:
    import notify
except Exception:          # notify.py opsional
    notify = None

# ---------------------------------------------------------------- konstanta
BASE = "https://takeucoin.com"
HERE = os.path.dirname(os.path.abspath(__file__))
CFG_FILE = os.path.join(HERE, "config.json")
STATE_FILE = os.path.join(HERE, "bot_state.json")
LOG_FILE = os.path.join(HERE, "bot.log")

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36")

# header yang bikin endpoint vercode faucet mau jawab
ORIGIN_JELAJAH = "https://jelajahcoin.com"

GAMES = ["space-shooter", "planet-match"]

# lid lootbox (dari halaman Redeems) + berapa key yang dibutuhkan
LOOTBOX = {"1515": 2, "1516": 5, "1517": 10, "1518": 15, "1519": 20}

# miner termurah -> mahal (spend coins), dipakai kalau buy_miner=true
MINERS = [
    ("zel-125", 350),
    ("zel-375", 1050),
    ("zel-750", 2100),
    ("asteroid-driller", 3500),
    ("cryo-core", 7000),
]

XHR = {"X-Requested-With": "XMLHttpRequest"}

CFG = None            # diisi di main(); dipakai notify_tg


# ---------------------------------------------------------------- utilitas
def log(msg):
    # penjaga re-entrancy: handler sinyal bisa memanggil log() di tengah
    # print() -> RuntimeError "reentrant call". Lewati saja kalau sedang dalam.
    if getattr(log, "_busy", False):
        return
    log._busy = True
    try:
        line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
        print(line, flush=True)
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
    finally:
        log._busy = False


def notify_tg(text, force=False, cfg=None):
    if notify is None:
        return False
    c = cfg if cfg is not None else CFG
    if c is not None and c.get("telegram_enabled") is False:
        return False
    try:
        return notify.send(text, force=force)
    except Exception as e:
        log("notify gagal: %s" % e)
        return False


def load_cfg():
    with open(CFG_FILE, encoding="utf-8") as f:
        return json.load(f)


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(st):
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(st, f, indent=2, ensure_ascii=False)
    except Exception as e:
        log("save_state gagal: %s" % e)


def jdump(obj, n=220):
    try:
        return json.dumps(obj, ensure_ascii=False)[:n]
    except Exception:
        return str(obj)[:n]


def ok_resp(j):
    """Cek sukses respons __apps dengan format apa pun yang dipakai situs ini.

    Situs memakai dua bentuk:
      {"success": true}                              (login, task, misi)
      {"messages": {"resp": "success~9~true", ...}}   (faucet, game, WD, dll)
    Pengecekan lama memakai '"success" in json.dumps(...)' — kebetulan benar
    tapi bisa salah positif kalau pesan error memuat kata 'success'.
    """
    if not j or not isinstance(j, dict):
        return False
    if j.get("success") is True:
        return True
    resp = (j.get("messages") or {}).get("resp")
    if isinstance(resp, str):
        return resp.startswith("success")
    return False


# ---------------------------------------------------------------- bot
class TakeucoinBot(object):
    def __init__(self, cfg):
        self.cfg = cfg
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": UA,
            "Accept-Language": "en-US,en;q=0.9",
            "Accept": "application/json, text/plain, */*",
        })
        self.emtoken = None
        self.state = load_state()
        self.state.setdefault("totals", {
            "faucet_claims": 0, "faucet_coins": 0.0,
            "games_won": 0, "fragments": 0,
            "loot_opened": 0, "withdrawals": 0,
            "wd_total_usd": 0.0, "miners_bought": 0,
        })
        self.tot = self.state["totals"]
        self.game_idx = 0
        self.stop = False
        self.last_status = ""
        # detik menuju klaim faucet berikutnya (dipakai untuk tidur adaptif)
        self.faucet_in = None

    # ------------------------------------------------------- http dasar
    def _url(self, path):
        return path if path.startswith("http") else BASE + path

    def _req(self, fn, what, tries=None):
        """Jalankan request dengan retry + backoff.

        Situs ini sering memutus koneksi di tengah (SSLError UNEXPECTED_EOF /
        RemoteDisconnected), dan kalau itu kena di GET /sign-in/ atau POST
        login, sesi langsung hilang. Retry 3x menutup hampir semua kasus.
        """
        n = tries or int(self.cfg.get("http_retries", 3))
        last = None
        for i in range(n):
            try:
                return fn()
            except Exception as e:
                last = e
                log("%s gagal (try %d/%d): %s" % (what, i + 1, n, e))
                if i < n - 1:
                    time.sleep(2.0 * (i + 1))
        raise last

    def get(self, path, params=None, headers=None, timeout=40):
        h = {"Referer": BASE + "/dashboard/"}
        if headers:
            h.update(headers)
        url = self._url(path)
        return self._req(
            lambda: self.s.get(url, params=params, headers=h,
                               timeout=timeout),
            "GET %s" % path)

    def post(self, path, data=None, headers=None, timeout=40):
        h = {"Referer": BASE + "/dashboard/"}
        if headers:
            h.update(headers)
        url = self._url(path)
        return self._req(
            lambda: self.s.post(url, data=data, headers=h, timeout=timeout),
            "POST %s" % path)

    # ------------------------------------------------------- auth / emtoken
    @staticmethod
    def _token(html):
        m = re.search(r'pid="[^"]*/([0-9a-f]{64})"', html or "")
        return m.group(1) if m else None

    @staticmethod
    def _is_auth(html):
        return bool(html) and ("hd_balances" in html or "sign-out" in html)

    def fetch_emtoken(self, page="/dashboard/"):
        """Ambil emtoken segar dari halaman (session-scoped!)."""
        try:
            r = self.get(page)
        except Exception as e:
            log("GET %s gagal: %s" % (page, e))
            return None
        tok = self._token(r.text)
        if tok:
            self.emtoken = tok
            return tok
        if self._is_auth(r.text):
            # halaman tanpa form pid -> cari di halaman lain
            for alt in ("/dashboard/earns/faucet/", "/dashboard/games/play/",
                        "/dashboard/user/settings/"):
                try:
                    tok = self._token(self.get(alt).text)
                except Exception:
                    tok = None
                if tok:
                    self.emtoken = tok
                    return tok
        return None

    def login(self):
        # 2 percobaan: POST login pernah gagal karena koneksi terputus
        # di tengah (bukan karena password salah) -> langsung retry
        for i in range(2):
            if self._login_once():
                return True
            if i == 0:
                time.sleep(3)
        return False

    def _login_once(self):
        email = self.cfg.get("email", "")
        log("login %s ..." % email)
        try:
            r = self.get("/sign-in/")
        except Exception as e:
            log("GET /sign-in/ gagal: %s" % e)
            return False
        tok = self._token(r.text)
        if not tok:
            if self._is_auth(r.text):
                log("sudah login (sesi masih hidup)")
                return True
            log("emtoken tidak ditemukan di /sign-in/")
            return False
        try:
            j = self.post(
                "/__apps/ua-2IgN1N",
                data={"emtoken": tok,
                      "usr_email": email,
                      "usr_pass": self.cfg.get("password", "")},
                headers=dict(XHR, **{"Referer": BASE + "/sign-in/"}),
            ).json()
        except Exception as e:
            log("POST login gagal: %s" % e)
            return False
        log("login resp: %s" % jdump(j))
        ok = bool(j.get("success")) or "dashboard" in json.dumps(j)
        if ok:
            self.emtoken = None      # token lama tidak berlaku setelah login
        return ok

    def ensure_login(self):
        if self.emtoken:
            return True
        try:
            r = self.get("/dashboard/")
            if self._is_auth(r.text):
                tok = self._token(r.text)
                if tok:
                    self.emtoken = tok
                    return True
        except Exception as e:
            log("GET /dashboard/ gagal: %s" % e)
        return self.login()

    # ------------------------------------------------------- generic form
    def api(self, app, page="/dashboard/", retry=True, **fields):
        """POST __apps/<app> {emtoken + semua named field} -> dict/None.

        Meniru handler generik apps.min.js. Kalau emtoken kedaluwarsa,
        segarkan sekali lalu ulangi.
        """
        if not self.emtoken:
            if not self.fetch_emtoken(page):
                if not self.ensure_login():
                    return None
        data = {"emtoken": self.emtoken}
        for k, v in fields.items():
            if v is not None:
                data[k] = v
        try:
            r = self.post("/__apps/" + app, data=data,
                          headers=dict(XHR, **{"Referer": BASE + page}))
            txt = r.text
            try:
                j = r.json()
            except Exception:
                log("%s bukan JSON (%d): %s" % (app, r.status_code, txt[:160]))
                return None
        except Exception as e:
            log("%s gagal: %s" % (app, e))
            return None

        blob = txt.lower()
        if ("unique token" in blob or "error: unique" in blob
                or '"redirect":"/sign-in/' in blob):
            log("emtoken kedaluwarsa -> segarkan")
            self.emtoken = None
            if retry and self.ensure_login():
                return self.api(app, page=page, retry=False, **fields)
            return None
        return j

    # ------------------------------------------------------- parsing
    def page(self, path):
        try:
            return self.get(path).text
        except Exception as e:
            log("GET %s gagal: %s" % (path, e))
            return ""

    def balances(self, html):
        """Balance dari header halaman dashboard."""
        raw = {}
        for val, title in re.findall(
                r'<span class="hdbmlia_v1">([^<]*)</span>\s*'
                r'<label class="hdbmlia_title">([^<]*)</label>', html or ""):
            try:
                raw[title.strip()] = float(val.replace(",", ""))
            except Exception:
                pass

        def pick(*needles, exact=False):
            for n in needles:
                if exact and n in raw:
                    return raw[n]
                for k, v in raw.items():
                    if n.lower() in k.lower():
                        return v
            return 0.0

        return {
            "main": pick("Main Balance", exact=True),
            "spend": pick("Spend Balance", exact=True),
            "tickets": pick("Roulette Ticket", exact=True),
            "faucet": pick("Faucet Balance"),
            "surfing": pick("Surfing Balance"),
            "offers": pick("Offers Balance"),
            "mining": pick("Mining Balance"),
            "referral": pick("Referral Balance"),
        }

    @staticmethod
    def games_bal(html):
        out = {}
        for val, key in re.findall(
                r'<div class="etbbba_(?:aval|pend)">\s*(?:<img[^>]*>)?\s*'
                r'<span>(\d+)</span>\s*<label>([^<]+)</label>', html or ""):
            out[key.strip()] = int(val)
        return {"keys": out.get("Keys", 0),
                "fragments": out.get("Fragments", 0),
                "energy": out.get("Energy", 0)}

    # ------------------------------------------------------- energy mission
    def claim_energy_missions(self, html):
        """Klaim misi energy yang berstatus Ready (punya input ge_code)."""
        got = 0
        # dua bentuk atribut yang pernah muncul: name dulu / value dulu
        codes = re.findall(r'name="ge_code"\s+value="([^"]+)"', html or "")
        codes += re.findall(r'value="([^"]+)"\s+name="ge_code"', html or "")
        # jaring pengaman: tag input apa pun yang memuat ge_code
        for tag in re.findall(r"<input[^>]*ge_code[^>]*>", html or ""):
            v = re.search(r'value="([^"]+)"', tag)
            if v:
                codes.append(v.group(1))
        for code in dict.fromkeys(codes):
            j = self.api("ug-Fr3En9", page="/dashboard/games/energy/",
                         ge_code=code)
            log("energy mission %s -> %s" % (code, jdump(j)))
            if ok_resp(j):
                got += 1
        return got

    # ------------------------------------------------------- faucet
    def faucet_claim(self):
        html = self.page("/dashboard/earns/faucet/")
        if not html:
            return 0
        m = re.search(r'fdt="(\d+)"', html)
        fdt = int(m.group(1)) if m else 0
        if fdt > 0:
            self.faucet_in = fdt
            log("faucet cooldown %d dtk" % fdt)
            return fdt
        # siap diklaim -> setelah sukses cooldown 3600 dtk (60 menit)
        self.faucet_in = 3600

        # 1) create -> {status:yes, response:{fid,url}}
        try:
            j = self.get("/call/api/faucet-vercode/", params={"act": "create"},
                         headers=dict(XHR, **{
                             "Referer": BASE + "/dashboard/earns/faucet/"})).json()
        except Exception as e:
            log("faucet create gagal: %s" % e)
            return -1
        log("faucet create: %s" % jdump(j))
        if str(j.get("status")).lower() != "yes":
            # kemungkinan besar cooldown / vercode belum bisa dibuat
            self.faucet_in = 300
            return -1
        fid = (j.get("response") or {}).get("fid") or ""

        # 2) get vercode -- wajib Origin jelajahcoin (bypass artikel)
        vercode = None
        for f in (fid, ""):
            try:
                g = self.get("/call/api/faucet-vercode/",
                             params={"act": "get", "fid": f},
                             headers=dict(XHR, **{
                                 "Origin": ORIGIN_JELAJAH,
                                 "Referer": ORIGIN_JELAJAH + "/"})).json()
                log("faucet get(fid=%s): %s" % (f, jdump(g, 180)))
                if g.get("vercode"):
                    vercode = g["vercode"]
                    break
            except Exception as e:
                log("faucet get gagal: %s" % e)
        if not vercode:
            self.faucet_in = 300
            return -1

        # jumlah reward dihitung sebagai delta balance (riwayat global
        # bisa menampilkan klaim user lain, jadi jangan dipakai)
        before = self.balances(html).get("faucet", 0.0)

        # 3) submit
        time.sleep(random.uniform(1.0, 2.5))
        j = self.api("ut-Fc7P1y", page="/dashboard/earns/faucet/",
                     fc_code=vercode)
        log("faucet submit: %s" % jdump(j))
        if not j:
            return -1
        resp = ((j.get("messages") or {}).get("resp")) or ""
        parts = resp.split("~")
        if parts and parts[0] == "success":
            time.sleep(random.uniform(1.0, 2.0))
            after = self.balances(
                self.page("/dashboard/earns/faucet/")).get("faucet", 0.0)
            amt = round(after - before, 4)
            self.tot["faucet_claims"] += 1
            if amt > 0:
                self.tot["faucet_coins"] = round(
                    self.tot.get("faucet_coins", 0) + amt, 4)
                log("FAUCET +%.2f coins (faucet bal %.2f)" % (amt, after))
                notify_tg("💧 takeucoin faucet +%.2f coins (faucet bal %.2f)"
                          % (amt, after))
            else:
                log("FAUCET sukses (delta %.2f, baca ulang nanti)" % amt)
            return 0
        log("faucet ditolak: %s" % resp)
        return -1

    # ------------------------------------------------------- game
    def game_target(self, game):
        for path in ("/call/games/data_play/", "/call/api/data_play/"):
            try:
                j = self.get(path, params={"game": game},
                             headers=XHR).json()
            except Exception:
                continue
            datas = j.get("datas") or {}
            target = datas.get("target") or {}
            sc = target.get("score") or j.get("score")
            if sc:
                try:
                    return int(sc)
                except Exception:
                    pass
        return 0

    def play_one(self, game):
        j = self.api("ug-P1yV4l", page="/dashboard/games/play/", game=game)
        if not j:
            return False
        resp = ((j.get("messages") or {}).get("resp")) or ""
        parts = resp.split("~")
        if len(parts) < 3 or parts[0] != "success":
            log("game start %s gagal: %s" % (game, resp))
            return False
        eg_code = parts[2]
        target = self.game_target(game) or 999999
        time.sleep(random.uniform(0.6, 1.6))
        j = self.api("ug-pLy3nD", page="/dashboard/games/play/",
                     eg_code=eg_code, eg_result=target)
        resp2 = ((j or {}).get("messages") or {}).get("resp") or jdump(j)
        win = str(resp2).startswith("success~true")
        log("game %s (target %d) -> %s" % (game, target, resp2))
        if win:
            self.tot["games_won"] += 1
            self.tot["fragments"] += 2
        return win

    def play_all_energy(self, html):
        gb = self.games_bal(html)
        energy = gb["energy"]
        played = 0
        while energy > 0 and not self.stop:
            game = GAMES[self.game_idx % len(GAMES)]
            self.game_idx += 1
            if not self.play_one(game):
                break
            played += 1
            time.sleep(random.uniform(1.0, 2.0))
            # baca ulang energy asli dari server
            energy = self.games_bal(
                self.page("/dashboard/games/play/"))["energy"]
        return played

    # ------------------------------------------------------- redeem
    def redeem_loop(self, html):
        """fragments -> keys -> Small Lootbox, berulang selama cukup."""
        gb = self.games_bal(html)
        opened = 0
        keys, frags = gb["keys"], gb["fragments"]

        # 1) fragments -> key (20 fragments / key)
        while frags >= 20 and not self.stop:
            want = min(frags // 20, 5)          # batasi biar tidak spam
            cost = want * 20
            j = self.api("ug-RdMK3y", page="/dashboard/games/redeems/",
                         rk_amount=want)
            log("redeem %d key <- %d frag: %s" % (want, cost, jdump(j)))
            if not ok_resp(j):
                break
            keys += want
            frags -= cost
            self.tot["fragments"] = max(0, self.tot.get("fragments", 0) - cost)
            time.sleep(random.uniform(0.8, 1.5))
            gb = self.games_bal(self.page("/dashboard/games/redeems/"))
            keys, frags = gb["keys"], gb["fragments"]

        # 2) keys -> Small Lootbox (2 keys, pool main+spend coins)
        cost = LOOTBOX["1515"]
        while keys >= cost and not self.stop:
            j = self.api("ug-R3mLo7", page="/dashboard/games/redeems/",
                         gl_loot="1515")
            log("open Small Lootbox (%d keys): %s" % (keys, jdump(j)))
            if not ok_resp(j):
                log("lootbox ditolak: %s" % jdump(j, 160))
                break
            rew = (j.get("messages") or {}).get("rewards") or {}
            log("lootbox reward: %s" % jdump(rew, 300))
            opened += 1
            self.tot["loot_opened"] += 1
            keys -= cost
            notify_tg("🎁 takeucoin lootbox #%d: %s"
                      % (opened, jdump(rew, 250)))
            time.sleep(random.uniform(1.0, 2.0))
            gb = self.games_bal(self.page("/dashboard/games/redeems/"))
            keys = gb["keys"]
        return opened

    # ------------------------------------------------------- surfing
    def surf(self):
        html = self.page("/dashboard/earns/surfing/")
        ids = re.findall(r'sv-id="([^"]+)"', html)
        if not ids:
            log("surfing: tidak ada iklan tersedia")
            return 0
        done = 0
        for raw in ids:
            if self.stop:
                break
            parts = raw.split("/")
            src = parts[0]
            try:
                j = self.get("/call/api/surf-data/", params={"src": src},
                             headers=XHR).json()
            except Exception as e:
                log("surf-data gagal: %s" % e)
                continue
            if str(j.get("status")).lower() != "yes":
                log("surf-data status=%s" % j.get("status"))
                continue
            datas = j.get("datas") or {}
            sid = datas.get("sid")
            dur = int(datas.get("dur") or 0)
            if not sid:
                continue
            log("surf '%s' dur=%ds -> tunggu" % (datas.get("title", "?"), dur))
            # tunggu 92% durasi saja (hemat waktu), minimal 3 dtk
            time.sleep(max(3, int(dur * 0.92)))
            if self.stop:
                break
            r = self.api("ut-SR7v1w", page="/dashboard/earns/surfing/",
                         surf_id=sid)
            log("surf submit: %s" % jdump(r))
            if r:
                done += 1
            time.sleep(random.uniform(2.0, 4.0))
        return done

    # ------------------------------------------------------- tasks
    def tasks(self):
        html = self.page("/dashboard/earns/tasks/")
        if not html:
            return 0
        done = 0
        user = self.cfg.get("social_username") or self.cfg.get(
            "email", "").split("@")[0]
        allowed = [str(x) for x in self.cfg.get("task_ids", [2, 3])]
        for m in re.finditer(
                r'<input type="hidden" name="ts_id" value="(\d+)"', html):
            tid = m.group(1)
            if tid not in allowed:
                continue
            seg = html[max(0, m.start() - 3000):m.start() + 400]
            # form hilang diganti label status setelah dikirim -> skip
            if "Pending" in seg or "Completed" in seg:
                continue
            if 'name="ts_value"' not in seg:
                continue
            key = "task_%s" % tid
            if self.state.get(key):
                continue
            j = self.api("ut-2B7tSk", page="/dashboard/earns/tasks/",
                         ts_value=user, ts_id=tid)
            log("task %s (%s) -> %s" % (tid, user, jdump(j)))
            if ok_resp(j):
                self.state[key] = True
                done += 1
                save_state(self.state)
                notify_tg("✅ takeucoin task %s submitted (+20 spend, +100 Gh/s)"
                          % tid)
            time.sleep(random.uniform(1.0, 2.0))
        return done

    # ------------------------------------------------------- mining
    def mining(self, bal):
        html = self.page("/dashboard/mining/")
        if not html:
            return
        # battery off -> nyalakan (free 12 jam pertama)
        # HANYA pakai class mssbb_status; teks "Power Off" di modal info
        # ("If you see Power Off, recharge...") selalu ada -> false positive.
        if re.search(r'mssbb_status\s+off', html):
            j = self.api("um-A4dbA7", page="/dashboard/mining/")
            log("mining battery (off): %s" % jdump(j))
            if ok_resp(j):
                notify_tg("🔋 takeucoin mining battery ON (12 jam)")
        else:
            m = re.search(r'mssbb_status\s+on.*?(\d+h\s*\d+m)', html, re.S)
            log("mining battery ON%s" % (" sisa " + m.group(1) if m else ""))

        # beli miner kalau spend mencukupi (termurah dulu; kalau kode itu
        # gagal karena stok/kode, coba satu kode berikutnya — maks 2 percobaan
        # supaya tidak spam endpoint kalau memang ditolak server)
        if self.cfg.get("buy_miner", True):
            spend = bal.get("spend", 0)
            tried = 0
            for code, price in MINERS:
                if spend < price or tried >= 2:
                    break
                tried += 1
                j = self.api("um-P4yS7r", page="/dashboard/mining/store/",
                             mse_type="miner", mse_code=code)
                log("beli miner %s (%d spend): %s" % (code, price, jdump(j)))
                if ok_resp(j):
                    self.tot["miners_bought"] += 1
                    notify_tg("⛏️ takeucoin beli miner %s (-%d spend)"
                              % (code, price), force=True)
                    time.sleep(random.uniform(1.5, 3.0))
                    break

        # equip miner yang belum terpasang
        inv = self.page("/dashboard/mining/inventory/")
        for raw in dict.fromkeys(re.findall(r'mie-id="([^"]+)"', inv)):
            p = raw.split("/")
            if len(p) < 2:
                continue
            j = self.api("um-3Qp17m", page="/dashboard/mining/inventory/",
                         mie_id=p[1])
            log("equip miner %s -> %s" % (p[1][:24], jdump(j)))
            if not ok_resp(j):
                break
            time.sleep(random.uniform(1.0, 2.0))

    # ------------------------------------------------------- withdraw
    def consolidate(self, bal):
        """Pindahkan balance terpisah ke tujuan utamanya."""
        moved = []
        if bal.get("faucet", 0) >= self.cfg.get("wd_faucet_min", 10):
            j = self.api("ut-Fc7W1T", page="/dashboard/earns/faucet/")
            log("faucet -> main (%.2f): %s" % (bal["faucet"], jdump(j)))
            if ok_resp(j):
                moved.append("faucet %.2f" % bal["faucet"])
        if bal.get("surfing", 0) >= self.cfg.get("wd_surfing_min", 10):
            j = self.api("ut-SrFW17", page="/dashboard/earns/surfing/")
            log("surfing -> main (%.2f): %s" % (bal["surfing"], jdump(j)))
            if ok_resp(j):
                moved.append("surfing %.2f" % bal["surfing"])
        if bal.get("offers", 0) >= self.cfg.get("wd_offers_min", 50):
            j = self.api("ut-O0fW1T", page="/dashboard/earns/offers/")
            log("offers -> spend (%.2f): %s" % (bal["offers"], jdump(j)))
            if ok_resp(j):
                moved.append("offers %.2f" % bal["offers"])
        return moved

    def withdraw_main(self, bal):
        address = (self.cfg.get("faucetpay_email") or "").strip()
        minimum = self.cfg.get("wd_main_min", 500)
        amount = bal.get("main", 0)
        if amount < minimum:
            log("main %.2f < %d -> belum WD" % (amount, minimum))
            return False
        if not address:
            log("faucetpay_email belum diisi di config.json -> lewati WD")
            return False
        amount = round(amount, 2)
        j = self.api("ut-W1t1Ns", page="/dashboard/user/withdraw/",
                     wd_address=address, wd_amount=amount, wd_method="FCP")
        log("WD %.2f coins -> %s : %s" % (amount, address, jdump(j)))
        if not j:
            return False
        if ok_resp(j):
            self.tot["withdrawals"] += 1
            self.tot["wd_total_usd"] = round(
                self.tot.get("wd_total_usd", 0) + amount * 0.001, 4)
            save_state(self.state)
            notify_tg("💰 takeucoin WD SUKSES: %.2f coins ($%.4f) -> %s"
                      % (amount, amount * 0.001, address), force=True)
            return True
        log("WD ditolak: %s" % jdump(j, 250))
        return False

    def roulette(self, bal):
        if bal.get("tickets", 0) <= 0:
            return False
        j = self.api("ut-P1yRLt", page="/dashboard/earns/roulette/")
        log("roulette (%d ticket): %s" % (bal["tickets"], jdump(j)))
        return ok_resp(j)

    # ------------------------------------------------------- siklus utama
    def cycle(self):
        self.faucet_in = None          # diisi ulang oleh faucet_claim()
        dash = self.page("/dashboard/")
        if not dash or not self._is_auth(dash):
            log("sesi mati -> login ulang")
            self.emtoken = None
            if not self.ensure_login():
                notify_tg("⚠️ takeucoin: gagal login, coba lagi nanti")
                return 600
            dash = self.page("/dashboard/")
        bal = self.balances(dash)
        log("balance: main=%.2f spend=%.2f faucet=%.2f surf=%.2f "
            "offers=%.2f ticket=%d"
            % (bal["main"], bal["spend"], bal["faucet"], bal["surfing"],
               bal["offers"], bal["tickets"]))

        # 0. weekly streak check-in (butuh dash pertama, tanpa request tambahan)
        if self.cfg.get("streak_enabled", True) and not self.stop:
            self.weekly_streak(dash)

        # 1. faucet & surfing & mining DULU supaya progress misi harian
        #    (klaim faucet 5x, surfing 5x, 10x block reward) langsung tercapai
        #    dan bisa diklaim di siklus YANG SAMA -> energy cepat masuk
        if self.cfg.get("faucet_enabled", True) and not self.stop:
            self.faucet_claim()

        # 2. surfing
        if self.cfg.get("surfing_enabled", True) and not self.stop:
            self.surf()

        # 3. mining
        if self.cfg.get("mining_enabled", True) and not self.stop:
            dash = self.page("/dashboard/")
            self.mining(self.balances(dash))

        # 4. energy missions yang sekarang Ready (setelah aktivitas di atas)
        e_html = self.page("/dashboard/games/energy/")
        if e_html:
            n = self.claim_energy_missions(e_html)
            if n:
                log("energy mission diklaim: %d" % n)
                e_html = self.page("/dashboard/games/energy/")

        # 5. games (energy dari misi di atas)
        if self.cfg.get("games_enabled", True) and not self.stop:
            g_html = self.page("/dashboard/games/play/")
            if g_html:
                e_before = self.games_bal(g_html)["energy"]
                if e_before > 0:
                    won = self.play_all_energy(g_html)
                    log("game selesai: %d menang" % won)
                else:
                    log("energy 0 -> lewati game")

        # 6. redeem -> lootbox
        if self.cfg.get("redeem_enabled", True) and not self.stop:
            r_html = self.page("/dashboard/games/redeems/")
            if r_html:
                gb = self.games_bal(r_html)
                if gb["fragments"] >= 20 or gb["keys"] >= 2:
                    n = self.redeem_loop(r_html)
                    if n:
                        log("lootbox dibuka: %d" % n)

        # 7. tasks
        if self.cfg.get("tasks_enabled", True) and not self.stop:
            self.tasks()

        # 8. konsolidasi + withdraw
        if self.cfg.get("auto_withdraw", True) and not self.stop:
            dash = self.page("/dashboard/")
            bal = self.balances(dash)
            moved = self.consolidate(bal)
            if moved:
                log("konsolidasi: %s" % ", ".join(moved))
                time.sleep(random.uniform(1.5, 3.0))
                dash = self.page("/dashboard/")
                bal = self.balances(dash)
            if self.withdraw_main(bal):
                dash = self.page("/dashboard/")
                bal = self.balances(dash)
            # roulette
            if bal.get("tickets", 0) > 0:
                self.roulette(bal)

        # ringkasan periodik
        self.maybe_summary(bal)
        save_state(self.state)
        return self.next_sleep(bal)

    def next_sleep(self, bal):
        """Tidur sampai aktivitas berikutnya layak dicoba.

        Dulu selalu loop_sleep_sec (300 dtk) -> 12 request/jam walau faucet
        masih cooldown 60 menit dan energy 0. Pola itulah yang memicu
        SSLError/RemoteDisconnected berulang. Sekarang ikuti sisa cooldown
        faucet: bangun 60 dtk sebelum bisa klaim lagi, dengan batas
        max_sleep_sec supaya battery/missions tetap terpantau.
        """
        base = int(self.cfg.get("loop_sleep_sec", 300))
        max_sleep = int(self.cfg.get("max_sleep_sec", 900))
        fdt = self.faucet_in
        if fdt and fdt > 0:
            wait = fdt - 60                 # bangun tepat sebelum cooldown habis
        else:
            wait = base                     # faucet tidak terbaca -> interval normal
        return max(60, min(wait, max_sleep))

    def weekly_streak(self, dash):
        """Klaim check-in Weekly Streak di dashboard (D1 30 ... D6 180 coins,
        D7 x1 roulette ticket) — +10 poin kontes.

        Syarat situs: "Earn or Deposit 1000 Coins or more to be able to
        check-in today." Selama syarat belum terpenuhi, tombolnya tidak ada
        di HTML (dicek dari teks infobox). Kalau sudah ada, tombolnya memakai
        handler generik (_pigeon pid="app/hash") seperti form lain.
        """
        h = dash or ""
        if "to be able to check-in" in h:
            return False                     # syarat 1000 coins belum terpenuhi
        i = h.find("Weekly Streak")
        if i < 0:
            return False
        seg = h[i:i + 8000]
        if "dsc_item" not in seg:
            return False
        m = re.search(r'<div class="p_for" pid="([A-Za-z0-9_-]+)/[0-9a-f]{16,}"',
                      seg)
        if not m:
            log("weekly streak: syarat terpenuhi tapi tombol tidak dikenali")
            notify_tg("🗓️ takeucoin: check-in Weekly Streak SIAP diklaim "
                      "(buka dashboard untuk lihat tombolnya)")
            return False
        j = self.api(m.group(1), page="/dashboard/")
        log("weekly streak check-in -> %s" % jdump(j))
        if ok_resp(j):
            notify_tg("🗓️ takeucoin weekly streak check-in SUKSES", force=True)
            return True
        log("weekly streak ditolak: %s" % jdump(j, 200))
        return False

    def contest(self):
        """Posisi di Weekly Activity Contest — hadiah dibayar otomatis di
        akhir periode (Rank 1 = 625, Rank 2 = 375, ... sampai Rank 100).
        Dipakai di ringkasan supaya tahu apakah masih masuk zona hadiah.
        """
        try:
            h = self.page("/dashboard/contests/activity/")
        except Exception as e:
            log("kontes gagal: %s" % e)
            return None, None
        m = re.search(r"Your Points:\s*([\d.]+)\s*Rank:\s*#(\d+)", h or "")
        if not m:
            return None, None
        return float(m.group(1)), int(m.group(2))

    def maybe_summary(self, bal):
        key = "last_summary"
        now = time.time()
        if now - float(self.state.get(key, 0)) < 6 * 3600:
            return
        self.state[key] = now
        t = self.tot
        pts, rank = self.contest()
        kontes = ("%.1f poin, rank #%s" % (pts, rank)) if rank else "n/a"
        msg = (
            "📊 takeucoin ringkasan\n"
            "main %.2f | spend %.2f | faucet %.2f\n"
            "faucet klaim: %d (+%.2f coins)\n"
            "game menang: %d | lootbox: %d | miner: %d\n"
            "WD: %d ($%.4f)\n"
            "kontes mingguan: %s"
            % (bal.get("main", 0), bal.get("spend", 0),
               bal.get("faucet", 0),
               t.get("faucet_claims", 0), t.get("faucet_coins", 0),
               t.get("games_won", 0), t.get("loot_opened", 0),
               t.get("miners_bought", 0),
               t.get("withdrawals", 0), t.get("wd_total_usd", 0),
               kontes))
        notify_tg(msg, force=True)
        # peringatan kalau keluar dari zona hadiah (rank > 100)
        if rank and rank > 100:
            notify_tg("⚠️ takeucoin kontes: rank #%d (di luar zona hadiah "
                      "top-100) — gencarkan faucet/surfing/game" % rank,
                      force=True)

    # ------------------------------------------------------- main loop
    def run(self):
        run_min = int(self.cfg.get("run_minutes", 0))   # 0 = selamanya
        started = time.time()
        log("config: faucetpay=%s wd_main>=%d wd_faucet>=%d wd_surf>=%d "
            "wd_offers>=%d | sleep=%ds buy_miner=%s task_ids=%s"
            % (self.cfg.get("faucetpay_email") or "(KOSONG)",
               self.cfg.get("wd_main_min", 500),
               self.cfg.get("wd_faucet_min", 10),
               self.cfg.get("wd_surfing_min", 10),
               self.cfg.get("wd_offers_min", 50),
               self.cfg.get("loop_sleep_sec", 300),
               self.cfg.get("buy_miner", True),
               self.cfg.get("task_ids", [2, 3])))
        notify_tg("🤖 takeucoin auto-all START (email %s | WD -> %s)"
                  % (self.cfg.get("email", ""),
                     self.cfg.get("faucetpay_email") or "belum diisi"),
                  force=True)
        log("=== START takeucoin auto-all ===")
        fails = 0                      # penghitung kegagalan beruntun (backoff)
        while not self.stop:
            try:
                wait = self.cycle()
                # cycle() = 600 cuma kalau login gagal -> perlakukan sbg gagal
                if wait == 600:
                    fails += 1
                    wait = min(60 * (2 ** min(fails, 4)), 1800)
                else:
                    fails = 0
            except requests.RequestException as e:
                fails += 1
                log("jaringan error (gagal ke-%d): %s" % (fails, e))
                wait = min(60 * (2 ** min(fails, 4)), 1800)
            except Exception as e:
                import traceback
                fails += 1
                log("ERROR (ke-%d): %s" % (fails, e))
                traceback.print_exc()
                wait = min(120 * (2 ** min(fails, 4)), 1800)
            if run_min and (time.time() - started) >= run_min * 60:
                log("run_minutes=%d tercapai -> berhenti" % run_min)
                break
            wait = max(15, min(wait, 3600))
            log("tidur %d dtk" % wait)
            # tidur bertahap supaya stop bisa cepat
            end = time.time() + wait
            while time.time() < end and not self.stop:
                time.sleep(min(5, max(1, end - time.time())))
        notify_tg("🛑 takeucoin auto-all STOP | %s" %
                  json.dumps(self.tot), force=True)
        log("=== STOP ===")
        save_state(self.state)


def main():
    if not os.path.exists(CFG_FILE):
        log("config.json tidak ada di %s" % CFG_FILE)
        sys.exit(1)
    cfg = load_cfg()
    global CFG
    CFG = cfg
    bot = TakeucoinBot(cfg)

    def _sig(*_a):
        # handler sinyal jangan print/log (bisa re-entrant di tengah I/O);
        # cukup angkat bendera, pesan dicetak oleh run() setelah loop keluar.
        bot.stop = True

    try:
        import signal
        signal.signal(signal.SIGTERM, _sig)
        signal.signal(signal.SIGINT, _sig)
    except Exception:
        pass

    bot.run()


if __name__ == "__main__":
    main()
