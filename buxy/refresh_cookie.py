#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""refresh_cookie.py — jaga secret GitHub BUXY_COOKIES tetap berlaku.

Latar (6 Des 2026): login buxy.top dari IP datacenter GitHub TIDAK BISA
(Turnstile tidak selesai — terukur di test-buxy-login: token='' 70s),
jadi runner memakai cookie sesi dari mesin lokal. Cookie mati -> run
GitHub gagal login terus ("COOKIE LOGIN: GAGAL").

Skrip ini dijadwalkan harian di PC:
  1. login buxy.top dari IP lokal (Turnstile bisa diselesaikan)
  2. simpan storage_state ke state.json (cadangan lokal)
  3. enkripsi SealedBox + PUT ke secret GitHub BUXY_COOKIES

Env wajib: BUXY_EMAIL, BUXY_PASSWORD, GITHUB_TOKEN (PAT scope repo).
Opsional: BUXY_CHROME (path Chrome/Edge; default: channel msedge di Windows).
Jalankan: python refresh_cookie.py
"""
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buxy_auto as B  # noqa: E402  EMAIL/PASSWORD/login/is_logged_in

REPO = "wolfcyber404-lab/auto-bots"
STATE = os.path.join(HERE, "state.json")


def launch(pw):
    """Browser seperti turnstile_server PC: Edge, sesi lokal."""
    kw = {}
    if B.CHROME:
        kw["executable_path"] = B.CHROME
    elif os.name == "nt":
        kw["channel"] = "msedge"
    br = pw.chromium.launch(
        headless=False,
        args=["--no-sandbox", "--disable-dev-shm-usage",
              "--disable-blink-features=AutomationControlled",
              "--window-size=1366,768"],
        **kw,
    )
    ctx = br.new_context(
        viewport={"width": 1366, "height": 768},
        locale="en-US",
        timezone_id="Asia/Jakarta",
    )
    ctx.set_default_timeout(45000)
    return br, ctx


def _gh_api(tok, method, url, payload=None):
    import urllib.error
    import urllib.request
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={
            "Authorization": "Bearer " + tok,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "buxy-cookie-refresh",
            "Content-Type": "application/json",
        })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
            return r.status, json.loads(body or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def upload_secret(value):
    """Enkripsi value dengan public key repo lalu tulis ke secret."""
    from nacl import public
    tok = (os.environ.get("GITHUB_TOKEN", "").strip()
           or open(os.path.join(os.path.expanduser("~"), ".gh_pat")).read().strip())
    st, pk = _gh_api(tok, "GET",
                     "https://api.github.com/repos/%s/actions/secrets/public-key"
                     % REPO)
    if st != 200:
        raise RuntimeError("public-key gagal: %s %s" % (st, pk))
    box = public.SealedBox(public.PublicKey(base64.b64decode(pk["key"])))
    enc = base64.b64encode(box.encrypt(value.encode())).decode()
    st, resp = _gh_api(tok, "PUT",
                       "https://api.github.com/repos/%s/actions/secrets/"
                       "BUXY_COOKIES" % REPO,
                       {"encrypted_value": enc, "key_id": pk["key_id"]})
    if st not in (200, 201, 204):
        raise RuntimeError("set secret gagal: %s %s" % (st, resp))
    return st


def main():
    if not B.EMAIL or not B.PASSWORD:
        print("BUXY_EMAIL/BUXY_PASSWORD kosong — isi .secrets dulu")
        return 2

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        br, ctx = launch(p)
        pg = ctx.new_page()
        # BUXY_COOKIES sengaja TIDAK di-set: kita mau form login segar,
        # bukan pakai cookie lama yang sudah mati.
        ok = B.login(pg)
        print("LOGIN:", "OK" if ok else "GAGAL", "url=", pg.url)
        if not ok:
            br.close()
            return 1
        state = ctx.storage_state()
        br.close()

    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    print("state.json disimpan: %d cookie -> %s"
          % (len(state.get("cookies", [])), STATE))

    st = upload_secret(json.dumps(state))
    print("secret BUXY_COOKIES diupdate: HTTP", st)
    return 0


if __name__ == "__main__":
    sys.exit(main())
