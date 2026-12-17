#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aztla_auto.py — bot auto-all aztlacoin.online (tanpa browser).

Backend = Supabase (REST + RPC publik). Semua kredensial dibaca dari
file .env di folder yang sama (TIDAK pernah di-commit).

Alur per siklus:
  1. jaga sesi login (refresh token -> password login kalau perlu)
  2. track_daily_login_secure + ensure_user_missions (sekali per hari UTC)
  3. klaim semua misi yang sudah completed tapi belum di-claim
  4. mainkan game sesuai kebutuhan misi (rotating game) -> power temp 24 jam
  5. distribusi power (default 100% AZT; auto pindah ke BNB kalau power besar)
  6. beli rack kalau ada miner menunggu slot + assign miner ke rack
  7. cek saldo yang bisa ditarik -> auto WD (butuh alamat wallet di .env)
  8. notifikasi Telegram event-driven + heartbeat harian

Dipakai bersama notify.py (Telegram anti-flood).
"""
import json
import logging
import logging.handlers
import os
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE_DIR, "bot_state.json")
LOG_FILE = os.path.join(BASE_DIR, "bot.log")
ENV_FILE = os.path.join(BASE_DIR, ".env")

SITE = "https://c--64c5abac-5c7e-4954-8438-83590e613f07-prod.lovable.cloud"
APIKEY = "sb_publishable_KnmxfbJd7BNuiH49JtVGcg_1bwtK7gu"

COIN_IDS = {
    "AZT": "1b7050af-9865-410f-bf70-e55ed3620cef",
    "BTC": "7084a520-1bc1-4f43-9504-f3676543531b",
    "BNB": "9f10e238-a8e8-4644-baa6-5aadff0302d4",
}
# game cepat (target kecil, min_duration pendek) untuk farming power
FAST_GAMES = ["math", "clicker", "memory", "catch", "ufo", "puzzle", "match3", "blocktap"]

# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------


def load_env_file(path):
    env = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return env


ENV = load_env_file(ENV_FILE)


def cfg(key, default=""):
    return ENV.get(key, os.environ.get(key, default))


CYCLE_SEC = int(cfg("CYCLE_SEC", "300"))
CYCLE_MAX_GAMES = int(cfg("CYCLE_MAX_GAMES", "25"))
GAME_WINS_PER_DAY = int(cfg("GAME_WINS_PER_DAY", "80"))
MINE_COIN = cfg("MINE_COIN", "AZT").upper()
POWER_WD_SWITCH = float(cfg("POWER_WD_SWITCH", "1000000"))  # 0 = tidak auto-switch
HB_HOUR_UTC = int(cfg("HB_HOUR_UTC", "13"))  # 13 UTC = 20:00 WIB

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.handlers.RotatingFileHandler(
            LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=2, encoding="utf-8"
        ),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("aztla")

try:
    import notify
except Exception:  # pragma: no cover
    class _N:
        @staticmethod
        def send(text, force=False):
            log.info("NOTIFY(dry): %s", text)
            return False
    notify = _N()


def utcnow():
    return datetime.now(timezone.utc)


def today_key():
    return utcnow().strftime("%Y-%m-%d")


# --------------------------------------------------------------------------
# state
# --------------------------------------------------------------------------

STATE_DEFAULTS = {
    "access_token": "",
    "refresh_token": "",
    "token_exp": 0,
    "user_id": "",
    "boot_date": "",
    "games_date": "",
    "games_today": 0,
    "wins_today": 0,
    "claims_date": "",
    "azg_claims_today": 0,
    "azt_claims_today": 0,
    "hb_date": "",
    "dist_next_change": 0,
    "wd_last_attempt": 0,
    "wd_count": 0,
    "wd_noaddr_notified": False,
    "captcha_notified_date": "",
    "last_free_miner": "",
    "started": False,
}


def load_state():
    st = dict(STATE_DEFAULTS)
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            st.update(json.load(f))
    except (OSError, ValueError):
        pass
    return st


_SLOCK = threading.Lock()   # save_state dipanggil dari banyak thread


def save_state():
    with _SLOCK:
        try:
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=1)
        except OSError as e:
            log.warning("save_state gagal: %s", e)


state = load_state()


# --------------------------------------------------------------------------
# HTTP / auth
# --------------------------------------------------------------------------


# Cloudflare memblokir signature "Python-urllib" (error 1010) -> pakai UA browser
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _req(url, data=None, headers=None, timeout=30):
    h = {
        "Content-Type": "application/json",
        "User-Agent": UA,
        "Accept": "application/json",
    }
    if headers:
        h.update(headers)
    body = json.dumps(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(
        url, data=body, headers=h, method="POST" if body is not None else "GET"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, (json.loads(raw) if raw.strip() else {"error": raw[:200]})
        except ValueError:
            return e.code, {"error": raw[:200]}
    except Exception as e:
        return 0, {"error": str(e)}


def _store_tokens(d):
    state["access_token"] = d.get("access_token", "")
    if d.get("refresh_token"):
        state["refresh_token"] = d["refresh_token"]
    state["token_exp"] = time.time() + int(d.get("expires_in", 3600)) - 180
    u = d.get("user") or {}
    if u.get("id"):
        state["user_id"] = u["id"]
    save_state()


def login(force=False):
    if not force and state.get("refresh_token"):
        code, d = _req(
            SITE + "/auth/v1/token?grant_type=refresh_token",
            {"refresh_token": state["refresh_token"]},
            {"apikey": APIKEY},
        )
        if code == 200 and d.get("access_token"):
            _store_tokens(d)
            log.info("refresh token OK")
            return True
        log.info("refresh gagal (%s), coba password login", code)
    email, pw = cfg("AZ_EMAIL"), cfg("AZ_PASSWORD")
    if not email or not pw:
        log.error("AZ_EMAIL / AZ_PASSWORD kosong di .env")
        return False
    code, d = _req(
        SITE + "/auth/v1/token?grant_type=password",
        {"email": email, "password": pw},
        {"apikey": APIKEY},
    )
    if code == 200 and d.get("access_token"):
        _store_tokens(d)
        log.info("login OK user=%s", state["user_id"])
        notify.send("AztlaCoin: login OK (sesi baru)", force=True)
        return True
    log.error("login gagal HTTP %s %s", code, str(d)[:250])
    notify.send("AztlaCoin: LOGIN GAGAL — cek AZ_EMAIL/AZ_PASSWORD di .env", force=True)
    return False


def ensure_token():
    if not state.get("access_token") or time.time() >= float(state.get("token_exp", 0)):
        return login()
    return True


def auth_headers():
    return {"apikey": APIKEY, "Authorization": "Bearer " + state.get("access_token", "")}


def rpc(name, payload=None, _retry=True):
    """Panggil RPC Supabase. Return hasil atau None kalau gagal."""
    if not ensure_token():
        return None
    code, d = _req(SITE + "/rest/v1/rpc/" + name, payload or {}, auth_headers())
    if code in (401, 403) and _retry and login(force=True):
        return rpc(name, payload, _retry=False)
    if code >= 400 or (isinstance(d, dict) and d.get("message") and d.get("code")):
        log.warning("rpc %s -> HTTP %s %s", name, code, str(d)[:220])
        return None
    return d


def rest(path, _retry=True):
    if not ensure_token():
        return None
    code, d = _req(SITE + "/rest/v1/" + path, None, auth_headers())
    if code in (401, 403) and _retry and login(force=True):
        return rest(path, _retry=False)
    if code >= 400 or (isinstance(d, dict) and d.get("message") and d.get("code")):
        log.warning("rest %s -> HTTP %s %s", path[:80], code, str(d)[:220])
        return None
    return d


# --------------------------------------------------------------------------
# profile / balances
# --------------------------------------------------------------------------


def get_profile():
    uid = state.get("user_id")
    if not uid:
        return None
    rows = rest(
        "profiles?select=balance,permanent_mining_power,temporary_mining_power,"
        "temporary_power_expires_at,current_level,username&user_id=eq." + uid
    )
    return rows[0] if isinstance(rows, list) and rows else None


def get_balances():
    uid = state.get("user_id")
    if not uid:
        return []
    rows = rest(
        "user_balances?select=balance,coin_id,coins(symbol,min_withdrawal,"
        "withdrawal_fee,can_withdraw)&user_id=eq." + uid
    )
    return rows if isinstance(rows, list) else []


def total_power(profile):
    if not profile:
        return 0.0
    return float(profile.get("permanent_mining_power") or 0) + float(
        profile.get("temporary_mining_power") or 0
    )


# --------------------------------------------------------------------------
# misi
# --------------------------------------------------------------------------


def get_missions():
    uid = state.get("user_id")
    if not uid:
        return []
    rows = rest(
        "user_missions?select=id,progress,is_completed,is_claimed,reset_at,"
        "missions(name,mission_type,requirement_type,requirement_value,"
        "requirement_target,reward_type,reward_amount)&user_id=eq." + uid
    )
    out = []
    for r in rows if isinstance(rows, list) else []:
        m = r.get("missions") or {}
        if not m:
            continue
        r["_m"] = m
        out.append(r)
    return out


def rotating_games():
    """Ambil game rotating untuk semua slot yang dipakai misi (cache 1 jam)."""
    now = time.time()
    if now - float(state.get("rot_cache_at", 0)) < 3600 and state.get("rot_cache"):
        return state["rot_cache"]
    cache = {}
    for slot in (1, 2, 3, 4, 5):
        g = rpc("rotating_game_for_slot", {"p_slot": slot})
        if isinstance(g, str) and g:
            cache[str(slot)] = g
    state["rot_cache"] = cache
    state["rot_cache_at"] = now
    save_state()
    return cache


def target_game(m, rot):
    t = m.get("requirement_target") or ""
    if t.startswith("rotating_"):
        return rot.get(t.split("_", 1)[1])
    return None


def claim_completed(missions):
    """Klaim semua misi completed-belum-claim. Return total reward per jenis."""
    got = {}
    for m in missions:
        if not (m.get("is_completed") and not m.get("is_claimed")):
            continue
        res = rpc("claim_mission_reward_secure", {"p_user_mission_id": m["id"]})
        if isinstance(res, dict) and res.get("success"):
            rt = res.get("reward_type") or "?"
            ra = float(res.get("reward_amount") or 0)
            got[rt] = got.get(rt, 0) + ra
            log.info("klaim misi '%s' -> %s %s", m["_m"].get("name"), ra, rt)
        else:
            log.warning("klaim misi gagal: %s", str(res)[:150])
        time.sleep(0.4)
    if got:
        parts = ", ".join("+%g %s" % (v, k) for k, v in got.items())
        if "AZT" in got:
            state["azt_claims_today"] = float(state.get("azt_claims_today", 0)) + got["AZT"]
        if "AZG" in got:
            state["azg_claims_today"] = float(state.get("azg_claims_today", 0)) + got["AZG"]
        save_state()
        notify.send("AztlaCoin: misi diklaim %s" % parts, force=("AZT" in got))
    return got


# --------------------------------------------------------------------------
# game
# --------------------------------------------------------------------------


def play_game(game, score_mult=1):
    """Start -> tunggu min_duration -> claim skor. Return hasil claim / None."""
    s = None
    for _ in range(4):  # server memberi jeda antar game (cooldown ±20 dtk)
        s = rpc(
            "start_game_session_secure",
            {"p_game_name": game, "p_request_id": str(uuid.uuid4())},
        )
        if isinstance(s, dict) and s.get("success"):
            break
        if isinstance(s, dict) and s.get("error") == "Cooldown active":
            left = int(s.get("seconds_left") or 20)
            log.info("cooldown game %ss, tunggu...", left)
            time.sleep(left + random.uniform(1.0, 3.0))
            continue
        if isinstance(s, dict) and s.get("error") == "CAPTCHA_REQUIRED":
            return "CAPTCHA"   # game ini ditolak server — jangan diulang
        log.info("start %s gagal: %s", game, str(s)[:150])
        return None
    if not isinstance(s, dict) or not s.get("success"):
        return None
    wait = float(s.get("min_duration") or 5) + random.uniform(1.0, 3.0)
    try:
        mca = datetime.fromisoformat(
            str(s["minimum_claim_at"]).replace("Z", "+00:00")
        ).timestamp()
        wait = max(wait, mca - time.time() + 1.0)
    except Exception:
        pass
    time.sleep(wait)
    score = int(s.get("target") or 1) * max(1, score_mult)
    for _ in range(3):
        c = rpc(
            "claim_game_session_secure",
            {"p_session_id": s["session_id"], "p_nonce": s["nonce"], "p_score": score},
        )
        if isinstance(c, dict) and c.get("success"):
            return c
        if isinstance(c, dict) and c.get("error") == "Too fast":
            time.sleep(int(c.get("retry_after") or 2))
            continue
        log.info("claim %s gagal: %s", game, str(c)[:150])
        return None
    return None


def push_win(game, level):
    """Sinkronkan progres misi seperti klien web setelah menang."""
    rpc(
        "update_mission_progress_secure",
        {"p_requirement_type": "win_game", "p_amount": 1, "p_target": game},
    )
    rpc(
        "update_mission_progress_secure",
        {"p_requirement_type": "total_wins", "p_amount": 1},
    )
    if level and int(level) >= 30:
        rpc(
            "update_mission_progress_secure",
            {"p_requirement_type": "reach_level", "p_amount": 30, "p_target": game},
        )


def do_games(missions, profile):
    """Mainkan game sesuai kebutuhan misi + budget harian. Return jumlah main."""
    if state.get("games_date") != today_key():
        state["games_date"] = today_key()
        state["games_today"] = 0
        state["wins_today"] = 0
        save_state()

    if rpc("game_captcha_needed") is True:
        if state.get("captcha_notified_date") != today_key():
            state["captcha_notified_date"] = today_key()
            save_state()
            notify.send(
                "AztlaCoin: captcha game aktif — sesi game ditunda dulu hari ini.",
                force=True,
            )
        return 0

    rot = rotating_games()
    budget = min(
        CYCLE_MAX_GAMES,
        max(0, GAME_WINS_PER_DAY - int(state.get("games_today", 0))),
    )
    if budget <= 0:
        return 0

    # game yang menolak captcha hari ini (server bisa menandai per game)
    blocked = set(state.get("captcha_blocked", {}).get(today_key(), []))

    # antrian: game rotating yang masih kurang misinya dulu
    queue = []
    for m in missions:
        if m.get("is_completed"):
            continue
        mm = m["_m"]
        if mm.get("mission_type") not in ("daily", "weekly"):
            continue
        if mm.get("requirement_type") == "win_game":
            need = int(mm.get("requirement_value") or 0) - int(m.get("progress") or 0)
            g = target_game(mm, rot)
            if g and need > 0:
                queue.extend([g] * min(need, budget))
        elif mm.get("requirement_type") == "total_wins":
            need = int(mm.get("requirement_value") or 0) - int(m.get("progress") or 0)
            if need > 0 and not queue:
                # menang di game bebas tetap menaikkan total_wins
                queue.extend(random.choice(FAST_GAMES) for _ in range(min(need, budget)))

    if not queue:
        # misi sudah terpenuhi -> farming power temp saja
        queue = [random.choice(FAST_GAMES) for _ in range(budget)]
    # buang game yang ditolak captcha hari ini
    queue = [g for g in queue if g not in blocked]

    played = 0
    level = (profile or {}).get("current_level")
    for game in queue[:budget]:
        if game in blocked:
            continue
        res = play_game(game)
        if res == "CAPTCHA":
            blocked.add(game)
            state.setdefault("captcha_blocked", {})[today_key()] = sorted(blocked)
            save_state()
            log.info("%s ditolak CAPTCHA_REQUIRED — skip hari ini", game)
            if len(blocked) >= len(FAST_GAMES):
                if state.get("captcha_notified_date") != today_key():
                    state["captcha_notified_date"] = today_key()
                    save_state()
                    notify.send(
                        "AztlaCoin: semua game minta captcha — sesi game "
                        "ditunda hari ini.",
                        force=True,
                    )
                return played
            continue
        if not res:
            time.sleep(random.uniform(3, 8))
            continue
        played += 1
        state["games_today"] = int(state.get("games_today", 0)) + 1
        state["wins_today"] = int(state.get("wins_today", 0)) + 1
        save_state()
        push_win(game, level)
        if res.get("free_miner"):
            name = res["free_miner"]
            state["last_free_miner"] = "%s @ %s" % (name, utcnow().isoformat())
            save_state()
            notify.send("AztlaCoin: FREE MINER dapat '%s' dari game!" % name, force=True)
        log.info(
            "game %s menang (power +%s, main hari ini %s/%s)",
            game,
            res.get("power_earned"),
            state["games_today"],
            GAME_WINS_PER_DAY,
        )
        time.sleep(random.uniform(4, 9))
    return played


# --------------------------------------------------------------------------
# power / rack / miner
# --------------------------------------------------------------------------


def desired_coin():
    p = total_power(get_profile())
    if POWER_WD_SWITCH > 0 and p >= POWER_WD_SWITCH:
        return "BNB"
    return MINE_COIN if MINE_COIN in COIN_IDS else "AZT"


def ensure_distribution():
    coin = desired_coin()
    want = COIN_IDS[coin]
    rows = rest(
        "user_power_distribution?select=percentage,coin_id&user_id=eq." + state["user_id"]
    )
    rows = rows if isinstance(rows, list) else []
    if (
        len(rows) == 1
        and rows[0].get("coin_id") == want
        and float(rows[0].get("percentage") or 0) == 100
    ):
        return
    if time.time() < float(state.get("dist_next_change", 0)):
        return  # masih dalam jeda 24 jam perubahan distribusi
    res = rpc(
        "update_power_distribution_secure",
        {"p_distributions": [{"coin_id": want, "percentage": 100}]},
    )
    if isinstance(res, dict) and res.get("success"):
        try:
            state["dist_next_change"] = datetime.fromisoformat(
                str(res["next_change_at"]).replace("Z", "+00:00")
            ).timestamp()
        except Exception:
            state["dist_next_change"] = time.time() + 86400
        save_state()
        notify.send("AztlaCoin: distribusi power -> 100%% %s" % coin, force=True)
        log.info("distribusi power diubah ke 100%% %s", coin)
    else:
        log.warning("update distribusi gagal: %s", str(res)[:150])


def racks_and_miners():
    """Beli rack kalau slot kurang, assign miner yang belum masuk rack."""
    uid = state["user_id"]
    racks = rest("racks?select=id,name,slots,price,azg_only")
    racks = racks if isinstance(racks, list) else []
    my_racks = rest("user_racks?select=*,racks(slots,name)&user_id=eq." + uid)
    my_racks = my_racks if isinstance(my_racks, list) else []
    my_miners = rest("user_miners?select=*&user_id=eq." + uid)
    my_miners = my_miners if isinstance(my_miners, list) else []

    slots = 0
    for r in my_racks:
        slots += int((r.get("racks") or {}).get("slots") or 0)
    used = 0
    unassigned = []
    for m in my_miners:
        rack_ref = m.get("user_rack_id") or m.get("rack_id")
        if rack_ref:
            used += 1
        else:
            unassigned.append(m)

    # beli rack kalau ada miner menggantung, atau sebagai persiapan pertama
    azt = float((get_profile() or {}).get("balance") or 0)
    free_slots = slots - used
    buy = None
    if unassigned and free_slots <= 0:
        buy = _cheapest_rack(racks, azt)
    elif not my_racks and not unassigned and azt >= 0.12:
        buy = _cheapest_rack(racks, azt)
    if buy:
        res = rpc(
            "purchase_rack_secure", {"p_rack_id": buy["id"], "p_quantity": 1}
        )
        if isinstance(res, dict) and res.get("success"):
            notify.send(
                "AztlaCoin: beli rack '%s' (%g AZT) — slot bertambah"
                % (buy["name"], float(buy["price"])),
                force=True,
            )
            my_racks = rest("user_racks?select=*,racks(slots,name)&user_id=eq." + uid) or []
            slots += int(buy.get("slots") or 0)
            free_slots = slots - used
        else:
            log.warning("beli rack gagal: %s", str(res)[:150])

    # assign miner ke rack yang masih ada slotnya
    if unassigned and my_racks:
        rack_ids = [r.get("id") for r in my_racks if r.get("id")]
        for m in unassigned:
            if not rack_ids or free_slots <= 0:
                break
            res = rpc(
                "assign_miner_to_rack_secure",
                {"p_user_miner_id": m.get("id"), "p_user_rack_id": rack_ids[0]},
            )
            if isinstance(res, dict) and res.get("success"):
                free_slots -= 1
                log.info("miner %s di-assign ke rack", m.get("id"))
            else:
                log.warning("assign miner gagal: %s", str(res)[:150])
            time.sleep(0.5)


def _cheapest_rack(racks, azt):
    cand = [r for r in racks if not r.get("azg_only") and float(r.get("price") or 0) > 0]
    cand.sort(key=lambda r: float(r.get("price") or 0))
    for r in cand:
        if float(r.get("price") or 0) <= azt:
            return r
    return None


# --------------------------------------------------------------------------
# withdraw
# --------------------------------------------------------------------------


def check_withdrawal():
    for b in get_balances():
        c = b.get("coins") or {}
        if not c.get("can_withdraw"):
            continue
        sym = c.get("symbol") or "?"
        bal = float(b.get("balance") or 0)
        minw = float(c.get("min_withdrawal") or 0)
        fee = float(c.get("withdrawal_fee") or 0)
        if minw <= 0 or bal < minw + fee:
            continue
        addr = cfg("WD_%s_ADDR" % sym, "").strip()
        if not addr:
            if not state.get("wd_noaddr_notified"):
                state["wd_noaddr_notified"] = True
                save_state()
                notify.send(
                    "AztlaCoin: saldo %s %.8f sudah lewat min WD %.8f, tapi alamat "
                    "wallet belum diisi (isi WD_%s_ADDR di .env)"
                    % (sym, bal, minw, sym),
                    force=True,
                )
            continue
        if time.time() - float(state.get("wd_last_attempt", 0)) < 3600:
            continue
        amount = round(bal - fee, 12)
        if amount < minw:
            continue
        state["wd_last_attempt"] = time.time()
        save_state()
        res = rpc(
            "create_transaction_request_secure",
            {
                "p_type": "withdrawal",
                "p_coin_id": b.get("coin_id"),
                "p_amount": amount,
                "p_wallet_address": addr,
                "p_network": None,
            },
        )
        if isinstance(res, dict) and res.get("success"):
            state["wd_count"] = int(state.get("wd_count", 0)) + 1
            state["wd_noaddr_notified"] = False
            save_state()
            notify.send(
                "AztlaCoin: WD %s %.10f -> %s (fee %g) DIKIRIM"
                % (sym, amount, addr[:16] + "...", fee),
                force=True,
            )
        else:
            notify.send(
                "AztlaCoin: WD %s gagal: %s" % (sym, str(res)[:150]), force=True
            )


# --------------------------------------------------------------------------
# heartbeat
# --------------------------------------------------------------------------


def heartbeat(profile, missions):
    if state.get("hb_date") == today_key():
        return
    if utcnow().hour < HB_HOUR_UTC:
        return
    bals = { (b.get("coins") or {}).get("symbol"): float(b.get("balance") or 0)
             for b in get_balances() }
    azt = float((profile or {}).get("balance") or 0)
    power = total_power(profile)
    done = sum(1 for m in missions if m.get("is_completed") and not m.get("is_claimed"))
    pend = sum(
        1
        for m in missions
        if not m.get("is_completed")
        and m["_m"].get("mission_type") in ("daily", "weekly")
    )
    txt = (
        "AztlaCoin harian %s\n"
        "Power: %s GH/s | Level %s\n"
        "AZT: %.6f | AZG: %g | BTC: %.10f | BNB: %.10f\n"
        "Game hari ini: %s menang | Misi diklaim: %g AZG / %g AZT\n"
        "Misi aktif: %s berjalan, %s siap klaim | WD terkirim: %s"
        % (
            today_key(),
            "{:,.0f}".format(power),
            (profile or {}).get("current_level"),
            azt,
            bals.get("AZG", 0),
            bals.get("BTC", 0),
            bals.get("BNB", 0),
            state.get("wins_today", 0),
            state.get("azg_claims_today", 0),
            state.get("azt_claims_today", 0),
            pend,
            done,
            state.get("wd_count", 0),
        )
    )
    state["hb_date"] = today_key()
    save_state()
    notify.send(txt, force=True)


# --------------------------------------------------------------------------
# siklus utama
# --------------------------------------------------------------------------


def daily_boot():
    if state.get("boot_date") == today_key():
        return
    res = rpc("track_daily_login_secure", {})
    counted = isinstance(res, dict) and res.get("counted")
    rpc("ensure_user_missions", {})
    state["boot_date"] = today_key()
    save_state()
    log.info("daily boot (login dihitung: %s)", counted)


def cycle_core():
    """Klaim prioritas: boot harian + klaim misi selesai + heartbeat."""
    if not ensure_token():
        return
    uid = state.get("user_id")
    if not uid:
        log.error("user_id kosong, login ulang")
        if not login(force=True):
            return
        uid = state["user_id"]

    daily_boot()
    profile = get_profile()
    missions = get_missions()

    if not state.get("started"):
        state["started"] = True
        save_state()
        notify.send(
            "AztlaCoin auto-all START di PC (power %.0f GH/s, AZT %.6f)"
            % (total_power(profile), float((profile or {}).get("balance") or 0)),
            force=True,
        )

    claim_completed(missions)
    missions = get_missions()  # refresh setelah klaim
    heartbeat(profile, missions)


def cycle_game():
    """Auto game di thread sendiri (tak menunggu klaim/upgrade)."""
    if not ensure_token():
        return
    profile = get_profile()
    missions = get_missions()
    if not profile or not missions:
        return
    do_games(missions, profile)


def cycle_upgrade():
    """Distribusi + rack/miner + cek WD di thread sendiri."""
    if not ensure_token():
        return
    profile = get_profile()
    if not profile:
        return
    ensure_distribution()
    racks_and_miners()
    check_withdrawal()


def cycle():
    cycle_core()
    cycle_game()
    cycle_upgrade()


# ── PARALEL PER TUGAS (13/12/2026) ─────────────────────────────────────
def _thread_loop(tag, fn, delay):
    log.info("[thread %s] mulai (thread sendiri, jeda %ss)", tag, delay)
    while True:
        t0 = time.time()
        try:
            fn()
        except Exception as e:
            log.exception("[thread %s] error: %s", tag, e)
        time.sleep(max(15.0, delay - (time.time() - t0))
                   + random.uniform(0, 10))


def main():
    log.info(
        "AztlaCoin auto-all dimulai (cycle=%ss, game/cycle=%s, game/hari=%s, koin=%s)",
        CYCLE_SEC,
        CYCLE_MAX_GAMES,
        GAME_WINS_PER_DAY,
        MINE_COIN,
    )
    # game & upgrade jalan paralel; klaim (cycle_core) di thread utama
    threading.Thread(target=_thread_loop, name="az-game",
                     args=("game", cycle_game, CYCLE_SEC),
                     daemon=True).start()
    threading.Thread(target=_thread_loop, name="az-upgrade",
                     args=("upgrade", cycle_upgrade, CYCLE_SEC),
                     daemon=True).start()
    _thread_loop("claim", cycle_core, CYCLE_SEC)


if __name__ == "__main__":
    main()
