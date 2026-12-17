# Bux4BTC auto-all (PC)

> **Runtime HANYA di PC.** Folder ini di HP hanyalah **mirror kode sumber**
> untuk keperluan deploy (scp) — jangan pernah menjalankan
> `python bux4btc_auto.py` di HP, dan tidak ada cron/timer HP yang
> memanggilnya. Log, state, dan task hanya ada di PC.

Bot `bux4btc.com` — murni HTTP + `urllib` (stdlib), **tanpa browser, tanpa
dependensi pip**. Dijalankan sebagai Windows Scheduled Task `Bux4BTC-PC`
di PC (`C:\Users\sshuser\bux4btc`), auto-start saat boot, auto-restart
lewat `bux4btc-pc.bat`.

## Kenapa pakai cookie, bukan password

Halaman login bux4btc.com dijaga **Cloudflare Turnstile**, jadi login
otomatis pakai `username/password` selalu ditolak (dicek server-side).
Bot memakai cookie sesi di `.env`:

```
B4C_COOKIES=fg_src=...; lang=en; fg_sid=...; PHPSESSID=...
```

Kalau cookie mati, bot kirim pesan Telegram `⚠️ sesi cookie hangus` lalu
berhenti — minta cookie baru dari browser (F12 → Application → Cookies).

## Yang dikerjakan tiap siklus (`CYCLE_SEC`, default 600 dtk)

| # | Fitur | Cara kerja | Hasil |
|---|-------|-----------|-------|
| 1 | Reward code | pantau `t.me/s/bux4btc`, masukkan kode 5 huruf yang masih hidup (berlaku 30 mnt) | 50 PEPE + undian $0.05 |
| 2 | Faucet | klaim tiap 60 menit | $0.000010–0.000050 / klaim |
| 3 | PTC ads | buka iklan → tunggu 20 dtk → konfirmasi | $0.0001 / iklan |
| 4 | Paid4Mail | buka mail → tunggu 30 dtk → konfirmasi | $0.000024–0.000048 / mail |
| 5 | Video ads | tonton 15 dtk → konfirmasi | $0.00005 / video |
| 6 | Auto-payout | sekali set: saldo otomatis dikirim ke FaucetPay (maks **$0.50/hari**, ditagih situs, tanpa WD manual) | FaucetPay |
| 7 | Auto WD | saldo ≥ `WD_MIN` ($2) → WD manual gateway FaucetPay (min $2, fee 0) | FaucetPay |

## Captcha faucet — tanpa jasa solve berbayar

Captcha berasal dari **mein-ppc.com**, tipe `rotate`: server memutar
**satu** banner iklan, kita tebak indeksnya (0–3), percobaan maks 2 per
kode. `pngutil.py` mendeteksi rotasi lewat geometri murni:

- `aspect` bbox konten — banner yang dirotasi 90° jadi sempit-vertikal
- sudut tepi dominan (histogram gradien) — mendekati 90° kalau kena rotasi 90°
- kemiringan kecil ±25° — untuk rotasi beberapa derajat

Sudah divalidasi: rotasi 90° dan rotasi 2°/4°/6°/9° semuanya terdeteksi
benar, dan satu jawaban terbukti diterima server (`{"ok": true, token}`).
Kalau tipe captcha bukan `rotate` (quiz/oddone), bot memakai Gemini vision
kalau `GEMINI_API_KEY` diisi; kalau kosong, dicatat di log dan dilewati.

## File

| File | Fungsi |
|------|--------|
| `bux4btc_auto.py` | bot utama (siklus + notifikasi) |
| `pngutil.py` | decoder PNG stdlib + detektor rotasi captcha |
| `notify.py` | kirim Telegram anti-flood |
| `.env` | cookie & konfigurasi — **tidak pernah di-commit** |
| `bux4btc-pc.bat` | loop auto-restart |
| `install_bux4btc_task.ps1` | daftarkan task `Bux4BTC-PC` |

## Perintah

```powershell
# uji satu siklus tanpa kirim Telegram
python bux4btc_auto.py --once --dry

# uji penuh
python bux4btc_auto.py --once

# daftarkan task
powershell -ExecutionPolicy Bypass -File install_bux4btc_task.ps1
```

Log: `bot.log` (rotasi 5 MB) dan `bot_console.log` (stdout).

## Cara deploy ulang (penting)

Jangan pakai `Stop-ScheduledTask`/`Start-ScheduledTask` untuk update kode —
cukup matikan **proses python-nya saja**, loop `bux4btc-pc.bat` akan
menjalankan ulang dengan kode baru dalam 30 detik (task tetap `Running`):

```powershell
# 1. salin file baru (scp dari HP)
# 2. bunuh proses lama -> .bat auto-restart dengan kode baru
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*bux4btc_auto.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
```

Catatan: `Stop-ScheduledTask` juga mematikan anak `python` (sudah diverifikasi),
tapi prosedur di atas lebih cepat dan tidak berisiko meninggalkan dua
instance yang menulis `bot_state.json` bersamaan.
