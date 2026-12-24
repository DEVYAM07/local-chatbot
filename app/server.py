#!/usr/bin/env python3
"""FastAPI backend for the Football RAG Agent custom dark-mode Web UI.

Endpoints:
  GET     /                -> serves app/static/index.html
  GET     /api/health      -> Ollama + ChromaDB health
  GET     /api/sources     -> indexed articles + total vectors
  POST    /api/chat        -> SSE stream (sources / token / done / error)
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from rag.engine import get_kb_stats, health_status, stream_answer  # noqa: E402

APP_HOST = os.getenv("APP_HOST", "127.0.0.1")
APP_PORT = int(os.getenv("APP_PORT", "8000"))

app = FastAPI(title="Football RAG Agent", version="0.2.0")

STATIC_DIR = ROOT / "app" / "static"
INDEX_HTML = STATIC_DIR / "index.html"


class ChatRequest(BaseModel):
    message: str
    history: list[dict[str, Any]] | None = None
    top_k: int = 4


@app.get("/")
async def root() -> FileResponse:
    if not INDEX_HTML.exists():
        raise HTTPException(status_code=404, detail="frontend not built")
    return FileResponse(INDEX_HTML)


@app.get("/api/health")
async def api_health() -> dict[str, Any]:
    return health_status()


@app.get("/api/sources")
async def api_sources() -> dict[str, Any]:
    stats = get_kb_stats()
    return {
        "total_vectors": stats.get("vector_count", 0),
        "article_count": stats.get("article_count", 0),
        "total_chunks": stats.get("total_chunks", 0),
        "articles": stats.get("articles", []),
    }


@app.post("/api/chat")
async def api_chat(req: ChatRequest):
    async def event_stream():
        question = (req.message or "").strip()
        if not question:
            yield "event: error\ndata: Empty message.\n\n"
            return

        top_k = max(1, min(int(req.top_k or 4), 10))
        history = req.history or []

        for event in stream_answer(question, history, top_k):
            payload = json.dumps(event["data"], ensure_ascii=False)
            yield f"event: {event['event']}\ndata: {payload}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


def main() -> None:
    import uvicorn

    uvicorn.run(
        "app.server:app",
        host=APP_HOST,
        port=APP_PORT,
        reload=False,
    )


if __name__ == "__main__":
    main()
