# cr_diag.ps1 - diagnosa task Crinf-Kasir (ASCII)
$t = Get-ScheduledTask -TaskName "Crinf-Kasir" -ErrorAction SilentlyContinue
if (-not $t) { "TASK TIDAK ADA"; exit }
"state: " + $t.State
$t.Actions | ForEach-Object { "exec: " + $_.Execute + " args: " + $_.Arguments }
"principal: user=" + $t.Principal.UserId + " logon=" + $t.Principal.LogonType + " runlevel=" + $t.Principal.RunLevel
$i = Get-ScheduledTaskInfo -TaskName "Crinf-Kasir"
"lastRun: " + $i.LastRunTime + " lastResult: 0x" + $i.LastTaskResult.ToString("X8")
"nextRun: " + $i.NextRunTime
"--- proses crinf ---"
$p = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like "*crinf_bot*" }
if ($p) { $p | ForEach-Object { "PID " + $_.ProcessId + " " + $_.CommandLine.Substring(0,[Math]::Min(130,$_.CommandLine.Length)) } } else { "(tidak ada)" }
"--- bat ada? ---"
Test-Path C:\Users\botkasir\crinf\run-forever.bat
"--- log tail ---"
if (Test-Path C:\Users\botkasir\crinf\cr_bot.log) { Get-Content C:\Users\botkasir\crinf\cr_bot.log -Tail 6 }
