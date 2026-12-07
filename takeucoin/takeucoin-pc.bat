@echo off
rem takeucoin-pc.bat — auto-restart bot takeucoin di Windows
rem CATATAN: JANGAN redirect stdout ke bot.log — bot sudah menulis bot.log
rem sendiri lewat log(); dua handle ke file sama = PermissionError.
set PYTHONUTF8=1
setlocal
set "HERE=%~dp0"
cd /d "%HERE%"
:loop
python takeucoin_auto.py >> bot_console.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 30s >> bot_console.log
ping -n 31 127.0.0.1 >nul
goto loop
