# trawl_watchdog.ps1 - pulihkan TRAWL kalau sehat. ASCII-ONLY.
# Dijalankan Scheduled Task "TrawlWatchdog" tiap 30 menit.
# 09/12/2026: 409 (pool penuh = sesi sedang BEKERJA) TIDAK boleh dianggap
# macet - restart membunuh solve yang sedang berjalan. Restart hanya untuk
# 500 / koneksi mati. Kalau penuh, buang sesi idle dulu.
$ErrorActionPreference = 'Continue'
$log = 'C:\Users\sshuser\trawl\watchdog.log'
$docker = 'C:\Program Files\Docker\Docker\resources\bin\docker.exe'

function W($m) {
    Add-Content -Path $log -Value ("{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m)
}

function Get-StatusCode($err) {
    try {
        if ($err.Exception.Response) { return [int]$err.Exception.Response.StatusCode }
    } catch { }
    return 0
}

# 1. cek health via Windows (port 8191 di-forward WSL)
$healthy = $false
try {
    $h = Invoke-RestMethod 'http://127.0.0.1:8191/health' -TimeoutSec 15
    if ($h.status -eq 'ok' -or $h.status -eq 'starting') { $healthy = $true }
} catch { }

if ($healthy) {
    # /health bisa OK tapi pool sesi MACET (2026-12-08: POST /sessions -> 500
    # "session context cleanup timed out", bot tak bisa buat sesi baru).
    # Probe sesi; 409 = penuh tapi sehat (sedang solve) -> buang idle dulu.
    $sessOk = $false
    $probe = "wd" + (Get-Date -Format "HHmmss")
    for ($a = 0; $a -lt 3 -and -not $sessOk; $a++) {
        try {
            $null = Invoke-RestMethod 'http://127.0.0.1:8191/sessions' -Method Post `
                -ContentType 'application/json' `
                -Body ('{"id":"' + $probe + '","keepPage":true}') -TimeoutSec 25
            $sessOk = $true
        } catch {
            $code = Get-StatusCode $_
            if ($code -eq 409) {
                $busyN = 0
                $idleN = 0
                try {
                    $list = Invoke-RestMethod 'http://127.0.0.1:8191/sessions' -TimeoutSec 15
                    foreach ($s in $list.sessions) {
                        if ($s.busy) { $busyN++ } else { $idleN++ }
                    }
                    if ($idleN -gt 0) {
                        foreach ($s in $list.sessions) {
                            if (-not $s.busy) {
                                try { Invoke-RestMethod ('http://127.0.0.1:8191/sessions/' + $s.id) -Method Delete -TimeoutSec 15 | Out-Null } catch { }
                            }
                        }
                    }
                } catch { }
                if ($busyN -gt 0) {
                    W ("pool penuh tapi " + $busyN + " sesi sedang bekerja -> sehat")
                    $sessOk = $true
                    break
                }
                W ("pool penuh (409), buang " + $idleN + " sesi idle -> coba lagi")
                Start-Sleep 5
            } else {
                W ("probe gagal HTTP " + $code + " -> coba lagi")
                Start-Sleep 8
            }
        }
    }
    if ($sessOk) {
        try { Invoke-RestMethod ('http://127.0.0.1:8191/sessions/' + $probe) -Method Delete -TimeoutSec 15 | Out-Null } catch { }
        W "sehat"
        exit 0
    }
    W "pool MACET (POST /sessions gagal 3x) -> docker restart trawl"
    & $docker -H tcp://127.0.0.1:2375 restart trawl 2>$null | Out-Null
    Start-Sleep 30
    try {
        $null = Invoke-RestMethod 'http://127.0.0.1:8191/' -TimeoutSec 20
        W "restart pool SUKSES - TRAWL balik"
    } catch { W "restart pool - TRAWL belum balik, cek lagi 30 menit" }
    exit 0
}

W "TIDAK SEHAT - mulai pemulihan"

# 2. pastikan dockerd hidup (kalau mati, jalankan task WslDocker)
$eng = $false
try {
    $p = Start-Process $docker -ArgumentList '-H','tcp://127.0.0.1:2375','version' `
        -RedirectStandardOutput "$env:TEMP\wd.txt" -RedirectStandardError "$env:TEMP\wde.txt" `
        -PassThru -WindowStyle Hidden
    if ($p.WaitForExit(12000)) { $eng = ($p.ExitCode -eq 0) }
    else { try { $p.Kill() } catch { } }
} catch { }

if (-not $eng) {
    W "dockerd mati -> jalankan task WslDocker"
    schtasks /run /tn WslDocker | Out-Null
    Start-Sleep 25
}

# 3. pastikan container trawl ada & jalan
$st = & $docker -H tcp://127.0.0.1:2375 ps -a --filter name=trawl --format "{{.Status}}" 2>$null
W ("status container: " + $st)
if (-not $st) {
    W "container tidak ada -> jalankan ulang"
    & $docker -H tcp://127.0.0.1:2375 run -d --name trawl -p 127.0.0.1:8191:8191 `
        --restart unless-stopped ghcr.io/germondai/trawl:latest 2>$null | Out-Null
} elseif ($st -notmatch 'Up') {
    W "container mati -> docker start trawl"
    & $docker -H tcp://127.0.0.1:2375 start trawl 2>$null | Out-Null
} else {
    W "container Up tapi health gagal -> docker restart trawl"
    & $docker -H tcp://127.0.0.1:2375 restart trawl 2>$null | Out-Null
}
Start-Sleep 20

# 4. verifikasi (TRAWL butuh ~45 dtk untuk start -> tunggu sampai 90 dtk)
$ok2 = $false
for ($i = 0; $i -lt 6; $i++) {
    Start-Sleep 15
    try {
        $h2 = Invoke-RestMethod 'http://127.0.0.1:8191/health' -TimeoutSec 20
        if ($h2.status -eq 'ok' -or $h2.status -eq 'starting') { $ok2 = $true; break }
    } catch { }
}

if ($ok2) { W "PEMULIHAN SUKSES" } else { W "PEMULIHAN GAGAL - perlu investigasi manual" }
