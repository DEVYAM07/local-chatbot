#!/usr/bin/env python3
"""Interactive and single-shot CLI for the Football RAG Agent.

Uses the exact same retrieval and generation code as the Web UI via
``rag/engine.py``.

Usage:
    uv run python rag/query_cli.py --question "Explain the offside rule in football"
    uv run python rag/query_cli.py          # interactive mode
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rag.engine import retrieve, build_rag_messages, stream_answer  # noqa: E402


def print_sources(chunks: list[dict]) -> None:
    print(f"\nRetrieved {len(chunks)} chunk(s):")
    for ch in chunks:
        section = f" [{ch['section']}]" if ch.get("section") else ""
        print(
            f"  {ch['rank']}. {ch['source_title']}{section} "
            f"(similarity={ch['similarity']:.3f})"
        )


def run(question: str, top_k: int = 4) -> None:
    print(f"\n[query_cli] Question: {question}")
    chunks = retrieve(question, top_k)
    print_sources(chunks)

    print(f"\n[query_cli] Generating answer...\n")
    for event in stream_answer(question, None, top_k):
        if event["event"] == "token":
            print(event["data"], end="", flush=True)
        elif event["event"] == "done":
            print(f"\n\n[query_cli] Answer complete ({event['data']}).\n")
        elif event["event"] == "error":
            print(f"\n[query_cli] ERROR: {event['data']}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Football RAG query CLI")
    parser.add_argument("--question", type=str, help="Single question to ask")
    parser.add_argument("--top-k", type=int, default=4, help="Retrieval top-k")
    args = parser.parse_args()

    if args.question:
        run(args.question, args.top_k)
        return

    print("=== Football RAG Chatbot (interactive) ===")
    print("Type your question and press Enter. Type 'exit' or 'quit' to leave.\n")
    history: list[dict] = []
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
            run(question, args.top_k)
            history.append({"role": "user", "content": question})
        except Exception as exc:  # noqa: BLE001
            print(f"[query_cli] ERROR: {exc}")
    print("Goodbye!")


if __name__ == "__main__":
    main()
