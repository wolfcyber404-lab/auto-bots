# trawl_captcha_check.ps1 - lokasi + URL trawl_captcha.py
Get-ChildItem C:\Users\sshuser\trawl_captcha.py,
  C:\Users\sshuser\cffaucet\trawl_captcha.py,
  C:\Users\sshuser\faucetjems\trawl_captcha.py -ErrorAction SilentlyContinue |
  Select-Object FullName, Length | Format-Table -AutoSize | Out-String
$src = $null
foreach ($c in @('C:\Users\sshuser\trawl_captcha.py',
                 'C:\Users\sshuser\cffaucet\trawl_captcha.py',
                 'C:\Users\sshuser\faucetjems\trawl_captcha.py')) {
  if (Test-Path $c) { $src = $c; break }
}
if ($src) {
  "sumber: $src"
  Select-String -Path $src -Pattern '8191', 'TRAWL_URL', 'http://' |
    Select-Object -First 10 |
    ForEach-Object {
      $t = $_.Line.Trim()
      $_.LineNumber.ToString() + ": " + $t.Substring(0, [Math]::Min(110, $t.Length))
    }
}
"=== logika root cffaucet (baris 160-175) ==="
$lines = Get-Content C:\Users\sshuser\cffaucet\cffaucet_auto.py
for ($i = 159; $i -lt 175 -and $i -lt $lines.Count; $i++) {
  "" + ($i + 1) + ": " + $lines[$i]
}

