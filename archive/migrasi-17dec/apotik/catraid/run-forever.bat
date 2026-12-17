@echo off
rem CatRaid auto-restart (migrasi dari GitHub Actions ke PC APOTIK)
rem Cookie dibaca dari cookie.txt di folder ini (env CATRAID_COOKIE kosong).
set PYTHONUTF8=1
cd /d C:\Users\sshuser\catraid
:loop
python catraid_auto.py >> bot.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 60s >> bot.log
timeout /t 60 /nobreak >nul
goto loop
