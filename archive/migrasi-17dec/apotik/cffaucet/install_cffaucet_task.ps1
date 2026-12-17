# install_cffaucet_task.ps1 — daftarkan task CFFaucet-PC (auto-start saat
# boot, loop auto-restart via cffaucet-pc.bat, tanpa batas 72 jam).
$py = "C:\Users\sshuser\AppData\Local\Programs\Python\Python312\python.exe"
$bat = "C:\Users\sshuser\cffaucet\cffaucet-pc.bat"
$tn = "CFFaucet-PC"

$act = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$bat`""
$trg = New-ScheduledTaskTrigger -AtStartup
# PT0S = ExecutionTimeLimit unlimited (default 72 jam akan mematikan bot)
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $tn -Action $act -Trigger $trg `
        -Settings $set -User "sshuser" -Password "REDACTED_PC" -Force | Out-Null

# jalankan sekarang juga (bot harus hidup segera, tanpa tunggu reboot)
Start-ScheduledTask -TaskName $tn
Start-Sleep -Seconds 8

$t = Get-ScheduledTask -TaskName $tn
$i = Get-ScheduledTaskInfo -TaskName $tn
Write-Output ("State   : " + $t.State)
Write-Output ("LastRun : " + $i.LastRunTime + " rc=" + $i.LastTaskResult)
