#!/bin/sh
# trawl_update_wsl.sh — update container TRAWL ke image terbaru (dijalankan di WSL Ubuntu APOTIK)
# Dipanggil: wsl.exe -d Ubuntu -u root --exec sh /root/trawl_update_wsl.sh
set -e
IMAGE=ghcr.io/germondai/trawl:latest
# ambil VISION_API_KEY dari container lama (fallback: konfigurasi tersimpan)
VISION_API_KEY=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' trawl 2>/dev/null \
  | grep '^VISION_API_KEY=' | cut -d= -f2-)
if [ -z "$VISION_API_KEY" ] && [ -f /root/.trawl_vision_key ]; then
  VISION_API_KEY=$(cat /root/.trawl_vision_key)
fi
export VISION_API_KEY
OLD_ID=$(docker inspect -f '{{.Id}}' "$IMAGE" 2>/dev/null || echo none)
echo "OLD_IMAGE_ID=$OLD_ID"
echo "PULL ..."
docker pull "$IMAGE" | tail -2
NEW_ID=$(docker inspect -f '{{.Id}}' "$IMAGE")
echo "NEW_IMAGE_ID=$NEW_ID"
if [ "$OLD_ID" = "$NEW_ID" ]; then
  echo "RESULT=already-latest"
  exit 0
fi
echo "RECREATE ..."
docker stop trawl >/dev/null 2>&1 || true
docker rm trawl >/dev/null 2>&1 || true
docker run -d --name trawl --restart unless-stopped \
  -p 127.0.0.1:8191:8191 \
  --shm-size 64m \
  -e MIMALLOC_PURGE_DELAY=0 \
  -e TRAWL_CAMOUFOX_CACHE_SEED_DIR=/opt/trawl-browser-cache \
  -e CAMOUFOX_EXECUTABLE_PATH=/opt/camoufox/camoufox \
  -e BROWSER_SESSION_TTL_SECONDS=600 \
  -e BUN_LOCKFILE_MIGRATION=false \
  -e CAMOUFOX_FPGEN_DATA=/opt/trawl-fpgen \
  -e BUN_AGENT_DISABLE=1 \
  -e BUN_DISABLE_SOURCEMAPS=1 \
  -e CAMOUFOX_GEOIP_AUTO_UPDATE=0 \
  -e BROWSER_SESSION_MAX_ENTRIES=16 \
  -e BUN_INSPECT=0 \
  -e "VISION_API_KEY=$VISION_API_KEY" \
  -e VISION_URL=https://generativelanguage.googleapis.com/v1beta/openai/chat/completions \
  -e VISION_MODEL=gemini-3.5-flash-lite \
  -e BROWSER_BLOCK_ADS=false \
  -e BUN_DEBUG=0 \
  -e BUN_DISABLE_CJS=1 \
  -e BROWSER_POOL_SIZE=5 \
  -e CAMOUFOX_INSTALL_DIR=/opt/camoufox \
  -e BUN_HTTP_KEEPALIVE=0 \
  "$IMAGE" >/dev/null
echo "VERIFY ..."
sleep 6
if docker ps --filter name=trawl --format '{{.Status}}' | grep -q Up; then
  echo "CONTAINER=Up"
else
  echo "CONTAINER=DOWN"
  echo "--- log ---"
  docker logs trawl 2>&1 | tail -15
  echo "ROLLBACK=$OLD_ID"
  docker rm -f trawl >/dev/null 2>&1 || true
  docker run -d --name trawl --restart unless-stopped \
    -p 127.0.0.1:8191:8191 --shm-size 64m \
    -e MIMALLOC_PURGE_DELAY=0 \
    -e TRAWL_CAMOUFOX_CACHE_SEED_DIR=/opt/trawl-browser-cache \
    -e CAMOUFOX_EXECUTABLE_PATH=/opt/camoufox/camoufox \
    -e BROWSER_SESSION_TTL_SECONDS=600 \
    -e BUN_LOCKFILE_MIGRATION=false \
    -e CAMOUFOX_FPGEN_DATA=/opt/trawl-fpgen \
    -e BUN_AGENT_DISABLE=1 \
    -e BUN_DISABLE_SOURCEMAPS=1 \
    -e CAMOUFOX_GEOIP_AUTO_UPDATE=0 \
    -e BROWSER_SESSION_MAX_ENTRIES=16 \
    -e BUN_INSPECT=0 \
    -e "VISION_API_KEY=$VISION_API_KEY" \
    -e VISION_URL=https://generativelanguage.googleapis.com/v1beta/openai/chat/completions \
    -e VISION_MODEL=gemini-3.5-flash-lite \
    -e BROWSER_BLOCK_ADS=false \
    -e BUN_DEBUG=0 \
    -e BUN_DISABLE_CJS=1 \
    -e BROWSER_POOL_SIZE=5 \
    -e CAMOUFOX_INSTALL_DIR=/opt/camoufox \
    -e BUN_HTTP_KEEPALIVE=0 \
    "$OLD_ID" >/dev/null
  echo "RESULT=rollback-ok"
  exit 2
fi
echo "RESULT=updated $OLD_ID -> $NEW_ID"
