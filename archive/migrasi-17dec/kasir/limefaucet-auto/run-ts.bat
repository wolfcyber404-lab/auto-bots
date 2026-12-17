@echo off
rem Turnstile lokal auto-restart (pengganti run-forever.sh untuk Windows)
set PYTHONUTF8=1
rem Buka ke LAN/Tailscale supaya FO/APOTIK bisa pakai (bypass_chain.py)
set TS_HOST=0.0.0.0
cd /d C:\Users\botkasir\limefaucet-auto
:loop
python turnstile_server.py >> turnstile_server.log 2>&1
echo [%date% %time%] server keluar, restart dalam10s >> turnstile_server.log
timeout /t 10 /nobreak >nul
goto loop

