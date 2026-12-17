@echo off
cd /d C:\Users\sshuser\auto-bots\cryptofisher
set PYTHONUTF8=1
python -u cf_manual.py > cf_manual.log 2>&1
