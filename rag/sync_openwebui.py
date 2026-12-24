#!/usr/bin/env python3
"""Optional helper to sync the football knowledge base into Open WebUI.

Reads ``OPENWEBUI_API_KEY`` from ``.env``. If unset, prints clean manual UI
instructions. Otherwise:
1. Creates/reuses a ``"Football Knowledge Base"`` collection via
   ``POST /api/v1/knowledge/create``.
2. Uploads each ``./knowledge_base/raw/*.md`` via ``POST /api/v1/files/``.
3. Waits for processing completion.
4. Links each file via ``POST /api/v1/knowledge/{id}/file/add``.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "knowledge_base" / "raw"

load_dotenv(ROOT / ".env")

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
WEBUI_URL = os.getenv("WEBUI_URL", "http://127.0.0.1:8080")
OPENWEBUI_API_KEY = os.getenv("OPENWEBUI_API_KEY", "")
COLLECTION_NAME = "Football Knowledge Base"


def requests_post(url: str, payload: dict | None = None, files: dict | None = None, headers: dict | None = None):
    import requests

    return requests.post(url, data=payload, files=files, headers=headers, timeout=120)


def requests_get(url: str, headers: dict | None = None):
    import requests

    return requests.get(url, headers=headers, timeout=120)


def manual_instructions() -> None:
    print("\n=== Open WebUI Manual Setup (OPENWEBUI_API_KEY not set) ===\n")
    print("1. Open http://127.0.0.1:8080 and sign in as admin.")
    print("2. Admin Panel -> Settings -> Documents:")
    print("   - Embedding Engine: Ollama")
    print("   - Embedding Model: nomic-embed-text")
    print("   - Chunk Size: 500")
    print("   - Chunk Overlap: 100")
    print("   - Top K: 4")
    print("   Save settings.")
    print("3. Workspace -> Knowledge -> Create Collection:")
    print("   - Name: Football Knowledge Base")
    print("4. Upload the Markdown files in knowledge_base/raw/:")
    for md in sorted(RAW_DIR.glob("*.md")):
        print(f"   - {md.name}")
    print("5. Wait for processing to complete.")
    print("6. Workspace -> Models -> football-assistant -> attach the 'Football Knowledge Base' collection.")
    print("\nThis enables retrieval-augmented generation in Open WebUI.\n")


def main() -> None:
    if not OPENWEBUI_API_KEY:
        manual_instructions()
        return

    if not RAW_DIR.exists():
        print(f"[sync_openwebui] No raw knowledge base at {RAW_DIR.relative_to(ROOT)}/")
        print("[sync_openwebui] Run rag/scraper.py first.")
        sys.exit(1)

    md_files = sorted(RAW_DIR.glob("*.md"))
    if not md_files:
        print(f"[sync_openwebui] No Markdown files found in {RAW_DIR.relative_to(ROOT)}/")
        return

    headers = {
        "Authorization": f"Bearer {OPENWEBUI_API_KEY}",
        "Accept": "application/json",
    }

    # 1. Try to find existing collection.
    collection_id = None
    resp = requests_get(f"{WEBUI_URL}/api/v1/knowledge/", headers=headers)
    if resp.ok:
        collections = resp.json()
        if isinstance(collections, dict):
            collections = collections.get("data", [])
        for col in collections:
            if col.get("name") == COLLECTION_NAME:
                collection_id = col.get("id")
                break

    if collection_id is None:
        print(f"[sync_openwebui] Creating collection '{COLLECTION_NAME}'...")
        create_resp = requests_post(
            f"{WEBUI_URL}/api/v1/knowledge/create",
            payload={"name": COLLECTION_NAME},
            headers={**headers, "Content-Type": "application/json"},
        )
        if not create_resp.ok:
            print(f"[sync_openwebui] ERROR creating collection: {create_resp.status_code} {create_resp.text}")
            sys.exit(1)
        created = create_resp.json()
        collection_id = created.get("id") or created.get("data", {}).get("id")
        print(f"[sync_openwebui] Collection created (id={collection_id}).")
    else:
        print(f"[sync_openwebui] Using existing collection '{COLLECTION_NAME}' (id={collection_id}).")

    # 2. Upload each file and link it.
    for md_file in md_files:
        print(f"[sync_openwebui] Uploading {md_file.name}...")
        with md_file.open("rb") as f:
            files = {"file": (md_file.name, f, "text/markdown")}
            upload_resp = requests_post(
                f"{WEBUI_URL}/api/v1/files/",
                files=files,
                headers={"Authorization": f"Bearer {OPENWEBUI_API_KEY}"},
            )
        if not upload_resp.ok:
            print(f"[sync_openwebui] ERROR uploading {md_file.name}: {upload_resp.status_code} {upload_resp.text}")
            continue
        upload_data = upload_resp.json()
        file_id = upload_data.get("id") or upload_data.get("data", {}).get("id")

        # Wait briefly for processing.
        for _ in range(10):
            time.sleep(1)
            link_resp = requests_post(
                f"{WEBUI_URL}/api/v1/knowledge/{collection_id}/file/add",
                payload={"file_id": file_id},
                headers={**headers, "Content-Type": "application/json"},
            )
            if link_resp.ok:
                print(f"[sync_openwebui]   linked {md_file.name} to collection.")
                break
        else:
            print(f"[sync_openwebui]   WARNING: could not link {md_file.name} after retries.")

    print(f"\n[sync_openwebui] Done. {len(md_file)} file(s) processed into '{COLLECTION_NAME}'.")
    print("Attach this collection to the football-assistant model in Workspace -> Models.")


if __name__ == "__main__":
    main()
