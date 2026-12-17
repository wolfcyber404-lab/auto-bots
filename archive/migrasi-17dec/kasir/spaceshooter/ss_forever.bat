@echo off
REM SpaceShooter auto-all - restart terus kalau crash
:loop
"C:\Program Files\Python312\python.exe" -u "C:\Users\botkasir\spaceshooter\ss_bot.py"
ping -n 31 127.0.0.1 > NUL
goto loop
