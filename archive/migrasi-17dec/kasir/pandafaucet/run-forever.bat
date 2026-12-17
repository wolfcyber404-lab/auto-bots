@echo off
rem PandaFaucet auto-restart (semua koin, migrasi dari PulseFaucet)
rem Email FaucetPay dibaca dari config.env di folder ini.
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d C:\Users\botkasir\pandafaucet
:loop
python panda_auto.py >> bot.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 120s >> bot.log
timeout /t 120 /nobreak >nul
goto loop
