# takeucoin-auto

Bot **auto-all** untuk <https://takeucoin.com/> — fokus **profit maksimal supaya
cepat auto-WD**. Murni HTTP (requests), tanpa browser, tanpa captcha.

## Isi folder

| File | Fungsi |
|---|---|
| `takeucoin_auto.py` | bot utama |
| `config.json` | **semua** setting (tidak ada CLI flags) |
| `notify.py` | pengirim notifikasi Telegram (stdlib) |
| `run.sh` | cara menjalankan |
| `bot.log` / `bot_state.json` | log & state (dibuat otomatis) |

## Menjalankan

```bash
./run.sh
```

Kalau mau uji cepat, ubah `run_minutes` di `config.json` (0 = jalan terus).

## Yang dikerjakan tiap siklus (`loop_sleep_sec`, default 300 dtk)

1. **Login / refresh sesi** — `emtoken` bersifat *session-scoped*, diambil dari
   halaman dengan cookie jar yang sama.
2. **Energy mission Ready** — `__apps/ug-Fr3En9` (`ge_code`), contoh `check_in` (+5 energy).
3. **Faucet** tiap 60 menit — bypass artikel vercode:
   - `GET /call/api/faucet-vercode/?act=create` → `fid`
   - `GET ...?act=get&fid=` dengan header `Origin: https://jelajahcoin.com`
     (tanpa Origin → 403)
   - `POST __apps/ut-Fc7P1y` (`fc_code`)
   - reward **0.54 / 1.38 / 3.47 / 6.94 / 13.88 / 34.72** coins → *faucet balance*
   - jumlah dihitung sebagai **delta balance** (riwayat global bisa menampilkan
     klaim user lain)
4. **Surfing** kalau ada iklan → tunggu `dur` → `__apps/ut-SR7v1w`.
5. **Mining** — nyalakan battery saat `mssbb_status off` (free 12 jam), beli
   miner termurah kalau *spend* mencukupi, equip miner yang belum terpasang.
6. **Game** selama energy > 0 — menang tanpa main:
   - `POST __apps/ug-P1yV4l` (`game`) → `eg_code`
   - `GET /call/games/data_play/?game=` → `datas.target.score`
   - `POST __apps/ug-pLy3nD` (`eg_code`, `eg_result=target`)
   - **+2 fragments / menang, −1 energy**
7. **Redeem** — 20 fragments → 1 key (`ug-RdMK3y`, `rk_amount`) → 2 keys →
   Small Lootbox (`ug-R3mLo7`, `gl_loot=1515`) → pool 25/10/5/2.5/1 coins
   main+spend, mining power, paid battery.
8. **Tasks** — X & Instagram (`ut-2B7tSk`, `ts_value` + `ts_id`) → +20 spend
   +100 Gh/s. Form hilang dari halaman setelah dikirim → aman dari double-submit.
9. **Konsolidasi** — faucet ≥10 → main, surfing ≥10 → main, offers ≥50 → spend.
10. **Withdraw** — main ≥500 → **FaucetPay** (`ut-W1t1Ns`, `wd_method=FCP`, gratis).
11. **Roulette** kalau punya ticket.

## Angka penting

- 1 coin = **$0.001** ; 500 coins ≈ 0.00001042 BTC
- Withdraw FaucetPay **min 500 coins, gratis**; direct BTC min 8000 (fee 0.00002)
- Energy **tidak regen** — hanya dari misi harian
- Mining butuh miner beli pakai **spend** coins (Zel 125 = 350)

## config.json

```jsonc
{
  "email": "...",                 // akun takeucoin
  "password": "...",
  "faucetpay_email": "",          // WAJIB diisi untuk auto-WD
  "social_username": "...",       // username untuk submit task X/IG
  "loop_sleep_sec": 300,          // jeda antar siklus
  "run_minutes": 0,               // 0 = jalan terus
  "task_ids": [2, 3],             // task yang boleh disubmit (4 = video, dilewati)
  "wd_main_min": 500,             // main -> FaucetPay
  "wd_faucet_min": 10,
  "wd_surfing_min": 10,
  "wd_offers_min": 50,
  "buy_miner": true,
  "telegram_enabled": true
}
```

> `config.json` berisi kredensial → **jangan pernah di-commit** kalau repo-nya publik.

## Berhenti dengan rapi

`kill -TERM <pid>` (SIGTERM) atau Ctrl+C — bot menyelesaikan siklus lalu
mengirim ringkasan Telegram.
