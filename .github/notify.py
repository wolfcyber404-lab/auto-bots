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

Mode heartbeat (dipakai langkah bot selama berjalan, bukan di akhir run):

    python3 .github/notify.py --heartbeat

Mengirim pesan "masih berjalan" + durasi + balance kini (live dari situs,
lihat .github/balances.py) + baris log terakhir.
Interval diatur lewat env HEARTBEAT_SECONDS (default 300 = 5 menit)
oleh loop di langkah `run:` workflow. Balance heartbeat bisa dimatikan
dengan HEARTBEAT_BALANCE=0.
"""
import datetime as _dt
import json
import os
import re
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


def _fmt_bals(bals):
    """{'USDT': 0.1, 'BTC': 0.0} -> 'USDT 0.10000000 | BTC 0.00000000'."""
    parts = [f"{k} {float(v):.8f}"
             for k, v in sorted(bals.items()) if float(v or 0) > 0]
    return " | ".join(parts) if parts else "saldo 0"


def _wd_summary(log_path):
    """Ringkas dana yang masuk FaucetPay selama sesi.

    Format baris log per bot:
      cryptofisher : "[WD] 💸 Withdraw terkirim (USDT 0.0012 -> email)"
      scrapper     : "[WD] 💸 TRX 123.4 -> FaucetPay (email)"
      gingerfaucet : "SUDAH MASUK KE FAUCETPAY #12" / "PTC LUNAS: +$0.0001"
    -> '2x (USDT 0.0024) | 6x klaim | 3x PTC ($0.0003)'  ("" kalau kosong)
    """
    try:
        with open(log_path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 262144))
            chunk = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    lines = chunk.splitlines()
    hits = [ln for ln in lines if "[WD]" in ln and "💸" in ln]
    gf = [ln for ln in lines if "SUDAH MASUK KE FAUCETPAY" in ln]
    ptc = [ln for ln in lines if "PTC LUNAS" in ln]
    parts = []
    if hits:
        sums = {}
        for ln in hits:
            # cocokkan gaya "(USDT 0.1 ->" maupun "TRX 1.2 -> FaucetPay"
            for coin, amt in re.findall(
                    r"([A-Z][A-Z0-9]{1,9})\s+([\d.]+)\s*->", ln):
                try:
                    sums[coin] = sums.get(coin, 0.0) + float(amt)
                except ValueError:
                    pass
        total = ", ".join(f"{c} {a:.8f}" for c, a in sorted(sums.items()))
        parts.append(f"{len(hits)}x" + (f" ({total})" if total else ""))
    if gf:
        parts.append(f"{len(gf)}x klaim")
    if ptc:
        usd = 0.0
        for ln in ptc:
            for m in re.findall(r"\+\$([\d.]+)", ln):
                try:
                    usd += float(m)
                except ValueError:
                    pass
        parts.append(f"{len(ptc)}x PTC (${usd:.8f})")
    return " | ".join(parts)


def _balance_section():
    """Bagian balance untuk pesan akhir sesi (butuh /tmp/balances.json)."""
    path = os.environ.get("BALANCES_FILE", "/tmp/balances.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    lines = []
    before = (data.get("before") or {}).get("balances") or {}
    after = (data.get("after") or {}).get("balances") or {}
    if before:
        lines.append(f"💰 SEBELUM sesi: {_fmt_bals(before)}")
    if after:
        lines.append(f"💰 SESUDAH sesi: {_fmt_bals(after)}")
    if before and after:
        deltas = []
        for k in sorted(set(before) | set(after)):
            d = float(after.get(k) or 0) - float(before.get(k) or 0)
            if abs(d) >= 1e-8:
                deltas.append(f"{k} {'+' if d > 0 else ''}{d:.8f}")
        lines.append("📈 Selisih: " +
                     (", ".join(deltas) if deltas else "tidak berubah"))
    fp = (data.get("faucetpay") or "").strip() or \
        os.environ.get("FAUCETPAY_EMAIL", "").strip()
    if fp:
        lines.append(f"🏦 FaucetPay (tujuan WD): {fp}")
    wd = _wd_summary(os.environ.get("HEARTBEAT_LOG", "/tmp/bot.log"))
    if wd:
        lines.append(f"💸 Masuk FaucetPay sesi ini: {wd}")
    return lines


def _num(v):
    """0.0007100037 -> '0.00071' (8 desimal, buang nol di belakang)."""
    s = f"{float(v):.8f}".rstrip("0").rstrip(".")
    return s or "0"


def _live_balance_line():
    """Baris balance LIVE untuk heartbeat (tanpa exception; "" kalau gagal).

    Ambil balance sekarang langsung dari situs (modul .github/balances.py,
    per BAL_SITE / BOT_NAME) lalu bandingkan dengan snapshot "before" sesi
    (BALANCES_FILE) supaya kenaikan saldo kelihatan selama bot berjalan.
    """
    if os.environ.get("HEARTBEAT_BALANCE", "1").strip().lower() in (
            "0", "false", "no"):
        return ""
    try:
        import balances as B
    except Exception:
        return ""
    try:
        site = (os.environ.get("BAL_SITE") or "").strip().lower()
        if not site:
            name = (os.environ.get("BOT_NAME") or "").strip().lower()
            site = {"cryptofisher": "cryptofisher",
                    "gingerfaucet": "gingerfaucet",
                    "scrapper": "scrapper"}.get(name, "cryptofisher")
        root = os.environ.get("GITHUB_WORKSPACE") or os.getcwd()
        bals, _ = B.fetch(site, root)
        if not bals:
            return ""
        before = {}
        try:
            with open(os.environ.get("BALANCES_FILE", "/tmp/balances.json"),
                      encoding="utf-8") as f:
                before = (json.load(f).get("before") or {}).get("balances") \
                    or {}
        except (OSError, ValueError):
            pass
        parts = []
        for k in sorted(bals):
            v = float(bals[k] or 0)
            d = v - float(before.get(k) or 0)
            if v <= 0 and abs(d) <= 1e-15:
                continue
            piece = f"{k} {_num(v)}"
            if before and abs(d) >= 1e-8:
                piece += f" ({'+' if d > 0 else ''}{_num(d)})"
            parts.append(piece)
        return ("💰 Kini: " + " | ".join(parts)) if parts else ""
    except Exception as e:
        print(f"balance heartbeat dilewati: {e}")
        return ""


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
    # balance semua coin sebelum/sesudah sesi + tujuan FaucetPay
    lines.extend(_balance_section())
    if run_url:
        lines.append(run_url)
    if status == "failure":
        lines.append("\nBuka run → klik job → langkah yang merah untuk lihat log.")
    return "\n".join(lines)


def _last_log_line(path, maxlen=160):
    """Baris log bot terakhir yang berguna (dibaca dari ekor file).

    Baris dipilih dari belakang; yang cocok format jam log (HH:MM:SS)
    diprioritaskan supaya potongan JSON error tidak ikut tampil.
    """
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 65536))
            chunk = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    lines = chunk.splitlines()
    if size > 65536 and lines:
        lines = lines[1:]  # buang baris pertama yang mungkin terpotong
    for ln in reversed(lines):
        s = ln.strip()
        if re.match(r"^\d{1,2}:\d{2}:\d{2}\b", s):
            return s[:maxlen]
    for ln in reversed(lines):
        if ln.strip():
            return ln.strip()[:maxlen]
    return ""


def build_heartbeat():
    """Pesan 'masih berjalan' — dikirim berkala selama bot beroperasi."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("heartbeat dilewati: token/chat_id kosong")
        return None

    bot = os.environ.get("BOT_NAME", "Bot").strip()
    run_url = os.environ.get("RUN_URL", "").strip()
    started = _resolve_start_time()
    now = _dt.datetime.now(_dt.timezone.utc)

    lines = [f"💓 {bot} — MASIH BERJALAN"]
    if started:
        elapsed = (now - started).total_seconds()
        total = os.environ.get("RUN_DURATION", "").strip()
        row = f"Berjalan: {_dur(elapsed)}"
        if total.isdigit() and int(total) > 0:
            row += f" dari {_dur(int(total))}"
        lines.append(row)

    # balance live (dari situs) + selisih vs awal sesi — lihat balances.py
    bal = _live_balance_line()
    if bal:
        lines.append(bal)

    last = _last_log_line(os.environ.get("HEARTBEAT_LOG", "/tmp/bot.log"))
    if last:
        lines.append(f"Log: {last}")

    lines.append(f"Waktu: {_clock(now)}")
    if run_url:
        lines.append(run_url)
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
    heartbeat = "--heartbeat" in sys.argv
    text = build_heartbeat() if heartbeat else build_message()
    if not text:
        return 0
    try:
        resp = send(text, token, chat_id)
        if resp.get("ok"):
            print("notifikasi terkirim" if not heartbeat
                  else "heartbeat terkirim")
        else:
            print(f"notifikasi gagal: {resp}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        # jangan pernah menjatuhkan job hanya karena notifikasi gagal
        print(f"notifikasi gagal dikirim: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
