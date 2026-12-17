@echo off
rem BitFaucet auto-restart (pc-kasir)
set PYTHONUTF8=1
cd /d C:\Users\botkasir\bitfaucet
:loop
python -u bitf_bot.py ltc >> bf_bot.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 30s >> bf_bot.log
timeout /t 30 /nobreak >nul
goto loop
