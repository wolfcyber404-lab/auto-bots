#!/bin/bash
# Phase A: tunggu PC -> cek status -> aktifkan WSL2+VMP -> reboot (izin user) -> upload script install
export SSHPASS='VpsHp2026!'
HOST=sshuser@100.101.212.68
OPTS="-o StrictHostKeyChecking=no -o ConnectTimeout=10"
PHASE=/tmp/trawl_phase.txt
echo "STOPPED" > "$PHASE"

echo "=== A1: tunggu PC bangun (maks 25 menit) ==="
up=0
for i in $(seq 1 100); do
  if tailscale ping --timeout 4s --c 1 100.101.212.68 2>/dev/null | grep -q "pong from"; then
    echo "[$i] tailscale HIDUP"; up=1; break
  fi
  [ $((i % 4)) -eq 0 ] && echo "[$i] belum hidup"
  sleep 15
done
if [ "$up" != "1" ]; then
  echo "HASIL: PC MASIH MATI setelah 25 menit — perlu console provider"
  exit 1
fi

echo "=== A2: tunggu SSH (maks 6 menit) ==="
ok=0
for i in $(seq 1 24); do
  out=$(sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"'ssh-OK'\"" 2>/dev/null)
  [ -n "$out" ] && { echo "$out"; ok=1; break; }
  echo "ssh try $i gagal"; sleep 15
done
if [ "$ok" != "1" ]; then
  echo "HASIL: tailscale HIDUP tapi SSH MATI — perlu cek manual"
  exit 1
fi

echo "=== A3: status sehat (tasks / python / bux4btc / sshd) ==="
echo "--- running tasks:"
sshpass -e ssh $OPTS $HOST "schtasks /query /fo csv | findstr /i Running" | tr -d '\r' | head -30
echo "--- jumlah proses python:"
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"(Get-Process python -ErrorAction SilentlyContinue | Measure-Object).Count\"" | tr -d '\r'
echo "--- proses bux4btc (harus 1):"
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"(Get-CimInstance Win32_Process -Filter 'Name=''python.exe''' | Where-Object CommandLine -like '*bux4btc*' | Measure-Object).Count\"" | tr -d '\r'
echo "--- sshd:"
sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"(Get-Service sshd).Status\"" | tr -d '\r'
echo "--- elevasi token:"
sshpass -e ssh $OPTS $HOST "whoami /groups" | tr -d '\r' | grep -i mandatory

echo "=== A4: aktifkan WSL2 + VirtualMachinePlatform (DISM, tanpa reboot) ==="
sshpass -e ssh $OPTS $HOST "dism /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart" | tr -d '\r' | tail -10
sshpass -e ssh $OPTS $HOST "dism /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart" | tr -d '\r' | tail -10

echo "=== A5: verifikasi state fitur ==="
STATE=$(sshpass -e ssh $OPTS $HOST "powershell -NoProfile -Command \"(Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Windows-Subsystem-Linux).State; (Get-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform).State\"" | tr -d '\r' | paste -sd, -)
echo "state: $STATE"

echo "=== A6: upload script install TRAWL ==="
if sshpass -e scp $OPTS /root/trawl_install.ps1 $HOST:C:/Users/sshuser/trawl_install.ps1; then
  echo "scp OK"
else
  echo "scp GAGAL"
fi

echo "=== A7: keputusan reboot ==="
case "$STATE" in
  *EnablePending*)
    echo "fitur ter-stage -> reboot kedua (izin user: 'Aktifkan + reboot sekarang')"
    if sshpass -e ssh $OPTS $HOST "shutdown /r /t 20 /c \"Reboot aktifasi WSL2 untuk TRAWL\""; then
      echo "REBOOT_DIKIRIM"
      echo "REBOOT_SENT" > "$PHASE"
    else
      echo "REBOOT GAGAL dikirim"
    fi
    ;;
  *Enabled*)
    echo "fitur SUDAH aktif — tidak perlu reboot, langsung menuju install"
    echo "NO_REBOOT" > "$PHASE"
    ;;
  *)
    echo "state tidak dikenal ($STATE) — TIDAK reboot, perlu investigasi"
    ;;
esac
echo "=== SELESAI PHASE A ==="
