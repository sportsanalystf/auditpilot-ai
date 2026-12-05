#!/usr/bin/env bash
# Start AuditPilot AI locally (macOS / Linux). Creates a virtualenv on first run and
# re-installs packages whenever requirements.txt changes.
set -euo pipefail
cd "$(dirname "$0")/backend"

# Pick the newest Python 3.9+ available (override with PYTHON=/path/to/python ./start.sh)
pick_python() {
  if [ -n "${PYTHON:-}" ]; then echo "$PYTHON"; return; fi
  for c in python3.13 python3.12 python3.11 python3.10 /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
      echo "$c"; return
    fi
  done
  echo ""
}

if [ ! -x .venv/bin/python ]; then
  PY=$(pick_python)
  if [ -z "$PY" ]; then
    echo "Python 3.9 or newer is required. Install it from https://www.python.org/downloads/ or with 'brew install python@3.12', then run ./start.sh again."
    exit 1
  fi
  echo "Creating virtual environment with $("$PY" --version)…"
  "$PY" -m venv .venv
fi

REQ_HASH=$(cksum requirements.txt | awk '{print $1}')
if [ ! -f .venv/.requirements-hash ] || [ "$(cat .venv/.requirements-hash)" != "$REQ_HASH" ]; then
  echo "Installing / updating Python packages…"
  ./.venv/bin/python -m pip install --upgrade pip >/dev/null
  ./.venv/bin/python -m pip install -r requirements.txt
  echo "$REQ_HASH" > .venv/.requirements-hash
fi

if [ ! -f .env ]; then
  cp .env.example .env
  echo
  echo "Created backend/.env. Add your ANTHROPIC_API_KEY there to enable agent runs."
  echo "(The app runs without a key; agent features stay disabled and nothing is simulated.)"
  echo
fi

if [ ! -f ../frontend/dist/index.html ]; then
  echo "frontend/dist is missing. Build it with: cd frontend && npm install && npm run build"
fi

echo
echo "AuditPilot AI → http://127.0.0.1:${PORT:-8000}   (press Ctrl+C to stop)"
exec ./.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8000}"
