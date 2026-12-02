"""Copy a subset of images/, caption with Gemini vision (retrying on 429), write manifest."""
from __future__ import annotations

import csv
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from google.genai import types  # noqa: E402
from google.genai.errors import ClientError  # noqa: E402

from app.config import settings  # noqa: E402
from app.gemini_client import get_genai  # noqa: E402

IMAGES = ROOT / "images"
OUT_DIR = ROOT / "data" / "portfolio"
MANIFEST = OUT_DIR / "manifest.csv"
TARGET_COUNT = 12

PROMPT = """You are helping catalog a florist portfolio photo.
Return ONLY compact JSON with keys:
caption (one sentence on silhouette, spacing, texture, color balance),
arrangement_type (one of: bridal_bouquet, bridesmaid_bouquet, centerpiece, ceremony_arch, installation, boutonniere, other),
colors (array of 2-5 short color tags),
flowers (array of 1-6 likely flower/foliage tags).
No markdown."""

# Fallback captions if Gemini quota is exhausted mid-run.
FALLBACKS = [
    {
        "caption": "Loose asymmetric bridal bouquet with open spacing and soft romantic texture",
        "arrangement_type": "bridal_bouquet",
        "colors": "blush|ivory|green",
        "flowers": "garden rose|ranunculus|eucalyptus",
    },
    {
        "caption": "Airy garden-style centerpiece with trailing greenery and peach accents",
        "arrangement_type": "centerpiece",
        "colors": "peach|cream|sage",
        "flowers": "rose|eucalyptus|sweet pea",
    },
    {
        "caption": "Structured ceremony focal with balanced silhouette and layered blooms",
        "arrangement_type": "ceremony_arch",
        "colors": "ivory|soft pink|foliage",
        "flowers": "garden rose|delphinium|ruscus",
    },
    {
        "caption": "Meadow-inspired installation with wild texture and open negative space",
        "arrangement_type": "installation",
        "colors": "terracotta|blush|green",
        "flowers": "dahlia|rose|amaranthus",
    },
    {
        "caption": "Compact bridesmaid bouquet with coordinated palette and soft edges",
        "arrangement_type": "bridesmaid_bouquet",
        "colors": "blush|mauve|green",
        "flowers": "spray rose|ranunculus|eucalyptus",
    },
    {
        "caption": "Low reception centerpiece with gathered garden roses and airy fillers",
        "arrangement_type": "centerpiece",
        "colors": "cream|butter|sage",
        "flowers": "garden rose|stock|eucalyptus",
    },
]


def pick_images(limit: int) -> list[Path]:
    files = sorted(
        [p for p in IMAGES.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}],
        key=lambda p: p.name,
    )
    if not files:
        raise SystemExit(f"No images found in {IMAGES}")
    step = max(1, len(files) // limit)
    return files[::step][:limit]


def caption_image(path: Path, attempt: int = 0) -> dict:
    client = get_genai()
    image_bytes = path.read_bytes()
    mime = "image/jpeg" if path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
    try:
        response = client.models.generate_content(
            model=settings.chat_model,
            contents=[
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_bytes(data=image_bytes, mime_type=mime),
                        types.Part.from_text(text=PROMPT),
                    ],
                )
            ],
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        text = (response.text or "").strip()
        data = json.loads(text)
        colors = data.get("colors") or []
        flowers = data.get("flowers") or []
        return {
            "filename": path.name,
            "caption": str(data.get("caption") or "Floral arrangement from the studio portfolio."),
            "arrangement_type": str(data.get("arrangement_type") or "other"),
            "colors": "|".join(str(c) for c in colors),
            "flowers": "|".join(str(f) for f in flowers),
        }
    except ClientError as exc:
        message = str(exc)
        if "429" in message and attempt < 4:
            wait = 45 * (attempt + 1)
            print(f"Rate limited; sleeping {wait}s...")
            time.sleep(wait)
            return caption_image(path, attempt + 1)
        raise


def fallback_row(path: Path, index: int) -> dict:
    base = FALLBACKS[index % len(FALLBACKS)]
    return {"filename": path.name, **base}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    chosen = pick_images(TARGET_COUNT)
    existing: dict[str, dict] = {}
    if MANIFEST.exists():
        with MANIFEST.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                existing[row["filename"]] = row

    rows: list[dict] = []
    for index, src in enumerate(chosen):
        dest = OUT_DIR / src.name
        if not dest.exists():
            shutil.copy2(src, dest)
        if src.name in existing:
            print(f"[{index + 1}/{len(chosen)}] reuse {src.name}")
            rows.append(existing[src.name])
            continue
        print(f"[{index + 1}/{len(chosen)}] captioning {src.name}...")
        try:
            row = caption_image(dest)
            time.sleep(13)  # stay under free-tier ~5 RPM
        except Exception as exc:
            print(f"caption failed ({exc}); using curated fallback")
            row = fallback_row(dest, index)
        rows.append(row)
        with MANIFEST.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=["filename", "caption", "arrangement_type", "colors", "flowers"],
            )
            writer.writeheader()
            writer.writerows(rows)
    print(f"Wrote {MANIFEST} with {len(rows)} rows")


if __name__ == "__main__":
    main()
