#!/usr/bin/env python3
"""Kirim notifikasi status run GitHub Actions ke Telegram.

Dipakai oleh workflow di .github/workflows/*.yml dengan step:

    - name: Notifikasi Telegram
      if: always()
      env:
        TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
        TELEGRAM_CHAT_ID:   ${{ secrets.TELEGRAM_CHAT_ID }}
        BOT_NAME:           CryptoFisher
        JOB_STATUS:         ${{ job.status }}
        RUN_URL:            ${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}
        RUN_STARTED_AT:     ${{ github.run_started_at }}
        NOTIFY_ON_SUCCESS:  "true"
      run: python3 .github/notify.py

Stdlib saja — tidak butuh dependensi tambahan.
Gagal kirim tidak pernah membuat job ikut gagal.
"""
import datetime as _dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

STATUS_LABEL = {
    "success":   ("✅", "BERHASIL"),
    "failure":   ("❌", "GAGAL"),
    "cancelled": ("⏸", "DIBATALKAN"),
    "skipped":   ("⏭", "DILEWATI"),
    "timed_out": ("⏰", "HABIS WAKTU"),
}


def _iso_to_dt(s):
    """'2026-12-02T16:17:15Z' -> aware datetime (UTC)."""
    if not s:
        return None
    try:
        return _dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def _dur(seconds):
    seconds = max(0, int(seconds))
    if seconds >= 3600:
        return f"{seconds // 3600}j{(seconds % 3600) // 60}m"
    if seconds >= 60:
        return f"{seconds // 60}m{seconds % 60}s"
    return f"{seconds}s"


def _clock(dt_utc):
    """Tampil jam UTC + WIB (UTC+7)."""
    wib = dt_utc.astimezone(_dt.timezone(_dt.timedelta(hours=7)))
    return f"{dt_utc:%H:%M} UTC / {wib:%H:%M} WIB"


def _resolve_start_time():
    """Waktu mulai run.

    Menerima RUN_STARTED_AT berupa ISO string (github.run_started_at)
    ATAU path ke file yang ditulis langkah awal — karena konteks
    github.run_started_at tidak selalu terisi di semua kondisi.
    """
    raw = os.environ.get("RUN_STARTED_AT", "").strip()
    if not raw:
        return None
    if os.path.isfile(raw):
        try:
            raw = open(raw, encoding="utf-8").read().strip()
        except OSError:
            return None
    return _iso_to_dt(raw)


def build_message():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("notifikasi dilewati: TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID kosong")
        return None

    status = os.environ.get("JOB_STATUS", "unknown").strip()
    emoji, label = STATUS_LABEL.get(status, ("❓", status.upper()))

    # Sukses di luar jam sibuk tidak dikirim kalau NOTIFY_ON_SUCCESS=false
    if status == "success" and \
       os.environ.get("NOTIFY_ON_SUCCESS", "true").strip().lower() not in (
               "1", "true", "yes"):
        print("notifikasi sukses dimatikan (NOTIFY_ON_SUCCESS=false)")
        return None

    bot = os.environ.get("BOT_NAME", "Bot").strip()
    run_url = os.environ.get("RUN_URL", "").strip()
    started = _resolve_start_time()
    now = _dt.datetime.now(_dt.timezone.utc)

    lines = [f"{emoji} {bot} — {label}"]
    if started:
        lines.append(f"Durasi: {_dur((now - started).total_seconds())}")
        lines.append(f"Selesai: {_clock(now)}")
    if run_url:
        lines.append(run_url)
    if status == "failure":
        lines.append("\nBuka run → klik job → langkah yang merah untuk lihat log.")
    return "\n".join(lines)


def send(text, token, chat_id):
    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=data, method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    text = build_message()
    if not text:
        return 0
    try:
        resp = send(text, token, chat_id)
        print("notifikasi terkirim" if resp.get("ok")
              else f"notifikasi gagal: {resp}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        # jangan pernah menjatuhkan job hanya karena notifikasi gagal
        print(f"notifikasi gagal dikirim: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
