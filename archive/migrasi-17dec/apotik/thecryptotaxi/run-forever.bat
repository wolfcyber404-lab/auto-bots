@echo off
rem CryptoTaxi auto-restart (migrasi dari GitHub Actions ke PC APOTIK)
set PYTHONUTF8=1
set "TAXI_COOKIE=ct_lang=en; __Host-ct_s=5mw9J8KWUHACYvdxr8lMkEy5dS1pZhxUtxX6waq9FgA"
cd /d C:\Users\sshuser\thecryptotaxi
:loop
python taxi_auto.py >> bot.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 60s >> bot.log
timeout /t 60 /nobreak >nul
goto loop
