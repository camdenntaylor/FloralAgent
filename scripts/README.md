# Portfolio inputs

Keep reviewed photos and a CSV together under `data/portfolio/`.

```csv
filename,caption,arrangement_type,colors,flowers,reviewed
example.jpg,"Loose asymmetric centerpiece with open spacing",centerpiece,peach|green,rose|eucalyptus,TRUE
```

### Review policy

The optional `reviewed` column controls what gets indexed. When the column is present,
`ingest.py` imports only rows marked `TRUE` and reports how many it skipped
(`skipped_unreviewed`). If the column is missing, every row is imported.

For the course demo every row in `manifest.csv` is marked `TRUE` so the whole sample
portfolio is searchable. In a real deployment a florist must approve each photo and its
caption before it is marked `TRUE`; that approval is a manual step. Photos that show
identifiable people (for example some cake-table shots) especially need the florist's
and clients' consent before they are shown to other clients.

Write each caption about the specific photo (view, setting, flowers, colors). Photos that
share a caption get identical search scores and crowd out other results.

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

## Evaluating retrieval

`eval_retrieval.py` measures how well search finds the right photos. It reads the queries in `data/eval/retrieval_queries.json`, runs them against the portfolio that is already ingested (local Supabase running, `GEMINI_API_KEY` set), and writes `docs/RETRIEVAL_EVAL.md`.

```powershell
uv run --project backend python scripts/eval_retrieval.py              # run and write the report
uv run --project backend python scripts/eval_retrieval.py --no-report  # terminal only
```

- A run uses one embedding call per query (36 now), so do not run it more than twice a minute on the free tier. The script waits and retries if it gets a 429.
- A returned photo counts as relevant when its manifest `arrangement_type`, `colors` and `flowers` satisfy the query's `expect` block. Use `"expect_empty": true` for queries that should return nothing.
- To add a query, append an object to `data/eval/retrieval_queries.json`. The script refuses to run if a query has fewer than 2 relevant photos in the portfolio.
- The "Findings" block in the report is written by hand and survives re-runs. Everything else is regenerated.
- Re-run it after changing captions, `WEAK_MATCH_DISTANCE` or the ranking logic in `backend/app/services/portfolio.py`.
