# Arsip Migrasi Bot — 17 Desember 2026

Arsip ini berisi **salinan bot duplikat** yang dihapus dari PC sumber setelah
dipindahkan ke PC tujuan (konsolidasi 3 PC: FO / KASIR / APOTIK).
Tujuan: jaga-jaga kalau file masih dibutuhkan — **jangan dijalankan dari sini**
(creds sudah disanitasi, state/sesi sudah dibuang).

## Peta PC

| PC | Peran | Bot |
|---|---|---|
| **KASIR** | bot produktif utama | EarnEmpire, Scrapper, CatRaid, CryptoTaxi, AztlaCoin, OreSpark, MonsterFaucet, CryptoFisher |
| **FO** | semua bot faucet sisanya | Bitfaucet, Crinf, PandaFaucet, FaucetJems, LimeFaucet, SpaceShooter, Gingerfaucet, Bux4BTC, CFFaucet, + bot FO lama |
| **APOTIK** | infra saja | TRAWL (:8191), BotStatus-All, MinerThrottle |

## Isi arsip

- `apotik/` — folder yang dihapus dari PC APOTIK:
  earnempire, scrapper, catraid, thecryptotaxi, aztlacoin, gingerfaucet,
  bux4btc, cffaucet, pandafaucet, limefaucet-auto, cryptofisher
- `fo/` — folder yang dihapus dari PC FO:
  orespark, monsterfaucet, aztlacoin, cryptofisher, spaceshooter
- `kasir/` — folder yang dihapus dari PC KASIR:
  bitfaucet, crinf, pandafaucet, faucetjems, limefaucet-auto, spaceshooter

Task scheduled yang ikut dihapus (JANGAN dibuat ulang tanpa cek dulu):

- APOTIK: EarnEmpire-Auto, Scrapper, CatRaid, CryptoTaxi, AztlaCoin-PC,
  Gingerfaucet, Bux4BTC-PC, CFFaucet-PC, PandaFaucet-PC, LimeFaucet,
  CryptoFisher-PC, TurnstileLocal, TurnstileWatchdog
- FO: OreSpark-FO, MonsterFaucet-FO, AztlaCoin-FO, CryptoFisher-FO
- KASIR: Bitfaucet-Kasir, Crinf-Kasir, PandaFaucet-Kasir, FaucetJems-Kasir,
  TurnstileKasir, LimeFaucet-Kasir, SpaceShooter-Kasir

## Catatan sanitasi

- Password, token Telegram, JWT, cookie, dan nilai `password`/`cookie` di
  config diganti `REDACTED*`.
- File state/sesi (`*_state.json`, `*_session.json`, `cookie.txt`, `cookies.json`),
  dump HTML/captcha (`.html`, `.png`, `.jpg`, `.bin`) **dibuang**.
- Kredensial untuk menjalankan ulang harus diisi sendiri (lihat `.env` /
  config masing-masing bot pada mesin tujuan).
