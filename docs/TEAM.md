# Sprint handoffs

## Shared goal

Intake → agent clarifies vision → retrieve real florist work → client approves a
concept request → generate with approved reference photos → client approves brief
→ florist reviews. Retrieval grounds the florist's style; generation makes this
an agent workflow when the model chooses and executes bounded tools.

## Suggested ownership

| Track | Starting point | First deliverable |
| --- | --- | --- |
| Data and portfolio | `scripts/`, `supabase/` | 20–50 approved photos, reviewed tags, private storage, repeatable embedding ingestion and scoped search |
| Agent and API | `backend/app/agent/`, `backend/app/main.py` | Durable repository, real tool-calling loop, search and vision tools, bounded execution and error handling |
| Client experience | `frontend/src/` | Palette/flower preferences, retrieval cards with provenance, pins, streaming and concept approval UI |
| Concepts and brief | New backend service modules + API contract | Reference-based image job, visible concept label, downloadable brief and explicit submission flow |

One person may own multiple tracks. Keep image generation in this week's goal;
PDF/email can follow once a downloadable or shareable brief works end to end.

## Decisions to make together before paid integration

- Ask the florist for the business name, approved style statement, photo rights,
  representative arrangements, realistic seasonal guidance and rough budget rules.
- Pick chat, image and embedding providers/models. The schema currently fixes
  embeddings to 1536 dimensions: verify actual model output, migrate if necessary,
  and use the same embedding space for all photos and queries. Do not assume model
  names or dimensions from the initial brainstorming are compatible.
- Agree on the API draft in `docs/API.md`, a per-session image quota, and a budget.
- Choose a shared development Supabase project only if needed. Each developer's
  local Docker database is independent. Share credentials through a password
  manager; never grant browser clients a service role.

## Agent integration boundary

Replace `agent/runner.py` with an adapter that uses the approved system prompt,
florist configuration, transcript and validated tools. Suggested tools:

- `search_portfolio(query, arrangement_type, season)`: return scoped matches and provenance.
- `update_vision_board(item_ids, palette, notes)`: validate IDs and persist structured state.
- `request_mockup(vision, reference_ids)`: require recorded client approval, enforce quota,
  schedule provider call, then record provenance and generation parameters.
- `prepare_brief(session_id)`: compile facts and approved concepts; ask the client
  before actual submission or external delivery.

Set maximum tool steps, timeouts, retries and token/image limits. Handle provider
failure with a recoverable user message. Test with fake provider adapters first.
Keep SDK-specific code in adapters and add dependencies only when implementing
their feature. Do not silently fall back to scripted text in a live mode.

## Integration acceptance checks

1. A new teammate can run the demo using only the README and no credentials.
2. In live development, the same preference query retrieves real approved portfolio
   photos, with labels distinguishing real work from generated inspiration.
3. A client can save references, request a conceptual image using their venue,
   palette and flowers, recover from a failed job, and see the result on the board.
4. A saved brief includes requested arrangements, selected examples, concept labels,
   and unresolved questions; submission happens only after explicit approval.
5. A different client cannot read a session, private photo, mockup or brief without
   authorization; provider keys stay server-side and quotas limit generation.

## Current limitations

The starter has no live provider integrations, durable sessions, storage buckets,
vector search RPC, SSE transport, mockup jobs, brief routes, email, authentication,
deployment, or verified florist-specific content. The initial SQL and existing
process diagram are retained; a follow-up migration enables RLS without exposing
client data through the Supabase Data API. SQL must be tested with Docker before
the team relies on it. CI currently checks the frontend and Python API only.
