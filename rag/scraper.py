#!/usr/bin/env python3
"""Scrape curated football Wikipedia articles via the MediaWiki Action API.

Reads ``knowledge_base/sources.json``, fetches each article's plain-text
extract through ``https://en.wikipedia.org/w/api.php``
(``action=query&format=json&formatversion=2&redirects=1&prop=extracts|info|pageprops&explaintext=1&inprop=url&titles=<title>``),
converts MediaWiki headings to Markdown, strips trailing non-content sections,
and writes YAML-frontmatter Markdown to ``knowledge_base/raw/<slug>.md``.

Mandatory validation gate:
  - Rejects pages returning ``missing: true``.
  - Rejects disambiguation pages.
  - Rejects pages with < 250 words or < 1500 characters of body text.
  - Deletes stale ``.md`` files in ``knowledge_base/raw/`` not in sources.json.
  - Prints a Slug | Title | Words | Chars | Status audit table.
  - Exits non-zero if ANY article fails validation.
"""

from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
SOURCES_FILE = ROOT / "knowledge_base" / "sources.json"
RAW_DIR = ROOT / "knowledge_base" / "raw"
API_URL = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "LocalFootballRAGAgent/2.0 (educational local prototype)"
DELAY_SECONDS = 1.5
MAX_RETRIES = 6
RETRY_BACKOFF = 4.0

MIN_WORDS = 250
MIN_CHARS = 1500

TRAILING_SECTION_HEADINGS = {
    "see also",
    "notes",
    "references",
    "further reading",
    "external links",
}

load_dotenv(ROOT / ".env")


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug or "article"


def mediawiki_heading_to_markdown(line: str) -> str | None:
    """Convert a MediaWiki heading line to Markdown, or None if not a heading."""
    stripped = line.strip()
    m = re.match(r"^(={2,6})\s*(.+?)\s*\1\s*$", stripped)
    if not m:
        return None
    level = len(m.group(1))
    text = m.group(2).strip()
    return "#" * level + " " + text


def strip_trailing_sections(text: str) -> str:
    """Remove trailing non-content sections (See also, References, etc.)."""
    lines = text.splitlines()
    cut_index = None
    for idx, line in enumerate(lines):
        heading = mediawiki_heading_to_markdown(line)
        if heading is None:
            # Also match raw MediaWiki headings before conversion.
            m = re.match(r"^(={2,6})\s*(.+?)\s*\1\s*$", line.strip())
            if m:
                heading_text = m.group(2).strip().lower()
                if heading_text in TRAILING_SECTION_HEADINGS:
                    cut_index = idx
                    break
            continue
        heading_text = heading.lstrip("#").strip().lower()
        if heading_text in TRAILING_SECTION_HEADINGS:
            cut_index = idx
            break
    if cut_index is not None:
        lines = lines[:cut_index]
    return "\n".join(lines).strip()


def convert_headings(text: str) -> str:
    """Convert MediaWiki headings (== X ==) to Markdown headings."""
    out: list[str] = []
    for line in text.splitlines():
        mh = mediawiki_heading_to_markdown(line)
        if mh is not None:
            out.append(mh)
        else:
            out.append(line)
    return "\n".join(out)


def fetch_article(title: str) -> dict:
    """Fetch a single article via the MediaWiki Action API with retries.

    Returns a dict with keys: title, source_url, extract, missing,
    disambiguation, words, chars, error.
    """
    params = {
        "action": "query",
        "format": "json",
        "formatversion": 2,
        "redirects": 1,
        "prop": "extracts|info|pageprops",
        "explaintext": 1,
        "inprop": "url",
        "titles": title,
    }
    headers = {"User-Agent": USER_AGENT}

    last_exc: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.get(API_URL, params=params, headers=headers, timeout=30)
            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After")
                wait = float(retry_after) if retry_after else (RETRY_BACKOFF * attempt * 3)
                last_exc = RuntimeError(f"HTTP 429 Too Many Requests")
                if attempt < MAX_RETRIES:
                    time.sleep(wait)
                    continue
                raise RuntimeError(f"HTTP 429 Too Many Requests after {MAX_RETRIES} retries")
            if resp.status_code in (500, 502, 503, 504):
                last_exc = RuntimeError(f"HTTP {resp.status_code}")
                if attempt < MAX_RETRIES:
                    time.sleep(RETRY_BACKOFF * attempt)
                    continue
                resp.raise_for_status()
            resp.raise_for_status()
            break
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BACKOFF * attempt)
                continue
            raise

    data = resp.json()
    pages = data.get("query", {}).get("pages", [])
    if not pages:
        return {
            "title": title,
            "source_url": "",
            "extract": "",
            "missing": True,
            "disambiguation": False,
            "words": 0,
            "chars": 0,
            "error": "no pages returned",
        }

    page = pages[0]
    if page.get("missing"):
        return {
            "title": title,
            "source_url": page.get("fullurl", ""),
            "extract": "",
            "missing": True,
            "disambiguation": False,
            "words": 0,
            "chars": 0,
            "error": "page missing",
        }

    extract = page.get("extract", "") or ""
    source_url = page.get("fullurl", "")

    pageprops = page.get("pageprops", {}) or {}
    disambiguation = bool(pageprops.get("disambiguation"))
    if not disambiguation and re.search(r"\bmay refer to\b", extract, re.IGNORECASE):
        disambiguation = True

    body = extract.strip()
    words = len(body.split())
    chars = len(body)

    return {
        "title": title,
        "source_url": source_url,
        "extract": body,
        "missing": False,
        "disambiguation": disambiguation,
        "words": words,
        "chars": chars,
        "error": "",
    }


def render_markdown(title: str, source_url: str, extract: str) -> str:
    text = strip_trailing_sections(extract)
    text = convert_headings(text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    scraped_at = datetime.now(timezone.utc).isoformat()
    word_count = len(text.split())
    frontmatter = (
        "---\n"
        f"title: {title}\n"
        f"source_url: {source_url}\n"
        f"scraped_at: {scraped_at}\n"
        f"word_count: {word_count}\n"
        "---\n\n"
    )
    return frontmatter + text


def main() -> int:
    with SOURCES_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)

    articles = data.get("articles", [])
    expected_titles = {a["title"] for a in articles}
    expected_slugs = {slugify(a["title"]) for a in articles}

    RAW_DIR.mkdir(parents=True, exist_ok=True)

    # Delete stale .md files not in sources.json.
    deleted = 0
    for md_file in RAW_DIR.glob("*.md"):
        if md_file.stem not in expected_slugs:
            md_file.unlink()
            deleted += 1

    rows: list[dict] = []
    all_pass = True

    for article in articles:
        title = article["title"]
        slug = slugify(title)
        out_path = RAW_DIR / f"{slug}.md"

        print(f"[scraper] Fetching: {title}")
        try:
            result = fetch_article(title)
        except Exception as exc:  # noqa: BLE001
            rows.append({
                "slug": slug,
                "title": title,
                "words": 0,
                "chars": 0,
                "status": "FAIL",
                "reason": str(exc),
            })
            all_pass = False
            time.sleep(DELAY_SECONDS)
            continue

        missing = result["missing"]
        disamb = result["disambiguation"]
        words = result["words"]
        chars = result["chars"]

        if missing:
            status = "FAIL"
            reason = "page missing"
        elif disamb:
            status = "FAIL"
            reason = "disambiguation page"
        elif words < MIN_WORDS or chars < MIN_CHARS:
            status = "FAIL"
            reason = f"too short ({words}w/{chars}c)"
        else:
            status = "PASS"
            reason = ""

        if status == "PASS":
            markdown = render_markdown(
                title, result["source_url"], result["extract"]
            )
            out_path.write_text(markdown, encoding="utf-8")

        rows.append({
            "slug": slug,
            "title": title,
            "words": words,
            "chars": chars,
            "status": status,
            "reason": reason,
        })

        if status == "FAIL":
            all_pass = False

        time.sleep(DELAY_SECONDS)

    # Print audit table.
    print()
    print("Slug | Title | Words | Chars | Status")
    print("-" * 70)
    for row in rows:
        flag = "PASS" if row["status"] == "PASS" else "FAIL"
        note = f" ({row['reason']})" if row["reason"] else ""
        print(f"{row['slug']} | {row['title']} | {row['words']} | {row['chars']} | {flag}{note}")
    print()

    if deleted:
        print(f"[scraper] Deleted {deleted} stale .md file(s) not in sources.json.")

    total = len(rows)
    passed = sum(1 for r in rows if r["status"] == "PASS")
    print(f"[scraper] {passed}/{total} articles passed validation.")

    if not all_pass:
        print("[scraper] VALIDATION FAILED: one or more articles did not pass.")
        return 1

    print(f"[scraper] All articles validated. Markdown written to {RAW_DIR.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
