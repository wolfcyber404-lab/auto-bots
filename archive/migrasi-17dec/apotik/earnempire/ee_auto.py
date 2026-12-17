#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ee_auto.py — otomasi penuh EarnEmpire.net (poin + XP + USD).

Fitur (semua native EarnEmpire, tanpa browser):
  ptc        klik semua iklan PTC -> poin (5/iklan)
  youtube    tonton iklan YouTube (aviso.bz) -> emas
  collect    kumpulkan bangunan siap -> XP + USD   <-- inti level & WD
  refill     isi ulang energi tambang (murah: kayu)
  alloc      alokasi seluruh daya ke tambang kristal (aturan min 800)
  upgrade    beli upgrade ber-skor pool_bonus (butuh --upgrade)
  quests     klaim quest yang selesai -> emas
  goals      klaim target harian yang siap -> emas (bonus)
  battlepass klaim tugas harian + hadiah level -> XP (sampai +150 XP/hari)
  expedition klaim hasil ekspedisi & kirim pasukan (kalau ada pasukan)
  train      latih pasukan (opsional: --train N, default 0 = tidak)

Ekonomi (terukur 5 Des 2026):
  1 kristal = 3,33e-05 USD = 0,333 poin   (market.prices.crystal)
  daya 953 -> +/-17 kristal/jam -> +/-5,7 poin/jam
  collect_ready kristal pada stok >= 10 (+/-36 menit) -> +3 poin
  Faucetpay min 500 poin = $0,05 (TIDAK dikunci level, hanya verif email)
  upgrade bangunan = +0,1 daya/emas (seragam); pembeda = pool_bonus
  SEMUA alokasi daya wajib >= 800, kalau tidak tambangnya MATI

Rahasia (TIDAK PERNAH di kode):
  EE_COOKIE         string cookie lengkap akun Anda
  TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID   (opsional, untuk notifikasi)
  AVISO_*           kredensial dinding YouTube (API key/hash/sig)
  Dibaca dari env OS atau file .env di folder ini (chmod 600).

Pemakaian:
  python3 ee_auto.py                  # sekali jalan: semua fitur
  python3 ee_auto.py ptc goals        # pilih fitur saja
  python3 ee_auto.py --loop 600       # terus-menerus, tiap 600 detik
  python3 ee_auto.py --train 5        # + latih 5 pasukan (butuh emas)
"""
import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.parse

import requests

# Console Windows (cp1252) tidak punya karakter seperti → atau •;
# paksa UTF-8 supaya log tidak crash saat jalan via Task Scheduler/SSH.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://earnempire.net"
GAME = BASE + "/game/api/actions"
AJAX = BASE + "/includes/ajax"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


# ------------------------------------------------------------- config
def load_env():
    """Muat KEY=VALUE dari .env (setdefault: env OS tetap menang)."""
    path = os.path.join(HERE, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def log(msg):
    print("[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg), flush=True)


def die(msg):
    log("GAGAL: " + msg)
    sys.exit(1)


# ------------------------------------------------------------ session
def make_session():
    cookie = os.environ.get("EE_COOKIE", "").strip()
    if not cookie:
        die("EE_COOKIE kosong — isi di .env atau env OS")
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Cookie": cookie,
        "Accept-Language": "id,en;q=0.8",
    })
    # verifikasi login: dashboard harus redirect ke /dashboard (bukan /signin)
    r = s.get(BASE + "/dashboard", timeout=30, allow_redirects=True)
    if "/signin" in r.url or r.status_code != 200:
        die("cookie kedaluwarsa / belum login (url akhir: %s)" % r.url)
    return s


def ajax_post(s, url, data, referer):
    """POST form ala XHR situs ini."""
    r = s.post(url, data=data, headers={
        "X-Requested-With": "XMLHttpRequest",
        "Referer": referer,
    }, timeout=30)
    try:
        return r.json()
    except Exception:
        return {"success": False, "message": "respons bukan JSON: %s"
               % r.text[:120]}


def game_post(s, action, body):
    r = s.post(GAME + "/" + action + ".php",
               data=json.dumps(body),
               headers={"Content-Type": "application/json",
                        "Referer": BASE + "/dashboard/game"},
               timeout=30)
    try:
        return r.json()
    except Exception:
        return {"ok": False, "error": "respons bukan JSON"}


def game_get(s, action):
    r = s.get(GAME + "/" + action + ".php",
              headers={"Referer": BASE + "/dashboard/game"}, timeout=30)
    try:
        return r.json()
    except Exception:
        return {"ok": False, "error": "respons bukan JSON"}


# ------------------------------------------------------------ snapshot
def snapshot(s):
    """Ringkas posisi akun.

    - xp/level/usd/gold : dari state game
    - wd                : availablePoints dari form tarik = poin yang
                          BENAR-BENAR bisa ditarik (10.000 poin = $1)
    """
    out = {"xp": None, "level": None, "usd": None, "gold": None,
           "wd": None}
    try:
        st = game_get(s, "state")
        u = st.get("user") or {}
        out["xp"] = float(u.get("xp") or 0)
        out["level"] = u.get("level")
        out["usd"] = float(u.get("usd") or 0)
        out["gold"] = float((u.get("resources") or {}).get("gold") or 0)
    except Exception:
        pass
    try:
        r = s.get(BASE + "/dashboard/withdraw", timeout=30)
        m = re.search(r'"availablePoints"\s*:\s*(\d+)', r.text)
        if m:
            out["wd"] = int(m.group(1))
    except Exception:
        pass
    return out


def fmt_snap(tag, sn):
    wd = sn["wd"]
    return ("%s: level=%s xp=%.1f | dompet: emas=%s usd=%.4f | "
            "bisa-tarik=%s poin ($%.4f)"
            % (tag, sn["level"], sn["xp"] or 0,
               int(sn["gold"]) if sn["gold"] is not None else "?",
               sn["usd"] or 0,
               wd if wd is not None else "?",
               (wd or 0) / 10000.0))


# ============================================================ FITUR
# ---------------------------------------------------------------- PTC
def ptc_view_one(s, ad_id):
    """Satu iklan: start -> begin -> tunggu -> complete -> (poin, xp)."""
    ref = BASE + "/dashboard/ptc"
    r = ajax_post(s, AJAX + "/ads/start.php", {"campaign_id": ad_id}, ref)
    if not r.get("success"):
        return None, r.get("message", "start gagal")
    vt = r.get("view_token")
    dur = int(r.get("duration_seconds") or 5)
    ajax_post(s, AJAX + "/ads/begin_watch.php", {"view_token": vt}, ref)
    time.sleep(dur + 2)          # timer server-side; tunggu lebih aman
    c = ajax_post(s, AJAX + "/ads/complete.php", {"view_token": vt}, ref)
    if c.get("success"):
        return (int(c.get("reward_points") or 0),
                "+%s poin (xp +%s)" % (c.get("reward_points"),
                                       c.get("reward_xp", 0)))
    return None, c.get("message", "complete gagal")


def do_ptc(s, opts):
    total, fails, seen_err = 0, 0, ""
    for i in range(80):                      # pengaman: maks 80 iklan/siklus
        r = s.get(BASE + "/dashboard/ptc", timeout=30)
        tags = re.findall(r'<button[^>]*js-ad-start[^>]*>', r.text)
        ids = []
        for t in tags:
            m = re.search(r'data-id="(\d+)"', t)
            if m:
                ids.append(m.group(1))
        if not ids:
            log("ptc: tidak ada iklan tersedia%s"
                % (" (akhirnya habis)" if i else ""))
            break
        for ad_id in ids:
            pts, msg = ptc_view_one(s, ad_id)
            if pts is None:
                fails += 1
                seen_err = msg
                log("ptc: iklan %s dilewati — %s" % (ad_id, msg))
                if any(k in (msg or "").lower()
                       for k in ("menunggu", "kuota", "habis", "limit",
                                 "tidak tersedia")):
                    return total, msg
                break               # coba muat ulang halaman
            total += pts
            fails = 0
            log("ptc: +%d poin" % pts)
    return total, ("selesai, +%d poin" % total)


# ----------------------------------------------------------- COLLECT
def do_collect(s, opts):
    """Kumpulkan bangunan yang `collect_ready` -> XP + USD.

    Terukur (5 Des 2026): `collect_ready` tambang kristal menjadi True
    pada stok >= 10 (±36 menit pada daya penuh), dan satu koleksi
    menghasilkan sekitar +3 poin (0,0003 USD) + XP. Koleksi di bawah
    threshold hanya membuang request, jadi cek dulu state-nya.
    """
    st = game_get(s, "state")
    ready = [b for b in st.get("buildings", []) if b.get("collect_ready")]
    if not ready:
        c = next((b for b in st.get("buildings", [])
                  if b.get("code") == "crystal_mine"), None)
        detail = ("kristal stok %.1f/10" % float(c.get("stock") or 0)
                  if c else "belum ada")
        log("collect: belum ada yang siap (%s)" % detail)
        return 0.0, 0.0
    log("collect: siap %s" % ", ".join(
        "%s(stok %.1f)" % (b["code"], float(b.get("stock") or 0))
        for b in ready))
    u0 = (st.get("user") or {})
    xp0, usd0 = float(u0.get("xp") or 0), float(u0.get("usd") or 0)
    r = game_post(s, "collect_all", {"scope": "all"})
    if not r.get("ok"):
        log("collect: %s" % (r.get("error") or "tidak ada yang bisa "
                                             "dikumpulkan"))
        return 0.0, 0.0
    u = r.get("user") or {}
    xp = float(u.get("xp") or 0)
    usd = float(u.get("usd") or 0)
    log("collect: +%d poin-tarik (+%.4f USD) | XP %+.1f -> %.1f | level=%s"
        % (round((usd - usd0) * 10000), usd - usd0, xp - xp0, xp,
           u.get("level")))
    return xp, usd


# --------------------------------------------------------------- REFILL
def do_refill(s, opts):
    """Isi ulang energi semua tambang (murah: cuma kayu).

    Tambang berhenti produksi saat energi habis (±13,5 jam), jadi ini
    wajib dijalankan tiap siklus agar pendapatan tidak berhenti.
    """
    r = game_post(s, "refill_all", {})
    if not r.get("ok"):
        err = (r.get("error") or "respons tidak ok").strip()
        # "sudah penuh" itu kondisi normal, bukan kegagalan.
        if "penuh" in err.lower():
            log("refill: sudah penuh (tidak perlu)")
            return 0
        log("refill: gagal — %s" % err)
        return 0
    u = r.get("user") or {}
    log("refill: energi penuh (kayu sisa %.0f)"
        % float((u.get("resources") or {}).get("wood") or 0))
    return 1


# ------------------------------------------------------------- ALOKASI
def do_alloc(s, opts):
    """Alokasikan SELURUH daya ke tambang kristal (sumber USD).

    Dua aturan terukur (5 Des 2026):
      1. Tiap alokasi wajib >= 800 daya (pool.min_power), kalau tidak
         tambangnya MATI. Dengan daya 953 hanya SATU tambang yang boleh
         menyala, dan kristal = satu-satunya yang menghasilkan USD.
         Split 800/153 -> emas hidup, kristal mati. Split 300/653 -> dua-
         duanya mati. Jadi: semua ke kristal.
      2. set_allocation TIDAK mengikuti kenaikan daya saat upgrade.
         Terukur: power=972 tapi pool_rates.crystal.power=953,95 sampai
         alokasi diset ulang. Tanpa langkah ini upgrade sia-sia.
    """
    st = game_get(s, "state")
    u = st.get("user") or {}
    power = int(u.get("power") or 0)
    alloc = u.get("allocation") or {}
    cur = int(alloc.get("crystal") or 0)
    if power < 800:
        log("alloc: daya %d < 800 (min pool) — tambang tidak akan jalan"
            % power)
        return 0
    if cur == power and int(alloc.get("gold") or 0) == 0:
        log("alloc: sudah benar (kristal %d/%d)" % (cur, power))
        return 0
    r = game_post(s, "set_allocation",
                  {"gold": 0, "crystal": power, "emerald": 0, "ruby": 0,
                   "mode": "power"})
    if r.get("ok"):
        new = (r.get("user") or {}).get("allocation") or {}
        log("alloc: daya penuh ke kristal %d -> %s (sebelumnya %s)"
            % (power, new.get("crystal"), cur))
        return 1
    log("alloc: gagal — %s" % r.get("error"))
    return 0


# -------------------------------------------------------------- UPGRADE
def do_upgrade(s, opts):
    """Naikkan level bangunan (butuh emas). Opsional: --upgrade.

    Fakta terukur (5 Des 2026):
      * SEMUA bangunan bernilai sama: +0,1 daya per emas.
        Jadi daya/emas TIDAK bisa jadi pembeda pilihan.
      * Pembedanya adalah `pool_bonus`: hanya tambang yang punya, dan
        pool_bonus ikut mengali pendapatan pool (lihat pool_rates.*.bonus).
        Tambang kristal = sumber USD yang bisa ditarik -> prioritas #1.
      * Uang masuk: 1 kristal = 3,33e-05 USD (market.prices.crystal).
    """
    if not opts.upgrade:
        return 0
    st = game_get(s, "state")
    u = st.get("user") or {}
    gold = float((u.get("resources") or {}).get("gold") or 0)
    best = None
    for b in st.get("buildings", []):
        if b.get("upgrade_remaining"):
            continue                       # sedang dibangun
        c = b.get("upgrade_cost") or {}
        g = float(c.get("gold") or 0)
        if g <= 0 or g > gold:
            continue
        power_gain = (b.get("next_power") or 0) - (b.get("power") or 0)
        bonus_gain = (float(b.get("next_pool_bonus") or 0)
                      - float(b.get("pool_bonus") or 0))
        # skor: bonus pool jauh lebih berharga daripada daya mentah,
        # karena bonus mengali seluruh pendapatan pool terus-menerus.
        score = (1000.0 * bonus_gain) + (power_gain / g if g else 0)
        if best is None or score > best[0]:
            best = (score, b, c, power_gain, bonus_gain)
    if not best:
        log("upgrade: emas tidak cukup untuk bangunan apa pun (%.0f emas)"
            % gold)
        return 0
    _, b, c, power_gain, bonus_gain = best
    r = game_post(s, "upgrade_building", {"building_id": b["id"]})
    if r.get("ok"):
        log("upgrade: %s lv%d -> lv%d (-%.0f emas, daya +%d%s)"
            % (b["code"], b["level"], (r.get("building") or {}).get(
                "level", b["level"] + 1), float(c.get("gold") or 0),
               power_gain,
               ", pool_bonus +%.1f" % bonus_gain if bonus_gain else ""))
        return 1
    log("upgrade: %s gagal — %s" % (b["code"], r.get("error")))
    return 0


# ------------------------------------------------------------- QUESTS
def do_quests(s, opts):
    st = game_get(s, "state")
    n = 0
    for q in st.get("quests", []):
        if q.get("claimable"):
            r = game_post(s, "claim_quest", {"quest": q["code"]})
            if r.get("ok"):
                n += 1
                log("quest: '%s' diklaim (hadiah %s)"
                    % (q.get("title"), json.dumps(q.get("reward"))))
            else:
                log("quest: %s gagal — %s"
                    % (q["code"], r.get("error")))
    if not n:
        log("quest: tidak ada yang siap diklaim")
    return n


# -------------------------------------------------------- DAILY GOALS
def do_goals(s, opts):
    """Target harian: klaim yang berstatus is-ready (butuh poin hari ini)."""
    r = s.get(BASE + "/dashboard/daily-goals", timeout=30)
    ready = []
    for tag in re.findall(r'<li[^>]*data-goal-id="\d+"[^>]*>', r.text):
        if "is-ready" in tag:
            m = re.search(r'data-goal-id="(\d+)"', tag)
            if m:
                ready.append(m.group(1))
    if not ready:
        # tampilkan progres saja (angka & teks bisa dipisah tag HTML)
        plain = re.sub(r'<[^>]+>', ' ', r.text)
        m = re.search(r'Hari ini\s*([\d.]+)\s*poin hari ini', plain)
        log("goals: belum ada yang siap (progress hari ini: %s poin)"
            % (m.group(1) if m else "?"))
        return 0
    n = 0
    for gid in ready:
        c = ajax_post(s, AJAX + "/daily_goals/claim.php", {"goal_id": gid},
                      BASE + "/dashboard/daily-goals")
        if c.get("success"):
            n += 1
            log("goals: target %s diklaim — %s"
                % (gid, c.get("message", "")))
        else:
            log("goals: target %s gagal — %s"
                % (gid, c.get("message", "")))
    return n


# -------------------------------------------------------- BATTLE PASS
def do_battlepass(s, opts):
    """Tugas harian (+150 XP/hari) + kumpulkan hadiah level yang terbuka."""
    v = (game_get(s, "battle_pass").get("view")) or {}
    n = 0
    for t in v.get("tasks", []):
        if t.get("status") == "ready":
            r = game_post(s, "battle_pass",
                          {"action": "claim", "task_id": t["id"]})
            if r.get("ok"):
                n += 1
                log("battlepass: tugas '%s' diklaim (+%s XP)"
                    % (t.get("title"), t.get("xp")))
            else:
                log("battlepass: tugas %s gagal — %s"
                    % (t["id"], r.get("error")))
    if int(v.get("claimable_count") or 0) > 0:
        r = game_post(s, "battle_pass", {"action": "collect", "level": 0})
        if r.get("ok"):
            n += 1
            log("battlepass: hadiah level terkumpul")
        else:
            log("battlepass: kumpul hadiah gagal — %s" % r.get("error"))
    if not n:
        prog = [(t.get("title"), t.get("progress_display"),
                 t.get("threshold_display")) for t in v.get("tasks", [])]
        log("battlepass: belum ada yang siap (tugas: %d, reset %s)"
            % (len(v.get("tasks", [])), v.get("reset_label", "?")))
    return n


# --------------------------------------------------------- EXPEDITION
def do_expedition(s, opts):
    """Kirim pasukan ke lokasi ekspedisi (kalau ada) & klaim yang selesai."""
    e = (game_get(s, "expeditions").get("expedition")) or {}
    if not e.get("enabled"):
        log("ekspedisi: tidak aktif")
        return 0
    n = 0
    # 1) klaim yang sudah kembali
    for tr in e.get("trips", []):
        st = str(tr.get("status") or tr.get("state") or "").lower()
        if st in ("ready", "done", "returned", "claimable") or tr.get(
                "can_claim"):
            tid = tr.get("id") or tr.get("exp_id")
            r = game_post(s, "expedition_claim", {"exp_id": tid})
            if r.get("ok"):
                n += 1
                log("ekspedisi: hasil diklaim (id=%s)" % tid)
            else:
                log("ekspedisi: klaim id=%s gagal — %s"
                    % (tid, r.get("error")))
    # 2) kirim kalau tidak ada perjalanan aktif & ada pasukan
    if not e.get("trips"):
        troops = [t for t in e.get("troops", [])
                  if int(t.get("qty") or t.get("quantity") or 0) > 0]
        if not troops:
            log("ekspedisi: tidak ada pasukan (latih pasukan dulu, "
                "lihat --train)")
            return n
        site = None
        for st_ in e.get("sites", []):
            if st_.get("state") not in ("empty", "open"):
                continue
            if any(int(r_.get("left") or 0) > 0
                   for r_ in st_.get("resources", [])):
                site = st_
                break
        if not site:
            log("ekspedisi: tidak ada lokasi kosong dengan stok")
            return n
        hours = max((d.get("hours") or 0) for d in e.get("durations", []))
        payload = [{"troop_id": t["troop_id"],
                    "qty": int(t.get("qty") or t.get("quantity") or 0)}
                   for t in troops]
        r = game_post(s, "expedition_send",
                      {"site_id": site["id"], "hours": hours,
                       "troops": payload})
        if r.get("ok"):
            n += 1
            log("ekspedisi: pasukan dikirim ke '%s' (%s jam)"
                % (site.get("name"), hours))
        else:
            log("ekspedisi: kirim gagal — %s" % r.get("error"))
    return n


# ---------------------------------------------------------------- TRAIN
def do_train(s, opts):
    """Latih pasukan (butuh emas). --train N = maks N pasukan."""
    want = int(opts.train or 0)
    if want <= 0:
        return 0
    st = game_get(s, "state")
    gold = float((st.get("user", {}).get("resources") or {}).get("gold") or 0)
    cat = next((t for t in st.get("troop_catalog", [])
                if t.get("code") == "warrior"), None)
    if not cat:
        log("train: katalog prajurit tidak ditemukan")
        return 0
    lv1 = cat["levels"][0]
    cost = float((lv1.get("cost") or {}).get("gold") or 100)
    reserve = 50.0                     # sisakan emas untuk keperluan lain
    afford = int(max(0.0, gold - reserve) // cost)
    qty = min(want, afford)
    if qty <= 0:
        log("train: emas kurang (ada %.0f, butuh %.0f+cadangan %.0f)"
            % (gold, cost, reserve))
        return 0
    bar = next((b for b in st.get("buildings", [])
                if b.get("code") == "barracks_infantry"), None)
    if not bar:
        log("train: barak infanteri tidak ada")
        return 0
    r = game_post(s, "train_troop",
                  {"building_id": bar["id"], "level": 1, "quantity": qty})
    if r.get("ok"):
        log("train: %d Prajurit mulai dilatih (emas %.0f -> sisa)"
            % (qty, gold - qty * cost))
        return qty
    log("train: gagal — %s" % r.get("error"))
    return 0


# ------------------------------------------------- YOUTUBE WALL (aviso.bz)
# Iklan YouTube dibayar lewat API pihak ketiga aviso.bz. Kredensialnya
# ada di halaman /dashboard/ptc (data-api-key, data-user-hash, dst) dan
# disimpan di .env, bukan di kode.
AVISO = "https://aviso.bz/api/v1"


def aviso_headers():
    return {
        "Content-Type": "application/json",
        "X-API-Key": os.environ.get("AVISO_API_KEY", "").strip(),
        "Accept-Language": "id",
        "Origin": BASE,
        "Referer": BASE + "/dashboard/ptc",
        "User-Agent": UA,
    }


def aviso_post(path, body):
    r = requests.post(AVISO + path, data=json.dumps(body),
                      headers=aviso_headers(), timeout=30)
    try:
        return r.json()
    except Exception:
        return {"error": "respons bukan JSON"}


def aviso_get(path):
    r = requests.get(AVISO + path, headers=aviso_headers(), timeout=30)
    try:
        return r.json()
    except Exception:
        return {"error": "respons bukan JSON"}


def do_youtube(s, opts):
    """Tonton iklan YouTube (jenis 'ads') -> emas. like/sub butuh akun YT."""
    key = os.environ.get("AVISO_API_KEY", "").strip()
    hsh = os.environ.get("AVISO_USER_HASH", "").strip()
    uid = os.environ.get("AVISO_USER_ID", "").strip()
    sig = os.environ.get("AVISO_USER_SIG", "").strip()
    if not key or not hsh or not sig:
        log("youtube: AVISO_* belum lengkap di .env")
        return 0
    ident = aviso_post("/youtube/tasks/identify",
                       {"hash": hsh, "ip": None, "userAgent": UA,
                        "fingerprint": None})
    if "error" in ident:
        log("youtube: identify gagal — %s" % ident.get("error"))
        return 0
    av = aviso_get("/youtube/tasks/available?hash=" + hsh)
    ads = [t for t in (av.get("ads") or [])
           if t.get("type") == "ads" and not t.get("inProgress")]
    if not ads:
        log("youtube: tidak ada iklan tersedia")
        return 0
    total = 0.0
    for t in ads[:20]:                      # pengaman: maks 20 iklan/siklus
        tid = t.get("id")
        st = aviso_post("/youtube/tasks/start", {
            "taskId": tid, "hash": hsh, "type": "ads",
            "platform": "Win32", "userId": int(uid or 0), "userSig": sig})
        if not st.get("success") or not st.get("attemptId"):
            log("youtube: task %s gagal start — %s"
                % (tid, st.get("error") or st.get("message")))
            continue
        aid = int(st["attemptId"])
        dur = max(int(st.get("duration") or 0), 1)
        aviso_post("/youtube/tasks/timer-status",
                   {"attemptId": aid, "action": "start"})
        time.sleep(dur + 1)
        aviso_post("/youtube/tasks/timer-status",
                   {"attemptId": aid, "action": "complete",
                    "watchedTime": dur + 2})
        c = aviso_post("/youtube/tasks/complete", {"attemptId": aid})
        if "earned" in c:
            total += float(c.get("earned") or 0)
            log("youtube: +%s %s"
                % (c.get("earned"), c.get("currencySymbol", "emas")))
        else:
            log("youtube: complete gagal — %s" % c)
    log("youtube: total +%s emas" % total)
    return total


# ------------------------------------------------------------ NOTIFIKASI
def tg_notify(text):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not tok or not chat:
        return
    try:
        r = requests.post(
            "https://api.telegram.org/bot%s/sendMessage" % tok,
            json={"chat_id": chat, "text": text, "parse_mode": "HTML"},
            timeout=20)
        ok = r.ok
        log("notifikasi Telegram terkirim" if ok
            else "notifikasi Telegram ditolak (%s)" % r.status_code)
        return ok
    except Exception as e:
        log("notifikasi Telegram gagal: %s" % e)
        return False


# Anti-spam: jadwal PC jalan tiap 10 menit = 144 run/hari. Kalau kirim
# tiap run, chat dibanjiri. Kirim HANYA bila ada peristiwa penting
# (poin naik / level naik / target 500) atau heartbeat per jam.
NOTIFY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           ".notify_state")
NOTIFY_HEARTBEAT = 3600


def notify_reason(before, after, dusd):
    """Alasan kirim Telegram, atau None kalau tidak ada yang layak kabar."""
    now = time.time()
    try:
        last = float(open(NOTIFY_FILE).read().strip() or 0)
    except Exception:
        last = 0.0
    wd = after.get("wd")
    if wd is not None and wd >= 500:
        return "🎯 TARGET 500 POIN — siap tarik FaucetPay $0,05!"
    if dusd:
        return "poin bertambah %+d" % round(dusd * 10000)
    if before.get("level") != after.get("level"):
        return "level naik %s → %s" % (before.get("level"), after.get("level"))
    if now - last >= NOTIFY_HEARTBEAT:
        return "heartbeat (posisi terkini)"
    return None


def mark_notified():
    try:
        open(NOTIFY_FILE, "w").write(str(time.time()))
    except Exception:
        pass


# ---------------------------------------------------------------- MAIN
FEATURES = {
    "ptc": do_ptc,
    "youtube": do_youtube,
    "collect": do_collect,
    "alloc": do_alloc,
    "refill": do_refill,
    "upgrade": do_upgrade,
    "quests": do_quests,
    "goals": do_goals,
    "battlepass": do_battlepass,
    "expedition": do_expedition,
    "train": do_train,
}

# ── PARALEL PER TUGAS (13/12/2026) ─────────────────────────────────────
# Sebelumnya SEMUA fitur jalan berurutan dalam satu siklus -> ptc/upgrade/
# game menunggu giliran. Sekarang dipecah jadi thread sendiri-sendiri;
# urutan wajib tetap dijaga di dalam tiap kelompok.
#   core : refill -> upgrade -> alloc -> collect (alloc WAJIB setelah
#          upgrade supaya daya baru terpakai) + snapshot/notifikasi
#   ptc  : ptc + youtube
#   side : quests, battlepass, expedition, train, goals
CORE_ORDER = ["refill", "upgrade", "alloc", "collect"]
SIDE_ORDER = ["quests", "battlepass", "expedition", "train", "goals"]
PTC_ORDER = ["ptc", "youtube"]


def _group_loop(tag, names, s, opts, interval):
    """Jalankan kelompok fitur berulang di thread sendiri."""
    log("[thread %s] mulai: %s (jeda %ds)" % (tag, ", ".join(names),
                                              interval))
    while True:
        for f in names:
            try:
                FEATURES[f](s, opts)
            except Exception as e:
                log("%s/%s: ERROR %s" % (tag, f, e))
        time.sleep(max(30, interval))


def start_feature_threads(feats, opts):
    """Pecah fitur non-core ke thread paralel. -> interval jeda."""
    interval = max(int(opts.loop or 0), 300)
    groups = {"ptc": [f for f in PTC_ORDER if f in feats],
              "side": [f for f in SIDE_ORDER if f in feats]}
    for tag, names in groups.items():
        if not names:
            continue
        try:
            ts = make_session()      # session TERPISAH per thread
        except SystemExit as e:
            log("[thread %s] session gagal: %s" % (tag, e))
            continue
        threading.Thread(target=_group_loop, name="ee-" + tag,
                         args=(tag, names, ts, opts, interval),
                         daemon=True).start()
    return interval


def run_once(s, feats, opts):
    before = snapshot(s)
    log(fmt_snap("SEBELUM", before))
    results = {}
    # urutan: bangun dulu (upgrade menaikkan daya), baru alokasikan daya
    # baru itu ke kristal, lalu kumpulkan, baru poin & klaim.
    # Tanpa alloc setelah upgrade, kenaikan daya tidak terpakai.
    order = ["refill", "upgrade", "alloc", "collect", "quests",
             "battlepass", "expedition", "train", "ptc", "youtube", "goals"]
    for name in order:
        if name not in feats:
            continue
        try:
            results[name] = FEATURES[name](s, opts)
        except Exception as e:
            log("%s: ERROR %s" % (name, e))
    time.sleep(1)
    after = snapshot(s)
    log(fmt_snap("SESUDAH ", after))
    dxp = (after["xp"] or 0) - (before["xp"] or 0)
    dusd = (after["usd"] or 0) - (before["usd"] or 0)
    dwd = ((after["wd"] or 0) - (before["wd"] or 0)
           if before["wd"] is not None and after["wd"] is not None else None)
    log("SELISIH: XP %+.1f | USD %+.4f | poin-tarik %s | level %s -> %s"
        % (dxp, dusd,
           ("%+d" % dwd) if dwd is not None else "?",
           before["level"], after["level"]))
    if after["wd"] is not None and after["wd"] < 500:
        log("→ menuju WD FaucetPay: kurang %d poin lagi (min 500 = $0.05)"
            % (500 - after["wd"]))
    if opts.notify:
        reason = notify_reason(before, after, dusd)
        if reason:
            sent = tg_notify(
                "🟢 <b>EarnEmpire auto</b> — %s\n"
                "Poin: %s / 500 ($%.4f)\n"
                "XP: %+.1f (total %.0f) | Level: %s → %s\n"
                "Emas: %.1f | USD: $%.4f"
                % (reason,
                   after["wd"] if after["wd"] is not None else "?",
                   (after["wd"] or 0) / 10000.0,
                   dxp, after["xp"] or 0,
                   before["level"], after["level"],
                   after.get("gold") or 0, after["usd"] or 0))
            if sent:
                mark_notified()
            else:
                log("notifikasi tidak terkirim — tidak dicatat (akan coba lagi)")
        else:
            log("notifikasi: tidak ada perubahan penting — diam (hemat chat)")
    return results


def main():
    ap = argparse.ArgumentParser(description="Auto-all EarnEmpire")
    ap.add_argument("features", nargs="*",
                    choices=sorted(FEATURES.keys()) + [],
                    help="fitur yang jalan (default: semua)")
    ap.add_argument("--loop", type=int, default=0, metavar="DETIK",
                    help="ulangi terus tiap N detik (0 = sekali jalan)")
    ap.add_argument("--train", type=int, default=0, metavar="N",
                    help="latih maks N pasukan (butuh emas; default 0)")
    ap.add_argument("--upgrade", action="store_true",
                    help="beli upgrade bangunan termurah (memakai emas)")
    ap.add_argument("--notify", action="store_true",
                    help="kirim ringkasan ke Telegram")
    opts = ap.parse_args()

    load_env()
    feats = opts.features or list(FEATURES.keys())
    s = make_session()
    log("login OK — fitur: %s" % ", ".join(feats))
    # paralel: ptc/youtube & quests/game jalan di thread sendiri-sendiri
    start_feature_threads(feats, opts)
    core = [f for f in CORE_ORDER if f in feats]
    log("thread utama (core): %s" % ", ".join(core))

    attempts = 0
    while True:
        try:
            run_once(s, core, opts)
            attempts = 0
        except Exception as e:
            # SSL/koneksi goyah jangan mematikan sesi — buat sesi baru + ulang
            attempts += 1
            log("run_once gagal (%s) — percobaan %d/3, sesi baru" %
                (str(e)[:120], attempts))
            if attempts >= 3:
                log("menyerah setelah 3 percobaan — jadwal 10 menit berikutnya "
                    "akan mengulang")
                raise
            time.sleep(20)
            s = make_session()
            log("login ulang OK")
            continue
        if not opts.loop:
            break
        log("istirahat %d detik..." % opts.loop)
        time.sleep(opts.loop)


if __name__ == "__main__":
    main()
