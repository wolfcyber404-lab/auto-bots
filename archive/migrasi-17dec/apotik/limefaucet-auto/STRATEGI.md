# STRATEGI LimeFaucet — profit maksimal (revisi 2026-11-14)

Folder: `Download/limefaucet-auto/` (BUKAN di sites/)
Email: `dodykurniawan7590@gmail.com` (beda dari akun lain!)
Preferensi koin: **LTC**

## Status live 14-11 13:47
- Faucet claim **362 sukses** / 1 gagal · YouTube **30 sukses** (436.5 pts)
- Total session **≈ $0.039 LTC** · payout faucet = success terus
- Bot jalan via **proot + run-forever.sh** (PID 16255/16270)
- `--youtube-max 10 --youtube-interval 600`

## Mesin uang (urutan prioritas)
1. **Faucet rotasi captcha lokal GRATIS** — +~2.1e-6 LTC / ~2 mnt,
   `payout=success` (bukti server). Ini mesin utama.
2. **YouTube aviso GRATIS** — 436.5 pts sudah masuk; durasi 1s, timer API.
3. **Daily bonus** — kalau muncul, jangan kelewat (streak).
4. PTC / shortlink: butuh `CAPTCHA_APIKEY` (waryono) — saat ini **KOSONG**
   → dilewati by design. Isi key = opsi tambahan, bukan wajib.

## WD
- Prefer LTC; auto-WD ikut konfigurasi bot (FaucetPay email di config.env).
- Rate jujur: ~$0.04/session beberapa jam → WD kecil tapi **konsisten**
  (payout=success).

## Yang DILARANG / sudah terbukti
- **Bukan banned** (log `Account has been banned` = transient lama).
- Actions/GH = **403 VPN/Proxy** → lime HANYA di HP (IP rumah).
- Jangan jalankan 2 proses lime (proot run-forever idempoten — cek dulu).

## Cara jalan
```bash
termux-wake-lock
bash /storage/emulated/0/Download/limefaucet-auto/start-proot.sh
```
Stop: `bash .../stop-bot.sh`
Log: `bot.log` / `run.log` (STATUS baris = ringkasan per 10 mnt).

## Pitfall
- Launcher lama `proot-distro login … start-bot.sh` = nohup mati saat
  sesi keluar → pakai **start-proot.sh** (setsid detached).
- `config()`/`main()` sudah ada retry (DNS mobile sesaat jangan bunuh bot).

## Patch registry
| Tanggal | File | Perubahan |
|---------|------|-----------|
| 2026-11-13 | start-proot.sh + run-forever.sh | fix bot hidup 5 dtk lalu dead |
| 2026-11-13 | boot 00-start-limefaucet | arahkan ke start-proot.sh |
