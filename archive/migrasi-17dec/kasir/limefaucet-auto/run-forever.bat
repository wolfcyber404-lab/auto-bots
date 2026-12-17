@echo off
rem LimeFaucet auto-restart (pengganti run-forever.sh untuk Windows)
set PYTHONUTF8=1
cd /d C:\Users\botkasir\limefaucet-auto
:loop
python limefaucet_auto.py >> bot.log 2>&1
echo [%date% %time%] bot keluar, restart dalam30s >> bot.log
timeout /t30 /nobreak >nul
goto loop
