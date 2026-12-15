#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trawl_github_sync.py — push semua script TRAWL ke GitHub (repo auto-bots).

Dijalankan otomatis tiap hari oleh automation OpenCode (03:00 WIB).
Stdlib saja. File: /root/*trawl*.{py,ps1,sh,bat} -> repo path trawl/<nama>.
Hanya commit file yang isinya BERUBAH (bandingkan sha blob GitHub).
"""
import base64
import glob
import json
import os
import re
import sys
import time
import urllib.request

REPO = "wolfcyber404-lab/auto-bots"
PREFIX = "trawl"
PAT_F = os.path.expanduser("~/.gh_pat")
ROOT = "/root"
EXTS = (".py", ".ps1", ".sh", ".bat")
# file debug/probe lama & duplikat subfolder tidak ikut
SKIP = re.compile(r"(probe|dbg|test|_inspect|xfer/|ecm/|wheelofgold/|bitf_|"
                  r"sl_|ss_|ce_|mf_|fp_|catraid_|mcw_|crinf_|fj_)", re.I)
# pola rahasia -> file tidak boleh ikut
RAHASIA = re.compile(
    r"AAGl[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY|password\s*=\s*[\"'][^\"']{6,}")


def api(method, path, body=None):
    req = urllib.request.Request(
        "https://api.github.com" + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": "Bearer " + PAT,
                 "Accept": "application/vnd.github+json",
                 "User-Agent": "trawl-sync"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, {}


def kumpulkan():
    files = []
    for ext in EXTS:
        for f in sorted(glob.glob(os.path.join(ROOT, "*" + ext))):
            name = os.path.basename(f)
            if not re.search(r"trawl", name, re.I):
                continue
            if SKIP.search(name):
                continue
            try:
                data = open(f, "rb").read()
            except Exception as e:
                print("  lewati %s (%s)" % (name, e))
                continue
            if RAHASIA.search(data.decode("utf-8", "replace")):
                print("  LEBIHAT rahasia -> %s TIDAK dipush" % name)
                continue
            files.append((name, data))
    return files


def main():
    global PAT
    PAT = open(PAT_F).read().strip()
    # daftar isi folder trawl di repo
    st, cur = api("GET", "/repos/%s/contents/%s" % (REPO, PREFIX))
    existing = {}
    if st == 200 and isinstance(cur, list):
        for x in cur:
            existing[x["name"]] = x["sha"]
    elif st != 404:
        print("GAGAL list folder %s: %s" % (PREFIX, st))
        return 1

    files = kumpulkan()
    print("%d file trawl ditemukan" % len(files))
    sama = ubah = gagal = 0
    for name, data in files:
        sha = existing.get(name)
        blob = None
        if sha:
            st, meta = api("GET",
                           "/repos/%s/git/blobs/%s" % (REPO, sha))
            if st == 200:
                blob = base64.b64decode(meta["content"])
        if blob == data:
            sama += 1
            continue
        body = {
            "message": "trawl sync %s %s" %
                       (name, time.strftime("%Y-%m-%d %H:%M WIB",
                                            time.localtime())),
            "content": base64.b64encode(data).decode(),
        }
        if sha:
            body["sha"] = sha
        st, res = api("PUT",
                      "/repos/%s/contents/%s/%s" % (REPO, PREFIX, name),
                      body)
        if st in (200, 201):
            ubah += 1
            print("  PUSH  %s (%d KB)" % (name, len(data) // 1024))
        else:
            gagal += 1
            print("  GAGAL %s -> %s %s" %
                  (name, st, str(res.get("message"))[:80]))
    print("RINGKAS: %d push, %d tidak berubah, %d gagal" %
          (ubah, sama, gagal))
    return 1 if gagal else 0


if __name__ == "__main__":
    sys.exit(main())
