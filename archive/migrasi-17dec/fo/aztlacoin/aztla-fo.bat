@echo off
rem aztla-fo.bat - launcher frontoffice
set PYTHONUTF8=1
setlocal
set "HERE=%~dp0"
cd /d "%HERE%"
:loop
D:\Python312\python.exe aztla_auto.py >> bot_console.log 2>&1
echo [%date% %time%] keluar, restart 30s >> bot_console.log
ping -n 31 127.0.0.1 >nul
goto loop
