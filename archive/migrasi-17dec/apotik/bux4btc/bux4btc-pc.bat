@echo off
rem bux4btc-pc.bat — auto-restart bot Bux4BTC di Windows (Task Scheduler)
rem stdout ke bot_console.log TERPISAH dari bot.log (milik logging FileHandler)
set PYTHONUTF8=1
setlocal
set "HERE=%~dp0"
cd /d "%HERE%"
:loop
python bux4btc_auto.py >> bot_console.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 30s >> bot_console.log
ping -n 31 127.0.0.1 >nul
goto loop
