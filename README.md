# Floral Agent

A wedding floral vision builder for a florist's website. Prospective clients explore
the florist's portfolio, describe venue/colors/flowers/style, request a conceptual
mockup, and prepare a florist-reviewed vision brief.

**Current state:** local Tier 1 + Tier 2 demo. With `APP_MODE=live`, the API uses
Supabase (sessions, portfolio RAG, concepts, briefs) and Gemini (chat, embeddings,
image concepts with placeholder fallback when image quota is exhausted). Demo mode
keeps scripted in-memory responses.

## Start here

Install Node.js 24 LTS, Python 3.12–3.14, [uv](https://docs.astral.sh/uv/), and Docker Desktop
(for local Supabase).

From the repository root:

```bash
npm install
uv sync --project backend
cp .env.example .env
```

For live mode set in `.env`:

```env
APP_MODE=live
SUPABASE_SERVICE_ROLE_KEY=<from npm run db:status>
GEMINI_API_KEY=<your key>
CHAT_MODEL=gemini-3.5-flash
EMBEDDING_MODEL=gemini-embedding-2
IMAGE_MODEL=gemini-2.5-flash-image
```

### Import the portfolio for local live search

On each machine, start local Supabase and run the import from the repository root
after configuring `.env` above. The importer expects `data/portfolio/manifest.csv`
and the photos it lists in the same directory.

```bash
npm run db:start
uv run --project backend python scripts/ingest.py data/portfolio/manifest.csv --apply
```

The import uploads the photos to local Supabase Storage and uses Gemini to embed
their captions, arrangement types, colors, and flower tags for search. Run it once
per local database. A normal Supabase restart preserves the imported portfolio.
Rerun the command after a local database reset or when you add photos or update
their metadata.

Only rows marked `reviewed = TRUE` in the manifest are imported (see
`scripts/README.md`). The demo manifest marks every row reviewed; in a real deployment
the florist approves photos and captions first. On the Gemini free tier the embedding
limit is 100 requests per minute, so a full import of about 160 photos can stop with a
429 error. Wait a minute and rerun it; rows are matched by file hash and updated in place.

### Run the app

Run API and UI from the repo root:

```bash
npm run dev:api
npm run dev
```

Open [the app](http://127.0.0.1:5173) and [API docs](http://127.0.0.1:8000/docs).
Vite proxies `/api` to the backend. After “Send vision brief,” open the share page at
`/brief/{token}` and download the PDF from that page.

## Local database

```bash
npm run db:start
npm run db:status
npm run db:reset   # disposable local data only
npm run db:stop
```

After pulling a branch that adds a file under `supabase/migrations/`, apply it without wiping your
data: `npx supabase migration up`. (`db:reset` also applies it but deletes the ingested portfolio.)

Studio: [http://127.0.0.1:54323](http://127.0.0.1:54323)

## Repository map

| Path | Purpose |
| --- | --- |
| `frontend/` | React, TypeScript, Vite, Tailwind; intake, chat, vision board, concepts, brief |
| `backend/app/` | FastAPI, live Gemini agent, portfolio/mockups/briefs services |
| `backend/tests/` | Demo-mode API checks |
| `supabase/` | Local config, migrations, seed florist |
| `scripts/` | Portfolio bootstrap + ingest |
| `docs/BUILD_CHECKLIST.md` | Original sprint checklist |
| `docs/API.md` | Endpoint contracts |

## Check before a PR

```bash
npm run build
npm run lint
npm test
```

## Security notes

Keep service-role keys and `GEMINI_API_KEY` in root `.env` only (never `VITE_` vars).
If a key was shared in chat, rotate it. Generated concepts are inspiration requiring
florist review, not product promises.
