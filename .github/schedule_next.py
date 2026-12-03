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
    wf_path = sys.argv[1]
    if not (REPO and TOKEN):
        print("GITHUB_REPOSITORY / token kosong — lewati")
        return 1

    # 1) ada run lain yang masih hidup untuk workflow ini? -> jangan dispatch
    st, data = api("GET", f"/repos/{REPO}/actions/workflows/{wf_path}/runs"
                          f"?per_page=10")
    if st != 200:
        print(f"gagal daftar run: {st} {data}")
        return 1
    for r in data.get("workflow_runs", []):
        if str(r.get("id")) == str(RUN_ID):
            continue
        if r.get("status") in ("queued", "in_progress", "pending",
                               "waiting", "requested"):
            print(f"skip: run {r['id']} masih {r['status']} -> tidak dispatch")
            return 0

    # 2) dispatch diri sendiri
    st, resp = api("POST", f"/repos/{REPO}/actions/workflows/{wf_path}/dispatches",
                   {"ref": os.environ.get("GITHUB_REF_NAME", "main")})
    if st in (204, 201):
        print(f"OK: run berikutnya {wf_path} dijadwalkan (HTTP {st})")
        return 0
    print(f"dispatch gagal: HTTP {st} {resp}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
