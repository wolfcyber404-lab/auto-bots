# 🤖 auto-bots — 5 bot auto-claim berjalan 24/7 di GitHub Actions

> **catatan 06 Des 2026**: bot **buxy DIHAPUS** — akun buxy.top diblokir
> situsnya (*Account blocked: bots, autoclickers and boosting — Rules 8.10
> & 14.1*). Workflow `buxy.yml` + folder `buxy/` dihapus dari repo.

Gratis, **tanpa kartu kredit**, tanpa nomor HP. Semua bot di-repo ini
dijalankan bergantian oleh GitHub Actions dengan pola *auto-stop + jadwal*.

| Bot | Situs | Dependensi | Rahasia yang dibutuhkan |
|---|---|---|---|
| **cryptofisher** | cryptofisher.online | `requests` | `CRYPTOFISHER_COOKIE`, `FAUCETPAY_EMAIL` |
| **scrapper** | tronscrapper / dogescrapper / pepescrapper / satoshiscrapper / ltcscrapper | stdlib saja | `FAUCETPAY_EMAIL` |
| **gingerfaucet** | gingerfaucet.site | `requests`, Playwright + Chromium + Xvfb | `GINGER_FAAS_SESSION`, `GINGER_GEMINI_API_KEY` |
| **thecryptotaxi** | thecryptotaxi.com | stdlib saja (murni HTTP) | `TAXI_COOKIE` (+ `FAUCETPAY_EMAIL` untuk label notifikasi) |
| **catraid** | catraid.com | stdlib saja (murni HTTP) | `CATRAID_COOKIE` (+ `FAUCETPAY_EMAIL` untuk label notifikasi) |

## Cara kerja

```
cron tiap 5 jam  →  job mulai  →  bot jalan  →  auto-stop setelah ~5 jam
        ↑                                                      |
        └──────────── job berikutnya langsung menyusul ────────┘
```

- **Satu job GitHub Actions maksimal 6 jam**, jadi bot berhenti sendiri
  (perintah `timeout`) sebelum dipaksa, lalu jadwal menjalankannya lagi.
- **`concurrency` per bot** memastikan tidak pernah ada dua instance
  sekaligus — kalau jadwal datang saat job lama masih jalan, yang baru
  *menunggu* (pending), bukan dobel.
- **Heartbeat** (di `scrapper.yml`) commit file `.heartbeat` tiap ~30 hari
  supaya GitHub tidak menonaktifkan scheduled workflow karena dianggap
  tidak ada aktivitas.

## Cron (UTC)

| Workflow | Jadwal | Auto-stop |
|---|---|---|
| `cryptofisher.yml` | `10 */5 * * *` | 5j25m |
| `scrapper.yml` | `25 */5 * * *` | 5j25m |
| `gingerfaucet.yml` | `40 */5 * * *` | 5j10m (ada instalasi browser) |
| `taxi.yml` | `50 */5 * * *` | 5 jam |
| `catraid.yml` | `45 */5 * * *` | 5 jam |

Digeser 15 menit supaya kelima (dulu keenam) tidak start di detik yang sama.

## Cara menambahkan / mengubah secret

**GitHub → repo ini → Settings → Secrets and variables → Actions → New repository secret**

| Name | Isi dari mana |
|---|---|
| `CRYPTOFISHER_COOKIE` | Login situs → F12 → Application → Cookies → `PHPSESSID` |
| `FAUCETPAY_EMAIL` | Alamat email FaucetPay kamu (dipakai cryptofisher & scrapper) |
| `GINGER_FAAS_SESSION` | Cookie `faas_session` (OAuth FaucetPay) |
| `GINGER_GEMINI_API_KEY` | https://aistudio.google.com/apikey |
| `TAXI_COOKIE` | Cookie `__Host-ct_s` akun thecryptotaxi.com (F12 → Application → Cookies) |
| `CATRAID_COOKIE` | Cookie sesi catraid.com (F12 → Application → Cookies, gabung semua jadi satu baris `a=b; c=d`) |

> Nilai secret **tidak pernah muncul di log** — GitHub otomatis menandainya `***`.

## Cara menjalankan manual

Buka tab **Actions** → pilih workflow → **Run workflow** → pilih branch `main`.

## Cara memantau

- **Log**: Actions → klik run → klik job → klik step *Jalankan bot*
- **Notifikasi email kalau gagal**: https://settings/notifications → bagian
  **Actions** → pilih *Only notify for failed workflow runs*
- **Badge**:
  ```
  https://github.com/<owner>/auto-bots/workflows/<Nama Workflow>/badge.svg
  ```

## ⚠️ Batasan & risiko (jujur)

1. **IP runner GitHub adalah IP datacenter.** Situs faucet bisa menolak
   request dari IP seperti ini, atau sesi cookie yang terikat IP asal kamu
   jadi tidak dikenali. **Ini risiko terbesar** — kalau terjadi, bot lokal
   (di Termux) harus tetap jadi cadangan.
2. **Cookie cepat kedaluwarsa** dan harus diperbarui manual.
3. **Repo ini public** (syarat agar menit Actions gratis tanpa batas).
   Cookie & email **tidak ada di kode** — semuanya di Secrets.
   Tapi struktur kode terlihat siapa pun.
4. **GitHub melarang cryptocurrency mining di Actions.** Bot ini bukan
   mining, tapi otomasi faucet crypto dari runner GitHub tetap berisiko
   kena peninjauan/penonaktifan akun.
5. **Jangan jalankan dua instance sekaligus** (lokal + Actions) untuk
   cryptofisher — README aslinya menulis: *"Hanya satu instance yang boleh
   jalan → error `Rod is already in the water`"*.

## Struktur

```
auto-bots/
├── .github/workflows/
│   ├── cryptofisher.yml
│   ├── scrapper.yml
│   ├── gingerfaucet.yml
│   ├── taxi.yml
│   └── catraid.yml
├── cryptofisher/
│   ├── cryptofisher_pro.py
│   └── cf_pro_config.json      # cookie & wd_email kosong (diisi Secret)
├── scrapper/
│   ├── scrapper_auto.py
│   └── scrapper_config.json    # email kosong (diisi Secret)
├── gingerfaucet/
│   ├── gingerfaucet_auto.py
│   ├── claim_worker.py
│   └── config.env              # FAAS_SESSION & GEMINI_API_KEY kosong
├── thecryptotaxi/
│   └── taxi_auto.py            # cookie dari env (TAXI_COOKIE Secret)
├── catraid/
│   └── catraid_auto.py         # cookie dari env (CATRAID_COOKIE Secret)
├── .gitignore
└── README.md
```
