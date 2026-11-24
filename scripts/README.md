# Portfolio ingestion handoff

Add `ingest.py` here as the data track's first feature. Keep original photos under
ignored `data/` and use only photos the florist has permission to use.

Required pipeline: validate file type/size → upload to private Supabase Storage →
caption and tag → florist review → embed → upsert portfolio item. Use a content
hash for idempotency, bounded concurrency, retries, and a dry-run option.

Agree on the embedding provider **before** ingesting. The current schema is
`vector(1536)`; use the same model and dimension for image records and text queries.
If the model differs, add a migration and re-embed all records; do not mix models.
No ingestion or paid AI calls are implemented by this starter.
