@echo off
rem aztla-pc.bat — auto-restart bot AztlaCoin di Windows (Task Scheduler)
rem CATATAN: stdout ke bot_console.log TERPISAH dari bot.log (milik logging
rem FileHandler) — dua handle ke file sama = PermissionError.
set PYTHONUTF8=1
setlocal
set "HERE=%~dp0"
cd /d "%HERE%"
:loop
python aztla_auto.py >> bot_console.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 30s >> bot_console.log
ping -n 31 127.0.0.1 >nul
goto loop
