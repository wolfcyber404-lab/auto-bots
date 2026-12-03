#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Jadwalkan run workflow BERIKUTNYA dari dalam run sekarang (self-chain).

Kenapa: scheduled workflow (cron) di repo ini tidak pernah menimbulkan
run (event=schedule selalu 0) — kemungkinan masalah di sisi GitHub.
Sebagai gantinya, tiap run yang hampir selesai mendispatch dirinya sendiri
lewat workflow_dispatch -> jaringan 24/7 tetap putus tanpa cron.

Pengaman:
  - Lewati dispatch bila masih ada run workflow yang sama berstatus
    queued/in_progress (kecuali run ini sendiri) -> tidak menumpuk.
  - GITHUB_TOKEN (github.token) cukup untuk workflow_dispatch di repo
    yang sama (dikecualikan dari aturan "GITHUB_TOKEN tidak memicu
    workflow baru").

Pemakaian:
    python3 .github/schedule_next.py .github/workflows/<file>.yml
"""
import json
import os
import sys
import urllib.request
import urllib.error

API = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
REPO = os.environ.get("GITHUB_REPOSITORY", "")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN", "")
RUN_ID = os.environ.get("GITHUB_RUN_ID", "")

# Jeda minimum antar-run. Kalau bot gagal cepat (mis. crash di menit 1),
# dispatch segera -> loop gagal tiap ~3 menit + spam notifikasi.
# Tidur dulu sampai MIN_GAP tercapai sejak run dimulai.
MIN_GAP = int(os.environ.get("MIN_GAP_SECONDS", "600") or 600)
MAX_SLEEP = int(os.environ.get("MAX_SLEEP_SECONDS", "1200") or 1200)
STARTED_AT_FILE = os.environ.get("RUN_STARTED_AT", "/tmp/run_started_at")


def elapsed_since_start():
    """Detik sejak run dimulai, atau None kalau tidak bisa dibaca."""
    import datetime as _dt

    def parse(raw):
        raw = raw.strip()
        for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z"):
            try:
                dt = _dt.datetime.strptime(raw, fmt)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=_dt.timezone.utc)
                return (_dt.datetime.now(_dt.timezone.utc)
                        - dt).total_seconds()
            except ValueError:
                continue
        return None

    # a) file langkah awal (auto-bots menulis /tmp/run_started_at)
    try:
        el = parse(open(STARTED_AT_FILE, encoding="utf-8").read())
        if el is not None:
            return el
    except Exception:
        pass
    # b) fallback: created_at run ini dari API
    if REPO and TOKEN and RUN_ID:
        st, data = api("GET", f"/repos/{REPO}/actions/runs/{RUN_ID}")
        if st == 200 and data.get("created_at"):
            return parse(data["created_at"])
    return None


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        API + path, data=data, method=method,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "schedule-next",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw.decode(errors="replace")}


def main():
    if len(sys.argv) < 2:
        print("pakai: schedule_next.py <path workflow yml>")
        return 1
    # API GitHub hanya menerima NAMA FILE (mis. bot.yml), bukan path penuh
    wf_file = os.path.basename(sys.argv[1].strip())
    if not (REPO and TOKEN):
        print("GITHUB_REPOSITORY / token kosong — lewati")
        return 1

    # 1) ada run lain yang masih hidup untuk workflow ini?
    #    Lewati hanya bila run itu sendiri akan meng-chain (run_seconds kosong
    #    atau '0'). Run uji (run_seconds != 0) TIDAK meng-chain, jadi ia tidak
    #    boleh menghalangi dispatch — kalau dihalangi, rantai 24/7 putus.
    st, data = api("GET", f"/repos/{REPO}/actions/workflows/{wf_file}/runs"
                          f"?per_page=10")
    if st != 200:
        print(f"gagal daftar run: {st} {data}")
        return 1
    for r in data.get("workflow_runs", []):
        if str(r.get("id")) == str(RUN_ID):
            continue
        if r.get("status") not in ("queued", "in_progress", "pending",
                                   "waiting", "requested"):
            continue
        rs = str((r.get("inputs") or {}).get("run_seconds", "") or "")
        if rs in ("", "0"):
            print(f"skip: run {r['id']} ({r['status']}, run_seconds={rs!r})"
                  " -> tidak dispatch")
            return 0
        print(f"run {r['id']} ({r['status']}) adalah run uji -> tetap dispatch")

    # 2) jaga jarak minimum antar-run (anti loop gagal cepat)
    el = elapsed_since_start()
    if el is not None and el < MIN_GAP:
        nap = min(MIN_GAP - el, MAX_SLEEP)
        if nap > 0:
            print(f"run baru {el:.0f}s lalu (< {MIN_GAP}s) -> tidur {nap:.0f}s"
                  " dulu sebelum dispatch")
            import time as _time
            _time.sleep(nap)

    # 3) dispatch diri sendiri
    st, resp = api("POST", f"/repos/{REPO}/actions/workflows/{wf_file}/dispatches",
                   {"ref": os.environ.get("GITHUB_REF_NAME", "main")})
    if st in (204, 201):
        print(f"OK: run berikutnya {wf_file} dijadwalkan (HTTP {st})")
        return 0
    print(f"dispatch gagal: HTTP {st} {resp}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
