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

MODEL_NAME="${MODEL_NAME:-general-assistant}"
BASE_MODEL="${BASE_MODEL:-llama3.2:3b}"

echo "=== Local Chatbot Setup (8 GB macOS) ==="
echo ""

# 1. Verify macOS
if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "ERROR: This prototype is designed for macOS. Detected: $(uname -s)"
  exit 1
fi
echo "[OK] macOS detected"

# 2. Verify ollama is installed
if ! command -v ollama >/dev/null 2>&1; then
  echo "ERROR: 'ollama' is not installed."
  echo "Install it with Homebrew:"
  echo "  brew install ollama"
  echo "Or download from: https://ollama.com/download"
  exit 1
fi
echo "[OK] ollama installed: $(ollama --version 2>/dev/null || echo 'version unknown')"

# 3. Verify / install uv
if ! command -v uv >/dev/null 2>&1; then
  echo "INFO: 'uv' not found. Installing via Astral installer..."
  if curl -LsSf https://astral.sh/uv/install.sh | sh; then
    echo "[OK] uv installed"
  else
    echo "INFO: Astral installer failed, trying Homebrew..."
    if brew install uv; then
      echo "[OK] uv installed via Homebrew"
    else
      echo "ERROR: Failed to install uv."
      exit 1
    fi
  fi
  # Ensure uv is on PATH for this session
  export PATH="${HOME}/.local/bin:${PATH}"
else
  echo "[OK] uv installed: $(uv --version 2>/dev/null || echo 'version unknown')"
fi

# 4. Ensure Ollama service is reachable on port 11434
OLLAMA_HOST="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
if curl -sf "${OLLAMA_HOST}/api/tags" >/dev/null 2>&1; then
  echo "[OK] Ollama reachable at ${OLLAMA_HOST}"
else
  echo "INFO: Ollama not reachable at ${OLLAMA_HOST}. Starting 'ollama serve'..."
  OLLAMA_KV_CACHE_TYPE="${OLLAMA_KV_CACHE_TYPE:-q8_0}" \
  OLLAMA_MAX_LOADED_MODELS="${OLLAMA_MAX_LOADED_MODELS:-1}" \
  nohup ollama serve >/dev/null 2>&1 &
  # Wait for it to come up
  for i in $(seq 1 30); do
    if curl -sf "${OLLAMA_HOST}/api/tags" >/dev/null 2>&1; then
      echo "[OK] Ollama is now reachable at ${OLLAMA_HOST}"
      break
    fi
    if [[ "${i}" -eq 30 ]]; then
      echo "ERROR: Ollama did not become reachable at ${OLLAMA_HOST} within ~30s."
      echo "Start it manually: ollama serve"
      exit 1
    fi
    sleep 1
  done
fi

# 5. Pull base model
echo "INFO: Pulling base model '${BASE_MODEL}' (this may take a while)..."
ollama pull "${BASE_MODEL}"
echo "[OK] Base model '${BASE_MODEL}' pulled"

# 6. Build custom model
echo "INFO: Building custom model '${MODEL_NAME}' from Modelfile..."
ollama create "${MODEL_NAME}" -f "${ROOT_DIR}/Modelfile"
echo "[OK] Custom model '${MODEL_NAME}' created"

# 7. Create data and logs directories
mkdir -p "${ROOT_DIR}/data/open-webui" "${ROOT_DIR}/logs"
echo "[OK] Directories created: ./data/open-webui ./logs"

echo ""
echo "=== Setup complete ==="
echo "Next: ./scripts/start.sh"
