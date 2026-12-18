#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trawl_upstream_update.py — cek + update TRAWL dari github.com/germondai/trawl.

Cara kerja:
1. Ambil digest image ghcr.io/germondai/trawl:latest terbaru (GHCR).
2. Bandingkan dengan image yang terpasang di PC APOTIK (via SSH/WSL).
3. Kalau beda -> jalankan /root/trawl_update_wsl.sh di WSL APOTIK:
   pull image baru, recreate container, verify; kalau gagal -> rollback
   otomatis ke image lama.
4. Laporan 1 baris (atau detail kalau ada update/rollback).

Dijalankan otomatis tiap hari oleh automation OpenCode.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

REPO = "germondai/trawl"
IMAGE = "ghcr.io/germondai/trawl:latest"
SSH_HOST = "sshuser@100.101.212.68"
STATE_F = "/root/trawl_upstream_state.json"
WSL_SCRIPT_LOCAL = "/root/trawl_update_wsl.sh"
WSL_SCRIPT_REMOTE_WIN = "C:/Users/sshuser/trawl_update_wsl.sh"
WSL_SCRIPT_REMOTE = "/mnt/c/Users/sshuser/trawl_update_wsl.sh"
SSHPASS = "VpsHp2026!"


def ghcr_digest():
    """Digest manifest :latest di GHCR (anonim)."""
    tok_req = urllib.request.Request(
        "https://ghcr.io/token?scope=repository:%s:pull&service=ghcr.io" % REPO)
    with urllib.request.urlopen(tok_req, timeout=30) as r:
        token = json.load(r)["token"]
    req = urllib.request.Request(
        "https://ghcr.io/v2/%s/manifests/latest" % REPO,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": ", ".join([
                "application/vnd.oci.image.index.v1+json",
                "application/vnd.oci.image.manifest.v1+json",
                "application/vnd.docker.distribution.manifest.list.v2+json",
                "application/vnd.docker.distribution.manifest.v2+json"]),
        })
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.headers.get("Docker-Content-Digest", "")


def wsl(cmd, timeout=60):
    """Jalankan perintah di WSL APOTIK via ssh -> wsl --exec."""
    env = dict(os.environ, SSHPASS=SSHPASS)
    full = ["/usr/bin/sshpass", "-e", "ssh",
            "-o", "StrictHostKeyChecking=no", "-o", "ConnectTimeout=25",
            SSH_HOST,
            "wsl.exe -d Ubuntu -u root --exec " + cmd]
    p = subprocess.run(full, capture_output=True, text=True,
                       timeout=timeout, env=env)
    out = (p.stdout or "") + (p.stderr or "")
    # buang warning ssh
    return "\n".join(l for l in out.splitlines()
                     if "WARNING" not in l and "post-quantum" not in l
                     and "store now" not in l and "upgraded" not in l)


def local_digest():
    # Bandingkan RepoDigest (bukan .Id) -> sama dgn digest manifest GHCR
    out = wsl("docker inspect -f %s %s" %
              ("'{{index .RepoDigests 0}}'", IMAGE), timeout=60)
    m = re.search(r"sha256:[0-9a-f]{64}", out)
    return m.group(0) if m else ""


def upload_script():
    env = dict(os.environ, SSHPASS=SSHPASS)
    subprocess.run(["/usr/bin/sshpass", "-e", "scp",
                    "-o", "StrictHostKeyChecking=no",
                    WSL_SCRIPT_LOCAL, SSH_HOST + ":" + WSL_SCRIPT_REMOTE_WIN],
                   capture_output=True, timeout=60, env=env)
    # salin dari /mnt/c ke /root di WSL
    # WSL cold-start di APOTIK bisa ±35 dtk -> beri napas
    wsl("cp %s /root/trawl_update_wsl.sh" % WSL_SCRIPT_REMOTE, timeout=120)
    wsl("chmod +x /root/trawl_update_wsl.sh", timeout=120)
    # pastikan key vision tersimpan sbg fallback di WSL
    return True


def main():
    t0 = time.time()
    try:
        up = ghcr_digest()
    except Exception as e:
        print("GAGAL cek upstream: %s" % e)
        return 1
    if not up:
        print("GAGAL: digest upstream kosong")
        return 1

    loc = local_digest()
    try:
        st = json.load(open(STATE_F))
    except Exception:
        st = {}
    last = st.get("digest", "")

    if loc and loc == up:
        print("TRAWL sudah terbaru (%s)" % up[:19])
        return 0

    print("UPDATE: lokal=%s upstream=%s" % (loc[:19] or "?", up[:19]))
    upload_script()
    out = wsl("sh /root/trawl_update_wsl.sh", timeout=900)
    print(out.strip()[-1500:])

    # verifikasi API setelah update
    time.sleep(5)
    try:
        req = urllib.request.Request("http://127.0.0.1:8191/sessions")
        # lewat SSH lokal ke APOTIK (port 8191 hanya di mesin itu)
        probe = wsl("curl -s -m 10 http://127.0.0.1:8191/sessions", timeout=30)
        api_ok = probe.strip().startswith("{")
    except Exception:
        api_ok = False

    new_loc = local_digest()
    updated = new_loc and new_loc == up
    json.dump({"digest": new_loc or up, "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "old": loc, "new": up, "api_ok": api_ok},
              open(STATE_F, "w"), indent=1)

    if "rollback" in out:
        print("RESULT: UPDATE GAGAL -> rollback ke image lama (TRAWL tetap jalan)")
        return 2
    if updated and api_ok:
        print("RESULT: TRAWL TERUPDATE %s -> %s (%.0f dtk), API OK" %
              (loc[:19] or "?", up[:19], time.time() - t0))
        return 0
    print("RESULT: update terpasang tapi API belum terverifikasi")
    return 3


if __name__ == "__main__":
    sys.exit(main())
