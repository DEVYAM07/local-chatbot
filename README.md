# Football RAG Agent (8 GB macOS)

A standalone, dedicated Football RAG Agent backed by **Ollama**, **ChromaDB**, and a custom **dark-mode FastAPI web UI** — completely replacing Open WebUI. Optimized for an 8 GB RAM macOS machine.

## Architecture

- **LLM:** `football-assistant` (built from `Modelfile.football-rag` on `llama3.2:3b`, `num_ctx 4096`, `temperature 0.15`, `top_p 0.85`) via Ollama at `http://127.0.0.1:11434`
- **Embeddings:** `nomic-embed-text` via Ollama batched `POST /api/embed` (`search_document:` / `search_query:` prefixes)
- **Vector store:** ChromaDB persistent (`./data/chroma`, collection `football_kb`, cosine similarity)
- **Backend:** FastAPI (`app/server.py`) on port 8000 with Server-Sent Events streaming
- **Frontend:** Custom dark-mode static UI (`app/static/`) — no Node.js, no Streamlit, no Open WebUI
- **Python deps:** single `uv` project at `rag/pyproject.toml` (Python >=3.11,<3.13)

## Branch workflow

```bash
# 1. Create / switch to the feature branch (done once)
git checkout -b feat/football-rag-custom-ui feat/football-rag   # or from main

# 2. Build everything (scrape, chunk, embed, index)
./scripts/build_rag.sh

# 3. Start the app
./scripts/start_app.sh

# 4. Open: http://localhost:8000

# 5. Healthcheck
./scripts/healthcheck.sh

# 6. Stop
./scripts/stop_app.sh
```

## Build (`scripts/build_rag.sh`)

1. Verifies Ollama is running (starts `ollama serve` if needed).
2. Pulls `nomic-embed-text`.
3. Creates/updates `football-assistant` from `Modelfile.football-rag`.
4. Syncs Python deps with `uv sync --project rag`.
5. Runs `rag/scraper.py` -> `rag/chunker.py` -> `rag/embed_index.py`.

The scraper fetches 15 canonical Wikipedia football articles via the MediaWiki Action API, validates each (not missing, not a disambiguation page, >= 250 words / >= 1500 chars), deletes stale `.md` files, and exits non-zero if any article fails.

## Start / Stop

```bash
chmod +x scripts/*.sh
./scripts/start_app.sh   # detached via nohup; PID in ./logs/app.pid
./scripts/stop_app.sh    # stops via PID file
```

## Environment (`.env` / `.env.example`)

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama base URL |
| `OLLAMA_MAX_LOADED_MODELS` | `2` | Keep LLM + embed model loaded together |
| `EMBED_MODEL` | `nomic-embed-text` | Embedding model |
| `RAG_MODEL_NAME` | `football-assistant` | Chat model for RAG |
| `CHUNK_SIZE` | `600` | Chunk character size |
| `CHUNK_OVERLAP` | `100` | Chunk overlap |
| `TOP_K` | `4` | Retrieval top-k |
| `CHROMA_DIR` | `./data/chroma` | Persistent vector store path |
| `APP_HOST` | `127.0.0.1` | FastAPI bind host |
| `APP_PORT` | `8000` | FastAPI bind port |

`data/`, `logs/`, `.env`, `.venv/`, `rag/.venv/`, `knowledge_base/raw/`, `knowledge_base/chunks/` are gitignored. `knowledge_base/sources.json` is tracked.

## CLI testing

```bash
UV_PROJECT=$(pwd)/rag uv run python rag/query_cli.py --question "Explain the offside rule in football"
```

## Testing the Web UI

Open http://localhost:8000. The UI shows:
- Left sidebar with live health, Top-K selector, and the full indexed Knowledge Base.
- Main chat with starter football prompts, message bubbles, inline `[1]` citation badges, and a collapsible "Sources Retrieved" drawer under each answer showing rank, title, section, similarity %, and the exact ChromaDB excerpt.

## 8 GB RAM Tuning

- `OLLAMA_MAX_LOADED_MODELS=2` — only `llama3.2:3b` + `nomic-embed-text` in memory at once.
- `num_ctx 4096` — prevents KV-cache RAM spikes.
- Pure FastAPI + static frontend keeps the Python process tiny.

---

## Merge (when reviewed)

Do NOT merge automatically. When ready:

```bash
git checkout main
git merge --no-ff feat/football-rag-custom-ui
```

Show the exact test URL (`http://localhost:8000`) and run `./scripts/healthcheck.sh` before merging.
