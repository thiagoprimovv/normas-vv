#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
: "${REDE:?Informe o nome da rede Docker do proxy}"
: "${MCP_DOMINIO:?Informe o domínio público sem protocolo nem caminho}"
test -s publico/normas.sqlite3
docker run -d --name normas-vv-mcp --restart unless-stopped \
  --network "$REDE" --network-alias normas-vv-mcp \
  --memory 320m --cpus 0.5 --pids-limit 64 --cap-drop ALL \
  --read-only --security-opt no-new-privileges --tmpfs /tmp:rw,size=16m \
  --log-opt max-size=3m --log-opt max-file=2 \
  -e MCP_DOMINIO="$MCP_DOMINIO" \
  -v "$PWD/app/busca.py:/app/busca.py:ro" \
  -v "$PWD/app/servidor.py:/app/servidor.py:ro" \
  -v "$PWD/publico:/publico:ro" \
  "${IMAGEM_MCP:-normas-vv-mcp:1.0}"
