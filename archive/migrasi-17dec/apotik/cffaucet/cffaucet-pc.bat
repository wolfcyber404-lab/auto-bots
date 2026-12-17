@echo off
rem cffaucet-pc.bat — auto-restart cffaucet bot di Windows
rem (pengganti run.sh xvfb — PC punya desktop, Chromium jalan langsung)
rem CATATAN: JANGAN redirect stdout ke bot.log — bot sudah menulis bot.log
rem sendiri lewat logging.FileHandler; dua handle ke file sama = PermissionError.
set PYTHONUTF8=1
setlocal
set "HERE=%~dp0"
cd /d "%HERE%"
:loop
python cffaucet_auto.py >> bot_console.log 2>&1
echo [%date% %time%] bot keluar, restart dalam 30s >> bot_console.log
ping -n 31 127.0.0.1 >nul
goto loop
