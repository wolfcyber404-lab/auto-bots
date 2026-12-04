#!/usr/bin/env python3
"""The Crypto Taxi — auto all (thecryptotaxi.com)

Otomatisasi penuh, tanpa CLI — semua konfigurasi di bawah:
  1. appCar      — lempar telur mobil aplikasi hari ini sampai kena (USDT harian)
  2. trips       — kirim taxi jalan terus sampai kuota harian habis (10/hari,
                   tiap trip 10-15 menit, earnings masuk otomatis server-side)
  3. FREE        — buka iklan -> tunggu detiknya -> cobrar (USDT per iklan,
                   tiap iklan dibayar sekali seumur hidup per akun)
  4. missions    — klaim semua mision/logros yang done tapi belum di-claim
  5. referrals   — klaim bonus trips referidos kalau ada yang pending
  6. dealer      — klaim challenge influencer/cheap kalau sudah done
  7. auto-WD     — opsional (matikan default): wallet/withdraw saat saldo >= 10

Jalankan: python3 taxi_auto.py   (restart terus oleh run-forever.sh)
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

# ------------------------------------------------------------- config ------
# Cookie sesi dari Secret TAXI_COOKIE (repo public — tidak boleh di kode).
# Sumber: bot lokal menyimpan cookie yang sama; kalau mati, ambil ulang dari
# browser (F12 -> Application -> Cookies -> __Host-ct_s) lalu perbarui Secret.
COOKIE = os.environ.get("TAXI_COOKIE", "").strip()

# Identitas perangkat stabil (format: ct.did 32hex + fingerprint sha256 64hex)
# — dikirim di header X-CT-Device di setiap request, sama seperti localStorage.
DEVICE = ("a1b2c3d4e5f60718293a4b5c6d7e8f90."
          "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

POLL_SEC = 60            # jeda antar ronde cek state
THROW_DELAY = 1.2        # jeda antar lemparan telur appCar (detik)
MAX_THROWS = 30          # batas lemparan appCar per hari
RATE_BACKOFF = 30        # tidur saat kena 429 (rate limit)
AUTH_COOLDOWN = 300      # tidur saat sesi mati sebelum coba lagi (detik)

# Auto-withdraw: saat saldo >= 10 USDT, kirim SEMUA ke alamat BEP20 di
# bawah (fee 0.2 dipotong otomatis oleh server).
# CATATAN: situs ini on-chain ONLY — email (FaucetPay) DITOLAK server
# ("A BEP20 address starts with 0x and has 42 characters").
# Alamat = alamat deposit BEP20 milik user (diverifikasi lolos validasi
# server: probe error pindah ke 'funds', bukan 'address').
AUTO_WD = True
WD_NETWORK = "BEP20"     # BEP20 | SOL
WD_ADDRESS = "0xA565Ec5876EcA2CE4aFFD6206eEEcE6102cdaCE3"
WD_MIN = 10.0

BASE = "https://thecryptotaxi.com/api/"
HERE = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(HERE, "auto.log")


# --------------------------------------------------------------- util ------
def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{msg}]"
    # format: waktu [tag] isi — tag bebas, ikuti pola bot lain
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a") as f:
            f.write(line + "\n")
    except Exception:
        pass


class RateLimited(Exception):
    pass


class AuthLost(Exception):
    pass


def call(ep, payload=None):
    """POST /api/<ep> — lempar exception RateLimited/AuthLost/ServerErr."""
    req = urllib.request.Request(
        BASE + ep,
        data=json.dumps(payload if payload is not None else {}).encode(),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-CT": "1",
            "X-CT-Lang": "en",
            "X-CT-Device": DEVICE,
            "Cookie": COOKIE,
            "User-Agent": UA,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            data = json.loads(raw or b"{}")
        except Exception:
            data = {}
        err = data.get("error") or {}
        code = err.get("code") or ("http_%s" % e.code)
        if e.code == 429 or code == "rate":
            raise RateLimited(err.get("message", "rate limited"))
        if code == "auth":
            raise AuthLost(err.get("message", "sesi habis"))
        raise RuntimeError(f"{ep}: {code} — {err.get('message') or raw[:200]!r}")
    data = json.loads(raw or b"{}")
    err = data.get("error")
    if err:
        code = err.get("code", "server")
        if code == "auth":
            raise AuthLost(err.get("message", "sesi habis"))
        if code == "rate":
            raise RateLimited(err.get("message", "rate limited"))
        raise RuntimeError(f"{ep}: {code} — {err.get('message')}")
    return data


# ----------------------------------------------------------- aksi-aksi -----
def do_appcar(state, noted):
    ac = state.get("appCar") or {}
    if not ac.get("available") or ac.get("rewarded"):
        return
    log("[appcar] mobil aplikasi lewat — lempar telur!")
    for i in range(1, MAX_THROWS + 1):
        try:
            r = call("appcar/throw")
        except RateLimited:
            log("[appcar] rate limit — tunggu %ds" % RATE_BACKOFF)
            time.sleep(RATE_BACKOFF)
            continue
        if r.get("reward"):
            log(f"[appcar] KENA! +{r['reward']} USDT (lemparan ke-{r.get('throws')})")
            return
        time.sleep(THROW_DELAY)
    log("[appcar] habis %d lemparan belum kena — coba lagi ronde berikutnya" % MAX_THROWS)


def do_trips(state, noted):
    for car in state.get("myCars") or []:
        if not car.get("isMine"):
            continue
        q = car.get("quota") or {}
        if car.get("trip"):
            continue
        if car.get("broken") or car.get("block") or not car.get("canDrive"):
            blk = (car.get("block") or {}).get("code")
            if blk and noted.get("block:" + car["id"]) != blk:
                noted["block:" + car["id"]] = blk
                log(f"[trip] {car['name']} terblokir: {blk}")
            continue
        if q.get("left", 0) <= 0:
            if noted.get("quota:" + car["id"]) != q.get("used"):
                noted["quota:" + car["id"]] = q.get("used")
                log(f"[trip] {car['name']} kuota hari ini habis ({q.get('used')}/{q.get('limit')}) — reset 00:00 UTC")
            continue
        r = call("trips/start", {"carId": car["id"]})
        t = r.get("trip") or {}
        mins = round((t.get("endsAt", 0) - t.get("startedAt", 0)) / 60000)
        log(f"[trip] {car['name']} berangkat — ~{mins} menit, earning ~{t.get('earning')} USDT (sisa kuota {q.get('left') - 1})")
        noted.pop("quota:" + car["id"], None)


def do_free(state, noted):
    d = call("free")
    pend = d.get("pending")
    now = int(time.time() * 1000)
    if pend:
        if now >= pend.get("endsAt", 0):
            r = call("free/claim", {"visitId": pend["visitId"]})
            log(f"[free] cobrar iklan -> +{r.get('reward')} USDT")
            noted.pop("free:wait", None)
        else:
            if noted.get("free:wait") != pend.get("linkId"):
                noted["free:wait"] = pend.get("linkId")
                s = round((pend["endsAt"] - now) / 1000)
                log(f"[free] tunggu {s}s iklan selesai lalu cobrar")
        return
    for l in d.get("links") or []:
        if not l.get("done"):
            call("free/start", {"linkId": l["id"]})
            log(f"[free] buka iklan '{l['title']}' — tunggu {l['seconds']}s, reward {l['reward']} USDT")
            noted.pop("free:wait", None)
            return
    if noted.get("free:done") != len(d.get("links") or []):
        noted["free:done"] = len(d.get("links") or [])
        log(f"[free] semua {len(d.get('links') or [])} iklan sudah dibayar (menunggu iklan baru dari pemilik)")


def do_missions(state, noted):
    d = call("missions")
    for grp in ("daily", "achievements"):
        for m in d.get(grp) or []:
            if m.get("done") and not m.get("claimed") and m.get("reward"):
                r = call("missions/claim", {"id": m["id"]})
                rw = m["reward"]
                log(f"[mission] klaim '{m['id']}' -> +{rw.get('amount')} {rw.get('cur')}")
    if d.get("claimable"):
        # ada yang done tapi reward-nya null (mis. telegram) — catat sekali
        key = "mis:" + str(d.get("resetsAt"))
        if noted.get(key) != d.get("claimable"):
            noted[key] = d.get("claimable")
            log(f"[mission] {d.get('claimable')} klaim tersedia (yang tanpa reward dilewati)")


def do_referrals(state, noted):
    if (state.get("referralPending") or 0) <= 0:
        return
    cars = [c for c in state.get("myCars") or [] if c.get("isMine")]
    if not cars:
        return
    r = call("referrals/claim", {"carId": cars[0]["id"]})
    log(f"[referral] bonus trips referidos diklaim di {cars[0]['name']}: {r}")


def do_dealer(state, noted):
    d = call("dealer")
    for key, ep, label in (("influencer", "dealer/influencer", "Taxi Influencer"),
                           ("cheap", "dealer/cheap", "challenge murah")):
        c = d.get(key)
        if not c:
            continue
        if c.get("done") and not c.get("claimed") and not c.get("owned"):
            r = call(ep)
            log(f"[dealer] klaim {label}: {r}")


def do_withdraw(state):
    if not AUTO_WD or not WD_ADDRESS:
        return
    usdt = (state.get("balances") or {}).get("usdt", 0)
    if usdt < WD_MIN:
        return
    # presisi 4 desimal — sama dengan tombol "Máx" di web (USDT 4 dp)
    amount = round(usdt, 4)
    r = call("wallet/withdraw", {"network": WD_NETWORK, "address": WD_ADDRESS,
                                 "amount": amount})
    log(f"[WD] withdraw {amount} USDT via {WD_NETWORK} -> {WD_ADDRESS} : {r}")


# --------------------------------------------------------------- main ------
def main():
    log("=" * 60)
    if not COOKIE:
        log("[AUTH] TAXI_COOKIE kosong — isi di Settings > Secrets lalu dispatch ulang")
        sys.exit(1)
    log("taxi_auto dimulai | akun thecryptotaxi.com | auto-WD: %s" % ("ON" if AUTO_WD else "OFF"))
    noted = {}
    saldo_logged = None
    auth_fails = 0
    while True:
        try:
            st = call("state")
            auth_fails = 0
            bal = st.get("balances") or {}
            if saldo_logged is None:
                saldo_logged = bal.get("usdt", 0)
                log(f"saldo awal: {bal.get('usdt')} USDT | efektivo {bal.get('efectivo')}")
            elif bal.get("usdt") != saldo_logged:
                # format sengaja sama dengan bot lain: "saldo A -> B"
                # (langkah Ringkas saldo di workflow membaca regex ini)
                log(f"saldo {saldo_logged} -> {bal.get('usdt')} USDT")
                saldo_logged = bal.get("usdt")

            do_appcar(st, noted)
            do_trips(st, noted)
            do_free(st, noted)
            do_missions(st, noted)
            do_referrals(st, noted)
            do_dealer(st, noted)
            do_withdraw(st)

        except RateLimited as e:
            log(f"[rate] {e} — tidur {RATE_BACKOFF}s")
            time.sleep(RATE_BACKOFF)
            continue
        except AuthLost as e:
            auth_fails += 1
            log(f"[AUTH] sesi habis ({auth_fails}/3): {e} — cookie mati, "
                f"perbarui secret TAXI_COOKIE; coba lagi dalam {AUTH_COOLDOWN}s")
            if auth_fails >= 3:
                log("[AUTH] 3x berturut-turut gagal — berhenti supaya run terlihat GAGAL di Actions")
                sys.exit(3)
            time.sleep(AUTH_COOLDOWN)
            continue
        except Exception as e:
            log(f"[ERROR] {e}")
            time.sleep(POLL_SEC)
            continue

        time.sleep(POLL_SEC)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("dihentikan manual")
        sys.exit(0)
