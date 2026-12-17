# -*- coding: utf-8 -*-
"""notify.py — kirim pesan Telegram (stdlib, tanpa dependensi).

Dipakai cffaucet_auto.py. Token/chat_id bisa di-override lewat env
TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID; kalau kosong memakai default
di bawah (sama dengan bot lain di auto-bots).

Anti-spam: minimal MIN_GAP detik antar pesan biasa;
pakai send(..., force=True) untuk pesan penting (WD sukses, fatal).
"""
import json
import os
import time
import urllib.parse
import urllib.request

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() or \
    "REDACTED_TG_TOKEN"
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip() or \
    "945249881"

MIN_GAP = 60          # detik minimum antar pesan biasa
_TIMEOUT = 15
_last_sent = [0.0]


def send(text, force=False):
    """Kirim pesan Telegram. True kalau terkirim (atau force & sukses)."""
    if not TOKEN or not CHAT_ID or not text:
        return False
    now = time.time()
    if not force and now - _last_sent[0] < MIN_GAP:
        return False
    url = "https://api.telegram.org/bot%s/sendMessage" % TOKEN
    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": str(text)[:4000],
        "disable_web_page_preview": "true",
    }).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as r:
            body = json.loads(r.read().decode("utf-8", "replace"))
        if body.get("ok"):
            _last_sent[0] = time.time()
            return True
        return False
    except Exception:
        return False
