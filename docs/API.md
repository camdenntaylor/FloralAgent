# API handoff

The current demo exposes GET /api/health, POST /api/sessions, GET /api/sessions/{id} and POST /api/sessions/{id}/chat. The chat request is {"message":"..."}. Both session creation and chat return the session with intake and messages. Inspect /docs on the running API for the existing fields and validation.

## Proposed additions for live mode

Use [contracts.py](../backend/app/contracts.py) for the field names and [the checklist](BUILD_CHECKLIST.md) for behavior. The live API derives owner and florist from the session and server configuration.

| Endpoint | Request | Response and persistence |
| --- | --- | --- |
| POST /api/sessions | Existing intake | Existing session fields plus current vision, initialized from intake |
| POST /api/sessions/{id}/chat | Existing message body | Existing session with appended messages. Attach validated source cards to the assistant message and store the updated session vision from GroundedTurn |
| GET /api/sessions/{id} | Owned session | Restore conversation, turn-specific sources, latest vision and saved concepts with fresh display URLs |
| POST /api/sessions/{id}/mockups | ConceptRequest from the confirmation screen | Concept on success. Reuse an existing result for identical retries. Return a conflict for changed inputs or an in-progress request under the same ID |

For a scoped local demo, pins and unconfirmed edits may stay in the UI until generation. The confirmed ConceptRequest is the snapshot to persist. Store private object paths on the server; issue expiring display URLs when serializing results. Handle missing/unauthorized references before generation and surface provider errors to the UI.
