#!/usr/bin/env bash
# Build the Football RAG pipeline on macOS (8 GB RAM).
# Pulls nomic-embed-text, builds football-assistant, installs rag deps via uv,
# then runs scraper -> chunker -> embed_index in sequence.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

ENV_FILE="${ROOT_DIR}/.env"
if [[ -f "${ENV_FILE}" ]]; then
  set -a; . "${ENV_FILE}"; set +a
fi

OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
EMBED_MODEL="${EMBED_MODEL:-nomic-embed-text}"
RAG_MODEL_NAME="${RAG_MODEL_NAME:-football-assistant}"
BASE_MODEL="${BASE_MODEL:-llama3.2:3b}"

echo "============================================================"
echo "  Football RAG Build (8 GB macOS)"
echo "============================================================"
echo ""

# 1. Verify ollama
if ! command -v ollama >/dev/null 2>&1; then
  echo "[ERROR] 'ollama' is not installed. Run ./scripts/setup.sh first."
  exit 1
fi
echo "[OK] ollama installed"

# 2. Verify uv
if ! command -v uv >/dev/null 2>&1; then
  echo "[INFO] 'uv' not found. Installing..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="${HOME}/.local/bin:${PATH}"
fi
echo "[OK] uv: $(uv --version 2>/dev/null || echo 'version unknown')"

# 3. Ensure Ollama is reachable
if ! curl -sf "${OLLAMA_BASE_URL}/api/tags" >/dev/null 2>&1; then
  echo "[INFO] Starting ollama serve..."
  OLLAMA_KV_CACHE_TYPE="${OLLAMA_KV_CACHE_TYPE:-q8_0}" \
  OLLAMA_MAX_LOADED_MODELS="${OLLAMA_MAX_LOADED_MODELS:-2}" \
  nohup ollama serve >"${ROOT_DIR}/logs/ollama.log" 2>&1 &
  for i in $(seq 1 30); do
    if curl -sf "${OLLAMA_BASE_URL}/api/tags" >/dev/null 2>&1; then
      echo "[OK] Ollama reachable at ${OLLAMA_BASE_URL}"
      break
    fi
    if [[ "${i}" -eq 30 ]]; then
      echo "[ERROR] Ollama did not become reachable."
      exit 1
    fi
    sleep 1
  done
else
  echo "[OK] Ollama reachable at ${OLLAMA_BASE_URL}"
fi

# 4. Pull embedding model
echo ""
echo "[1/4] Pulling embedding model '${EMBED_MODEL}'..."
ollama pull "${EMBED_MODEL}"
echo "[OK] '${EMBED_MODEL}' pulled"

# 5. Build football-assistant
echo ""
echo "[2/4] Building '${RAG_MODEL_NAME}' from Modelfile.football-rag..."
if curl -sf "${OLLAMA_BASE_URL}/api/tags" | grep -q "\"name\":\"${RAG_MODEL_NAME}:latest\""; then
  echo "[INFO] '${RAG_MODEL_NAME}' already exists. Deleting and rebuilding..."
  ollama rm "${RAG_MODEL_NAME}" >/dev/null 2>&1 || true
fi
ollama create "${RAG_MODEL_NAME}" -f "${ROOT_DIR}/Modelfile.football-rag"
echo "[OK] '${RAG_MODEL_NAME}' created"

# 6. Sync rag dependencies via uv
echo ""
echo "[3/4] Installing RAG Python dependencies via uv..."
uv sync --project "${ROOT_DIR}/rag" --python 3.12
echo "[OK] RAG dependencies installed"

# 7. Run RAG pipeline
echo ""
echo "[4/4] Running RAG pipeline: scraper -> chunker -> embed_index"

echo "    --- scraper.py ---"
UV_PROJECT="${ROOT_DIR}/rag" uv run python "${ROOT_DIR}/rag/scraper.py"

echo "    --- chunker.py ---"
UV_PROJECT="${ROOT_DIR}/rag" uv run python "${ROOT_DIR}/rag/chunker.py"

echo "    --- embed_index.py ---"
UV_PROJECT="${ROOT_DIR}/rag" uv run python "${ROOT_DIR}/rag/embed_index.py"

echo ""
echo "============================================================"
echo "  Football RAG build complete."
echo "  Test with: UV_PROJECT=${ROOT_DIR}/rag uv run python ${ROOT_DIR}/rag/query_cli.py --question \"Explain the offside rule\""
echo "============================================================"
