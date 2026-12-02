# Build the two-phase florist demo

Today the website collects intake and sends chat messages to a scripted FastAPI demo. The four tickets below describe the live implementation. Start on a small set of photos your florist has approved. Have her write one paragraph about her style and a sentence per photo describing details she considers characteristic, such as silhouette, spacing, texture and color balance.

| Ticket | Owner | Work area | Dependency |
| --- | --- | --- | --- |
| A. Searchable portfolio | Data | [Importer](../scripts/ingest.py), [retrieval](../backend/app/services/portfolio.py), portfolio migration | Reviewed photos and captions |
| B. Grounded conversation | Agent/API | [Live runner](../backend/app/agent/live_runner.py), [system prompt](../backend/app/agent/system_prompt.py), [API entry](../backend/app/main.py), session migration | Can start with fake search hits |
| C. Personalized concept | Image generation | [Concept service](../backend/app/services/mockups.py), concept migration | Can start with a sample vision and approved reference images |
| D. Website integration | Frontend | [Chat and board](../frontend/src/main.tsx), [API client](../frontend/src/api.ts) | Can start with fixtures matching the [live contracts](../backend/app/contracts.py) |

B owns route registration and settings. A, B and C each own the SQL for their feature in a new ordered migration. Use the existing session and message models where possible. [API handoff](API.md)

## Phase 1 — Semantic chat about the florist’s work

- [x] **A / Index.** Use a reviewed CSV and original photos. Store the image bytes in private Supabase Storage. Embed reviewed captions and tags as text and keep each vector, caption, tags, object path, florist ID, model and file hash together in Postgres. Map the existing required image_url column to a stable object path or migrate it. Upsert by florist/hash so repeated imports reuse records. Use the same model for queries and records. Verify its output against vector(1536) before import.
- [x] **A / Retrieve.** Given a phrase such as “airy, loose garden flowers,” search only the configured florist’s approved rows. Return relevant IDs, captions and signed display URLs. Check a paraphrase that shares few keywords with the caption, an unrelated request, and a different florist’s data.
- [x] **B / Ground the answer.** From the owned session, pass history, intake, prior vision and the new message to the live runner. Load the approved style summary and rules. The chat model can clarify missing preferences or call search. For an answer about past work, feed retrieved captions and IDs back to the model; resolve citations against those results. Save the message, revised vision and cited IDs together. On weak matches, explain what evidence is available and ask what the client wants to explore next.
- [x] **D / Show the evidence.** Extend the existing chat and board in place. Render the reply with its actual source photos. Let the client select references and review/edit venue, arrangement, mood, colors and flowers. Retain earlier choices on follow-up turns and refresh signed URLs when loading a saved session.

**Phase 1 acceptance.** Ask “What has she done that would suit an airy garden reception?” Check the cited IDs against actual reviewed pieces. Follow with “Keep the loose shape, but use peach instead of blush.” The venue and silhouette should survive the edit. A request for undocumented past work should produce an honest gap.

## Phase 2 — Generate the client’s vision using selected past work

- [x] **D / Confirm the design.** Show the current vision and one to three selected real photos. On “Generate my concept,” send the reviewed snapshot, reference IDs and one request ID. If the client has no suitable references, return to Phase 1.
- [x] **C / Generate.** Validate that the session saw those approved references, load the original image bytes and submit them to an image model that accepts reference images. Use the florist’s approved style and captions for shape, spacing and texture. Use the confirmed client vision for venue, palette, flowers, mood and arrangement. Store the output separately from portfolio work with its snapshot, model and source IDs.
- [x] **B + D / Deliver.** B exposes the concept service on the owned session. D shows progress, failure or the resulting image labeled **AI concept**, alongside its source photos and vision summary. Reuse the request ID for retries of the same design. For a deliberate revision, confirm the new design and create a new request ID.

**Phase 2 acceptance.** With a fake image provider, assert it receives the selected photo bytes and the revised peach garden brief. Reject an unrelated reference before the provider call. Retrying the same successful request should return the saved image. For the live demo, have the florist compare one generated concept against its references and identify which style traits carried through.

## Scope for the week

Prefer one JSON response per chat turn and one concept request with a bounded timeout. Keep the existing demo mode usable while adding live mode. Add session ownership before sharing live client data, keep keys server-side and set a generation limit. The displayed concept, references and vision summary form the first handoff. Email/PDF export, an admin portal, streaming and a durable job queue can follow if the team needs them.
