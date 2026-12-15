#!/bin/bash
# Phase B: tunggu PC (pasca reboot WSL2) -> jalankan trawl_install.ps1 -> verifikasi akhir
export SSHPASS='VpsHp2026!'
HOST=sshuser@100.101.212.68
OPTS="-o StrictHostKeyChecking=no -o ConnectTimeout=10"
PHASE=$(cat /tmp/trawl_phase.txt 2>/dev/null || echo STOPPED)
echo "phase marker: $PHASE"

if [ "$PHASE" = "REBOOT_SENT" ]; then
  echo "=== B1: tunggu PC MATI dulu (reboot dikirim) ==="
  down=0
  for i in $(seq 1 16); do
    if ! tailscale ping --timeout 4s --c 1 100.101.212.68 2>/dev/null | grep -q "pong from"; then
      echo "[$i] PC sudah mati"; down=1; break
    fi
    sleep 10
  done
  [ "$down" = "1" ] || echo "(PC tidak terlihat mati — lanjut tunggu bangun)"

  echo "=== B2: tunggu PC bangun lagi (maks 25 menit) ==="
  up=0
  for i in $(seq 1 100); do
    if tailscale ping --timeout 4s --c 1 100.101.212.68 2>/dev/null | grep -q "pong from"; then
      echo "[$i] tailscale HIDUP"; up=1; break
    fi
    [ $((i % 4)) -eq 0 ] && echo "[$i] belum hidup"
    sleep 15
  done
  if [ "$up" != "1" ]; then
    echo "HASIL: PC tidak bangun dalam 25 menit — PERLU CEK MANUAL"
    exit 1
  fi
fi

echo "=== B3: tunggu SSH siap (maks 8 menit) ==="
ok=0
for i in $(seq 1 32); do
  out=$(sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"'ssh-OK'\"" 2>/dev/null)
  [ -n "$out" ] && { echo "$out"; ok=1; break; }
  echo "ssh try $i gagal"; sleep 15
done
if [ "$ok" != "1" ]; then
  echo "HASIL: tailscale HIDUP tapi SSH MATI — PERLU CEK MANUAL"
  exit 1
fi

echo "=== B3.5: hidupkan task bot yang mati setelah boot ==="
for t in LimeFaucet TurnstileLocal CFFaucet-PC AztlaCoin-PC CryptoFisher-PC EarnEmpire-Auto; do
  if sshpass -e ssh $OPTS $HOST "schtasks /query /tn $t" 2>/dev/null | tr -d '\r' | grep -qi "Running"; then
    echo "$t: OK Running"
  else
    echo "$t: mati -> kick"
    sshpass -e ssh $OPTS $HOST "schtasks /run /tn $t" 2>/dev/null | tr -d '\r' | grep -i success || echo "   (kick gagal)"
  fi
done

echo "=== B4: cek WSL2 aktif sebelum install ==="
sshpass -e ssh $OPTS $HOST "wsl --status" | tr -d '\r' | head -8
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"(Get-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform).State\"" | tr -d '\r'

echo "=== B4.5: update kernel WSL (abaikan kalau sudah baru/tdk didukung) ==="
sshpass -e ssh $OPTS $HOST "wsl --update" | tr -d '\r' | tail -6

echo "=== B5: jalankan trawl_install.ps1 (download Docker + pull image, bisa 10-30 menit) ==="
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -ExecutionPolicy Bypass -File C:/Users/sshuser/trawl_install.ps1" 2>&1 | tr -d '\r'

echo "=== B6: verifikasi akhir ==="
echo "--- health TRAWL dari PC:"
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"(Invoke-RestMethod 'http://127.0.0.1:8191/health' -TimeoutSec 15).status\"" | tr -d '\r'
echo "--- container:"
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"& 'C:\Program Files\Docker\Docker\resources\bin\docker.exe' ps --format '{{.Names}} {{.Status}} {{.Ports}}'\"" | tr -d '\r'
echo "--- running tasks:"
sshpass -e ssh $OPTS $HOST "schtasks /query /fo csv | findstr /i Running" | tr -d '\r' | head -30
echo "--- proses bux4btc (harus 1):"
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"(Get-CimInstance Win32_Process -Filter 'Name=''python.exe''' | Where-Object CommandLine -like '*bux4btc*' | Measure-Object).Count\"" | tr -d '\r'
echo "=== SELESAI PHASE B ==="
