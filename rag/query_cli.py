#!/usr/bin/env python3
"""Interactive and single-shot CLI for querying the Football RAG knowledge base.

Usage:
    python rag/query_cli.py --question "Explain the offside rule in football"
    python rag/query_cli.py          # interactive mode

Embeds the query with ``nomic-embed-text`` (``search_query:`` prefix),
retrieves top TOP_K chunks from ChromaDB, prints sources & distances,
builds a grounded prompt, and streams the answer from Ollama ``/api/chat``
using the ``football-assistant`` model.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
CHROMA_DIR = ROOT / "data" / "chroma"

load_dotenv(ROOT / ".env")

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
RAG_MODEL_NAME = os.getenv("RAG_MODEL_NAME", "football-assistant")
TOP_K = int(os.getenv("TOP_K", "4"))
CHROMA_DIR_PATH = os.getenv("CHROMA_DIR", "./data/chroma")
COLLECTION_NAME = "football_kb"
QUERY_PREFIX = "search_query: "


def requests_post(url: str, payload: dict, stream: bool = False):
    import requests

    return requests.post(url, json=payload, stream=stream, timeout=120)


def get_chroma_client():
    import chromadb

    return chromadb.PersistentClient(path=str(ROOT / CHROMA_DIR_PATH))


def embed_query(text: str) -> list[float]:
    resp = requests_post(f"{OLLAMA_BASE_URL}/api/embed", {
        "model": EMBED_MODEL,
        "input": [QUERY_PREFIX + text],
    })
    data = resp.json()
    embeddings = data.get("embeddings", [])
    if not embeddings:
        raise RuntimeError(f"No embedding returned by Ollama: {data}")
    return embeddings[0]


def retrieve(query_embedding: list[float], top_k: int) -> list[dict]:
    client = get_chroma_client()
    try:
        collection = client.get_collection(name=COLLECTION_NAME)
    except Exception as exc:
        print(f"[query_cli] ERROR: ChromaDB collection '{COLLECTION_NAME}' not found: {exc}")
        print("[query_cli] Run ./scripts/build_rag.sh to create the index first.")
        sys.exit(1)

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    chunks: list[dict] = []
    ids = results.get("ids", [[]])[0]
    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    for chunk_id, doc, meta, dist in zip(ids, documents, metadatas, distances):
        chunks.append({
            "chunk_id": chunk_id,
            "text": doc,
            "metadata": meta or {},
            "distance": dist,
        })
    return chunks


def build_prompt(question: str, chunks: list[dict]) -> str:
    context_parts: list[str] = []
    for i, ch in enumerate(chunks, 1):
        meta = ch["metadata"]
        title = meta.get("source_title", "unknown source")
        section = meta.get("section", "")
        section_str = f" (section: {section})" if section else ""
        context_parts.append(
            f"[Context {i}] Source: {title}{section_str}\n{ch['text']}\n"
        )
    context = "\n".join(context_parts)

    prompt = f"""You are Football Assistant. Answer the user's question using ONLY the provided context chunks.

Context:
{context}

Question: {question}

Instructions:
- Answer primarily from the provided context.
- Cite the source title when available (e.g., "According to Offside (association football)...").
- If the answer is not covered in the context, state clearly that the information is not in the knowledge base.
- Be concise and accurate.

Answer:"""
    return prompt


def stream_chat(prompt: str) -> str:
    payload = {
        "model": RAG_MODEL_NAME,
        "messages": [
            {"role": "system", "content": "You are a helpful football assistant that answers strictly from provided context."},
            {"role": "user", "content": prompt},
        ],
        "stream": True,
    }

    full = []
    resp = requests_post(f"{OLLAMA_BASE_URL}/api/chat", payload, stream=True)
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
            print(content, end="", flush=True)
            full.append(content)
        if data.get("done"):
            break
    print()
    return "".join(full)


def run(question: str) -> None:
    print(f"\n[query_cli] Question: {question}")
    print(f"[query_cli] Embedding query with '{EMBED_MODEL}'...")
    query_embedding = embed_query(question)

    print(f"[query_cli] Retrieving top {TOP_K} chunks from ChromaDB...")
    chunks = retrieve(query_embedding, TOP_K)

    print(f"\n[query_cli] Retrieved {len(chunks)} chunk(s):")
    for i, ch in enumerate(chunks, 1):
        meta = ch["metadata"]
        title = meta.get("source_title", "unknown")
        section = meta.get("section", "")
        dist = ch["distance"]
        section_str = f" [{section}]" if section else ""
        print(f"  {i}. {title}{section_str} (distance={dist:.4f})")

    prompt = build_prompt(question, chunks)
    print(f"\n[query_cli] Generating answer with '{RAG_MODEL_NAME}'...\n")
    answer = stream_chat(prompt)
    print(f"\n[query_cli] Answer complete.\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Football RAG query CLI")
    parser.add_argument("--question", type=str, help="Single question to ask")
    args = parser.parse_args()

    if args.question:
        run(args.question)
        return

    print("=== Football RAG Chatbot (interactive) ===")
    print("Type your question and press Enter. Type 'exit' or 'quit' to leave.\n")
    while True:
        try:
            question = input("Q> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not question:
            continue
        if question.lower() in {"exit", "quit"}:
            break
        try:
            run(question)
        except Exception as exc:  # noqa: BLE001
            print(f"[query_cli] ERROR: {exc}")
    print("Goodbye!")


if __name__ == "__main__":
    main()
