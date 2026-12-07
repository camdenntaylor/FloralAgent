"""A. Import a reviewed CSV plus photos from data/portfolio (ignored by Git)."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import mimetypes
import sys
import time
from pathlib import Path
from uuid import UUID

from google.genai.errors import ClientError

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import settings
from app.db import PORTFOLIO_BUCKET, get_client, upload_bytes
from app.services.portfolio import embed_text, embedding_model_id

REQUIRED_COLUMNS = ("filename", "caption", "arrangement_type", "colors", "flowers")
# Optional approval column. When the manifest has it, only rows marked as approved are indexed.
REVIEWED_COLUMN = "reviewed"
_REVIEWED_VALUES = {"true", "t", "yes", "y", "1"}


def _split_tags(raw: str) -> list[str]:
    return [part.strip() for part in (raw or "").split("|") if part.strip()]


def _is_reviewed(row: dict) -> bool:
    return (row.get(REVIEWED_COLUMN) or "").strip().lower() in _REVIEWED_VALUES


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_rows(manifest: Path) -> list[dict]:
    with manifest.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or any(col not in reader.fieldnames for col in REQUIRED_COLUMNS):
            raise SystemExit(f"Manifest must include columns: {', '.join(REQUIRED_COLUMNS)}")
        return [dict(row) for row in reader]


def _embed_with_retry(text: str, filename: str) -> list[float]:
    for attempt in range(4):
        try:
            return embed_text(text)
        except ClientError as exc:
            if exc.code != 429:
                raise
            error = exc.details.get("error", exc.details)
            retry = next(
                (item["retryDelay"] for item in error.get("details", [])
                 if item.get("@type") == "type.googleapis.com/google.rpc.RetryInfo"
                 and "retryDelay" in item),
                "60s",
            )
            delay = float(retry.removesuffix("s")) + 1
            if attempt == 3 or delay > 61:
                raise SystemExit(
                    f"Gemini rate-limited {filename}. Rerun the import after the quota resets "
                    "to resume from the saved photos."
                ) from None
            print(f"Gemini rate limit at {filename}. Retrying in {delay:.0f}s.", flush=True)
            time.sleep(delay)
    raise AssertionError("Embedding retries exhausted")


def ingest(manifest: Path, florist_id: UUID, apply: bool) -> None:
    """CSV columns: filename,caption,arrangement_type,colors,flowers (tags use |).

    If a ``reviewed`` column is present, only rows marked TRUE are imported, so photos the
    florist has not approved never reach clients.
    """
    rows = _read_rows(manifest)
    base = manifest.parent
    prepared: list[dict] = []
    missing: list[str] = []
    seen_hashes: set[str] = set()
    duplicates: list[str] = []
    unreviewed: list[str] = []
    has_reviewed_column = bool(rows) and REVIEWED_COLUMN in rows[0]

    for row in rows:
        filename = (row.get("filename") or "").strip()
        if has_reviewed_column and not _is_reviewed(row):
            unreviewed.append(filename)
            continue
        path = (base / filename).resolve()
        if not path.is_file():
            missing.append(filename)
            continue
        file_hash = _file_hash(path)
        if file_hash in seen_hashes:
            duplicates.append(filename)
            continue
        seen_hashes.add(file_hash)
        prepared.append(
            {
                "filename": filename,
                "path": path,
                "file_hash": file_hash,
                "caption": (row.get("caption") or "").strip(),
                "arrangement_type": (row.get("arrangement_type") or "arrangement").strip(),
                "colors": _split_tags(row.get("colors") or ""),
                "flowers": _split_tags(row.get("flowers") or ""),
            }
        )

    print(json.dumps({
        "rows": len(rows),
        "valid": len(prepared),
        "missing": missing,
        "duplicates": duplicates,
        "reviewed_column": has_reviewed_column,
        "skipped_unreviewed": len(unreviewed),
        "apply": apply,
    }, indent=2))
    if missing:
        raise SystemExit("Missing photos; aborting.")
    if not apply:
        print("Dry run only. Re-run with --apply to upload and upsert.")
        return

    client = get_client()
    model_id = embedding_model_id()
    skipped = 0
    for item in prepared:
        object_path = f"{florist_id}/{item['file_hash']}{item['path'].suffix.lower()}"
        payload = {
            "florist_id": str(florist_id),
            "image_url": object_path,
            "object_path": object_path,
            "arrangement_type": item["arrangement_type"],
            "color_tags": item["colors"],
            "flower_tags": item["flowers"],
            "ai_description": item["caption"],
            "file_hash": item["file_hash"],
            "embedding_model": model_id,
        }
        existing = (
            client.table("portfolio_items")
            .select(f"id,embedding,{','.join(payload)}")
            .eq("florist_id", str(florist_id))
            .eq("file_hash", item["file_hash"])
            .limit(1)
            .execute()
        )
        saved = existing.data[0] if existing.data else None
        if saved and saved.get("embedding") and all(saved[key] == value for key, value in payload.items()):
            skipped += 1
            continue

        tag_text = (
            f"{item['caption']}. Arrangement: {item['arrangement_type']}. "
            f"Colors: {', '.join(item['colors'])}. Flowers: {', '.join(item['flowers'])}."
        )
        payload["embedding"] = _embed_with_retry(tag_text, item["filename"])
        content_type = mimetypes.guess_type(item["path"].name)[0] or "image/jpeg"
        upload_bytes(PORTFOLIO_BUCKET, object_path, item["path"].read_bytes(), content_type)
        if saved:
            client.table("portfolio_items").update(payload).eq(
                "id", saved["id"]
            ).execute()
            print(f"updated {item['filename']}")
        else:
            client.table("portfolio_items").insert(payload).execute()
            print(f"inserted {item['filename']}")

    print(f"Import complete. Skipped {skipped} already indexed photos.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--florist-id", type=UUID, default=settings.florist_id)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    ingest(args.manifest, args.florist_id, args.apply)
