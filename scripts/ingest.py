"""A. Import a reviewed CSV plus photos from data/portfolio (ignored by Git)."""
import argparse
from pathlib import Path
from uuid import UUID


def ingest(manifest: Path, florist_id: UUID, apply: bool) -> None:
    """CSV columns: filename,caption,arrangement_type,colors,flowers (tags use |).
    Paths are relative to the manifest. Validate all rows/files before writes.
    Without --apply, report rows, missing photos and duplicates locally.
    For each approved row, hash the bytes, upload to a private florist-scoped path,
    embed the caption plus tags with app.services.portfolio.embed_text, then upsert
    by florist_id and hash. Store the model ID so a model change triggers reindexing.
    Add backend/ to the CLI import path when wiring the app import.
    """
    raise NotImplementedError("Implement reviewed portfolio import")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--florist-id", type=UUID, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    ingest(args.manifest, args.florist_id, args.apply)
