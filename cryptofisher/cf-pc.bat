@echo off
rem =========================================================================
rem  cf-pc.bat — pemicu CryptoFisher di PC (APOTIK)
rem  Dipanggil oleh Task Scheduler "CryptoFisher-PC" tiap 5 jam.
rem
rem  Isi env (SEMUA rahasia) dibaca dari file env — tidak ada di kode:
rem      C:\Users\sshuser\.secrets\cryptofisher.env
rem  Format file: satu KEY=VALUE per baris, tanpa tanda kutip.
rem =========================================================================
setlocal EnableDelayedExpansion

set "HERE=%~dp0"
set "REPO=%HERE%..\.."
set "ENVFILE=%USERPROFILE%\.secrets\cryptofisher.env"

if not exist "%ENVFILE%" (
    echo [%date% %time%] file env tidak ada: %ENVFILE%
    exit /b 1
)

rem --- muat rahasia ke environment -----------------------------------------
for /f "usebackq tokens=1,* delims==" %%A in ("%ENVFILE%") do (
    if not "%%A"=="" if not "%%A:~0,1"=="#" set "%%A=%%B"
)

rem --- env kerja (semua path Windows, jangan pakai /tmp) ---------------------
set "GITHUB_WORKSPACE=%REPO%"
set "BAL_SITE=cryptofisher"
set "BALANCES_FILE=%TEMP%\cf_balances.json"
set "RUN_STARTED_AT=%TEMP%\cf_started_at"
set "HEARTBEAT_LOG=%TEMP%\cf_bot.log"
set "BOT_NAME=CryptoFisher"
set "NOTIFY_ON_SUCCESS=true"
set "CF_BANNED_FILE=%TEMP%\cf_banned.txt"
if not defined RUN_DURATION set "RUN_DURATION=19500"

rem --- jalankan driver -------------------------------------------------------
cd /d "%HERE%"
echo [%date% %time%] memulai CryptoFisher (durasi %RUN_DURATION%s)...
python pc_run.py
set "RC=%ERRORLEVEL%"
echo [%date% %time%] selesai rc=%RC%
exit /b %RC%
