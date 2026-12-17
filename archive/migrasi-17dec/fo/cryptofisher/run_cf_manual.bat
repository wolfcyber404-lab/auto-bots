@echo off
cd /d C:\Users\sshuser\auto-bots\cryptofisher
set PYTHONUTF8=1
"C:\Users\sshuser\AppData\Local\Programs\Python\Python312\python.exe" -u cf_manual.py >> cf_login_live.log 2>&1