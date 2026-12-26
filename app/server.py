#!/usr/bin/env python3
"""FastAPI backend for the Football Assistant consumer web UI.

Endpoints:
  GET     /                -> serves index.html
  GET     /static/<file>   -> static assets (CSS, JS)
  GET     /styles.css      -> fallback static asset
  GET     /app.js          -> fallback static asset
  GET     /favicon.ico     -> fallback favicon (204)
  GET     /api/health      -> service health
  GET     /api/sources     -> indexed articles
  POST    /api/chat        -> SSE stream (sources / token / done / error)
"""

from __future__ import annotations

import json
import logging
import os
import sys
import traceback
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from rag.engine import get_kb_stats, health_status, stream_answer  # noqa: E402

APP_HOST = os.getenv("APP_HOST", "127.0.0.1")
APP_PORT = int(os.getenv("APP_PORT", "8000"))

LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    filename=str(LOG_DIR / "app.log"),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

app = FastAPI(title="Football Assistant", version="1.0.0")

STATIC_DIR = ROOT / "app" / "static"
INDEX_HTML = STATIC_DIR / "index.html"

# Mount static assets at /static.
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class ChatRequest(BaseModel):
    message: str
    history: list[dict[str, Any]] | None = None
    top_k: int = 4  # optional, server-side default; not exposed in UI


def _no_cache(resp):
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@app.get("/")
async def root() -> FileResponse:
    if not INDEX_HTML.exists():
        raise HTTPException(status_code=404, detail="frontend not found")
    return _no_cache(FileResponse(INDEX_HTML))


@app.get("/styles.css")
async def styles_css() -> FileResponse:
    path = STATIC_DIR / "styles.css"
    if not path.exists():
        raise HTTPException(status_code=404, detail="styles.css not found")
    return _no_cache(FileResponse(path, media_type="text/css"))


@app.get("/app.js")
async def app_js() -> FileResponse:
    path = STATIC_DIR / "app.js"
    if not path.exists():
        raise HTTPException(status_code=404, detail="app.js not found")
    return _no_cache(FileResponse(path, media_type="application/javascript"))


@app.get("/favicon.ico")
async def favicon():
    return StreamingResponse(iter([b""]), media_type="image/svg+xml", status_code=204)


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
            yield "event: error\ndata: {\"message\": \"Please type a question before sending.\"}\n\n"
            return

        top_k = max(1, min(int(req.top_k or 4), 10))
        history = req.history or []

        try:
            for event in stream_answer(question, history, top_k):
                payload = json.dumps(event["data"], ensure_ascii=False)
                yield f"event: {event['event']}\ndata: {payload}\n\n"
        except Exception as exc:  # noqa: BLE001
            logging.exception("Unhandled error in /api/chat stream")
            err = json.dumps(
                {"message": "Unable to answer right now. Please try again."},
                ensure_ascii=False,
            )
            yield f"event: error\ndata: {err}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "X-Accel-Buffering": "no",
            "Pragma": "no-cache",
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
