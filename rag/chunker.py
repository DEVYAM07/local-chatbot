#!/usr/bin/env python3
"""Chunk cleaned Markdown articles and export JSONL for embedding.

Reads ``knowledge_base/raw/*.md``, splits text by Markdown section headings
first, then by paragraph/sentence-aware character windows
(CHUNK_SIZE=600, CHUNK_OVERLAP=100, never cutting mid-word). Attaches flat
metadata (source_title, source_url, section, chunk_index, chunk_id) and writes
``knowledge_base/chunks/chunks.jsonl``. Prints total files, total chunks, and
min/avg/max chunk length.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "knowledge_base" / "raw"
CHUNKS_DIR = ROOT / "knowledge_base" / "chunks"
CHUNKS_FILE = CHUNKS_DIR / "chunks.jsonl"

load_dotenv(ROOT / ".env")

CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "600"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "100"))

FRONTMATTER_RE = re.compile(r"---\s*\n(.*?)\n---\s*\n", re.DOTALL)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


def parse_frontmatter(text: str) -> tuple[dict, str]:
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    meta_block = match.group(1)
    body = text[match.end():]
    meta: dict = {}
    for line in meta_block.splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
    return meta, body


def split_into_blocks(text: str) -> list[tuple[str, str]]:
    """Split into (section, block) where block is a paragraph or list item."""
    blocks: list[tuple[str, str]] = []
    current_section = "Introduction"
    current_paragraph: list[str] = []

    def flush_para() -> None:
        if current_paragraph:
            para = " ".join(current_paragraph).strip()
            if para:
                blocks.append((current_section, para))
            current_paragraph.clear()

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            flush_para()
            continue
        m = HEADING_RE.match(stripped)
        if m:
            flush_para()
            current_section = m.group(2).strip() or current_section
            continue
        current_paragraph.append(stripped)
    flush_para()
    return blocks


def window_split(text: str, size: int, overlap: int) -> list[str]:
    """Split text into windows of ~size chars, never cutting mid-word."""
    if len(text) <= size:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            last_space = text.rfind(" ", start, end)
            if last_space > start:
                end = last_space
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def main() -> None:
    CHUNKS_DIR.mkdir(parents=True, exist_ok=True)

    md_files = sorted(RAW_DIR.glob("*.md"))
    if not md_files:
        print(f"[chunker] No Markdown files found in {RAW_DIR.relative_to(ROOT)}/")
        return

    total_chars = 0
    chunk_id = 0
    records: list[dict] = []

    for md_file in md_files:
        text = md_file.read_text(encoding="utf-8")
        meta, body = parse_frontmatter(text)
        source_title = meta.get("title", md_file.stem)
        source_url = meta.get("source_url", "")

        blocks = split_into_blocks(body)
        chunk_index = 0
        for section, block in blocks:
            windows = window_split(block, CHUNK_SIZE, CHUNK_OVERLAP)
            for window in windows:
                record = {
                    "chunk_id": f"chunk-{chunk_id:05d}",
                    "chunk_index": chunk_index,
                    "source_title": source_title,
                    "source_url": source_url,
                    "section": section,
                    "text": window,
                }
                records.append(record)
                total_chars += len(window)
                chunk_id += 1
                chunk_index += 1

    with CHUNKS_FILE.open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    count = len(records)
    sizes = [len(r["text"]) for r in records]
    avg_size = (sum(sizes) / count) if count else 0
    min_size = min(sizes) if sizes else 0
    max_size = max(sizes) if sizes else 0

    print(f"[chunker] Processed {len(md_files)} article(s).")
    print(f"[chunker] Total chunks: {count}")
    print(f"[chunker] Min chunk size: {min_size} chars")
    print(f"[chunker] Avg chunk size: {avg_size:.1f} chars")
    print(f"[chunker] Max chunk size: {max_size} chars")
    print(f"[chunker] Wrote {CHUNKS_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
