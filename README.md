# Floral Agent

A wedding floral vision builder for a florist's website. Help prospective clients
explore the florist's actual portfolio, describe their venue, colors, flowers and
style, then request a conceptual mockup and prepare a florist-reviewed vision brief.

**Current state:** runnable local development foundation. Intake and chat work with
scripted responses and in-memory sessions. Supabase migrations are provided but the
API does not yet use the database. No live LLM, portfolio search, image generation,
PDF, email, or production authentication is connected.

## Start here

Install Node.js 24 LTS, Python 3.12 or newer (below 3.15), and
[uv](https://docs.astral.sh/uv/getting-started/installation/). Docker Desktop is
needed only for local Supabase, not for the app demo.

From the repository root:

```powershell
npm install
uv sync --project backend
Copy-Item .env.example .env
```

On macOS/Linux use `cp .env.example .env`. Keep `APP_MODE=demo`; no keys are needed.
The backend resolves the root `.env` from its own location, not the current folder.

Run in two terminals, both from the repo root:

```powershell
npm run dev:api
```

```powershell
npm run dev
```

Open [the app](http://127.0.0.1:5173) and [API docs](http://127.0.0.1:8000/docs).
Vite forwards `/api` to the backend, so the browser needs no keys or CORS changes.
API health: [health endpoint](http://127.0.0.1:8000/api/health).
Sessions reset whenever the API restarts. Use one local API worker.

## Local database (data/backend track)

Start Docker Desktop, then from the repo root:

```powershell
npm run db:start
npm run db:status
```

The CLI applies migrations and the fictional seed on first startup. Visit
[Supabase Studio](http://127.0.0.1:54323). Put local service-role credentials from
`db:status` into root `.env` only when implementing the database adapter.
Do not post status output or keys in commits, issues, screenshots, or team chat.

After adding a migration, apply all migrations to a **disposable local database**:

```powershell
npm run db:reset
```

**Reset erases the local database and reloads seed data.** Never use a reset for
shared or hosted data. Stop the stack with `npm run db:stop`.
The existing CLI 3.4.0 and `config.jsonc` are preserved and pinned.

## Repository map

| Path | Purpose |
| --- | --- |
| `frontend/` | React, TypeScript, Vite, Tailwind; intake, chat, vision board shell |
| `backend/app/` | FastAPI, validated contracts, settings, replaceable demo agent |
| `backend/tests/` | API lifecycle and input validation checks |
| `supabase/` | Local configuration, ordered migrations, fictional seed |
| `scripts/` | Portfolio ingestion integration instructions |
| `docs/TEAM.md` | Sprint tracks, integration decisions, acceptance criteria |
| `docs/API.md` | Implemented endpoints and proposed API contracts |
| `process_flow_diagram.png` | Original project process diagram |
| `.github/` | Build/test workflow and PR template |

## Check before a PR

```powershell
npm run build
npm run lint
npm test
```

The scaffold's dependency install could not finish in the setup environment
because package registries were unreachable. Run the install commands above to
refresh `package-lock.json` and generate `backend/uv.lock`, then commit both.
After that, use `npm ci` and `uv sync --project backend --locked` for repeatable
installs and change CI to those commands too. CI initially resolves dependencies
using `npm install` and `uv sync` so the missing locks do not block bootstrap.
CI runs the checks on pushes and pull requests. Database migrations still
require validation against a running local Supabase instance.

## Share with your team

There is no remote configured yet. Create an empty **private** GitHub repository,
then run these from this folder, replacing the example URL:

```powershell
git branch -M main
git add .
git diff --cached --stat
git commit -m "Set up Floral Agent team starter"
git remote add origin https://github.com/YOUR-TEAM/FloralAgent.git
git push -u origin main
```

Review staged files before committing. Invite collaborators through GitHub settings;
require pull requests and the `checks` CI job on `main`. Each teammate clones the
repo and follows Start here. Work in branches such as `feat/portfolio-ingestion`
and `feat/agent-tools`. See [contribution notes](CONTRIBUTING.md).

## Before live client use

This is a loopback-only starter, not a deployment. Add authenticated ownership of
sessions, protected admin routes, durable state, rate limits, generation quotas,
and explicit submission approval before exposing the API. Keep service-role keys
server-side; never use a `VITE_` variable for secrets. RLS currently denies browser
access to all five business tables; the backend must enforce authorization even
when it uses the service role. Use signed URLs for private images and do not store
private client content in public storage buckets.

The florist must approve style descriptions, photo permissions, availability rules,
and pricing guidance. Generated concepts are inspiration requiring review, never
an exact product promise. Start with reference images and retrieval rather than
claiming that a model has been trained on the portfolio.
