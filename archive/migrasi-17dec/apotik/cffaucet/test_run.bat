@echo off
rem test_run.bat — jalankan cffaucet bot sekali untuk uji (tanpa loop)
set PYTHONUTF8=1
cd /d C:\Users\sshuser\cffaucet
python cffaucet_auto.py > bot_test.log 2>&1
