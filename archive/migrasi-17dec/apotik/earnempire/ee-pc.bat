@echo off
rem EarnEmpire auto — dijalankan Task Scheduler tiap 10 menit.
rem Log dibatasi 5 MB: file lama dibuang supaya tidak membesar selamanya.
cd /d C:\Users\sshuser\earnempire
if exist run.log for %%A in (run.log) do if %%~zA GTR 5000000 del /q run.log
python ee_auto.py --notify >> run.log 2>&1
