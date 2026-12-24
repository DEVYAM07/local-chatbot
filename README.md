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
