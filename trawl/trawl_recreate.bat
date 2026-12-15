@echo off
REM Ganti VISION_MODEL TRAWL ke gemini-3.5-flash (akurasi vision hCaptcha)
docker -H tcp://127.0.0.1:2375 inspect trawl --format "{{range .Config.Env}}{{println .}}{{end}}" > C:\trawl_env.txt
powershell -NoProfile -Command "(Get-Content C:\trawl_env.txt) -replace '^VISION_MODEL=.*$','VISION_MODEL=gemini-3.5-flash-lite' -replace '^BROWSER_POOL_SIZE=.*$','BROWSER_POOL_SIZE=5' | Set-Content C:\trawl_env.txt"
findstr /b VISION_MODEL C:\trawl_env.txt
findstr /b BROWSER_POOL_SIZE C:\trawl_env.txt
docker -H tcp://127.0.0.1:2375 stop trawl
docker -H tcp://127.0.0.1:2375 rm trawl
docker -H tcp://127.0.0.1:2375 run -d --name trawl -p 127.0.0.1:8191:8191 --restart unless-stopped --env-file C:\trawl_env.txt ghcr.io/germondai/trawl:latest
powershell -NoProfile -Command "Start-Sleep -Seconds 15; (Invoke-WebRequest 'http://127.0.0.1:8191/health' -TimeoutSec 20 -UseBasicParsing).Content"
echo.
docker -H tcp://127.0.0.1:2375 inspect trawl --format "{{range .Config.Env}}{{println .}}{{end}}" | findstr VISION
