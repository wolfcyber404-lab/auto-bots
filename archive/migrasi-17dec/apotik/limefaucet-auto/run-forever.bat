@echo off
rem LimeFaucet auto-restart - FOKUS: faucet + YouTube + daily (13/12/2026)
set PYTHONUTF8=1
cd /d C:\Users\sshuser\limefaucet-auto
:loop
python limefaucet_auto.py --no-ptc --no-shortlinks >> bot.log 2>&1
echo [%date% %time%] bot keluar, restart dalam30s >> bot.log
timeout /t30 /nobreak >nul
goto loop
