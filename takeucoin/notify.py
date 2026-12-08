# -*- coding: utf-8 -*-
"""notify.py — kirim pesan Telegram (stdlib, tanpa dependensi).

Dipakai takeucoin_auto.py. Token/chat_id diambil dari, dengan urutan:
  1. env TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID
  2. file secrets.env di folder yang sama (di-gitignore — repo publik,
     jadi token TIDAK boleh ditulis di sini)
  3. kalau keduanya kosong -> notifikasi dilewati (bot tetap jalan)

Isi secrets.env (satu baris satu variabel, boleh pakai # komentar):

    TELEGRAM_BOT_TOKEN=123456:ABC-DEF...
    TELEGRAM_CHAT_ID=123456789

Anti-spam: minimal MIN_GAP detik antar pesan biasa;
pakai send(..., force=True) untuk pesan penting (WD sukses, fatal).
Kegagalan kirim TIDAK PERNAH menjatuhkan bot (retry 3x lalu dilewati).
"""
import json
import os
import time
import urllib.parse
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load_secrets():
    out = {}
    for path in (os.path.join(_HERE, "secrets.env"),
                 os.path.join(_HERE, "secrets.txt")):
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    out[k.strip()] = v.strip().strip('"').strip("'")
        except OSError:
            continue
    return out


_SEC = _load_secrets()
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() or \
    _SEC.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip() or \
    _SEC.get("TELEGRAM_CHAT_ID", "").strip()

MIN_GAP = 60          # detik minimum antar pesan biasa
_TIMEOUT = 15
_last_sent = [0.0]


def send(text, force=False):
    """Kirim pesan Telegram. True kalau terkirim (atau force & sukses)."""
    if not TOKEN or not CHAT_ID or not text:
        return False
    now = time.time()
    if not force and now - _last_sent[0] < MIN_GAP:
        print("[%s] notify DILEWATI (anti-flood %ds): %s"
              % (time.strftime("%Y-%m-%d %H:%M:%S"), MIN_GAP,
                 str(text)[:60].replace("\n", " ")),
              flush=True)
        return False
    url = "https://api.telegram.org/bot%s/sendMessage" % TOKEN
    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": str(text)[:4000],
        "disable_web_page_preview": "true",
    }).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    # retry: handshake Telegram pernah timeout sekali -> pesan hilang
    last = None
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as r:
                body = json.loads(r.read().decode("utf-8", "replace"))
            # jejak ke console (bot_console.log) -> tahu pesan terkirim/tidak
            print("[%s] notify -> ok=%s text=%s"
                  % (time.strftime("%Y-%m-%d %H:%M:%S"),
                     body.get("ok"), str(text)[:70].replace("\n", " ")),
                  flush=True)
            if body.get("ok"):
                _last_sent[0] = time.time()
                return True
            return False                    # server jawab tapi menolak -> jangan ulang
        except Exception as e:
            last = e
            print("[%s] notify GAGAL (try %d/3): %s"
                  % (time.strftime("%Y-%m-%d %H:%M:%S"), i + 1, e), flush=True)
            if i < 2:
                time.sleep(3 * (i + 1))
    print("[%s] notify GAGAL total: %s" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                           last), flush=True)
    return False
