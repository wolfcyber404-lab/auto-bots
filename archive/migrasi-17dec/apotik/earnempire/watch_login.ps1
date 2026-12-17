# watch_login.ps1 — picu CryptoFisher-PC lalu pantau hasil auto-login.
schtasks /run /tn "CryptoFisher-PC" | Out-Null
Start-Sleep -Seconds 12
$deadline = (Get-Date).AddSeconds(800)
$hit = ""
while ((Get-Date) -lt $deadline) {
  $c = Get-Content "$env:TEMP\cf_bot.log" -Tail 10 -Encoding UTF8 -ErrorAction SilentlyContinue
  $txt = ($c -join "`n")
  if ($txt -match "auto-login SUKSES|auto-login gagal|auto-login timeout|cookie masih VALID") { $hit = $txt; break }
  Start-Sleep -Seconds 15
}
if (-not $hit) { $hit = (Get-Content "$env:TEMP\cf_bot.log" -Tail 20 -Encoding UTF8) -join "`n" }
Write-Output "=== cf_bot.log ==="
Write-Output $hit
Write-Output "=== pro.log tail ==="
Get-Content "C:\Users\sshuser\auto-bots\cryptofisher\cryptofisher_pro.log" -Tail 6 -Encoding UTF8 -ErrorAction SilentlyContinue
Write-Output "=== python procs ==="
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  ForEach-Object { $_.ProcessId.ToString() + " || " + $_.CommandLine }
