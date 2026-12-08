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

## Yang dikerjakan tiap siklus (tidur adaptif, lihat `max_sleep_sec`)

0. **Weekly Streak check-in** di dashboard — hadiah D1 30 ... D6 180 coins +
   D7 roulette ticket, tapi situs mewajibkan *earn/deposit ≥1000 coins* dulu;
   selama belum terpenuhi tombolnya tidak muncul (dilewati otomatis).
1. **Login / refresh sesi** — `emtoken` bersifat *session-scoped*, diambil dari
   halaman dengan cookie jar yang sama. Kalau sesi mati → login ulang (2 percobaan).
2. **Faucet** tiap 60 menit — **didahulukan** supaya progress misi harian
   tercapai di siklus yang sama:
   - bypass artikel vercode:
   - `GET /call/api/faucet-vercode/?act=create` → `fid`
   - `GET ...?act=get&fid=` dengan header `Origin: https://jelajahcoin.com`
     (tanpa Origin → 403)
   - `POST __apps/ut-Fc7P1y` (`fc_code`)
   - reward **0.54 / 1.38 / 3.47 / 6.94 / 13.88 / 34.72** coins → *faucet balance*
   - jumlah dihitung sebagai **delta balance** (riwayat global bisa menampilkan
     klaim user lain)
3. **Surfing** kalau ada iklan → tunggu `dur` → `__apps/ut-SR7v1w`.
4. **Mining** — nyalakan battery saat `mssbb_status off` (free 12 jam), beli
   miner termurah kalau *spend* mencukupi (maks 2 percobaan/siklus), equip
   miner yang belum terpasang.
5. **Energy mission Ready** — `__apps/ug-Fr3En9` (`ge_code`), contoh `check_in`
   (+5 energy). Dicek **setelah** faucet/surfing/mining biar langsung Ready.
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
12. **Ringkasan + kontes** tiap 6 jam — posisi *Weekly Activity Contest*
    (`Your Points / Rank`) ikut dikirim; peringatan otomatis kalau rank keluar
    dari top-100 (zona hadiah berhenti).

### Tidur adaptif & ketahanan jaringan

- `next_sleep()` mengikuti sisa cooldown faucet: bangun 60 dtk sebelum bisa
  klaim lagi, dibatasi `max_sleep_sec` (default 900). Dulu selalu 300 dtk →
  12 request/jam walau idle, dan pola itulah yang memicu `SSLError
  UNEXPECTED_EOF` berulang.
- Semua GET/POST lewat retry `http_retries` (default 3) + backoff; kegagalan
  beruntun makin lama (60 → 1800 dtk) alih-alih spam tiap menit.
- Cek sukses pakai `ok_resp()`: `{"success": true}` ATAU
  `messages.resp` diawali `success` — bukan sekadar kata "success" di JSON.

## Angka penting

- 1 coin = **$0.001** ; 500 coins ≈ 0.00001042 BTC
- Withdraw FaucetPay **min 500 coins, gratis**; direct BTC min 8000 (fee 0.00002)
- Energy **tidak regen** — hanya dari misi harian (check-in 5, faucet-5x 3, dst.)
- Mining butuh miner beli pakai *spend* coins (Zel 125 = 350). **Tanpa power =
  0 block reward** — makanya beli miner diprioritaskan begitu spend cukup.
- **Weekly Activity Contest** (pool 2500/minggu, berakhir Senin/Minggu UTC):
  faucet +4 poin, game +2.5, surfing +1, check-in +10, roulette +5.
  Hadiah Rank 1 = 625, Rank 2 = 375, ... Rank 100 = 4 coins → otomatis masuk
  saldo. Ringkasan 6-jam selalu memuat posisi kita.
- **Weekly Streak**: check-in harian perlu *earn/deposit ≥1000 coins*;
  hadiah D1 30 → D6 180 coins + D7 1 ticket, reset tiap Senin 00:00 UTC.
- Task X/IG sudah pernah disubmit → statusnya *Pending* (review admin), jadi
  formnya hilang dari halaman dan bot tidak mengulang submit.

## config.json

```jsonc
{
  "email": "...",                 // akun takeucoin
  "password": "...",
  "faucetpay_email": "",          // WAJIB diisi untuk auto-WD
  "social_username": "...",       // username untuk submit task X/IG
  "loop_sleep_sec": 300,          // jeda minimum antar siklus
  "max_sleep_sec": 900,           // batas tidur adaptif (ikuti cooldown faucet)
  "http_retries": 3,              // percobaan ulang per request
  "run_minutes": 0,               // 0 = jalan terus
  "task_ids": [2, 3],             // task yang boleh disubmit (4 = video, dilewati)
  "streak_enabled": true,         // klaim Weekly Streak kalau syarat terpenuhi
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
