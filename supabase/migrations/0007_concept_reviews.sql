ALTER TABLE public.concepts
  ADD COLUMN venue_photo_path text,
  ADD COLUMN review_status text NOT NULL DEFAULT 'pending_review'
    CHECK (review_status IN ('pending_review', 'approved', 'changes_requested')),
  ADD COLUMN review_note text NOT NULL DEFAULT '',
  ADD COLUMN reviewed_at timestamptz;
