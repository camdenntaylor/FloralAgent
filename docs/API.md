# API handoff

Live and demo modes share the same routes. `GET /api/health` reports `mode`.

## Implemented endpoints

| Endpoint | Request | Response |
| --- | --- | --- |
| GET /api/health | — | `{status, mode}` |
| POST /api/generate-image | `{"prompt":"..."}` | `{mime_type, data_url}` from Nano Banana. Works in demo mode. Requires `GEMINI_API_KEY`. Capped server-wide per day (`GENERATE_IMAGE_DAILY_CAP`, default 20); 429 past the cap |
| POST /api/sessions | Intake (`venue_type`, optional date/budget/name/email/`needed_items`) | Session with `vision` initialized from intake |
| GET /api/sessions/{id} | Owned session id | Conversation, sources with fresh signed URLs, vision, concepts, brief token |
| POST /api/sessions/{id}/chat | `{"message":"..."}` | Session with appended messages; live mode attaches verified `sources` and updates `vision` |
| POST /api/sessions/{id}/mockups | ConceptRequest (`vision`, `reference_ids` 1–3, `request_id`) | Concept with signed `display_url`. Live only. Idempotent on `request_id`; 409 on conflicting reuse. Max 3 concepts per session (400 past it) |
| POST /api/sessions/{id}/proposals/{pid}/approve | optional `{reference_ids}` to drop photos from the proposal (cannot add; ignored after generation) | Concept. The human approval gate for an agent-proposed image; idempotent. 400 guardrail block, 404 unknown, 409 already rejected/failed. Live only |
| POST /api/sessions/{id}/proposals/{pid}/reject | — | The proposal with `status: rejected`. Idempotent; 409 if already generated. Live only |
| POST /api/sessions/{id}/brief | `{client_name?, client_email?, approved}` | VisionBrief with `share_token`, `share_url` (`/brief/{token}`), `pdf_path`. Live only |
| GET /api/briefs/{share_token} | Share token | Display payload: vision, references, concepts, markdown, `pdf_path`, disclaimer |
| GET /api/briefs/{share_token}/pdf | Share token | PDF download (`application/pdf`) |

Public UI for briefs: `http://127.0.0.1:5173/brief/{token}` (see `PUBLIC_APP_URL`).

Private object paths stay server-side. Display URLs are short-lived signed Storage links. Concepts are labeled as AI inspiration requiring florist review.

Agent concept proposals and every guardrail behind them are described in `docs/GUARDRAILS.md`. `Session.proposals` lists them; a `pending` one is shown to the client as a confirm card.
