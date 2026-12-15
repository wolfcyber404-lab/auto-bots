#!/bin/bash
# Reboot PC -> tunggu bangun -> verifikasi bot -> Phase C (WSL+engine+TRAWL) -> verifikasi akhir
export SSHPASS='VpsHp2026!'
OPTS="-o StrictHostKeyChecking=no -o ConnectTimeout=8"
HOST="sshuser@100.101.212.68"

echo "=== [1] minta reboot (user sudah izin) ==="
sshpass -e ssh $OPTS $HOST "shutdown /r /t 10" 2>&1 | tr -d '\r' | grep -viE "warning|post-quantum|store now|openssh" || true
echo "perintah reboot terkirim, menunggu PC mati + nyala lagi..."

echo "=== [2] tunggu PC bangun (maks 15 menit) ==="
UP=0
for i in $(seq 1 90); do
  sleep 10
  if sshpass -e ssh $OPTS -o BatchMode=no $HOST "echo ssh-OK" 2>/dev/null | grep -q "ssh-OK"; then
    echo "ssh-OK setelah $((i*10)) detik"
    UP=1
    break
  fi
done
if [ "$UP" != "1" ]; then echo "!! PC TIDAK KEMBALI dalam 15 menit"; exit 1; fi

echo "=== [3] tunggu BotBootKick selesai (jalan ~30 dtk setelah boot) ==="
sleep 75
echo "--- log kick:"
sshpass -e ssh $OPTS $HOST "type C:\Users\sshuser\kick_bots.log" 2>/dev/null | tr -d '\r' | tail -10

echo "=== [4] status tasks + proses python ==="
sshpass -e ssh $OPTS $HOST "schtasks /query /fo csv" 2>/dev/null | tr -d '\r' | grep -iE "Lime|Turnstile|CFFaucet|Aztla|EarnEmpire|CryptoFisher|BotStatus|Bux4BTC|BotBootKick"
sshpass -e ssh $OPTS $HOST 'powershell -NoProfile -Command "(Get-Process python -ErrorAction SilentlyContinue | Measure-Object).Count"' 2>/dev/null | tr -d '\r' | sed 's/^/python proses: /'

echo "=== [5] jalankan Phase C (WSL efektif -> engine -> pull TRAWL) ==="
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\sshuser\trawl_phase_c.ps1" 2>/dev/null | tr -d '\0' | sed 's/\r$//'

echo "=== [6] verifikasi akhir ==="
echo "--- health TRAWL:"
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"(Invoke-RestMethod 'http://127.0.0.1:8191/health' -TimeoutSec 15) | ConvertTo-Json -Compress\"" 2>/dev/null | tr -d '\r'
echo "--- docker ps:"
sshpass -e ssh $OPTS $HOST '"C:\Program Files\Docker\Docker\resources\bin\docker.exe" ps --format "{{.Names}} {{.Status}} {{.Ports}}"' 2>/dev/null | tr -d '\r'
echo "--- tasks bot:"
sshpass -e ssh $OPTS $HOST "schtasks /query /fo csv" 2>/dev/null | tr -d '\r' | grep -iE "Lime|Turnstile|CFFaucet|Aztla|EarnEmpire|CryptoFisher|BotStatus|Bux4BTC"
echo "--- bux4btc proses (harus 1):"
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"(Get-CimInstance Win32_Process -Filter 'Name=''python.exe''' | Where-Object CommandLine -like '*bux4btc*' | Measure-Object).Count\"" 2>/dev/null | tr -d '\r'
echo "=== SELESAI DRIVER REBOOT+TRAWL ==="
