#!/data/data/com.termux/files/usr/bin/bash
# Launcher lime untuk Termux: satu sesi proot detached yang MEMBAWA
# run-forever.sh sebagai proses utama → proot hidup selama bot hidup,
# tak mati karena --kill-on-exit saat shell login selesai.
DIR="$(cd "$(dirname "$0")" && pwd)"
LOG="$DIR/bot.log"

# cegah dobel: cukup cari proses run-forever di host
if ps -ef | grep -E "[r]un-forever\.sh" >/dev/null 2>&1; then
  echo "[lime] sudah jalan (PID $(ps -ef | grep -E '[r]un-forever\.sh' | awk '{print $2}' | head -1)) — batal"
  exit 0
fi

command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock

# tunggu DNS/jaringan benar-benar siap sebelum masuk proot
for i in $(seq 1 12); do
  if python3 -c "import socket; socket.gethostbyname('limefaucet.com')" 2>/dev/null; then break; fi
  sleep 5
done

setsid nohup proot-distro login ubuntu -- bash -lc \
  "export TZ=Asia/Jakarta; cd /mnt/sdcard/Download/limefaucet-auto && exec bash run-forever.sh" \
  >> "$LOG" 2>&1 < /dev/null &
sleep 3
if ps -ef | grep -E "[r]un-forever\.sh" >/dev/null 2>&1; then
  echo "[lime] OK — PID $(ps -ef | grep -E '[r]un-forever\.sh' | awk '{print $2}' | head -1)"
else
  echo "[lime] GAGAL start, log:"
  tail -20 "$LOG"
  exit 1
fi
