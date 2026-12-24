#!/usr/bin/env python3
"""Embed chunks and index them into persistent ChromaDB.

Reads ``knowledge_base/chunks/chunks.jsonl``, batch-embeds via Ollama
``POST /api/embed`` using ``nomic-embed-text`` with the ``search_document:``
prefix, and stores embeddings + documents + metadata into ChromaDB at
``./data/chroma`` (collection ``football_kb``, cosine similarity).

The collection is dropped and recreated on every run so rebuilds are clean,
idempotent, and free of orphaned vectors. Writes a lightweight manifest
``./data/kb_stats.json`` (indexed articles, word counts, chunk counts,
timestamp) for the UI sidebar.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from collections import defaultdict

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
CHUNKS_FILE = ROOT / "knowledge_base" / "chunks" / "chunks.jsonl"
CHROMA_DIR = ROOT / "data" / "chroma"
STATS_FILE = ROOT / "data" / "kb_stats.json"

load_dotenv(ROOT / ".env")

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
CHROMA_DIR_PATH = os.getenv("CHROMA_DIR", "./data/chroma")
COLLECTION_NAME = "football_kb"
DOCUMENT_PREFIX = "search_document: "
BATCH_SIZE = 16


def requests_post(url: str, payload: dict):
    import requests

    resp = requests.post(url, json=payload, timeout=120)
    resp.raise_for_status()
    return resp


def embed_texts(texts: list[str]) -> list[list[float]]:
    prefixed = [DOCUMENT_PREFIX + t for t in texts]
    resp = requests_post(f"{OLLAMA_HOST}/api/embed", {
        "model": EMBED_MODEL,
        "input": prefixed,
    })
    data = resp.json()
    embeddings = data.get("embeddings", [])
    if not embeddings:
        raise RuntimeError(f"No embeddings returned by Ollama: {data}")
    return embeddings


def get_chroma_client():
    import chromadb

    return chromadb.PersistentClient(path=str(ROOT / CHROMA_DIR_PATH))


def main() -> None:
    import chromadb  # noqa: F401

    ROOT.joinpath("data").mkdir(parents=True, exist_ok=True)

    if not CHUNKS_FILE.exists():
        print(f"[embed_index] Chunks file not found: {CHUNKS_FILE.relative_to(ROOT)}")
        print("[embed_index] Run rag/chunker.py first.")
        sys.exit(1)

    records: list[dict] = []
    with CHUNKS_FILE.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))

    if not records:
        print("[embed_index] No chunks to embed.")
        sys.exit(1)

    client = get_chroma_client()

    # Drop and recreate so rebuilds are clean and free of orphaned vectors.
    try:
        client.delete_collection(name=COLLECTION_NAME)
        print(f"[embed_index] Dropped existing collection '{COLLECTION_NAME}'.")
    except Exception:
        print(f"[embed_index] No existing collection '{COLLECTION_NAME}' to drop.")

    collection = client.create_collection(
        name=COLLECTION_NAME,
        configuration={"hnsw": {"space": "cosine"}},
    )
    print(f"[embed_index] Created collection '{COLLECTION_NAME}' (cosine).")

    print(f"[embed_index] Embedding {len(records)} chunk(s) (batch size {BATCH_SIZE})...")

    for i in range(0, len(records), BATCH_SIZE):
        batch = records[i:i + BATCH_SIZE]
        texts = [r["text"] for r in batch]
        embeddings = embed_texts(texts)

        ids = [r["chunk_id"] for r in batch]
        documents = [r["text"] for r in batch]
        metadatas = [
            {
                "source_title": r["source_title"],
                "source_url": r["source_url"],
                "section": r["section"],
                "chunk_index": r["chunk_index"],
                "chunk_id": r["chunk_id"],
            }
            for r in batch
        ]

        collection.add(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )
        print(f"[embed_index]   indexed batch {i // BATCH_SIZE + 1}: {len(batch)} chunk(s)")
        time.sleep(0.1)

    total = collection.count()
    print(f"[embed_index] Done. Total vectors in '{COLLECTION_NAME}': {total}")

    # Build manifest stats.
    article_stats: dict[str, dict] = {}
    for r in records:
        title = r["source_title"]
        if title not in article_stats:
            article_stats[title] = {
                "title": title,
                "source_url": r["source_url"],
                "chunk_count": 0,
                "word_count": 0,
            }
        article_stats[title]["chunk_count"] += 1
        article_stats[title]["word_count"] += len(r["text"].split())

    articles = sorted(article_stats.values(), key=lambda a: a["title"])
    total_words = sum(a["word_count"] for a in articles)

    manifest = {
        "collection": COLLECTION_NAME,
        "vector_count": total,
        "article_count": len(articles),
        "total_chunks": len(records),
        "total_words": total_words,
        "indexed_at": datetime.now(timezone.utc).isoformat(),
        "embed_model": EMBED_MODEL,
        "articles": articles,
    }
    STATS_FILE.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[embed_index] Wrote manifest {STATS_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
