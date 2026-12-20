#!/bin/zsh
# Invoked by the user's launchd agent. No paid service or browser required.
set -eu
umask 077
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
if (( 10#$(date +%H) < 8 )); then exit 0; fi
if ! curl -fsS --max-time 3 http://127.0.0.1:8788/ >/dev/null || ! docker compose exec -T db pg_isready -U postgres -d zhijian >/dev/null 2>&1; then
  ./启动知涧.command --no-open
fi
if ! curl -fsS --max-time 3 http://127.0.0.1:11434/api/tags >/dev/null; then
  open -gj -a Ollama || true
  for i in {1..15}; do curl -fsS --max-time 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break; sleep 2; done
fi
exec .venv/bin/python -u -m zhijian.money --owner "$1"
