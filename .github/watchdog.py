#!/usr/bin/env python3
"""Watchdog eksternal untuk bot GitHub Actions — berjalan di CircleCI.

Kenapa di CircleCI (di LUAR GitHub): self-chain dan chain_guard
GitHub ikut mati kalau GitHub-nya sendiri bermasalah (cron mati,
workflow rusak, concurrency macet, dsb). Watchdog ini tetap jalan
dari luar dan bisa mendeteksi lalu dispatch ulang dari luar.

Peran:
  1. Untuk tiap workflow bot aktif: cek run terbaru di GitHub.
  2. Kalau tak ada run baru >= STALE_HOURS jam (dan tidak ada yang
     sedang berjalan) -> dispatch ulang + peringatan Telegram.
     (chain_guard di GitHub memakai 7 jam; 9 jam = cadangan luar
     yang tidak berebut dengan GitHub.)
  3. Sekali sehari (jam 00 UTC) -> ringkasan sehat via Telegram.
  4. Workflow yang dimatikan (chain_disable.txt / file hilang
     karena banned) -> dilewati, TANPA dispatch.

Environment (diisi di CircleCI Project Settings -> Env Variables):
  GH_PAT        - GitHub PAT (scope repo auto-bots, Actions rw)
  TG_TOKEN      - token bot Telegram
  TG_CHAT_ID    - chat id penerima notifikasi
  STALE_HOURS   - opsional, ambang basi (default 9)
  WATCHDOG_DRY  - "1" = uji lokal: jangan dispatch / jangan kirim TG
  WATCHDOG_INTRO / WATCHDOG_TRIGGER - diisi otomatis config CircleCI

Rahasia: skrip ini TIDAK PERNAH mencetak nilai env ke log.
"""
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone

REPO = "wolfcyber404-lab/auto-bots"
# catatan 05 Des: cryptofisher.yml DIHAPUS dari pantauan — bot itu sudah
# dipindah ke PC APOTIK (Task Scheduler CryptoFisher-PC), bukan GitHub.
# catatan 06 Des: buxy.yml DIHAPUS — akun buxy.top diblokir situs
# (Account blocked: bots/autoclickers, Rules 8.10 & 14.1).
BOTS = ["scrapper.yml", "gingerfaucet.yml",
        "taxi.yml", "catraid.yml"]
DISABLE_FILE = ".github/chain_disable.txt"
STALE_HOURS = float(os.environ.get("STALE_HOURS", "9"))
GH_PAT = os.environ.get("GH_PAT", "").strip()
TG_TOKEN = os.environ.get("TG_TOKEN", "").strip()
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()


def gh(method, path, body=None):
    """API GitHub. -> (status, json|None)."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        "https://api.github.com" + path, data=data, method=method,
        headers={
            "Authorization": "Bearer " + GH_PAT,
            "Accept": "application/vnd.github+json",
            "User-Agent": "circleci-watchdog",
            "Content-Type": "application/json",
        })
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
        return r.status, (json.loads(raw) if raw else None)


def tg(text):
    """Kirim pesan Telegram. -> status HTTP."""
    url = "https://api.telegram.org/bot%s/sendMessage" % TG_TOKEN
    data = json.dumps({"chat_id": TG_CHAT_ID, "text": text}).encode()
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status


def read_disabled():
    """Workflow yang dimatikan manual: .github/chain_disable.txt.

    Satu nama file per baris; '#' = komentar. Format yang sama
    dengan yang dipakai schedule_next.py (single source of truth).
    """
    out = set()
    try:
        with open(DISABLE_FILE, encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#"):
                    out.add(s)
    except FileNotFoundError:
        pass
    return out


def age_hours(iso):
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - t).total_seconds() / 3600.0


def fmt_age(h):
    s = ("%.1f" % h).replace(".", ",")
    return s + "j" if h >= 1 else "%dm" % int(h * 60)


def env_status():
    """Boolean saja — TIDAK PERNAH mencetak nilai rahasia."""
    return "GH_PAT=%s | TG_TOKEN=%s | TG_CHAT_ID=%s" % tuple(
        "ada" if v else "KOSONG" for v in (GH_PAT, TG_TOKEN, TG_CHAT_ID))


def main():
    dry = os.environ.get("WATCHDOG_DRY") == "1"
    intro = os.environ.get("WATCHDOG_INTRO", "").lower() == "true"
    status = env_status()
    print("diagnosa env: " + status)

    # Rahasia belum terisi: laporkan dulu ke Telegram (kalau TG sudah ada)
    # supaya kegagalan ini terlihat tanpa harus membuka log CircleCI.
    if not GH_PAT:
        if TG_TOKEN and TG_CHAT_ID and not dry:
            try:
                tg("⚠️ Watchdog CircleCI belum bisa jalan\n"
                   "Variabel: %s\n"
                   "Isi di Project Settings -> Environment Variables: "
                   "GH_PAT, TG_TOKEN, TG_CHAT_ID." % status)
                print("TG> diagnosa kekurangan variabel terkirim")
            except Exception as e:
                print("kirim TG gagal: %s" % str(e)[:80])
        raise SystemExit("GH_PAT kosong — isi Environment Variables CircleCI")

    disabled = read_disabled()
    healthy, fixed, skipped, errors = [], [], [], []

    for wf in BOTS:
        name = wf[:-4]  # buang .yml
        if wf in disabled:
            skipped.append(name + " (chain_disable)")
            print("SKIP %s: dimatikan di chain_disable.txt" % wf)
            continue
        try:
            st, data = gh(
                "GET", "/repos/%s/actions/workflows/%s/runs?per_page=1"
                % (REPO, wf))
        except Exception as e:
            errors.append("%s: %s" % (name, str(e)[:100]))
            continue
        if st == 404:
            # file workflow hilang dari repo -> kemungkinan banned dan
            # dihapus ban_off.py; lewati tanpa dispatch (dan tanpa error)
            skipped.append(name + " (file hilang)")
            print("SKIP %s: workflow tak ada di GitHub (dihapus/banned?)" % wf)
            continue
        if st != 200:
            errors.append("%s: GitHub API HTTP %s" % (name, st))
            continue

        runs = (data or {}).get("workflow_runs") or []
        if runs:
            r0 = runs[0]
            status = r0.get("status") or ""
            age = age_hours(r0["created_at"])
            berjalan = status in ("in_progress", "queued", "waiting",
                                  "requested", "pending")
            stale = (not berjalan) and age >= STALE_HOURS
            if berjalan:
                keterangan = "berjalan %s" % fmt_age(age)
            else:
                keterangan = "run terakhir %s lalu (%s)" % (
                    fmt_age(age), status)
        else:
            stale, berjalan, age = True, False, None
            keterangan = "belum pernah ada run"

        if not stale:
            healthy.append("%s: %s" % (name, keterangan))
            print("OK %s: %s" % (wf, keterangan))
            continue

        # ---- PULIHKAN: dispatch ulang dari luar GitHub ----
        line = "🚨 Watchdog CircleCI: %s %s -> dispatch ulang" % (
            name, keterangan)
        print(line)
        if dry:
            fixed.append(line + "  [DRY_RUN]")
            continue
        st2, err = None, ""
        try:
            st2, _ = gh("POST",
                        "/repos/%s/actions/workflows/%s/dispatches"
                        % (REPO, wf),
                        {"ref": "main"})
        except Exception as e:
            err = str(e)[:90]
        if st2 == 204:
            fixed.append("%s\nhttps://github.com/%s/actions/workflows/%s"
                         % (line, REPO, wf))
        else:
            errors.append("%s: dispatch gagal (%s)" % (
                name, err or "HTTP %s" % st2))

    # ---------- pesan Telegram ----------
    msgs = []
    if intro:
        msgs.append(
            "🟢 Watchdog CircleCI AKTIF — memantau %s\n"
            "Ambang basi: %g jam | jadwal: cron 23 */4 * * * UTC\n"
            "Peran: cadangan LUAR GitHub (self-chain + chain_guard)\n"
            "Variabel: %s"
            % (", ".join(w[:-4] for w in BOTS), STALE_HOURS, status))
    if fixed:
        msgs.append("\n\n".join(fixed))
    if errors:
        msgs.append("⚠️ Watchdog CircleCI error:\n- " + "\n- ".join(errors))
    # ringkasan harian sekali sehari (jam 00 UTC = slot jadwal 23 */4)
    if datetime.now(timezone.utc).hour == 0 and not fixed:
        msgs.append(
            "🟢 Watchdog CircleCI harian: %d/%d bot sehat\n%s%s"
            % (len(healthy), len(BOTS), "\n".join(healthy),
               ("\nDilewati: " + ", ".join(skipped)) if skipped else ""))

    for m in msgs:
        print("TG>", m.replace("\n", " | ")[:300])
        if dry:
            continue
        try:
            tg(m)
        except Exception as e:
            errors.append("kirim Telegram gagal: %s" % str(e)[:80])

    print("ringkas: sehat=%d dipulihkan=%d dilewati=%d error=%d dry=%s"
          % (len(healthy), len(fixed), len(skipped), len(errors), dry))
    if errors and not dry:
        sys.exit(1)


if __name__ == "__main__":
    main()
