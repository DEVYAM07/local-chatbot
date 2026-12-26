#!/usr/bin/env bash
# Stop the Football RAG Agent FastAPI app.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

APP_PID="${ROOT_DIR}/logs/app.pid"

echo "=== Stopping Football RAG Agent ==="

STOPPED=0
if [[ -f "${APP_PID}" ]]; then
  PID="$(cat "${APP_PID}")"
  if kill -0 "${PID}" 2>/dev/null; then
    echo "INFO: Terminating app (PID ${PID})..."
    kill "${PID}" 2>/dev/null || true
    for i in $(seq 1 10); do
      if ! kill -0 "${PID}" 2>/dev/null; then
        echo "[OK] App stopped (PID ${PID})."
        STOPPED=1
        break
      fi
      sleep 1
    done
    if [[ "${STOPPED}" -eq 0 ]]; then
      echo "WARN: App (PID ${PID}) did not exit; forcing..."
      kill -9 "${PID}" 2>/dev/null || true
      echo "[OK] App force-stopped."
      STOPPED=1
    fi
  else
    echo "INFO: App PID ${PID} not running (stale pid file)."
    STOPPED=1
  fi
  rm -f "${APP_PID}"
else
  echo "INFO: No app PID file found at ${APP_PID}."
fi

echo "=== Stop complete ==="
