# fix_time_limit.ps2 — tambah ExecutionTimeLimit=PT0S (unlimited) ke task
# LimeFaucet & TurnstileLocal supaya tidak berhenti otomatis setelah 72 jam.
# Encoding dipertahankan sesuai deklarasi XML asli (UTF-16) — itu sebabnya
# percobaan pertama (tulis UTF-8) ditolak schtasks.
foreach ($t in @("LimeFaucet","TurnstileLocal")) {
  $f = "$env:TEMP\$t.xml"
  cmd /c "schtasks /query /tn $t /xml > `"$f`""
  try { [xml]$x = Get-Content $f } catch { Write-Output "${t}: XML gagal dibaca"; continue }
  $settings = $x.DocumentElement.SelectSingleNode("/*[local-name()='Task']/*[local-name()='Settings']")
  if (-not $settings) { Write-Output "${t}: Settings tidak ada"; continue }
  $ns = "http://schemas.microsoft.com/windows/2004/02/mit/task"
  $existing = $settings.SelectSingleNode("*[local-name()='ExecutionTimeLimit']")
  if ($existing) {
    $existing.InnerText = "PT0S"
    Write-Output "${t}: ExecutionTimeLimit lama -> PT0S"
  } else {
    $el = $x.CreateElement("ExecutionTimeLimit", $ns)
    $el.InnerText = "PT0S"
    $settings.AppendChild($el) | Out-Null
    Write-Output "${t}: ExecutionTimeLimit DITAMBAH (PT0S)"
  }
  $x.Save($f)
  # /ru /rp wajib: XML ekspor tidak memuat password tersimpan,
  # tanpa itu schtasks menolak dengan "user name or password is incorrect".
  cmd /c "schtasks /create /tn $t /xml `"$f`" /f /ru sshuser /rp REDACTED_PC"
}
Write-Output "=== verifikasi ==="
foreach ($t in @("LimeFaucet","TurnstileLocal")) {
  $v = cmd /c "schtasks /query /tn $t /fo LIST /v"
  $lim = ($v | Select-String "Stop Task If Runs").Line
  $st  = ($v | Select-String "^Status:").Line
  Write-Output "${t} | $st | $lim"
}
