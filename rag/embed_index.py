#!/usr/bin/env python3
"""Embed chunks and upsert into persistent ChromaDB.

Reads ``knowledge_base/chunks/chunks.jsonl``, batches requests to Ollama
``POST /api/embed`` using ``nomic-embed-text`` with the ``search_document:``
prefix, and upserts embeddings + documents + metadata into ChromaDB at
``./data/chroma`` (collection ``football_kb``). Idempotent on re-run.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
CHUNKS_FILE = ROOT / "knowledge_base" / "chunks" / "chunks.jsonl"
CHROMA_DIR = ROOT / "data" / "chroma"

load_dotenv(ROOT / ".env")

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
CHROMA_DIR_PATH = os.getenv("CHROMA_DIR", "./data/chroma")
COLLECTION_NAME = "football_kb"
DOCUMENT_PREFIX = "search_document: "
BATCH_SIZE = 16


def get_chroma_client():
    import chromadb

    client = chromadb.PersistentClient(path=str(ROOT / CHROMA_DIR_PATH))
    return client


def embed_texts(texts: list[str]) -> list[list[float]]:
    prefixed = [DOCUMENT_PREFIX + t for t in texts]
    resp = requests_post(f"{OLLAMA_BASE_URL}/api/embed", {
        "model": EMBED_MODEL,
        "input": prefixed,
    })
    data = resp.json()
    embeddings = data.get("embeddings", [])
    if not embeddings:
        raise RuntimeError(f"No embeddings returned by Ollama: {data}")
    return embeddings


def requests_post(url: str, payload: dict):
    import requests

    resp = requests.post(url, json=payload, timeout=120)
    resp.raise_for_status()
    return resp


def main() -> None:
    import chromadb  # noqa: F401  (ensured installed via uv)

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
        return

    client = get_chroma_client()
    try:
        collection = client.get_collection(name=COLLECTION_NAME)
        existing = collection.count()
        print(f"[embed_index] Collection '{COLLECTION_NAME}' already has {existing} vector(s).")
    except Exception:
        collection = client.create_collection(name=COLLECTION_NAME)
        print(f"[embed_index] Created collection '{COLLECTION_NAME}'.")

    # Determine which chunk_ids are already indexed to keep it idempotent.
    try:
        existing_data = collection.get(ids=[r["chunk_id"] for r in records], include=[])
        existing_ids = set(existing_data.get("ids", []))
    except Exception:
        existing_ids = set()

    to_embed = [r for r in records if r["chunk_id"] not in existing_ids]
    if not to_embed:
        print(f"[embed_index] All {len(records)} chunk(s) already indexed. Nothing to do.")
        print(f"[embed_index] Total vectors in '{COLLECTION_NAME}': {collection.count()}")
        return

    print(f"[embed_index] Embedding {len(to_embed)} new chunk(s) (batch size {BATCH_SIZE})...")

    for i in range(0, len(to_embed), BATCH_SIZE):
        batch = to_embed[i:i + BATCH_SIZE]
        texts = [r["text"] for r in batch]
        embeddings = embed_texts(texts)

        ids = [r["chunk_id"] for r in batch]
        documents = [r["text"] for r in batch]
        metadatas = [
            {
                "source_title": r["source_title"],
                "source_url": r["source_url"],
                "section": r["section"],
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

    total = collection.count()
    print(f"[embed_index] Done. Total vectors in '{COLLECTION_NAME}': {total}")


if __name__ == "__main__":
    main()
