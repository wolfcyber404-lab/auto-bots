@echo off
rem OreSpark auto-restart (frontoffice)
set PYTHONUTF8=1
cd /d D:\bots\orespark
:loop
python -u os_bot.py >> os_bot.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 30s >> os_bot.log
timeout /t 30 /nobreak >nul
goto loop
