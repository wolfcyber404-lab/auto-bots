#!/bin/bash
# Tunggu PC kembali dari Tailscale (maks 25 menit) -> lanjut Phase C + verifikasi
export SSHPASS='VpsHp2026!'
OPTS="-o StrictHostKeyChecking=no -o ConnectTimeout=8"
HOST="sshuser@100.101.212.68"

echo "=== menunggu PC kembali (maks 25 menit, cek tiap 15 dtk) ==="
UP=0
for i in $(seq 1 100); do
  if tailscale ping --timeout 5s 100.101.212.68 2>/dev/null | grep -q "pong from"; then
    echo "tailscale pong setelah $((i*15)) detik"
    UP=1
    break
  fi
  sleep 15
done
if [ "$UP" != "1" ]; then echo "!! PC MASIH OFFLINE setelah 25 menit"; exit 1; fi

# tunggu ssh benar-benar siap
for i in $(seq 1 40); do
  if sshpass -e ssh $OPTS $HOST "echo ssh-OK" 2>/dev/null | grep -q "ssh-OK"; then echo "ssh-OK"; break; fi
  sleep 10
done

echo "=== log kick_bots ==="
sshpass -e ssh $OPTS $HOST "type C:\Users\sshuser\kick_bots.log" 2>/dev/null | tr -d '\r' | tail -10

echo "=== status tasks ==="
sshpass -e ssh $OPTS $HOST "schtasks /query /fo csv" 2>/dev/null | tr -d '\r' | grep -iE "Lime|Turnstile|CFFaucet|Aztla|EarnEmpire|CryptoFisher|BotStatus|Bux4BTC|BotBootKick"
sshpass -e ssh $OPTS $HOST 'powershell -NoProfile -Command "(Get-Process python -ErrorAction SilentlyContinue | Measure-Object).Count"' 2>/dev/null | tr -d '\r' | sed 's/^/python proses: /'

echo "=== Phase C (WSL + engine + pull TRAWL) ==="
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\sshuser\trawl_phase_c.ps1" 2>/dev/null | tr -d '\0' | sed 's/\r$//'

echo "=== verifikasi akhir ==="
echo "--- health:"
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"(Invoke-RestMethod 'http://127.0.0.1:8191/health' -TimeoutSec 15) | ConvertTo-Json -Compress\"" 2>/dev/null | tr -d '\r'
echo "--- docker ps:"
sshpass -e ssh $OPTS $HOST '"C:\Program Files\Docker\Docker\resources\bin\docker.exe" ps --format "{{.Names}} {{.Status}} {{.Ports}}"' 2>/dev/null | tr -d '\r'
echo "--- tasks bot:"
sshpass -e ssh $OPTS $HOST "schtasks /query /fo csv" 2>/dev/null | tr -d '\r' | grep -iE "Lime|Turnstile|CFFaucet|Aztla|EarnEmpire|CryptoFisher|BotStatus|Bux4BTC"
echo "=== SELESAI ==="
