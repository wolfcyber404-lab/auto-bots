# force_restart_takeucoin.ps1 — matikan proses takeucoin_auto.py DAN task-nya,
# lalu start ulang. Dibutuhkan karena task memakai MultipleInstances IgnoreNew:
# Stop-ScheduledTask saja sering tidak mematikan proses python anaknya,
# sehingga Start-ScheduledTask diabaikan dan config baru tidak pernah termuat.

# 1) matikan proses yang command-line-nya BENAR-BENAR takeucoin_auto.py
#    (jangan pakai Get-Process nama-only — banyak bot python lain)
$procs = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -match 'takeucoin_auto\.py' }
foreach ($p in $procs) {
    Write-Output ("kill PID " + $p.ProcessId + " : " + $p.CommandLine)
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}
if (-not $procs) { Write-Output "tidak ada proses takeucoin_auto.py" }

Start-Sleep -Seconds 3

# 2) pastikan task-nya berhenti dulu supaya start berikutnya tidak di-ignore
Stop-ScheduledTask -TaskName "Takeucoin-PC" -ErrorAction SilentlyContinue
Start-Sleep -Seconds 4

# 3) start ulang
Start-ScheduledTask -TaskName "Takeucoin-PC"
Start-Sleep -Seconds 12

$t = Get-ScheduledTask -TaskName "Takeucoin-PC"
$i = Get-ScheduledTaskInfo -TaskName "Takeucoin-PC"
Write-Output ("TaskState : " + $t.State)
Write-Output ("LastRun   : " + $i.LastRunTime + " rc=" + $i.LastTaskResult)

$after = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -match 'takeucoin_auto\.py' }
foreach ($p in $after) { Write-Output ("NEW PID   : " + $p.ProcessId) }
