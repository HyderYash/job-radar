#!/bin/bash
set -euo pipefail
command -v docker >/dev/null || { echo 'Install/start Docker Desktop first.'; exit 1; }
docker info >/dev/null 2>&1 || { echo 'Start Docker Desktop, then run this again.'; exit 1; }
ROOT="$HOME/.job-radar/searxng"
mkdir -p "$ROOT/config" "$ROOT/data"
if [ ! -f "$ROOT/config/settings.yml" ]; then
  SECRET=$(openssl rand -hex 32)
  umask 077
  cat > "$ROOT/config/settings.yml" <<EOF
use_default_settings: true
server:
  secret_key: "$SECRET"
  limiter: false
  public_instance: false
search:
  formats:
    - html
    - json
  safe_search: 1
EOF
  chmod 644 "$ROOT/config/settings.yml"
fi
if docker container inspect job-radar-searxng >/dev/null 2>&1; then
  docker start job-radar-searxng >/dev/null
else
  docker run -d --name job-radar-searxng --restart unless-stopped \
    -p 127.0.0.1:8088:8080 \
    -v "$ROOT/config:/etc/searxng" \
    -v "$ROOT/data:/var/cache/searxng" \
    docker.io/searxng/searxng:latest
fi
printf '\nLocal search: http://localhost:8088\nTest once the container is ready:\n'
printf '%s\n' "curl -G 'http://localhost:8088/search' --data-urlencode 'q=remote AI engineer India' --data-urlencode 'format=json'"
printf '\nPython uses http://127.0.0.1:8088/search.\n'
