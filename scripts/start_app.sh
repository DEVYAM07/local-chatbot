#!/usr/bin/env bash
# Start the Football RAG Agent FastAPI app (detached).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

ENV_FILE="${ROOT_DIR}/.env"
if [[ -f "${ENV_FILE}" ]]; then
  set -a; . "${ENV_FILE}"; set +a
fi

OLLAMA_HOST="${OLLAMA_HOST:-http://127.0.0.1:11434}"
OLLAMA_MAX_LOADED_MODELS="${OLLAMA_MAX_LOADED_MODELS:-2}"
APP_HOST="${APP_HOST:-127.0.0.1}"
APP_PORT="${APP_PORT:-8000}"

LOG_DIR="${ROOT_DIR}/logs"
APP_PID="${LOG_DIR}/app.pid"
APP_LOG="${LOG_DIR}/app.log"

mkdir -p "${LOG_DIR}"

echo "=== Starting Football RAG Agent ==="

# 1. Ensure Ollama reachable
if ! curl -sf "${OLLAMA_HOST}/api/tags" >/dev/null 2>&1; then
  echo "INFO: Starting ollama serve (MAX_LOADED_MODELS=${OLLAMA_MAX_LOADED_MODELS})..."
  OLLAMA_MAX_LOADED_MODELS="${OLLAMA_MAX_LOADED_MODELS}" \
    nohup ollama serve >"${LOG_DIR}/ollama.log" 2>&1 &
  for i in $(seq 1 30); do
    if curl -sf "${OLLAMA_HOST}/api/tags" >/dev/null 2>&1; then
      echo "[OK] Ollama reachable at ${OLLAMA_HOST}"
      break
    fi
    if [[ "${i}" -eq 30 ]]; then
      echo "ERROR: Ollama did not become reachable."
      exit 1
    fi
    sleep 1
  done
else
  echo "[OK] Ollama already reachable at ${OLLAMA_HOST}"
fi

# 2. Stop any existing app instance
if [[ -f "${APP_PID}" ]] && kill -0 "$(cat "${APP_PID}")" 2>/dev/null; then
  echo "INFO: Stopping existing app (PID $(cat "${APP_PID}"))..."
  kill "$(cat "${APP_PID}")" 2>/dev/null || true
  for i in $(seq 1 10); do
    kill -0 "$(cat "${APP_PID}")" 2>/dev/null || break
    sleep 1
  done
  kill -9 "$(cat "${APP_PID}")" 2>/dev/null || true
  rm -f "${APP_PID}"
fi

# 3. Start uvicorn detached
echo "INFO: Starting uvicorn on ${APP_HOST}:${APP_PORT}..."
APP_HOST="${APP_HOST}" APP_PORT="${APP_PORT}" \
  nohup uv run --project "${ROOT_DIR}/rag" python "${ROOT_DIR}/app/server.py" \
    >"${APP_LOG}" 2>&1 &
APP_PID_VAL=$!
echo "${APP_PID_VAL}" > "${APP_PID}"
echo "INFO: App started (PID ${APP_PID_VAL}). Logs: ${APP_LOG}"

# 4. Wait for /api/health
echo "INFO: Waiting for http://${APP_HOST}:${APP_PORT}/api/health ..."
for i in $(seq 1 60); do
  if curl -sf "http://${APP_HOST}:${APP_PORT}/api/health" >/dev/null 2>&1; then
    echo ""
    echo "=== Success ==="
    echo "Football RAG Agent live: http://localhost:${APP_PORT}"
    echo "Health: http://localhost:${APP_PORT}/api/health"
    echo "PID saved to: ${APP_PID}"
    exit 0
  fi
  if [[ $((i % 5)) -eq 0 ]]; then echo -n "."; fi
  sleep 1
done

echo ""
echo "ERROR: App did not become reachable within ~60s."
echo "Check logs: ${APP_LOG}"
exit 1
