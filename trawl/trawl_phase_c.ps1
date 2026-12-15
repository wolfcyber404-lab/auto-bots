# trawl_phase_c.ps1 - perbaiki WSL (stub -> paket lengkap) -> engine -> install TRAWL
# ASCII-ONLY. Log: C:\Users\sshuser\trawl_install.log
$ErrorActionPreference = 'Continue'
$log = 'C:\Users\sshuser\trawl_install.log'
function W($m) {
    $t = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $m"
    Write-Host $t
    Add-Content -Path $log -Value $t
}
function Clean([string]$s) {
    if ($null -eq $s) { return '' }
    return $s.Replace([string][char]0, '')
}
function Eng-Chk {
    $p = Start-Process $script:docker -ArgumentList 'info' `
        -RedirectStandardOutput "$env:TEMP\dd.txt" -RedirectStandardError "$env:TEMP\dde.txt" `
        -PassThru -WindowStyle Hidden
    if (-not $p.WaitForExit(8000)) { try { $p.Kill() } catch {}; return $false }
    if ($p.ExitCode -ne 0) { return $false }
    $t = Get-Content "$env:TEMP\dd.txt" -Raw -ErrorAction SilentlyContinue
    return ($t -match 'Server Version')
}

$docker = "$env:ProgramFiles\Docker\Docker\resources\bin\docker.exe"
$ddExe = 'C:\Program Files\Docker\Docker\Docker Desktop.exe'

W "=== PHASE C: perbaiki WSL + install TRAWL ==="

W "1. state wsl saat ini (stub = print usage)"
$st = Clean (& wsl --status 2>&1 | Out-String)
W ("   " + $st.Trim())

W "2. install WSL lengkap: wsl --install --web-download --no-distribution"
$ins = Clean (& wsl --install --web-download --no-distribution 2>&1 | Out-String)
W ("   " + $ins.Trim())

W "3. test: wsl --set-default-version 2"
$sv = Clean (& wsl --set-default-version 2 2>&1 | Out-String)
W ("   " + $sv.Trim())
if ($sv -match 'Usage:') {
    W "3b. masih stub - fallback: wsl --install --inbox --no-distribution"
    $ib = Clean (& wsl --install --inbox --no-distribution 2>&1 | Out-String)
    W ("   " + $ib.Trim())
    $sv = Clean (& wsl --set-default-version 2 2>&1 | Out-String)
    W ("   set-default: " + $sv.Trim())
}

W "4. coba wsl --update (kernel) - abaikan kalau tidak didukung"
$wu = Clean (& wsl --update 2>&1 | Out-String)
W ("   " + $wu.Trim())
$wv = Clean (& wsl --version 2>&1 | Out-String)
W ("   wsl --version: " + ($wv.Trim() -replace '\s+', ' '))

W "5. (re)start Docker Desktop"
Get-Process 'Docker Desktop' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep 2
if (Test-Path $ddExe) { Start-Process $ddExe } else { W "!! Docker Desktop.exe tidak ada"; exit 1 }

W "6. tunggu engine (maks 5 menit, tiap probe dibatasi 8 dtk)"
$ok = $false
$dl = (Get-Date).AddMinutes(5)
while ((Get-Date) -lt $dl) {
    if (Eng-Chk) { $ok = $true; break }
    Start-Sleep 6
}
if (-not $ok) { W "ENGINE TIDAK SIAP dalam 5 menit - perlu investigasi lagi"; exit 1 }
W "engine SIAP"

W "7. pull ghcr.io/germondai/trawl:latest (~0.95GB)"
& $docker pull ghcr.io/germondai/trawl:latest 2>&1 | ForEach-Object { W ("pull: " + $_) }
if ($LASTEXITCODE -ne 0) { W "PULL GAGAL"; exit 1 }

W "8. run container trawl - port 127.0.0.1:8191"
& $docker rm -f trawl 2>$null | Out-Null
& $docker run -d --name trawl -p 127.0.0.1:8191:8191 --restart unless-stopped ghcr.io/germondai/trawl:latest 2>&1 | ForEach-Object { W ("run: " + $_) }
if ($LASTEXITCODE -ne 0) { W "RUN GAGAL"; exit 1 }
Start-Sleep 12

W "9. health check + uji scrape example.com"
try {
    $h = Invoke-RestMethod 'http://127.0.0.1:8191/health' -TimeoutSec 20
    W ("health: status=" + $h.status + " uptime=" + $h.uptime + "s")
} catch { W ("HEALTH GAGAL: " + $_); exit 1 }
try {
    $body = @{ url = 'https://example.com'; maxTimeout = 60000 } | ConvertTo-Json
    $r = Invoke-RestMethod 'http://127.0.0.1:8191/scrape' -Method Post -Body $body `
        -ContentType 'application/json' -TimeoutSec 90
    W ("scrape OK: tier=" + $r.tier + " totalMs=" + $r.totalMs + " bytes=" + ($r.html).Length)
} catch { W ("scrape UJI GAGAL: " + $_) }

W "=== SELESAI PHASE C: TRAWL SIAP DI PC ==="
