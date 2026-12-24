#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

ENV_FILE="${ROOT_DIR}/.env"
WEBUI_PID="${ROOT_DIR}/logs/open-webui.pid"

# Load .env if present
if [[ -f "${ENV_FILE}" ]]; then
  # shellcheck disable=SC1090
  set -a; . "${ENV_FILE}"; set +a
fi

WEBUI_PORT="${WEBUI_PORT:-8080}"

echo "=== Stopping Local Chatbot ==="

STOPPED=0

if [[ -f "${WEBUI_PID}" ]]; then
  PID="$(cat "${WEBUI_PID}")"
  if kill -0 "${PID}" 2>/dev/null; then
    echo "INFO: Terminating Open WebUI (PID ${PID})..."
    kill "${PID}" 2>/dev/null || true
    # Wait up to 10s for clean exit
    for i in $(seq 1 10); do
      if ! kill -0 "${PID}" 2>/dev/null; then
        echo "[OK] Open WebUI stopped (PID ${PID})."
        STOPPED=1
        break
      fi
      sleep 1
    done
    if [[ "${STOPPED}" -eq 0 ]]; then
      echo "WARN: Open WebUI (PID ${PID}) did not exit; forcing..."
      kill -9 "${PID}" 2>/dev/null || true
      echo "[OK] Open WebUI force-stopped."
      STOPPED=1
    fi
  else
    echo "INFO: Open WebUI PID ${PID} not running (stale pid file)."
    STOPPED=1
  fi
  rm -f "${WEBUI_PID}"
else
  echo "INFO: No Open WebUI PID file found at ${WEBUI_PID}."
fi

# Fallback: check for any open-webui process on the port (only our uvx serve)
if [[ "${STOPPED}" -eq 0 ]]; then
  FOUND_PID=""
  if command -v lsof >/dev/null 2>&1; then
    FOUND_PID="$(lsof -ti tcp:${WEBUI_PORT} 2>/dev/null || true)"
  fi
  if [[ -n "${FOUND_PID}" ]]; then
    echo "WARN: Process still listening on port ${WEBUI_PORT} (PID ${FOUND_PID}) not from our pid file; leaving it alone to avoid killing unrelated processes."
  else
    echo "[OK] No Open WebUI process running."
  fi
fi

echo "=== Stop complete ==="
