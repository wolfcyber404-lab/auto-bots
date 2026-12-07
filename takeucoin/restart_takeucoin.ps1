# restart_takeucoin.ps1 — restart task Takeucoin-PC dengan rapi
Stop-ScheduledTask -TaskName "Takeucoin-PC" -ErrorAction SilentlyContinue
Start-Sleep -Seconds 4
Start-ScheduledTask -TaskName "Takeucoin-PC"
Start-Sleep -Seconds 12

$t = Get-ScheduledTask -TaskName "Takeucoin-PC"
$i = Get-ScheduledTaskInfo -TaskName "Takeucoin-PC"
Write-Output ("State   : " + $t.State)
Write-Output ("LastRun : " + $i.LastRunTime + " rc=" + $i.LastTaskResult)
