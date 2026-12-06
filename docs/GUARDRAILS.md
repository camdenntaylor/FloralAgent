# Guardrails for agent actions

The agent can take one consequential action: asking for an AI concept image, which costs money
and shows the client something that looks like florist work. This page lists every control on
that action, where it lives in code, and the test that proves it.

## The action and who approves it

| Step | Who | What happens |
| --- | --- | --- |
| Propose | Agent (`propose_concept` tool) | Saves a `pending` row. Generates nothing. |
| Approve or reject | The client, on a confirm card | Only `POST .../proposals/{id}/approve` reaches image generation. |
| Review | The florist | Every concept is labeled "AI concept — inspiration requiring florist review" and rides inside the brief. |

The agent has no tool that generates an image. `test_agent_has_no_tool_that_generates_images`
checks the tool list directly.

Approval authority is the client for each generation (they pay the cost in time and quota), and
the florist for what happens to the concept afterwards.

## Gates (all enforced in code, not in the prompt)

| Gate | Code | Evidence (`backend/tests/test_guardrails.py`) |
| --- | --- | --- |
| Vision must have a palette and an arrangement | `proposals.check_proposal` | `test_vision_needs_palette_and_arrangement`, `test_agent_tool_blocks_incomplete_vision` |
| 1 to 3 reference photos | `check_proposal` | `test_needs_between_one_and_three_references` |
| References must be photos the client already saw (the agent cannot invent IDs) | `check_proposal`, `seen_item_ids` | `test_references_must_have_been_shown_to_the_client`, `test_agent_tool_cannot_use_a_photo_the_client_never_saw`, `test_agent_tool_rejects_invented_ids` |
| Max 3 concept images per session | `check_proposal`, re-checked at approval, and inside `mockups.create_concept` (so the manual button is capped too) | `test_session_concept_cap_is_enforced`, `test_cap_is_rechecked_at_approval_time`, `test_mockups_button_is_capped_per_session` |
| One pending proposal at a time | `check_proposal` plus a unique partial index in migration 0007 | `test_only_one_pending_proposal_at_a_time`, `test_agent_tool_blocks_a_second_pending_proposal` |
| Nothing generated before approval | `create_proposal` never calls `create_concept` | `test_creating_a_proposal_saves_it_pending_and_generates_nothing` |
| Rejected or failed proposals can never be approved | `approve_proposal` state check (409) | `test_rejected_proposal_can_never_be_approved`, `test_failed_generation_marks_the_proposal_failed` |
| Double click or retry never makes a second image | Stored `request_id` plus idempotent `create_concept` | `test_approving_twice_returns_the_same_concept_and_logs_once` |
| Demo `/generate` page capped per day, server-wide | `image_gen.reserve_daily_slot`, 429 | `test_daily_cap_blocks_after_the_limit`, `test_generate_route_returns_429_past_the_daily_cap` |
| Image service down is shown honestly, not hidden | `Concept.placeholder`, UI banner | `test_placeholder_result_is_flagged_for_the_ui` |

Route status codes (400 blocked, 404 unknown, 409 wrong state) are covered by
`test_approve_route_status_codes`.

## Audit trail

Every decision writes a row to `guardrail_events` (`event`, `reason`, `proposal_id`, `session_id`).
Events: `proposal_created`, `proposal_blocked`, `proposal_approved`, `proposal_rejected`,
`approve_blocked`, `concept_generated`, `generation_failed`, `concept_cap_blocked`.

```sql
select created_at, event, reason
from guardrail_events
order by created_at desc
limit 30;
```

Run it in Supabase Studio (`http://127.0.0.1:54323`, SQL editor).

## Known limits

- The daily cap for `/generate` lives in server memory, so a restart resets it. Fine for a demo;
  a real deployment would store it in the database.
- There is no login. Anyone holding a session id can approve its proposals.
- Caps are per session, so a determined person can start a new session. A per-day global cap on
  the main flow would close that gap.
- Failed events log on a best-effort basis: if the audit insert itself fails, the action still
  proceeds and the error prints to the API log.
