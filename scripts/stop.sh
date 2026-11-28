#!/usr/bin/env bash
# Hummy — stop the demo on macOS/Linux without PowerShell.
# Usage: bash scripts/stop.sh [port ...]
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOGS="$ROOT/.logs"
PORTS=("$@")
if [ ${#PORTS[@]} -eq 0 ]; then
  PORTS=(3000 8000)
fi

echo "Hummy demo shutdown"

stop_pid() {
  local pid="$1"
  local reason="$2"
  if [ -z "$pid" ] || ! [[ "$pid" =~ ^[0-9]+$ ]]; then
    return
  fi
  if ! kill -0 "$pid" 2>/dev/null; then
    return
  fi
  echo "  stopping PID $pid ($reason)..."
  kill -TERM "$pid" 2>/dev/null || true
}

# 1. PIDs written by scripts/dev.sh
for name in backend frontend; do
  pid_file="$LOGS/$name.pid"
  if [ -f "$pid_file" ]; then
    stop_pid "$(cat "$pid_file" | tr -d '[:space:]')" "$name pid file"
    rm -f "$pid_file"
  fi
done

# 2. Whatever is listening on the demo ports
for port in "${PORTS[@]}"; do
  pids="$(lsof -ti "tcp:$port" -sTCP:LISTEN 2>/dev/null || true)"
  for pid in $pids; do
    stop_pid "$pid" "port $port"
  done
done

sleep 0.7

# 3. Verify and force leftovers
busy=()
for port in "${PORTS[@]}"; do
  if lsof -ti "tcp:$port" -sTCP:LISTEN >/dev/null 2>&1; then
    busy+=("$port")
  fi
done

if [ ${#busy[@]} -gt 0 ]; then
  echo "Ports still listening after TERM: ${busy[*]}"
  for port in "${busy[@]}"; do
    pids="$(lsof -ti "tcp:$port" -sTCP:LISTEN 2>/dev/null || true)"
    for pid in $pids; do
      echo "  force stopping PID $pid (port $port)..."
      kill -9 "$pid" 2>/dev/null || true
    done
  done
  sleep 0.5
fi

still_busy=()
for port in "${PORTS[@]}"; do
  if lsof -ti "tcp:$port" -sTCP:LISTEN >/dev/null 2>&1; then
    still_busy+=("$port")
  fi
done

if [ ${#still_busy[@]} -gt 0 ]; then
  echo "Could not free port(s): ${still_busy[*]}" >&2
  echo "Check manually with: lsof -nP -iTCP -sTCP:LISTEN | grep -E ':(3000|8000)'" >&2
  exit 1
fi

echo "Hummy stopped. Ports ${PORTS[*]} are free."
