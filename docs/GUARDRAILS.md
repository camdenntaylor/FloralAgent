# Guardrails for vision board submission

## Who takes each action

| Step | Who | What happens |
| --- | --- | --- |
| Discover | Client and chat assistant | Discuss preferences and quantities, browse the florist's portfolio, and select reference photos. Chat tools search the portfolio and update the board. |
| Submit | Client in the Studio | The explicit **Submit vision board to florist for review** action captures the saved vision and selected photos, generates a private image, and prepares a pricing estimate. |
| Review and release | Florist at `/florist/review` | The florist can change the range before approving, or request changes. After approval, the client can see the submitted board, approved estimate, and image. |

## Server-side checks

- A submission requires a saved palette and arrangement focus, and one to three client-selected photos the session has already seen. The backend validates the photos against the florist's portfolio.
- The image limit is three per session. The request ID identifies a completed submission on retry. Migration 0010 keeps one submitted board pending per session.
- Generation failures return a retryable error. The florist API requires `FLORIST_REVIEW_KEY`, and the client image endpoint checks approval before returning any image.
- The pricing tool uses published Bronte's Florals reference rates. It identifies unpriced items, flags an assumed one-piece estimate, and leaves delivery, setup, tax, and the other florist's booking minimum outside the benchmark. The florist sets the range to release.
- The legacy proposal API can still resolve existing proposals. The discovery agent has no proposal or image tool.

## Audit trail

The new submission flow records `vision_board_submitted` and continues to record concept cap blocks in `guardrail_events`. The API log records the generation and release decisions. To see the audit records, run this in Supabase Studio:

```sql
select created_at, event, reason
from guardrail_events
order by created_at desc
limit 30;
```

## Known limits

- The daily cap for `/generate` lives in server memory, so a restart resets it. Fine for a demo;
  a real deployment would store it in the database.
- There is no client login. A session ID provides access to that client's Studio. The florist review page uses a shared key from `.env`, not per-user accounts.
- Caps are per session, so a determined person can start a new session. A per-day global cap on
  the main flow would close that gap.
- Failed events log on a best-effort basis: if the audit insert itself fails, the action still
  proceeds and the error prints to the API log.
