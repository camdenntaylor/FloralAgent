ALTER TABLE public.concepts
  ADD COLUMN submission_details jsonb,
  ADD COLUMN draft_estimate jsonb,
  ADD COLUMN approved_price_range jsonb;

CREATE UNIQUE INDEX concepts_one_pending_submission_idx
  ON public.concepts (session_id)
  WHERE submission_details IS NOT NULL AND review_status = 'pending_review';
