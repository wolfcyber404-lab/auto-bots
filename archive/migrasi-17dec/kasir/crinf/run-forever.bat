@echo off
rem CrinfFaucet auto-restart (pc-kasir)
set PYTHONUTF8=1
cd /d C:\Users\botkasir\crinf
:loop
python -u crinf_bot.py >> cr_bot.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 30s >> cr_bot.log
timeout /t 30 /nobreak >nul
goto loop
