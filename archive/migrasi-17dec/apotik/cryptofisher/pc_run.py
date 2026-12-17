# -*- coding: utf-8 -*-
"""pc_run.py — driver CryptoFisher untuk PC (APOTIK), pengganti GitHub Actions.

Replika langkah di .github/workflows/cryptofisher.yml:
  1. siapkan config  (cookie valid? kalau tidak -> auto-login cf_login.py)
  2. balance sebelum sesi
  3. jalankan bot dengan auto-stop RUN_DURATION + heartbeat Telegram
  4. balance sesudah sesi
  5. notifikasi Telegram
  6. cek tanda banned

Jadwal: Task Scheduler Windows memanggil skrip ini (lihat cf-pc.bat).
Ada lock file supaya dua jadwal tak pernah menimpa sesi yang masih jalan.

Env: semua rahasia dibaca dari file env (bukan dari kode).
     Lihat cf-pc.bat — di situ LETAK_FILE_ENV ditentukan.
"""
import json
import os
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
GITHUB_PY = os.path.join(REPO, ".github")

BASE = "https://cryptofisher.online"
DEFAULT_DURATION = 19500          # 5j25m — sama dengan workflow
HEARTBEAT_SECONDS = 999999  # heartbeat individual DIMATIKAN — status via BotStatus-All


def load_env_file(path=None):
    """Muat KEY=VALUE dari file env (rahasia TIDAK ada di kode).

    Baris '#' = komentar. Nilai boleh mengandung '=' (mis. cookie
    PHPSESSID=...); hanya pemisah PERTAMA yang dipakai.
    """
    path = path or os.environ.get("CF_ENV_FILE") or os.path.join(
        os.environ.get("USERPROFILE", os.path.expanduser("~")),
        ".secrets", "cryptofisher.env")
    if not os.path.exists(path):
        log("file env tidak ada: %s" % path)
        return 0
    n = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip()
            if k:
                os.environ.setdefault(k, v)   # env eksplisit tetap menang
                n += 1
    log("env dimuat: %d kunci dari %s" % (n, path))
    return n



def log(msg):
    print("[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg), flush=True)


# --------------------------------------------------------------- lock
def acquire_lock():
    """Kembalikan path lock, atau None kalau sesi lain masih berjalan."""
    lock = os.path.join(os.environ.get("TEMP", REPO), "cf_pc.lock")
    if os.path.exists(lock):
        try:
            with open(lock) as f:
                pid = int(f.read().strip() or 0)
            # cek proses masih hidup (Windows: tasklist)
            if pid:
                out = subprocess.run(
                    ["tasklist", "/FI", "PID eq %d" % pid],
                    capture_output=True, text=True, timeout=30)
                if str(pid) in out.stdout and "python" in out.stdout.lower():
                    log("sesi lain masih jalan (pid %d) — keluar" % pid)
                    return None
        except Exception:
            pass
        log("lock lama basi dibuang")
    with open(lock, "w") as f:
        f.write(str(os.getpid()))
    return lock


def release_lock(lock):
    try:
        if lock and os.path.exists(lock):
            os.remove(lock)
    except Exception:
        pass


# ------------------------------------------------------- 1. config + cookie
def prepare_config():
    """Sama dengan langkah 'Siapkan config' di workflow."""
    import requests

    path = os.path.join(HERE, "cf_pro_config.json")
    cfg = json.load(open(path, encoding="utf-8"))
    cookie = (os.environ.get("CRYPTOFISHER_COOKIE") or "").strip()
    if os.environ.get("FAUCETPAY_EMAIL"):
        cfg["wd_email"] = os.environ["FAUCETPAY_EMAIL"]

    def valid(ck):
        if not ck:
            return False
        hdr = {"X-Requested-With": "XMLHttpRequest",
               "Referer": BASE + "/",
               "User-Agent": cfg.get("user_agent", "Mozilla/5.0")}
        hdr["Cookie"] = ck if "=" in ck else "PHPSESSID=%s" % ck
        for _try in range(3):
            try:
                r = requests.get(BASE + "/ajax.php?action=get_state",
                                 headers=hdr, timeout=30)
                return r.json().get("success") is True
            except Exception:
                if _try < 2:
                    time.sleep(5)
        return False

    if valid(cookie):
        log("cookie masih VALID — auto-login tidak perlu")
    else:
        log("cookie kedaluwarsa -> jalankan auto-login (cf_login.py)")
        env = dict(os.environ)
        new = ""
        for attempt in (1, 2):
            try:
                out = subprocess.run(
                    [sys.executable, os.path.join(HERE, "cf_login.py")],
                    capture_output=True, text=True, timeout=2400, env=env)
            except subprocess.TimeoutExpired:
                log("auto-login timeout")
                out = None
            log("--- auto-login percobaan %d/2 ---" % attempt)
            if out:
                sys.stdout.write(out.stdout[-3000:])
                if out.stderr:
                    sys.stderr.write(out.stderr[-1000:])
                lines = [l.strip() for l in out.stdout.splitlines()
                         if l.strip().startswith("PHPSESSID=")]
                new = lines[-1].split("=", 1)[1] if lines else ""
                if new and valid(new):
                    break
            new = ""
            if attempt == 1:
                log("percobaan 1 gagal -> ulangi dengan sesi baru")
        if new:
            cookie = new
            log("cookie BARU terverifikasi — auto-login SUKSES")
        else:
            log("auto-login gagal -> pakai cookie lama")

    if not cookie.strip():
        raise SystemExit("cookie kosong — isi CRYPTOFISHER_COOKIE di file env")

    cfg["cookie"] = cookie
    json.dump(cfg, open(path, "w", encoding="utf-8"),
              indent=2, ensure_ascii=False)
    # balances.py membaca cookie dari env, bukan dari config
    os.environ["CRYPTOFISHER_COOKIE"] = cookie
    log("config siap")
    return cookie


# ------------------------------------------------------------- 2. helpers
def run_helper(name, *args, ok_rc=(0,)):
    """Jalankan .github/<name>; jangan pernah menjatuhkan sesi."""
    script = os.path.join(GITHUB_PY, name)
    if not os.path.exists(script):
        log("helper %s tidak ada — lewati" % name)
        return None
    try:
        p = subprocess.run([sys.executable, script, *args],
                           capture_output=True, text=True, timeout=180)
        sys.stdout.write(p.stdout[-2000:])
        if p.stderr:
            sys.stderr.write(p.stderr[-1000:])
        return p.returncode
    except Exception as e:
        log("%s gagal: %s" % (name, e))
        return None


# --------------------------------------------------------------- 3. bot
def run_bot(duration, bot_log):
    """Jalankan cryptofisher_pro.py + heartbeat; -> exit code bot."""
    stop = threading.Event()

    def heartbeat():
        while not stop.wait(HEARTBEAT_SECONDS):
            run_helper("notify.py", "--heartbeat")

    t = threading.Thread(target=heartbeat, daemon=True)
    t.start()
    log("heartbeat Telegram tiap %ds" % HEARTBEAT_SECONDS)

    env = dict(os.environ)
    env["RUN_DURATION"] = str(duration)
    env["HEARTBEAT_LOG"] = bot_log
    rc = 0
    with open(bot_log, "w", encoding="utf-8", errors="replace") as f:
        proc = subprocess.Popen(
            [sys.executable, "-u", "cryptofisher_pro.py"],
            cwd=HERE, stdout=f, stderr=subprocess.STDOUT, env=env)
        try:
            rc = proc.wait(timeout=duration)
        except subprocess.TimeoutExpired:
            log("auto-stop %ds tercapai — matikan bot" % duration)
            try:
                proc.send_signal(signal.SIGTERM)
            except Exception:
                pass
            try:
                proc.wait(timeout=30)
            except Exception:
                proc.kill()
            rc = 124          # auto-stop = normal, seperti `timeout` di Linux
    stop.set()
    t.join(timeout=5)
    log("bot selesai (rc=%s)" % rc)
    return rc


# ---------------------------------------------------------------- main
def main():
    load_env_file()
    duration = int(os.environ.get("RUN_DURATION") or DEFAULT_DURATION)
    bot_log = os.environ.get(
        "HEARTBEAT_LOG",
        os.path.join(os.environ.get("TEMP", REPO), "cf_bot.log"))

    lock = acquire_lock()
    if lock is None:
        return 0

    try:
        # env dasar untuk notify.py / balances.py
        os.environ.setdefault("BAL_SITE", "cryptofisher")
        os.environ.setdefault("BALANCES_FILE",
                              os.path.join(os.environ.get("TEMP", REPO),
                                           "cf_balances.json"))
        os.environ.setdefault("RUN_STARTED_AT",
                              os.path.join(os.environ.get("TEMP", REPO),
                                           "cf_started_at"))
        os.environ.setdefault("BOT_NAME", "CryptoFisher")
        os.environ.setdefault("NOTIFY_ON_SUCCESS", "true")
        os.environ.setdefault("RUN_URL", "")
        with open(os.environ["RUN_STARTED_AT"], "w") as f:
            f.write(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))

        prepare_config()

        run_helper("balances.py", "before")

        rc = run_bot(duration, bot_log)

        run_helper("balances.py", "after")

        # tanda banned?
        ban = os.environ.get("CF_BANNED_FILE", "")
        if ban and os.path.exists(ban):
            log("akun ditandai banned: %s" % ban)
            run_helper("ban_off.py", open(ban).read().strip())

        os.environ["JOB_STATUS"] = "success" if rc in (0, 124) else "failure"
        run_helper("notify.py")
        log("sesi selesai (rc=%s)" % rc)
        return 0 if rc in (0, 124) else rc
    finally:
        release_lock(lock)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        import traceback
        traceback.print_exc()
        os.environ["JOB_STATUS"] = "failure"
        try:
            run_helper("notify.py")
        except Exception:
            pass
        raise SystemExit(1)
