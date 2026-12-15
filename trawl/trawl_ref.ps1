# trawl_ref.ps1 - cek referensi TRAWL/IP di dua bot
"=== cffaucet ==="
Select-String -Path C:\Users\sshuser\cffaucet\cffaucet_auto.py -Pattern 'TRAWL_', '100.101', '8191', 'localhost' |
  Select-Object -First 12 |
  ForEach-Object { $_.LineNumber.ToString() + ": " + $_.Line.Trim().Substring(0, [Math]::Min(110, $_.Line.Trim().Length)) }
"=== faucetjems ==="
Select-String -Path C:\Users\sshuser\faucetjems\faucetjems_auto.py -Pattern 'TRAWL_', '100.101', '8191', 'localhost' |
  Select-Object -First 12 |
  ForEach-Object { $_.LineNumber.ToString() + ": " + $_.Line.Trim().Substring(0, [Math]::Min(110, $_.Line.Trim().Length)) }
