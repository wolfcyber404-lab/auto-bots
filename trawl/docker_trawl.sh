#!/bin/bash
# Restart Docker Desktop -> tunggu pipe engine (maks 10 menit) -> pull+run TRAWL -> health
export SSHPASS='VpsHp2026!'
OPTS="-o StrictHostKeyChecking=no -o ConnectTimeout=8"
HOST="sshuser@100.101.212.68"
DOCKER='"C:\Program Files\Docker\Docker\resources\bin\docker.exe"'

echo "=== [1] bersihkan proses Docker ==="
sshpass -e ssh $OPTS $HOST "taskkill /f /im \"Docker Desktop.exe\" 2>nul & taskkill /f /im com.docker.backend.exe 2>nul & echo cleaned" 2>/dev/null | tr -d '\r' | grep -i cleaned
sleep 5

echo "=== [2] start Docker Desktop ==="
sshpass -e ssh $OPTS $HOST "start \"\" \"C:\Program Files\Docker\Docker\Docker Desktop.exe\" & echo started" 2>/dev/null | tr -d '\r' | grep -i started

echo "=== [3] tunggu pipe engine (maks 10 menit) ==="
PIPE_OK=0
for i in $(seq 1 60); do
  R=$(sshpass -e ssh $OPTS $HOST "if exist \"\\\\.\\pipe\\dockerDesktopLinuxEngine\" echo PIPE-OK" 2>/dev/null | tr -d '\r' | grep -c "PIPE-OK")
  if [ "$R" -ge 1 ]; then echo "PIPE-OK setelah $((i*10)) detik"; PIPE_OK=1; break; fi
  sleep 10
done
if [ "$PIPE_OK" != "1" ]; then
  echo "!! PIPE TIDAK ADA dalam 10 menit - dump log error:"
  sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"Get-Content 'C:\Users\sshuser\AppData\Local\Docker\log\host\com.docker.backend.exe.log' -Tail 25\"" 2>/dev/null | tr -d '\r' | tail -25
  exit 1
fi

echo "=== [4] docker ps ==="
sshpass -e ssh $OPTS $HOST "$DOCKER ps -a --format \"{{.Names}} | {{.Status}} | {{.Ports}}\"" 2>&1 | tr -d '\r' | grep -viE "warning|post-quantum|store now|openssh"

echo "=== [5] pull ghcr.io/germondai/trawl:latest (~0.95GB) ==="
sshpass -e ssh $OPTS $HOST "$DOCKER pull ghcr.io/germondai/trawl:latest" 2>&1 | tr -d '\r' | grep -viE "warning|post-quantum|store now|openssh" | tail -12

echo "=== [6] run container (127.0.0.1:8191) ==="
sshpass -e ssh $OPTS $HOST "$DOCKER rm -f trawl 2>nul & $DOCKER run -d --name trawl -p 127.0.0.1:8191:8191 --restart unless-stopped ghcr.io/germondai/trawl:latest" 2>&1 | tr -d '\r' | grep -viE "warning|post-quantum|store now|openssh" | tail -3
sleep 15

echo "=== [7] health + scrape test ==="
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"(Invoke-RestMethod 'http://127.0.0.1:8191/health' -TimeoutSec 20) | ConvertTo-Json -Compress\"" 2>/dev/null | tr -d '\r'
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"\$b = @{url='https://example.com'; maxTimeout=60000} | ConvertTo-Json; \$r = Invoke-RestMethod 'http://127.0.0.1:8191/scrape' -Method Post -Body \$b -ContentType 'application/json' -TimeoutSec 90; 'tier=' + \$r.tier + ' ms=' + \$r.totalMs + ' bytes=' + \$r.html.Length\"" 2>/dev/null | tr -d '\r'

echo "=== [8] status bot (pastikan aman) ==="
sshpass -e ssh $OPTS $HOST "schtasks /query /fo csv" 2>/dev/null | tr -d '\r' | grep -iE "Lime|Turnstile|CFFaucet|Aztla|EarnEmpire|CryptoFisher|BotStatus|Bux4BTC"
echo "=== SELESAI DRIVER DOCKER+TRAWL ==="
