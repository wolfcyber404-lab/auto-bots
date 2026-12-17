#!/bin/bash
# Pantau IP publik — deteksi pindah jaringan (opsi 4: pindah WiFi lain).
# Kalau IP baru lolos test login limefaucet → nudge run-forever biar
# retry SEKARANG (bunuh sleep backoff-nya), bot hidup tanpa nunggu 10 menit.
cd "$(dirname "$0")" || exit 1
LOG=ip_watch.log
UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'

last="$(curl -s -m 10 https://api.ipify.org 2>/dev/null)"
echo "[$(date '+%F %T')] watch mulai, IP awal: ${last:-?}" >> "$LOG"

while true; do
  ip="$(curl -s -m 10 https://api.ipify.org 2>/dev/null)"
  if [ -n "$ip" ] && [ "$ip" != "$last" ]; then
    code="$(curl -s -m 15 -o /dev/null -w '%{http_code}' -X POST \
      https://limefaucet.com/api/auth/login \
      -H "User-Agent: $UA" -H 'Content-Type: application/json' \
      -H 'Origin: https://limefaucet.com' -H 'Referer: https://limefaucet.com/' \
      -d '{"email":"dodykurniawan7590@gmail.com"}')"
    echo "[$(date '+%F %T')] IP ${last:-?} -> $ip | login-test=$code" >> "$LOG"
    if [ "$code" = "200" ]; then
      rp="$(pgrep -f '^bash run-forever\.sh$' | head -1)"
      if [ -n "$rp" ]; then
        pkill -P "$rp" sleep 2>/dev/null
        echo "[$(date '+%F %T')] IP BERSIH — nudge run-forever (pid $rp), bot retry sekarang" >> "$LOG"
      fi
    fi
    last="$ip"
  fi
  sleep 45
done
