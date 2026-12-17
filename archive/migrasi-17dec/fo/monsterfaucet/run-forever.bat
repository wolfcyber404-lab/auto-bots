@echo off
rem MonsterFaucet auto-restart (frontoffice)
set PYTHONUTF8=1
cd /d D:\bots\monsterfaucet
:loop
python -u mf_bot.py >> mf_bot.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 30s >> mf_bot.log
timeout /t 30 /nobreak >nul
goto loop
