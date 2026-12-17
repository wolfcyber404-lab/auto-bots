#!/bin/bash
# Dijalankan DI DALAM proot Ubuntu. Loop selamanya: bot exit/crash →
# tunggu 30s → start lagi. Sesi proot hidup selama loop ini hidup
# (launch dari Termux pakai exec, jadi --kill-on-exit tak membunuh
# bot saat shell login keluar).
cd "$(dirname "$0")" || exit 1
echo "[$(date '+%F %T')] run-forever dimulai"
while true; do
  /usr/bin/python3 limefaucet_auto.py --youtube-max 10 --youtube-interval 600 >> bot.log 2>&1
  rc=$?
  # rc=3 = login gagal (403 VPN/Proxy) — jangan spam tiap 30s, bisa
  # memperpanjang blokir IP. Tunggu 10 menit, coba lagi.
  if [ "$rc" = "3" ]; then
    echo "[$(date '+%F %T')] bot exit rc=3 (login 403 VPN/Proxy) — backoff 10m" >> bot.log
    sleep 600
  else
    echo "[$(date '+%F %T')] bot exit rc=$rc — restart dalam 30s" >> bot.log
    sleep 30
  fi
done
