@echo off
rem =========================================================================
rem  cf-pc.bat ? pemicu CryptoFisher di PC (APOTIK)
rem  Dipanggil oleh Task Scheduler "CryptoFisher-PC" tiap 5 jam.
rem
rem  SEMUA rahasia dibaca pc_run.py dari file env (bukan dari kode):
rem      %USERPROFILE%\.secrets\cryptofisher.env
rem  Format: satu KEY=VALUE per baris, '#' = komentar.
rem =========================================================================
setlocal

rem PYTHONUTF8 wajib: tanpa ini console Windows (cp1252) crash saat bot
rem mencetak emoji (? dsb) ? terukur 5 Des 2026, sesi mati di menit ke-5.
set PYTHONUTF8=1

set "HERE=%~dp0"
set "REPO=%HERE%..\.."

rem --- env kerja (semua path Windows ? jangan pakai /tmp) -------------------
set "GITHUB_WORKSPACE=%REPO%"
set "BAL_SITE=cryptofisher"
set "BALANCES_FILE=%TEMP%\cf_balances.json"
set "RUN_STARTED_AT=%TEMP%\cf_started_at"
set "HEARTBEAT_LOG=%TEMP%\cf_bot.log"
set "BOT_NAME=CryptoFisher"
set "NOTIFY_ON_SUCCESS=true"
set "CF_BANNED_FILE=%TEMP%\cf_banned.txt"
set "CF_ENV_FILE=%USERPROFILE%\.secrets\cryptofisher.env"
if not defined RUN_DURATION set "RUN_DURATION=17400"

if not exist "%CF_ENV_FILE%" (
    echo [%date% %time%] file env tidak ada: %CF_ENV_FILE%
    exit /b 1
)

rem --- jalankan driver -------------------------------------------------------
cd /d "%HERE%"
echo [%date% %time%] memulai CryptoFisher (durasi %RUN_DURATION%s)...
D:\Python312\python.exe pc_run.py >> cf_console.log 2>&1
set "RC=%ERRORLEVEL%"
echo [%date% %time%] selesai rc=%RC%
exit /b %RC%
