#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

ENV_FILE="${ROOT_DIR}/.env"

# Load .env if present
if [[ -f "${ENV_FILE}" ]]; then
  # shellcheck disable=SC1090
  set -a; . "${ENV_FILE}"; set +a
fi

OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
WEBUI_PORT="${WEBUI_PORT:-8080}"
MODEL_NAME="${MODEL_NAME:-general-assistant}"

PASS=0
FAIL=0

pass() { echo "  [PASS] $1"; PASS=$((PASS+1)); }
fail() { echo "  [FAIL] $1"; FAIL=$((FAIL+1)); }

echo "=== Local Chatbot Healthcheck ==="
echo ""

# 1. Ollama API
echo "1. Ollama API (${OLLAMA_BASE_URL}/api/tags)"
if curl -sf "${OLLAMA_BASE_URL}/api/tags" >/dev/null 2>&1; then
  pass "Ollama API reachable"
else
  fail "Ollama API not reachable"
fi

# 2. general-assistant listed
echo "2. Custom model '${MODEL_NAME}' available"
MODELS_JSON="$(curl -sf "${OLLAMA_BASE_URL}/api/tags" 2>/dev/null || echo '{}')"
if echo "${MODELS_JSON}" | grep -q "\"name\":\"${MODEL_NAME}:latest\"" || echo "${MODELS_JSON}" | grep -q "\"name\":\"${MODEL_NAME}\""; then
  pass "Model '${MODEL_NAME}' found in Ollama"
else
  fail "Model '${MODEL_NAME}' not found in Ollama (run ./scripts/setup.sh)"
fi

# 3. Smoke test generate
echo "3. Smoke test prompt to '${MODEL_NAME}'"
SMOKE_RESP="$(curl -sf -X POST "${OLLAMA_BASE_URL}/api/generate" \
  -H "Content-Type: application/json" \
  -d "{\"model\":\"${MODEL_NAME}\",\"prompt\":\"Say hello in one sentence.\",\"stream\":false}" 2>/dev/null || echo '')"
if [[ -n "${SMOKE_RESP}" ]] && echo "${SMOKE_RESP}" | grep -q '"response"'; then
  RESP_TEXT="$(echo "${SMOKE_RESP}" | grep -o '"response":"[^"]*"' | head -1 | sed 's/"response":"//;s/"$//')"
  pass "Smoke test responded: ${RESP_TEXT}"
else
  fail "Smoke test returned empty/invalid response"
fi

# 4. Open WebUI HTTP
echo "4. Open WebUI HTTP (http://127.0.0.1:${WEBUI_PORT})"
WEBUI_CODE="$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:${WEBUI_PORT}/" 2>/dev/null || echo '000')"
if [[ "${WEBUI_CODE}" =~ ^2[0-9][0-9]$ ]] || [[ "${WEBUI_CODE}" =~ ^3[0-9][0-9]$ ]]; then
  pass "Open WebUI responded HTTP ${WEBUI_CODE}"
else
  fail "Open WebUI returned HTTP ${WEBUI_CODE} (expected 2xx/3xx)"
fi

echo ""
echo "=== Summary ==="
echo "  PASS: ${PASS}"
echo "  FAIL: ${FAIL}"
if [[ "${FAIL}" -eq 0 ]]; then
  echo "  RESULT: ALL CHECKS PASSED"
  echo "  Open WebUI live: http://localhost:${WEBUI_PORT}"
  exit 0
else
  echo "  RESULT: SOME CHECKS FAILED"
  exit 1
fi
