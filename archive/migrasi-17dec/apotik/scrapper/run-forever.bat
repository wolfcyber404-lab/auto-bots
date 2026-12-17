@echo off
rem Scrapper auto-restart (migrasi dari GitHub Actions ke PC APOTIK)
set PYTHONUTF8=1
set FAUCETPAY_EMAIL=dodykurniaw4n@gmail.com
cd /d C:\Users\sshuser\scrapper
:loop
python scrapper_auto.py >> bot.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 60s >> bot.log
timeout /t 60 /nobreak >nul
goto loop
