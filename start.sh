#!/usr/bin/env bash
# Day 16. Document. IFRS 16 lease calculator. Port 1016.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x "../.venv/bin/python" ]]; then
  cat <<EOF
ERROR: virtual environment not found at ../.venv/
First-time setup (from project root):
  python -m venv .venv
  ./.venv/bin/python -m pip install -r requirements.txt
  cp .env.example .env
EOF
  exit 1
fi
if [[ ! -f "server.py" ]]; then echo "ERROR: server.py not found." ; exit 1 ; fi

PORT="${1:-1016}"
FALLBACKS=(1116 1216 1316)
port_in_use() {
  if command -v lsof >/dev/null 2>&1; then
    lsof -iTCP:"$1" -sTCP:LISTEN -t >/dev/null 2>&1
  else
    (echo > "/dev/tcp/127.0.0.1/$1") >/dev/null 2>&1
  fi
}
if port_in_use "$PORT"; then
  echo "NOTICE: port $PORT in use, trying ${FALLBACKS[*]}..."
  found=""
  for p in "${FALLBACKS[@]}"; do
    if ! port_in_use "$p"; then PORT="$p"; found="1"; break; fi
  done
  if [[ -z "$found" ]]; then echo "ERROR: no fallback free."; exit 1; fi
fi

(
  sleep 2
  if command -v open >/dev/null 2>&1; then
    open "http://127.0.0.1:${PORT}/"
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "http://127.0.0.1:${PORT}/" >/dev/null 2>&1 || true
  fi
) &

echo
echo "Starting Day 16 Document. IFRS 16 calculator on port ${PORT}..."
echo "Local URL: http://127.0.0.1:${PORT}/"
echo

PYTHONIOENCODING=utf-8 ../.venv/bin/python server.py --port "$PORT"
