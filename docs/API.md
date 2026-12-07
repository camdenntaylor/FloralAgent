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
| POST /api/sessions/{id}/mockups | `vision`, 1–3 `reference_ids`, `request_id`, `venue_photo_base64` | Latest draft starts `pending_review` with no image URL. A repeated request ID returns the existing result. Conflicting reuse returns 409. Live only. Max 3 mockups per session (400 past it) |
| GET /api/sessions/{id}/mockup | Session ID | Current mockup status and the image URL after approval |
| GET /api/sessions/{id}/mockups/{concept_id}/image | Session and mockup IDs | PNG for the latest approved mockup. Returns 409 before approval and 404 for an older or unknown mockup |
| GET /api/florist/mockups | Florist review key as a bearer token | Current pending mockups for the configured florist, newest first |
| GET /api/florist/sessions/{id}/mockup | Florist review key as a bearer token | Current draft, original venue photo, preferences and portfolio references |
| POST /api/florist/sessions/{id}/mockups/{concept_id}/decision | Florist review key as a bearer token, `decision` (`approved` or `changes_requested`), optional `note` | Saves the decision for the current pending draft |
| POST /api/sessions/{id}/proposals/{pid}/approve | optional `{reference_ids}` to drop photos from the proposal (cannot add; ignored after generation) | Concept. The human approval gate for an agent-proposed image; idempotent. 400 guardrail block, 404 unknown, 409 already rejected/failed. Live only |
| POST /api/sessions/{id}/proposals/{pid}/reject | — | The proposal with `status: rejected`. Idempotent; 409 if already generated. Live only |
| POST /api/sessions/{id}/brief | `{client_name?, client_email?, approved}` | VisionBrief with `share_token`, `share_url` (`/brief/{token}`), `pdf_path`. Live only |
| GET /api/briefs/{share_token} | Share token | Display payload: vision, references, concepts, markdown, `pdf_path`, disclaimer |
| GET /api/briefs/{share_token}/pdf | Share token | PDF download (`application/pdf`) |

Public UI for briefs: `http://127.0.0.1:5173/brief/{token}` (see `PUBLIC_APP_URL`).

Agent concept proposals and every guardrail behind them are described in `docs/GUARDRAILS.md`. `Session.proposals` lists them; a `pending` one is shown to the client as a confirm card. Approving a proposal generates a draft that then goes through the florist review below.

Apply the concept review and queue migrations (`0007` and `0008`) and set `FLORIST_REVIEW_KEY` in the backend environment for live review. In the Studio, upload a JPEG, PNG, or WebP under 8 MB, choose portfolio references, and generate a mockup. Open `/florist/review` directly, sign in with the key, and select a mockup from the queue. The client panel updates when the florist records a decision. Generating another mockup starts a fresh review.

The API serves client mockup images after approval and gives only the authenticated review page short-lived links to private drafts and venue photos. API logs record generation, review decisions, blocked image access, and release.
