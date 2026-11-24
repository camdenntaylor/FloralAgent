# API contracts

Interactive schemas for implemented endpoints: `http://127.0.0.1:8000/docs`.
All paths below include `/api`. Demo endpoints are unauthenticated and local-only.

## Implemented

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/api/health` | Status and current mode |
| POST | `/api/sessions` | Create a temporary session from intake |
| GET | `/api/sessions/{id}` | Read a temporary session |
| POST | `/api/sessions/{id}/chat` | Append user message and return session with scripted reply |

Intake request:

```json
{
  "venue_type": "outdoor garden",
  "wedding_date": "2027-06-19",
  "budget_range": "$2,000–$5,000",
  "needed_items": {"bridal_bouquet": 1, "centerpiece": 12}
}
```

Chat request: `{"message":"I love blush roses and airy greenery."}`.
Session response contains `id`, `intake`, `mode: "demo"`, and `messages`, each with
`role` (`user` or `assistant`) and `content`. Invalid input returns 422; unknown
session returns 404. The frontend types live in `frontend/src/api.ts`.

## Proposed next contracts — not implemented

Agree on these before starting integration; preserve JSON chat until the frontend
and API switch together. Introduce SSE via `Accept: text/event-stream` with typed
events: `assistant_delta`, `portfolio_results`, `vision_updated`, `error`, `done`.
Include `event:` and JSON `data:` lines, separated by a blank line. The client must
handle partial chunks, errors and disconnects; use an idempotency key for retries.

| Method | Proposed path | Contract to settle |
| --- | --- | --- |
| PATCH | `/api/sessions/{id}/vision` | Pin approved portfolio IDs, palette, notes |
| POST | `/api/sessions/{id}/mockups` | Approved brief + reference IDs → job ID; client approves cost first |
| GET | `/api/sessions/{id}/mockups/{job_id}` | Pending/completed/failed; signed result URL with concept label |
| POST | `/api/sessions/{id}/brief` | Explicit client approval → saved brief; email as separate delivery status |
| GET | `/api/briefs/{share_token}` | Opt-in read-only brief with minimized personal data; revoke/expire token |
| POST | `/api/admin/portfolio` | Authenticated administrator upload + reviewed metadata |

Resolve session ownership and authorization before these are exposed. Never use
knowledge of a UUID alone as permission. Scope every portfolio lookup to the
configured florist and validate pinned IDs against that scope.
