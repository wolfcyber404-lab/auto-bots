# AztlaCoin auto-all bot

Bot otomatis untuk <https://aztlacoin.online> — **tanpa browser**, murni
Supabase REST + RPC publik (aman untuk HP/PC ringan).

## File

| File | Fungsi |
|---|---|
| `aztla_auto.py` | bot utama (loop siklus) |
| `notify.py` | kirim Telegram (anti-flood) |
| `.env` | kredensial + parameter (**jangan di-commit**) |
| `aztla-pc.bat` | launcher Windows (restart loop, `PYTHONUTF8=1`) |
| `install_aztla_task.ps1` | daftarkan Task Scheduler `AztlaCoin-PC` |
| `bot.log` | log internal (rotasi 5 MB) |
| `bot_state.json` | token + counter harian |

## Yang dikerjakan tiap siklus (default 5 menit)

1. **Sesi**: refresh token, kalau kadaluarsa → login email/password.
2. **Harian (1×/hari UTC)**: `track_daily_login_secure` + `ensure_user_missions`.
3. **Klaim misi** yang `is_completed && !is_claimed` → AZG/AZT masuk.
4. **Game**: main sesuai kebutuhan misi
   - misi `win_game` punya `requirement_target=rotating_N` → ambil nama game
     dari `rotating_game_for_slot(N)` lalu main game itu (wajib cocok, kalau
     tidak cocok progres tidak naik);
   - `total_wins` naik dari kemenangan mana pun;
   - tiap menang dipanggil `update_mission_progress_secure`
     (`win_game` p_target=nama game, `total_wins`, `reach_level` bila level≥30);
   - sisa budget → game cepat (`math`, `clicker`, `memory`, …) untuk
     **power temp 24 jam** (±200–230 GH/s per menang, menumpuk).
5. **Distribusi power** → default `100% AZT` (perubahan dikunci server 24 jam).
   Kalau total power ≥ `POWER_WD_SWITCH` (default 1 Juta GH/s) otomatis pindah
   ke **BNB** (ambang WD paling dekat).
6. **Rack & miner**: beli rack AZT termurah kalau ada miner menunggu slot,
   lalu `assign_miner_to_rack_secure`.
7. **Auto-WD**: saldo koin `can_withdraw` ≥ `min_withdrawal + fee` →
   `create_transaction_request_secure` (butuh `WD_<Koin>_ADDR` di `.env`).
8. **Notifikasi Telegram** event-driven + heartbeat harian 20:00 WIB.

## Ekonomi (hasil pengukuran 5 Des 2026)

- Block tiap **600 detik**. Reward per blok per koin:
  `power_kamu / network_power × block_reward`.
  - BTC `6e-7` / jaringan 12.634.977 GH/s → **6,84e-12 BTC per GH/s per blok**
  - BNB `6.1e-5` / 12.190.953 → 7,20e-11 BNB
  - AZT `0.08` / 12.867.772 → 8,94e-7 AZT (**≈3× nilai USD BTC/BNB**)
- Ambang WD: BTC 0.0002 (fee 0.000012), BNB 0.015 (fee 0.00008),
  USDT/USDC 10, TRX 40, SOL 0.13, POL 100. **AZT tidak bisa ditarik**
  (`Operation not supported for this coin`).
- Butuh ±**20,8 Juta GH/s** agar BNB 0.015 tercapai dalam 1 hari →
  jalur WD gratis realistisnya bertahun-tahun; fokus awal = **upgrade in-game**
  (rack 0,12/0,16 AZT, Gem rack 320 AZG) + misi harian (±152 AZG/hari).
- Misi `buy_azt`, `open_chest`, `offerwall_azt_cents` butuh deposit/tugas
  manual → **dilewati otomatis** (bukan jalur gratis).

## Menjalankan di PC (Windows)

```powershell
cd C:\Users\sshuser\aztlacoin
python aztla_auto.py            # tes sekali jalan (Ctrl+C untuk berhenti)
powershell -ExecutionPolicy Bypass -File .\install_aztla_task.ps1
```

Task `AztlaCoin-PC` jalan saat boot + auto-restart, tanpa batas 72 jam.
