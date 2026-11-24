# Contributing

1. Pull `main`, then create a focused feature branch: `git switch -c feat/your-feature`.
2. Read `docs/API.md` before changing requests or responses. Update the contract
   and coordinate the change with the consuming track in the same pull request.
3. Add schema changes as new ordered files in `supabase/migrations/`. Do not edit
   migrations that teammates have already applied. Save Studio experiments as SQL.
4. Run `npm run build`, `npm run lint`, and `npm test`. For SQL changes also start
   local Supabase and apply migrations to disposable local data.
5. Open a PR with the behavior change, checks run, and setup implications. Ask a
   teammate to review before merging. Avoid committing directly to shared `main`.

Keep `.env`, private photos, client records, API responses containing personal
information, generated artifacts, and database backups out of Git. Root `data/`
and `outputs/` are ignored. Use synthetic fixtures in tests. Add new configuration
names to `.env.example` with blank credentials, never real values.
