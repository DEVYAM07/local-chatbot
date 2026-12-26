#!/usr/bin/env bash
# Football RAG Agent healthcheck.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

ENV_FILE="${ROOT_DIR}/.env"
if [[ -f "${ENV_FILE}" ]]; then
  set -a; . "${ENV_FILE}"; set +a
fi

OLLAMA_HOST="${OLLAMA_HOST:-http://127.0.0.1:11434}"
EMBED_MODEL="${EMBED_MODEL:-nomic-embed-text}"
RAG_MODEL_NAME="${RAG_MODEL_NAME:-football-assistant}"
APP_HOST="${APP_HOST:-127.0.0.1}"
APP_PORT="${APP_PORT:-8000}"
CHROMA_DIR="${CHROMA_DIR:-./data/chroma}"
TOP_K="${TOP_K:-4}"

RAW_DIR="${ROOT_DIR}/knowledge_base/raw"
CHROMA_PATH="${ROOT_DIR}/${CHROMA_DIR}"

PASS=0
FAIL=0

pass() { echo "  [PASS] $1"; PASS=$((PASS+1)); }
fail() { echo "  [FAIL] $1"; FAIL=$((FAIL+1)); }

echo "=== Football RAG Agent Healthcheck ==="
echo ""

# 1. Ollama + models
echo "1. Ollama API + models (${OLLAMA_HOST})"
if curl -sf "${OLLAMA_HOST}/api/tags" >/dev/null 2>&1; then
  pass "Ollama API reachable"
else
  fail "Ollama API not reachable"
fi

MODELS_JSON="$(curl -sf "${OLLAMA_HOST}/api/tags" 2>/dev/null || echo '{}')"

echo "2. RAG model '${RAG_MODEL_NAME}' available"
if echo "${MODELS_JSON}" | grep -q "\"name\":\"${RAG_MODEL_NAME}:latest\"" || echo "${MODELS_JSON}" | grep -q "\"name\":\"${RAG_MODEL_NAME}\""; then
  pass "Model '${RAG_MODEL_NAME}' found"
else
  fail "Model '${RAG_MODEL_NAME}' not found (run ./scripts/build_rag.sh)"
fi

echo "3. Embedding model '${EMBED_MODEL}' available"
if echo "${MODELS_JSON}" | grep -q "\"name\":\"${EMBED_MODEL}:latest\"" || echo "${MODELS_JSON}" | grep -q "\"name\":\"${EMBED_MODEL}\""; then
  pass "Model '${EMBED_MODEL}' found"
else
  fail "Model '${EMBED_MODEL}' not found (run ./scripts/build_rag.sh)"
fi

# 2. Raw articles
echo "4. Scraped articles in ${RAW_DIR} (>= 1500 bytes each)"
EXPECTED=15
MISSING=0
SMALL=0
FOUND=0
if [[ -d "${RAW_DIR}" ]]; then
  for f in "${RAW_DIR}"/*.md; do
    [[ -e "${f}" ]] || continue
    FOUND=$((FOUND+1))
    SIZE=$(wc -c < "${f}" 2>/dev/null || echo 0)
    if [[ "${SIZE}" -lt 1500 ]]; then
      SMALL=$((SMALL+1))
      echo "    WARNING: $(basename "${f}") is ${SIZE} bytes (<1500)"
    fi
  done
else
  MISSING=1
fi

if [[ "${MISSING}" -eq 1 ]]; then
  fail "Raw directory missing (run ./scripts/build_rag.sh)"
elif [[ "${FOUND}" -lt "${EXPECTED}" ]]; then
  fail "Only ${FOUND}/${EXPECTED} articles scraped"
else
  pass "${FOUND}/${EXPECTED} articles present"
fi

if [[ "${SMALL}" -gt 0 ]]; then
  fail "${SMALL} article(s) smaller than 1500 bytes"
else
  pass "All articles >= 1500 bytes"
fi

# 3. ChromaDB
echo "5. ChromaDB collection 'football_kb' vector count > 0"
if [[ -d "${CHROMA_PATH}" ]] && [[ -n "$(ls -A "${CHROMA_PATH}" 2>/dev/null)" ]]; then
  VECTOR_COUNT="$(UV_PROJECT="${ROOT_DIR}/rag" uv run python -c "
import chromadb, os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path('${ROOT_DIR}/.env'))
c = chromadb.PersistentClient(path='${CHROMA_PATH}')
try:
    col = c.get_collection(name='football_kb')
    print(col.count())
except Exception:
    print(0)
" 2>/dev/null || echo 0)"
  if [[ "${VECTOR_COUNT}" -gt 0 ]]; then
    pass "ChromaDB has ${VECTOR_COUNT} vector(s)"
  else
    fail "ChromaDB collection has 0 vectors"
  fi
else
  fail "ChromaDB directory missing/empty"
fi

# 4. App health endpoint
echo "6. App health endpoint (http://${APP_HOST}:${APP_PORT}/api/health)"
HEALTH_CODE="$(curl -s -o /dev/null -w "%{http_code}" "http://${APP_HOST}:${APP_PORT}/api/health" 2>/dev/null || echo '000')"
if [[ "${HEALTH_CODE}" =~ ^2[0-9][0-9]$ ]]; then
  pass "App /api/health returned HTTP ${HEALTH_CODE}"
else
  fail "App /api/health returned HTTP ${HEALTH_CODE} (start with ./scripts/start_app.sh)"
fi

# 5. Live RAG CLI query
echo "7. Live RAG CLI query (citing a source)"
CLI_OUT="$(UV_PROJECT="${ROOT_DIR}/rag" uv run python "${ROOT_DIR}/rag/query_cli.py" --question "What is the offside rule in football?" --top-k "${TOP_K}" 2>/dev/null || true)"
if echo "${CLI_OUT}" | grep -qiE "\[1\]|\[2\]|\[3\]|\[4\]" && echo "${CLI_OUT}" | grep -qiE "offside|context|football|knowledge base"; then
  pass "RAG CLI returned a grounded answer with citations"
else
  fail "RAG CLI did not return a recognizable grounded answer"
fi

echo ""
echo "=== Summary ==="
echo "  PASS: ${PASS}"
echo "  FAIL: ${FAIL}"
if [[ "${FAIL}" -eq 0 ]]; then
  echo "  RESULT: ALL CHECKS PASSED"
  echo "  App live: http://localhost:${APP_PORT}"
  exit 0
else
  echo "  RESULT: SOME CHECKS FAILED"
  exit 1
fi
