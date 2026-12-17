#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Notifikasi Telegram untuk LimeFaucet Auto (opsional, tanpa dependensi).

Aktifkan di config.env:
    TG_TOKEN=***
    TG_CHAT_ID=***
    TG_INTERVAL=3600            # detik antar heartbeat (0 = heartbeat mati)

Aturan desain:
  * TIDAK PERNAH menjatuhkan bot — semua kegagalan ditelan & dicatat ke log.
  * Hanya pesan teks (kuota minimal).
  * Ada throttle supaya tidak membanjiri chat.
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Optional

log = logging.getLogger("tg")

_last_ok = 0.0          # timestamp kirim terakhir (heartbeat)
_fail_streak = 0        # berapa kali kirim berturut-turut gagal

# TLS ke api.telegram.org kadang intermiten (lihat kejadian 2026-12-05:
# "self-signed certificate in certificate chain" sesaat lalu lolos) —
# karena itu kirim diulang sampai 3x dengan jeda sebelum menyerah.
_ATTEMPTS = 3
_RETRY_GAP = 2.0        # detik


def _cfg(name: str, default: str = "") -> str:
    return (os.environ.get(name, "") or default).strip()


def token() -> str:
    return _cfg("TG_TOKEN") or _cfg("TELEGRAM_BOT_TOKEN")


def chat_id() -> str:
    return _cfg("TG_CHAT_ID") or _cfg("TELEGRAM_CHAT_ID")


def enabled() -> bool:
    return bool(token() and chat_id())


def interval() -> int:
    try:
        return max(0, int(_cfg("TG_INTERVAL", "3600")))
    except ValueError:
        return 3600


def send(text: str) -> bool:
    """Kirim pesan Telegram. Return True bila terkirim. TIDAK PERNAH raise."""
    global _last_ok, _fail_streak
    if not text or not enabled():
        return False
    if len(text) > 4000:          # batas aman Telegram 4096
        text = text[:3990] + "\n…"
    payload = urllib.parse.urlencode({
        "chat_id": chat_id(),
        "text": text,
        "disable_web_page_preview": "true",
    }).encode()
    last = ""
    for i in range(1, _ATTEMPTS + 1):
        req = urllib.request.Request(
            "https://api.telegram.org/bot%s/sendMessage" % token(),
            data=payload, method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                resp = json.loads(r.read().decode("utf-8", "replace"))
            if resp.get("ok"):
                if i > 1:
                    log.info("TG terkirim pada percobaan ke-%d.", i)
                _last_ok = time.time()
                _fail_streak = 0
                return True
            last = str(resp.get("description") or resp)[:160]
            # Error permanen (chat id salah / token salah) — jangan diulang.
            if any(s in last.lower() for s in
                   ("chat not found", "unauthorized", "bad request")):
                break
        except Exception as exc:  # noqa: BLE001 — notifikasi tak boleh matikan bot
            last = str(exc)[:160]
        if i < _ATTEMPTS:
            time.sleep(_RETRY_GAP * i)
    _fail_streak += 1
    log.warning("TG gagal (%dx berturut, percobaan %d): %s",
                _fail_streak, _ATTEMPTS, last)
    return False


def heartbeat_due() -> bool:
    """True bila heartbeat berikutnya sudah waktunya (sesuai TG_INTERVAL)."""
    iv = interval()
    if iv <= 0 or not enabled():
        return False
    return (time.time() - _last_ok) >= iv


def send_heartbeat(text: str) -> bool:
    """Kirim heartbeat hanya bila waktunya; return status kirim."""
    if not heartbeat_due():
        return False
    return send(text)


def send_once(text: str) -> bool:
    """Kirim tanpa throttle (untuk start/stop/peringatan)."""
    return send(text)


def notify_once(builder: Callable[[], Optional[str]]) -> bool:
    """Bangun pesan lewat builder() lalu kirim — aman bila builder error."""
    try:
        text = builder()
    except Exception:              # noqa: BLE001
        return False
    return send_once(text) if text else False
