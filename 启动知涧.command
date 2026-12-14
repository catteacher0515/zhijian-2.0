#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! docker info >/dev/null 2>&1; then
  open -a Docker
  for i in {1..60}; do docker info >/dev/null 2>&1 && break; sleep 2; done
fi
if [[ ! -e .env ]]; then
  umask 077
  printf "PG_PASSWORD=%s\nSESSION_KEY=%s\n" "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" >.env
fi
docker compose up -d
for i in {1..30}; do docker compose exec -T db pg_isready -U postgres -d zhijian >/dev/null && break; sleep 1; done
uv sync --frozen --offline || uv sync --frozen --system-certs
.venv/bin/python local.py
if [[ "${1:-}" != "--no-open" ]]; then open 'http://127.0.0.1:8788/'; fi
