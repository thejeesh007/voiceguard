#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

HOST="${VOICEGUARD_HOST:-127.0.0.1}"
PORT="${VOICEGUARD_PORT:-8000}"
SKIP_SETUP="${VOICEGUARD_SKIP_SETUP:-0}"

if [[ "$SKIP_SETUP" != "1" ]]; then
  python3 -m pip install -e "." >/dev/null
  if command -v npm >/dev/null 2>&1; then
    (cd frontend && npm install >/dev/null && npm run build >/dev/null)
  else
    echo "Warning: npm is not installed; starting API without rebuilding the dashboard." >&2
  fi
fi

export PYTHONPATH="$ROOT_DIR"
echo "Starting VoiceGuard at http://$HOST:$PORT"
python3 -m voiceguard.cli serve --host "$HOST" --port "$PORT"
