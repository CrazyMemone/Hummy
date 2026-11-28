#!/usr/bin/env bash
# Hummy — start backend + frontend on macOS/Linux.
# Usage:
#   bash scripts/dev.sh          # Next.js dev server
#   bash scripts/dev.sh --prod   # production build + next start (recommended for pitches)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOGS="$ROOT/.logs"
MODE="${1:-dev}"

if [ ! -f "$ROOT/.env" ]; then
  echo "Missing .env. Copy .env.example to .env and fill in the keys." >&2
  exit 1
fi

BACKEND_PY="$ROOT/backend/.venv/bin/python"
if [ ! -x "$BACKEND_PY" ]; then
  echo "Backend virtualenv missing. Run:" >&2
  echo "  cd backend" >&2
  echo "  python3 -m venv .venv" >&2
  echo "  source .venv/bin/activate" >&2
  echo "  pip install -r requirements.txt" >&2
  exit 1
fi

mkdir -p "$LOGS"

if command -v lsof >/dev/null 2>&1; then
  for port in 3000 8000; do
    if lsof -ti "tcp:$port" -sTCP:LISTEN >/dev/null 2>&1; then
      echo "Port $port is already in use. Stop the demo first:" >&2
      echo "  bash scripts/stop.sh" >&2
      exit 1
    fi
  done
fi

echo "Starting backend on http://127.0.0.1:8000 ..."
(
  cd "$ROOT/backend"
  PYTHONUNBUFFERED=1 nohup "$BACKEND_PY" -m uvicorn app.main:app \
    --host 127.0.0.1 --port 8000 \
    > "$LOGS/backend.log" 2>&1 &
  echo $! > "$LOGS/backend.pid"
)

FRONTEND_DIR="$ROOT/frontend"
if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
  echo "Installing frontend dependencies..."
  (cd "$FRONTEND_DIR" && npm install)
fi

if [ "$MODE" = "--prod" ] || [ "$MODE" = "prod" ]; then
  echo "Building frontend for production..."
  (cd "$FRONTEND_DIR" && npm run build)
  echo "Starting frontend on http://localhost:3000 ..."
  (
    cd "$FRONTEND_DIR"
    nohup npm run start -- --port 3000 \
      > "$LOGS/frontend.log" 2>&1 &
    echo $! > "$LOGS/frontend.pid"
  )
else
  echo "Starting frontend dev server on http://localhost:3000 ..."
  (
    cd "$FRONTEND_DIR"
    nohup npm run dev -- --port 3000 \
      > "$LOGS/frontend.log" 2>&1 &
    echo $! > "$LOGS/frontend.pid"
  )
fi

sleep 5

if curl -fsS "http://127.0.0.1:8000/api/health" >/dev/null 2>&1; then
  echo "Backend OK."
else
  echo "Backend did not respond. Check $LOGS/backend.log" >&2
fi

echo ""
echo "Demo ready: http://localhost:3000"
echo "Logs: $LOGS"
echo "Stop: bash scripts/stop.sh"

if command -v open >/dev/null 2>&1; then
  open "http://localhost:3000" >/dev/null 2>&1 || true
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://localhost:3000" >/dev/null 2>&1 || true
fi
