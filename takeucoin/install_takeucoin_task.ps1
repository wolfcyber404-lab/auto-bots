# install_takeucoin_task.ps1 — daftarkan task Takeucoin-PC
# (auto-start saat boot, loop auto-restart via takeucoin-pc.bat, tanpa batas 72 jam)
#
# Password akun PC diambil dari secrets.env (di-gitignore) supaya tidak
# ikut ter-commit ke repo publik. Kalau file tidak ada, pakai env PC_PASSWORD.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = "C:\Users\sshuser\AppData\Local\Programs\Python\Python312\python.exe"
$bat = Join-Path $here "takeucoin-pc.bat"
$tn = "Takeucoin-PC"

$pw = $env:PC_PASSWORD
if (-not $pw) {
    $sf = Join-Path $here "secrets.env"
    if (Test-Path $sf) {
        Get-Content $sf | ForEach-Object {
            if ($_ -match '^\s*PC_PASSWORD\s*=\s*(.+?)\s*$') { $pw = $Matches[1] }
        }
    }
}
if (-not $pw) {
    Write-Output "ERROR: PC_PASSWORD tidak ditemukan di secrets.env maupun env."
    exit 1
}

$act = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$bat`""
$trg = New-ScheduledTaskTrigger -AtStartup
# PT0S = ExecutionTimeLimit unlimited (default 72 jam akan mematikan bot)
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $tn -Action $act -Trigger $trg `
        -Settings $set -User "sshuser" -Password $pw -Force | Out-Null

# jalankan sekarang juga (bot harus hidup segera, tanpa tunggu reboot)
Start-ScheduledTask -TaskName $tn
Start-Sleep -Seconds 8

$t = Get-ScheduledTask -TaskName $tn
$i = Get-ScheduledTaskInfo -TaskName $tn
Write-Output ("State   : " + $t.State)
Write-Output ("LastRun : " + $i.LastRunTime + " rc=" + $i.LastTaskResult)
