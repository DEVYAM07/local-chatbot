#!/usr/bin/env python3
"""Shared RAG core for the Football RAG Agent.

Provides reusable functions used by both ``rag/query_cli.py`` (CLI) and
``app/server.py`` (Web UI) so retrieval and generation are identical:

  - get_kb_stats() / health_status()
  - retrieve(question, top_k) -> structured chunks with rank, similarity
  - build_rag_messages(question, chunks, history) -> grounded chat messages
  - stream_answer(question, history, top_k) -> yields SSE-ready events
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
CHROMA_DIR = ROOT / "data" / "chroma"
STATS_FILE = ROOT / "data" / "kb_stats.json"
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    filename=str(LOG_DIR / "app.log"),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

load_dotenv(ROOT / ".env")

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
RAG_MODEL_NAME = os.getenv("RAG_MODEL_NAME", "football-assistant")
CHROMA_DIR_PATH = os.getenv("CHROMA_DIR", "./data/chroma")
COLLECTION_NAME = "football_kb"
QUERY_PREFIX = "search_query: "
TOP_K_DEFAULT = int(os.getenv("TOP_K", "4"))

MAX_HISTORY_TURNS = 4

SYSTEM_PROMPT = """You are Football Assistant, a dedicated football (soccer) RAG agent. Answer the user's question using ONLY the provided numbered context chunks ([1], [2], ...).

Rules:
1. Answer primarily from the provided context chunks. Do not use outside knowledge unless the context is insufficient.
2. Cite sources inline using the chunk numbers, e.g. "[1]", "[2]". Combine as "[1][2]" when relevant.
3. Never invent rules, dates, stats, scores, or roles that are not in the retrieved context.
4. If the question is not about football, or the answer is not covered in the retrieved context, state exactly: "I don't have enough information in my Football Knowledge Base to answer that."
5. Be concise, accurate, and helpful. Focus on football rules, competitions, history, and terminology."""


def requests_post(url: str, payload: dict, stream: bool = False):
    import requests

    return requests.post(url, json=payload, stream=stream, timeout=120)


def get_chroma_client():
    import chromadb

    return chromadb.PersistentClient(path=str(ROOT / CHROMA_DIR_PATH))


def get_kb_stats() -> dict:
    if STATS_FILE.exists():
        try:
            return json.loads(STATS_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {
        "collection": COLLECTION_NAME,
        "vector_count": 0,
        "article_count": 0,
        "total_chunks": 0,
        "total_words": 0,
        "indexed_at": None,
        "embed_model": EMBED_MODEL,
        "articles": [],
    }


def health_status() -> dict:
    status = {
        "ollama_reachable": False,
        "ollama_host": OLLAMA_HOST,
        "rag_model_available": False,
        "embed_model_available": False,
        "chroma_ready": False,
        "vector_count": 0,
        "error": None,
    }

    # Ollama + models.
    import requests

    try:
        tags = requests.get(f"{OLLAMA_HOST}/api/tags", timeout=15)
        tags.raise_for_status()
        status["ollama_reachable"] = True
        names = [m.get("name", "") for m in tags.json().get("models", [])]
        short_names = {n.split(":")[0] for n in names}
        status["rag_model_available"] = RAG_MODEL_NAME.split(":")[0] in short_names
        status["embed_model_available"] = EMBED_MODEL.split(":")[0] in short_names
    except Exception as exc:  # noqa: BLE001
        status["error"] = f"Ollama unreachable: {exc}"
        logging.warning("Ollama health check failed: %s", exc)

    # ChromaDB.
    try:
        client = get_chroma_client()
        collection = client.get_collection(name=COLLECTION_NAME)
        status["chroma_ready"] = True
        status["vector_count"] = collection.count()
    except Exception as exc:  # noqa: BLE001
        status["chroma_error"] = str(exc)

    return status


def embed_query(text: str) -> list[float]:
    resp = requests_post(f"{OLLAMA_HOST}/api/embed", {
        "model": EMBED_MODEL,
        "input": [QUERY_PREFIX + text],
    })
    data = resp.json()
    embeddings = data.get("embeddings", [])
    if not embeddings:
        raise RuntimeError(f"No embedding returned by Ollama: {data}")
    return embeddings[0]


def retrieve(question: str, top_k: int = TOP_K_DEFAULT) -> list[dict]:
    query_embedding = embed_query(question)

    client = get_chroma_client()
    try:
        collection = client.get_collection(name=COLLECTION_NAME)
    except Exception as exc:
        raise RuntimeError(
            f"ChromaDB collection '{COLLECTION_NAME}' not found. Run ./scripts/build_rag.sh."
        ) from exc

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    ids = results.get("ids", [[]])[0]
    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    chunks: list[dict] = []
    for rank, (chunk_id, doc, meta, dist) in enumerate(zip(ids, documents, metadatas, distances), 1):
        meta = meta or {}
        similarity = 1.0 - (dist if dist is not None else 0.0)
        chunks.append({
            "rank": rank,
            "chunk_id": chunk_id,
            "text": doc,
            "source_title": meta.get("source_title", "unknown source"),
            "source_url": meta.get("source_url", ""),
            "section": meta.get("section", ""),
            "similarity": similarity,
        })
    return chunks


def build_context_block(chunks: list[dict]) -> str:
    parts: list[str] = []
    for ch in chunks:
        title = ch["source_title"]
        section = ch["section"]
        section_str = f" (section: {section})" if section else ""
        parts.append(
            f"[{ch['rank']}] Source: {title}{section_str}\n{ch['text']}\n"
        )
    return "\n".join(parts)


def build_rag_messages(question: str, chunks: list[dict], history: list[dict] | None) -> list[dict]:
    context_block = build_context_block(chunks)

    user_prompt = f"""Context (numbered chunks):
{context_block}

Question: {question}

Instructions:
- Answer using ONLY the context chunks above.
- Cite sources inline using chunk numbers like [1], [2] (combine as [1][2]).
- If the answer is not in the context, or the question is not about football, state exactly:
  "I don't have enough information in my Football Knowledge Base to answer that."
- Be concise and accurate.

Answer:"""

    messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]

    # Trim recent history to the last MAX_HISTORY_TURNS turns (user+assistant pairs).
    recent = (history or [])[-MAX_HISTORY_TURNS * 2:]
    for msg in recent:
        role = msg.get("role", "user")
        if role in ("user", "assistant", "system"):
            messages.append({"role": role, "content": msg.get("content", "")})

    messages.append({"role": "user", "content": user_prompt})
    return messages


def stream_answer(question: str, history: list[dict] | None, top_k: int = TOP_K_DEFAULT) -> Iterator[dict]:
    """Yield SSE-ready event dicts: sources, token(s), done, or error."""
    start = time.time()
    try:
        chunks = retrieve(question, top_k)
    except Exception as exc:  # noqa: BLE001
        logging.exception("Retrieval failed for question: %s", question)
        yield {"event": "error", "data": {"message": "Unable to answer right now. Please try again."}}
        return

    # Deduplicate sources by article title, keeping highest similarity.
    seen_titles: dict[str, dict] = {}
    for ch in chunks:
        title = ch["source_title"]
        if title not in seen_titles or ch["similarity"] > seen_titles[title]["similarity"]:
            seen_titles[title] = {
                "rank": ch["rank"],
                "source_title": ch["source_title"],
                "source_url": ch["source_url"],
                "section": ch["section"],
                "similarity": ch["similarity"],
                "excerpt": ch["text"][:300],
            }
    sources_payload = list(seen_titles.values())
    yield {"event": "sources", "data": sources_payload}

    if not chunks:
        yield {
            "event": "token",
            "data": {"text": "I don't have enough information in my Football Knowledge Base to answer that."},
        }
        yield {"event": "done", "data": {"ok": True}}
        return

    messages = build_rag_messages(question, chunks, history)

    payload = {
        "model": RAG_MODEL_NAME,
        "messages": messages,
        "stream": True,
    }

    full = []
    try:
        resp = requests_post(f"{OLLAMA_HOST}/api/chat", payload, stream=True)
        resp.raise_for_status()
        for raw_line in resp.iter_lines():
            if not raw_line:
                continue
            line = raw_line.decode("utf-8").strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = data.get("message", {})
            content = msg.get("content", "")
            if content:
                full.append(content)
                yield {"event": "token", "data": {"text": content}}
            if data.get("done"):
                break
    except Exception as exc:  # noqa: BLE001
        logging.exception("Generation failed for question: %s", question)
        yield {"event": "error", "data": {"message": "Unable to answer right now. Please try again."}}
        return

    yield {"event": "done", "data": {"ok": True}}
