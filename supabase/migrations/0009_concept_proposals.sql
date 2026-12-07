-- Agent concept proposals and the guardrail audit trail.
--
-- The chat agent can only PROPOSE a concept image. A human approves each proposal, and only the
-- approval path generates the image. Every block, approval, rejection and generation is logged in
-- guardrail_events so the controls can be shown working.

CREATE TABLE IF NOT EXISTS public.concept_proposals (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id UUID NOT NULL REFERENCES public.vision_sessions(id) ON DELETE CASCADE,
  vision jsonb NOT NULL,
  reference_ids UUID[] NOT NULL,
  rationale text NOT NULL DEFAULT '',
  status text NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'approved', 'rejected', 'generated', 'failed')),
  -- Reused for generation so approving the same proposal twice returns the same concept.
  request_id UUID NOT NULL DEFAULT gen_random_uuid(),
  concept_id UUID,
  decided_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- At most one pending proposal per session, enforced by the database as well as the code.
CREATE UNIQUE INDEX IF NOT EXISTS concept_proposals_one_pending_idx
  ON public.concept_proposals (session_id)
  WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS idx_concept_proposals_session
  ON public.concept_proposals (session_id, created_at);

ALTER TABLE public.concept_proposals ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS public.guardrail_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id UUID NOT NULL REFERENCES public.vision_sessions(id) ON DELETE CASCADE,
  proposal_id UUID,
  event text NOT NULL,
  reason text NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_guardrail_events_session
  ON public.guardrail_events (session_id, created_at);

ALTER TABLE public.guardrail_events ENABLE ROW LEVEL SECURITY;
