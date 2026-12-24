#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

ENV_FILE="${ROOT_DIR}/.env"

# Load .env if present
if [[ -f "${ENV_FILE}" ]]; then
  set -a; . "${ENV_FILE}"; set +a
fi

OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
WEBUI_PORT="${WEBUI_PORT:-8080}"
MODEL_NAME="${MODEL_NAME:-general-assistant}"
BASE_MODEL="${BASE_MODEL:-llama3.2:3b}"
EMBED_MODEL="${EMBED_MODEL:-nomic-embed-text}"
RAG_MODEL_NAME="${RAG_MODEL_NAME:-football-assistant}"
CHROMA_DIR="${CHROMA_DIR:-./data/chroma}"
TOP_K="${TOP_K:-4}"

PASS=0
FAIL=0

pass() { echo "  [PASS] $1"; PASS=$((PASS+1)); }
fail() { echo "  [FAIL] $1"; FAIL=$((FAIL+1)); }

echo "=== Local Chatbot + Football RAG Healthcheck ==="
echo ""

# 1. Ollama API
echo "1. Ollama API (${OLLAMA_BASE_URL}/api/tags)"
if curl -sf "${OLLAMA_BASE_URL}/api/tags" >/dev/null 2>&1; then
  pass "Ollama API reachable"
else
  fail "Ollama API not reachable"
fi

# 2. Models available
MODELS_JSON="$(curl -sf "${OLLAMA_BASE_URL}/api/tags" 2>/dev/null || echo '{}')"

echo "2. Base model '${BASE_MODEL}' available"
if echo "${MODELS_JSON}" | grep -q "\"name\":\"${BASE_MODEL}:latest\"" || echo "${MODELS_JSON}" | grep -q "\"name\":\"${BASE_MODEL}\""; then
  pass "Model '${BASE_MODEL}' found"
else
  fail "Model '${BASE_MODEL}' not found (run ./scripts/setup.sh)"
fi

echo "3. Embedding model '${EMBED_MODEL}' available"
if echo "${MODELS_JSON}" | grep -q "\"name\":\"${EMBED_MODEL}:latest\"" || echo "${MODELS_JSON}" | grep -q "\"name\":\"${EMBED_MODEL}\""; then
  pass "Model '${EMBED_MODEL}' found"
else
  fail "Model '${EMBED_MODEL}' not found (run ./scripts/build_rag.sh)"
fi

echo "4. RAG model '${RAG_MODEL_NAME}' available"
if echo "${MODELS_JSON}" | grep -q "\"name\":\"${RAG_MODEL_NAME}:latest\"" || echo "${MODELS_JSON}" | grep -q "\"name\":\"${RAG_MODEL_NAME}\""; then
  pass "Model '${RAG_MODEL_NAME}' found"
else
  fail "Model '${RAG_MODEL_NAME}' not found (run ./scripts/build_rag.sh)"
fi

# 5. Smoke test generate to general-assistant
echo "5. Smoke test prompt to '${MODEL_NAME}'"
SMOKE_RESP="$(curl -sf -X POST "${OLLAMA_BASE_URL}/api/generate" \
  -H "Content-Type: application/json" \
  -d "{\"model\":\"${MODEL_NAME}\",\"prompt\":\"Say hello in one sentence.\",\"stream\":false}" 2>/dev/null || echo '')"
if [[ -n "${SMOKE_RESP}" ]] && echo "${SMOKE_RESP}" | grep -q '"response"'; then
  RESP_TEXT="$(echo "${SMOKE_RESP}" | grep -o '"response":"[^"]*"' | head -1 | sed 's/"response":"//;s/"$//')"
  pass "Smoke test responded: ${RESP_TEXT}"
else
  fail "Smoke test returned empty/invalid response"
fi

# 6. ChromaDB index present
echo "6. ChromaDB index at ${CHROMA_DIR} (collection football_kb)"
CHROMA_PATH="${ROOT_DIR}/${CHROMA_DIR}"
if [[ -d "${CHROMA_PATH}" ]] && [[ -n "$(ls -A "${CHROMA_PATH}" 2>/dev/null)" ]]; then
  pass "ChromaDB directory exists and is non-empty"
else
  fail "ChromaDB directory missing/empty (run ./scripts/build_rag.sh)"
fi

# 7. RAG retrieval smoke test via query_cli.py
echo "7. RAG retrieval smoke test (query_cli.py)"
if [[ -f "${ROOT_DIR}/rag/query_cli.py" ]] && command -v uv >/dev/null 2>&1; then
  RAG_TEST_RESP="$(UV_PROJECT="${ROOT_DIR}/rag" uv run python "${ROOT_DIR}/rag/query_cli.py" --question "What is the offside rule in football?" 2>/dev/null || true)"
  if echo "${RAG_TEST_RESP}" | grep -qi "offside\|context\|football\|knowledge base"; then
    pass "RAG retrieval returned a grounded answer"
  else
    fail "RAG retrieval did not return a recognizable answer"
  fi
else
  fail "query_cli.py missing or uv not installed"
fi

# 8. Open WebUI HTTP
echo "8. Open WebUI HTTP (http://127.0.0.1:${WEBUI_PORT})"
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
