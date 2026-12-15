# trawl_ready.ps1 - cek reachability TRAWL + logika import faucetjems + env API
"=== TRAWL dari PC ini ==="
try {
  $r = Invoke-WebRequest -Uri 'http://100.101.212.68:8191/health' -TimeoutSec 8 -UseBasicParsing
  "HTTP " + $r.StatusCode + " :: " + $r.Content.Substring(0, [Math]::Min(160, $r.Content.Length))
} catch { "GAGAL: " + $_.Exception.Message }
"=== env override di trawl_captcha? ==="
Select-String -Path C:\Users\sshuser\trawl_captcha.py -Pattern 'environ', 'getenv' |
  ForEach-Object {
    $t = $_.Line.Trim()
    $_.LineNumber.ToString() + ": " + $t.Substring(0, [Math]::Min(110, $t.Length))
  }
"=== logika root faucetjems ==="
$lines = Get-Content C:\Users\sshuser\faucetjems\faucetjems_auto.py
for ($i = 283; $i -lt 300 -and $i -lt $lines.Count; $i++) {
  "" + ($i + 1) + ": " + $lines[$i]
}
