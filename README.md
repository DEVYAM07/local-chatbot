# Local Chatbot Prototype (8 GB macOS)

A clean, fast, local ChatGPT-style chatbot running natively on macOS with Ollama (`llama3.2:3b`) and Open WebUI (served via `uvx`, no Docker Desktop required).

## Quick Start

```bash
./scripts/setup.sh
./scripts/start.sh
./scripts/healthcheck.sh
```

Then open: http://localhost:8080

## Stack

- Model runtime: Ollama native, `llama3.2:3b` (Q4, ~2 GB RAM)
- Custom model: `general-assistant` (built from `Modelfile`)
- Frontend: Open WebUI via `uvx --python 3.12 open-webui@latest serve` (native, no Docker)
- Ports: Ollama 11434, Open WebUI 8080
- Data: `./data/open-webui` (gitignored, survives restarts)

## 8 GB RAM Tuning

- `OLLAMA_KV_CACHE_TYPE=q8_0` — smaller KV cache footprint
- `OLLAMA_MAX_LOADED_MODELS=1` — only one model in memory at a time
- `num_ctx 4096` — prevents KV-cache RAM spikes

## Customizing the Modelfile

Edit `Modelfile` then rebuild:

```bash
ollama create general-assistant -f Modelfile
```

## Troubleshooting

- **Port 11434 already in use**: another Ollama instance is running; `start.sh` skips starting a new one.
- **Port 8080 already in use**: change `WEBUI_PORT` in `.env`.
- **Ollama not reachable**: run `ollama serve` manually or reinstall via `brew install ollama`.
- **`uv` not found**: `setup.sh` installs it automatically, or run `brew install uv`.

---

## Football RAG Setup (`feat/football-rag`)

The `feat/football-rag` branch extends this chatbot into a local Football RAG chatbot
optimized for 8 GB RAM macOS. It adds a `football-assistant` model (built from
`llama3.2:3b`), the `nomic-embed-text` embedding model, and a ChromaDB vector index
over a curated Wikipedia football knowledge base.

### Branch workflow

```bash
# 1. Create / switch to the feature branch (done once)
git checkout -b feat/football-rag

# 2. Build everything
./scripts/build_rag.sh

# 3. Test the RAG pipeline
UV_PROJECT=$(pwd)/rag uv run python rag/query_cli.py --question "Explain the offside rule in football"

# 4. Run healthcheck
./scripts/healthcheck.sh

# 5. When reviewed and ready, merge into main:
#    git checkout main && git merge --no-ff feat/football-rag
```

### Running the build

```bash
chmod +x scripts/*.sh
./scripts/build_rag.sh
```

This:
1. Pulls `nomic-embed-text` into Ollama.
2. Builds `football-assistant` from `Modelfile.football-rag`.
3. Installs RAG dependencies under `rag/` via `uv` (Python 3.12, isolated venv).
4. Runs `scraper.py` → `chunker.py` → `embed_index.py` to populate `./data/chroma`.

### Testing via CLI

```bash
UV_PROJECT=$(pwd)/rag uv run python rag/query_cli.py --question "How does VAR work in football?"
```

Run without `--question` for interactive mode.

### Open WebUI configuration

In Open WebUI (http://localhost:8080):

1. **Admin Panel → Settings → Documents**
   - Embedding Engine: `Ollama`
   - Embedding Model: `nomic-embed-text`
   - Chunk Size: `500`
   - Chunk Overlap: `100`
   - Top K: `4`
   - Save.

2. **Workspace → Knowledge**
   - Create collection `Football Knowledge Base`.
   - Upload the Markdown files in `knowledge_base/raw/`.
   - Wait for processing to complete.
   - (Or run `rag/sync_openwebui.py` with `OPENWEBUI_API_KEY` set in `.env`.)

3. **Workspace → Models**
   - Open `football-assistant` and attach the `Football Knowledge Base` collection so
     retrieval preloads chunks reliably for the 3B model.

### Environment variables (`.env.example` / `.env`)

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_MAX_LOADED_MODELS` | `2` | Keep `llama3.2:3b` + `nomic-embed-text` loaded together |
| `EMBED_MODEL` | `nomic-embed-text` | Embedding model |
| `RAG_MODEL_NAME` | `football-assistant` | Chat model for RAG |
| `CHUNK_SIZE` | `600` | Chunk character size |
| `CHUNK_OVERLAP` | `100` | Chunk overlap |
| `TOP_K` | `4` | Retrieval top-k |
| `CHROMA_DIR` | `./data/chroma` | Persistent vector store path |

`data/`, `logs/`, `.env`, `.venv/`, `rag/.venv/`, and `knowledge_base/chunks/` are gitignored.
`knowledge_base/sources.json` is tracked so the corpus is reproducible.
