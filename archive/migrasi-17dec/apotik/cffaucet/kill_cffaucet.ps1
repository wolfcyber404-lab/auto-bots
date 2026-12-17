# kill_cffaucet.ps1 — hentikan proses uji cffaucet (bukan loop bat)
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like "*cffaucet*" } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force
                   "killed PID " + $_.ProcessId }
$left = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like "*cffaucet*" }
if (-not $left) { "bersih: tidak ada proses cffaucet" }
