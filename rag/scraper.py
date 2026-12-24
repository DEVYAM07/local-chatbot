#!/usr/bin/env python3
"""Scrape curated football Wikipedia articles into clean Markdown.

Reads ``knowledge_base/sources.json``, fetches each URL with a polite
``User-Agent`` header and a 0.5s delay between requests, strips navigation
boxes / citation brackets / reference footers / tables of contents / scripts,
and writes Markdown files with YAML frontmatter to ``knowledge_base/raw/``.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
SOURCES_FILE = ROOT / "knowledge_base" / "sources.json"
RAW_DIR = ROOT / "knowledge_base" / "raw"
USER_AGENT = "LocalFootballRAGPrototype/1.0"
DELAY_SECONDS = 0.5

# Elements to strip entirely before extracting content.
STRIP_SELECTORS = [
    "script",
    "style",
    "nav",
    ".mw-portlet",          # sidebar portlets
    ".mw-jump-link",        # jump-to-nav link
    ".toc",                 # table of contents
    ".toctoggle",           # TOC toggle
    ".mw-empty-elt",
    ".navbox",              # navigation boxes
    ".navbox-group",
    ".navbox-list",
    ".navbox-title",
    ".navbox-abovebelow",
    ".navbox-bar",
    ".reflist",             # reference footers
    ".references",
    ".reference",
    ".mw-references-wrap",
    ".mw-references",
    ".plainlist",           # sometimes used in navs
    ".hatnote",             # hatnotes / disambiguation links
    ".dablink",
    ".ambox",               # article message boxes
    ".imbox",
    ".tmbox",
    ".ombox",
    ".cmbox",
    ".infobox",             # infoboxes (keep prose, drop sidebars)
    ".mw-parser-output .toc",
]

CITATION_RE = re.compile(r"\[\d+(?:,\s*\d+)*\]")
EDIT_LINK_RE = re.compile(r"\s*\[edit\]\s*", re.IGNORECASE)


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug or "article"


def clean_html(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")

    # Remove unwanted elements.
    for selector in STRIP_SELECTORS:
        for el in soup.select(selector):
            el.decompose()

    # Find the main content area.
    content = soup.select_one(".mw-parser-output") or soup.body or soup

    # Remove edit links text.
    for el in content.find_all(string=EDIT_LINK_RE):
        el.replace_with("")

    lines: list[str] = []

    for elem in content.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "li"]):
        tag = elem.name
        text = elem.get_text(" ", strip=True)
        if not text:
            continue
        # Strip citation brackets like [1], [2, 3].
        text = CITATION_RE.sub("", text)
        text = text.strip()
        if not text:
            continue

        if tag == "h1":
            lines.append(f"# {text}")
        elif tag == "h2":
            lines.append(f"## {text}")
        elif tag == "h3":
            lines.append(f"### {text}")
        elif tag == "h4":
            lines.append(f"#### {text}")
        elif tag == "h5":
            lines.append(f"##### {text}")
        elif tag == "h6":
            lines.append(f"###### {text}")
        elif tag == "li":
            lines.append(f"- {text}")
        else:
            lines.append(text)

    # Collapse multiple blank lines.
    markdown = "\n".join(lines)
    markdown = re.sub(r"\n{3,}", "\n\n", markdown)
    return markdown.strip()


def fetch_article(title: str, url: str) -> str:
    headers = {"User-Agent": USER_AGENT}
    resp = requests.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    markdown = clean_html(resp.text)

    scraped_at = datetime.now(timezone.utc).isoformat()
    frontmatter = (
        "---\n"
        f"title: {title}\n"
        f"source_url: {url}\n"
        f"scraped_at: {scraped_at}\n"
        "---\n\n"
    )
    return frontmatter + markdown


def main() -> None:
    with SOURCES_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)

    articles = data.get("articles", [])
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    saved: list[str] = []
    for article in articles:
        title = article["title"]
        url = article["url"]
        slug = slugify(title)
        out_path = RAW_DIR / f"{slug}.md"

        print(f"[scraper] Fetching: {title} ({url})")
        try:
            content = fetch_article(title, url)
            out_path.write_text(content, encoding="utf-8")
            saved.append(title)
            print(f"[scraper]   saved -> {out_path.relative_to(ROOT)}")
        except Exception as exc:  # noqa: BLE001
            print(f"[scraper]   ERROR fetching {title}: {exc}")

        time.sleep(DELAY_SECONDS)

    print(f"\n[scraper] Done. {len(saved)}/{len(articles)} articles saved to {RAW_DIR.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
