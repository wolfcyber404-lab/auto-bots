@echo off
rem Gingerfaucet auto-restart (migrasi dari GitHub Actions ke PC APOTIK)
rem Session & Gemini dibaca dari config.env di folder ini.
rem Chromium dijalankan headless (hemat RAM, tanpa Xvfb).
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d C:\Users\sshuser\gingerfaucet
:loop
python gingerfaucet_auto.py >> bot.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 120s >> bot.log
timeout /t 120 /nobreak >nul
goto loop
