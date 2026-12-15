# trawl_install.ps1 - install TRAWL di PC (WSL2 + Docker Desktop + image)
# HARUS ASCII-ONLY (PowerShell 5.1 baca non-BOM sebagai ANSI; UTF-8 merusak parse)
# Log: C:\Users\sshuser\trawl_install.log
$ErrorActionPreference = 'Continue'
$log = 'C:\Users\sshuser\trawl_install.log'
function W($m) {
    $t = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $m"
    Write-Host $t
    Add-Content -Path $log -Value $t
}
function Wait-Docker([int]$minutes) {
    $deadline = (Get-Date).AddMinutes($minutes)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep 5
        if (Test-Path $script:docker) {
            & $script:docker info *> $null
            if ($LASTEXITCODE -eq 0) { return $true }
        }
    }
    return $false
}

W "=== PHASE: install TRAWL ==="
$docker = "$env:ProgramFiles\Docker\Docker\resources\bin\docker.exe"
$ddExe = 'C:\Program Files\Docker\Docker\Docker Desktop.exe'

W "1. set WSL default version 2"
wsl --set-default-version 2 2>&1 | ForEach-Object { W "wsl: $_" }

W "2. unduh Docker Desktop installer (curl.exe, ~500MB)"
$setup = 'C:\Users\sshuser\DockerDesktopInstaller.exe'
if (!(Test-Path $setup) -or ((Get-Item $setup).Length -lt 100MB)) {
    & curl.exe -L --retry 3 --connect-timeout 30 -o $setup 'https://desktop.docker.com/win/main/amd64/Docker%20Desktop%20Installer.exe'
    if ($LASTEXITCODE -ne 0 -or !(Test-Path $setup)) { W "UNDUH GAGAL, curl exit=$LASTEXITCODE"; exit 1 }
}
W ("ukuran installer: {0:N0} byte" -f (Get-Item $setup).Length)

W "3. install Docker Desktop silent (backend wsl-2)"
$p = Start-Process -FilePath $setup -ArgumentList 'install','--quiet','--accept-license','--backend=wsl-2','--always-run-service' -Wait -PassThru
W "installer exit code: $($p.ExitCode)"
if ($p.ExitCode -ne 0) { W "INSTALL GAGAL"; exit 1 }

W "4. batasi memori WSL 3GB (.wslconfig)"
@"
[wsl2]
memory=3GB
processors=4
swap=2GB
"@ | Set-Content -Path "$env:USERPROFILE\.wslconfig" -Encoding ascii
W ".wslconfig ditulis"

W "5. start Docker Desktop + tunggu engine (maks 3 menit)"
if (Test-Path $ddExe) { Start-Process $ddExe } else { W "!! Docker Desktop.exe tidak ketemu" }
if (Wait-Docker 3) {
    W "docker engine SIAP"
} else {
    W "engine belum siap - coba update kernel WSL (msi bawaan Docker)"
    $upd = "$env:ProgramFiles\Docker\Docker\resources\wsl\wsl_update_x64.msi"
    if (-not (Test-Path $upd)) { $upd = "$env:ProgramFiles\Docker\Docker\resources\wsl\wsl.msi" }
    if (Test-Path $upd) {
        W "msi kernel: $upd"
        Start-Process msiexec.exe -ArgumentList "/i `"$upd`" /qn /norestart" -Wait
        W "msi selesai - restart Docker Desktop"
        Stop-Process -Name 'Docker Desktop' -Force -ErrorAction SilentlyContinue
        Start-Sleep 5
        if (Test-Path $ddExe) { Start-Process $ddExe }
        if (Wait-Docker 3) { W "docker engine SIAP setelah kernel update" }
        else { W "ENGINE TETAP TIDAK SIAP"; exit 1 }
    } else {
        W "msi kernel tidak ditemukan: $upd"; exit 1
    }
}

W "6. pull ghcr.io/germondai/trawl:latest (~0.95GB)"
& $docker pull ghcr.io/germondai/trawl:latest 2>&1 | ForEach-Object { W "pull: $_" }
if ($LASTEXITCODE -ne 0) { W "PULL GAGAL"; exit 1 }

W "7. jalankan container trawl - port 8191 localhost only"
& $docker rm -f trawl 2>$null | Out-Null
& $docker run -d --name trawl -p 127.0.0.1:8191:8191 --restart unless-stopped ghcr.io/germondai/trawl:latest | ForEach-Object { W "run: $_" }
Start-Sleep 10

W "8. health check"
try {
    $h = Invoke-RestMethod 'http://127.0.0.1:8191/health' -TimeoutSec 15
    W ("health: status={0} uptime={1}s" -f $h.status, $h.uptime)
} catch { W "HEALTH GAGAL: $_"; exit 1 }

W "9. uji scrape example.com dari PC"
try {
    $body = @{ url = 'https://example.com'; maxTimeout = 60000 } | ConvertTo-Json
    $r = Invoke-RestMethod 'http://127.0.0.1:8191/scrape' -Method Post -Body $body `
        -ContentType 'application/json' -TimeoutSec 90
    W ("scrape OK: tier={0} totalMs={1} bytes={2}" -f $r.tier, $r.totalMs, ($r.html).Length)
} catch { W "scrape UJI GAGAL: $_" }

W "=== SELESAI: TRAWL SIAP DI PC ==="
