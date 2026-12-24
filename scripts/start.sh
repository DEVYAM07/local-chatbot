#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

ENV_FILE="${ROOT_DIR}/.env"
LOG_DIR="${ROOT_DIR}/logs"
WEBUI_LOG="${LOG_DIR}/open-webui.log"
WEBUI_PID="${LOG_DIR}/open-webui.pid"

# Load .env if present
if [[ -f "${ENV_FILE}" ]]; then
  # shellcheck disable=SC1090
  set -a; . "${ENV_FILE}"; set +a
fi

OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
WEBUI_PORT="${WEBUI_PORT:-8080}"
DATA_DIR="${DATA_DIR:-./data/open-webui}"
OLLAMA_KV_CACHE_TYPE="${OLLAMA_KV_CACHE_TYPE:-q8_0}"
OLLAMA_MAX_LOADED_MODELS="${OLLAMA_MAX_LOADED_MODELS:-1}"

mkdir -p "${LOG_DIR}"

echo "=== Starting Local Chatbot ==="

# 1. Start Ollama serve if port 11434 is not listening
if ! curl -sf "${OLLAMA_BASE_URL}/api/tags" >/dev/null 2>&1; then
  echo "INFO: Starting ollama serve (KV_CACHE_TYPE=${OLLAMA_KV_CACHE_TYPE}, MAX_LOADED_MODELS=${OLLAMA_MAX_LOADED_MODELS})..."
  OLLAMA_KV_CACHE_TYPE="${OLLAMA_KV_CACHE_TYPE}" \
  OLLAMA_MAX_LOADED_MODELS="${OLLAMA_MAX_LOADED_MODELS}" \
  nohup ollama serve >"${LOG_DIR}/ollama.log" 2>&1 &
  OLLAMA_PID=$!
  echo "${OLLAMA_PID}" > "${LOG_DIR}/ollama.pid"
  # Wait for Ollama
  for i in $(seq 1 30); do
    if curl -sf "${OLLAMA_BASE_URL}/api/tags" >/dev/null 2>&1; then
      echo "[OK] Ollama reachable at ${OLLAMA_BASE_URL}"
      break
    fi
    if [[ "${i}" -eq 30 ]]; then
      echo "ERROR: Ollama did not become reachable."
      exit 1
    fi
    sleep 1
  done
else
  echo "[OK] Ollama already reachable at ${OLLAMA_BASE_URL}"
fi

# 2. Start Open WebUI via uvx (native, no Docker)
if [[ -f "${WEBUI_PID}" ]] && kill -0 "$(cat "${WEBUI_PID}")" 2>/dev/null; then
  echo "INFO: Open WebUI already running (PID $(cat "${WEBUI_PID}"))."
else
  echo "INFO: Starting Open WebUI on port ${WEBUI_PORT}..."
  DATA_DIR="$(pwd)/${DATA_DIR}" \
  OLLAMA_BASE_URL="${OLLAMA_BASE_URL}" \
  nohup uvx --python 3.12 open-webui@latest serve --port "${WEBUI_PORT}" \
    >"${WEBUI_LOG}" 2>&1 &
  WEBUI_PID_VAL=$!
  echo "${WEBUI_PID_VAL}" > "${WEBUI_PID}"
  echo "INFO: Open WebUI started (PID ${WEBUI_PID_VAL}). Logs: ${WEBUI_LOG}"
fi

# 3. Wait for Open WebUI to respond
echo "INFO: Waiting for Open WebUI at http://127.0.0.1:${WEBUI_PORT}..."
for i in $(seq 1 60); do
  if curl -sf "http://127.0.0.1:${WEBUI_PORT}/" >/dev/null 2>&1; then
    echo ""
    echo "=== Success ==="
    echo "Open WebUI is live: http://localhost:${WEBUI_PORT}"
    echo "Ollama base URL: ${OLLAMA_BASE_URL}"
    echo "Model: ${MODEL_NAME:-general-assistant}"
    echo "PID saved to: ${WEBUI_PID}"
    exit 0
  fi
  if [[ $((i % 5)) -eq 0 ]]; then
    echo -n "."
  fi
  sleep 1
done

echo ""
echo "ERROR: Open WebUI did not become reachable within ~60s."
echo "Check logs: ${WEBUI_LOG}"
exit 1se