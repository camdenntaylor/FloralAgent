# Portfolio inputs

Keep reviewed photos and a CSV together under the ignored `data/portfolio/` directory.

```csv
filename,caption,arrangement_type,colors,flowers
example.jpg,"Loose asymmetric centerpiece with open spacing",centerpiece,peach|green,rose|eucalyptus
```

## Bootstrap + ingest

```bash
# Caption/copy a subset of images/ (uses Gemini when quota allows; curated fallbacks otherwise)
uv run --project backend python scripts/bootstrap_portfolio.py

# Upload to private Storage, embed captions, upsert portfolio_items
uv run --project backend python scripts/ingest.py data/portfolio/manifest.csv --apply
```

Dry-run without writes:

```bash
uv run --project backend python scripts/ingest.py data/portfolio/manifest.csv
```
