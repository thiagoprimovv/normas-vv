#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
: "${REDE:?Informe o nome da rede Docker do proxy}"
test -s publico/normas.sqlite3
docker run -d --name normas-vv-api --restart unless-stopped \
  --network "$REDE" --network-alias normas-vv-api \
  --memory 320m --cpus 0.6 --pids-limit 64 --cap-drop ALL \
  --read-only --security-opt no-new-privileges --tmpfs /tmp:rw,size=16m \
  --log-opt max-size=5m --log-opt max-file=2 \
  -v "$PWD/app:/app:ro" -v "$PWD/publico:/publico:ro" \
  "${IMAGEM_NORMAS:-normas-vv:0.3}" python -m uvicorn api:app --host 0.0.0.0 --port 8080 \
  --no-access-log --limit-concurrency 24 --timeout-keep-alive 5
