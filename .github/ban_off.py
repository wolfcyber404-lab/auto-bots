#!/usr/bin/env python3
"""Hapus bot dari GitHub begitu akunnya kena BANNED.

Dipakai langkah "Cek banned & hapus bot" di .github/workflows/*.yml:

    - name: Cek banned & hapus bot
      if: always()
      run: |
        [ -f /tmp/banned.txt ] && python3 .github/ban_off.py "$(cat /tmp/banned.txt)"

Isi /tmp/banned.txt:  <workflow.yml>|<alasan>
(ditulis bot sendiri lewat _mark_banned saat mendeteksi banned)

Urutan aksi (semua di server GitHub, tanpa HP):
  1. notifikasi Telegram 🚫 — langsung tahu sejak menit pertama
  2. tambah <workflow.yml> ke .github/chain_disable.txt
     -> self-chain & chain_guard bot LAIN berhenti menyalakannya
  3. hapus .github/workflows/<workflow.yml> + folder bot dari repo
     -> workflow tidak bisa lagi dijalankan / di-dispatch dari mana pun
  4. commit + push (GITHUB_TOKEN; permissions contents: write)

Selalu exit 0 — kegagalan langkah mana pun TIDAK menjatuhkan job.
Semua bisa dikembalikan: file tetap ada di git history (git revert).

Env:
  BAN_OFF_DRY=1            -> hanya cetak rencana (uji lokal), tanpa aksi
  TELEGRAM_BOT_TOKEN/_CHAT_ID -> notifikasi (opsional; dilewati kalau kosong)
"""
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request

DRY = os.environ.get("BAN_OFF_DRY", "") == "1"


def log(msg):
    print(f"ban_off: {msg}", flush=True)


def send_telegram(text):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (token and chat):
        log("token Telegram kosong — notifikasi dilewati")
        return
    data = urllib.parse.urlencode({
        "chat_id": chat, "text": text,
        "disable_web_page_preview": "true",
    }).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=data, method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            ok = json.loads(r.read()).get("ok")
        log(f"kirim Telegram: {'OK' if ok else 'gagal'}")
    except Exception as e:
        log(f"kirim Telegram gagal: {e}")


def git(*args):
    p = subprocess.run(["git", *args], capture_output=True, text=True)
    if p.returncode != 0:
        log(f"git {' '.join(args[:2])}... gagal: "
            f"{(p.stderr or p.stdout).strip()[:300]}")
    return p.returncode == 0


def main():
    arg = (sys.argv[1] if len(sys.argv) > 1 else "").strip()
    if "|" in arg:
        wf, reason = [x.strip() for x in arg.split("|", 1)]
    elif len(sys.argv) >= 3:
        wf, reason = sys.argv[1].strip(), sys.argv[2].strip()
    else:
        log("pakai: ban_off.py '<workflow.yml>|<alasan>'")
        return 0  # tetap 0 supaya job tidak ikut gagal
    wf = os.path.basename(wf)
    bot = wf[:-4] if wf.endswith(".yml") else wf
    folder = bot + "/"
    reason = " ".join(reason.split())[:200]

    log(f"AKUN BANNED: {wf} — {reason}")

    if DRY:
        log(f"DRY: akan kirim Telegram, tambah {wf} ke chain_disable.txt, "
            f"hapus {wf} + {folder}, lalu push — TANPA aksi nyata")
        return 0

    send_telegram(
        f"🚫 AKUN BANNED — {bot}\n"
        f"Alasan: {reason}\n"
        f"Bot dihapus dari GitHub (workflow + folder) & rantai dihentikan.\n"
        f"HP tidak perlu diapa-apakan.\n"
        f"Kembalikan kapan pun: git revert commit-nya")

    # 1) matikan rantai di FILE LOKAL dulu — langkah self-chain run INI
    #    membaca file ini SETELAH langkah ini, jadi tidak dispatch lagi.
    disable_path = ".github/chain_disable.txt"
    try:
        cur = open(disable_path, encoding="utf-8").read()
    except OSError:
        cur = ""
    if wf not in cur:
        with open(disable_path, "a", encoding="utf-8") as f:
            f.write(f"\n# auto {wf}: akun banned — {reason}\n{wf}\n")
        log(f"{wf} ditambahkan ke {disable_path} (lokal)")

    # 2) hapus workflow + folder bot. -f: buang walau ada perubahan lokal
    #    (config berisi cookie/session TIDAK ikut ter-commit — justru ikut
    #    terhapus). --ignore-unmatch: tidak error bila sudah tidak ada.
    ok = git("rm", "-rq", "-f", "--ignore-unmatch", wf, folder)
    # 3) pastikan folder benar-benar hilang dari worktree (file untracked
    #    seperti __pycache__ tidak disentuh git rm)
    if ok:
        import shutil
        shutil.rmtree(folder, ignore_errors=True)
        git("add", disable_path)

        # 4) commit + push (retry 3x — push bisa gagal sesaat)
        msg = f"hapus {bot}: akun BANNED — {reason}"[:200]
        if git("-c", "user.name=github-actions[bot]",
               "-c", "user.email=41898282+github-actions[bot]"
                     "@users.noreply.github.com",
               "commit", "-q", "-m", msg):
            for i in range(3):
                if git("push", "origin", "HEAD:main"):
                    log(f"{bot} TERHAPUS dari GitHub ✔ "
                        "(workflow + folder + rantai)")
                    break
                import time
                time.sleep(3)
            else:
                log("push gagal 3x — bot akan dicoba hapus lagi oleh "
                    "run berikutnya (chain_guard tetap menyalakan)")
        else:
            log("commit gagal (mungkin tidak ada perubahan) — cek manual")
    else:
        log("git rm gagal — tidak ada yang dihapus")
    return 0


if __name__ == "__main__":
    sys.exit(main())
