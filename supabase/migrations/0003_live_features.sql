-- Live mode: portfolio hashing, session vision JSON, concepts, retrieval RPC, storage.

ALTER TABLE public.portfolio_items
  ADD COLUMN IF NOT EXISTS file_hash text,
  ADD COLUMN IF NOT EXISTS embedding_model text,
  ADD COLUMN IF NOT EXISTS object_path text;

UPDATE public.portfolio_items
SET object_path = image_url
WHERE object_path IS NULL AND image_url IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS portfolio_items_florist_hash_uidx
  ON public.portfolio_items (florist_id, file_hash)
  WHERE file_hash IS NOT NULL;

ALTER TABLE public.vision_sessions
  ADD COLUMN IF NOT EXISTS vision jsonb NOT NULL DEFAULT '{}'::jsonb;

CREATE TABLE IF NOT EXISTS public.concepts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id UUID NOT NULL REFERENCES public.vision_sessions(id) ON DELETE CASCADE,
  request_id UUID NOT NULL,
  vision jsonb NOT NULL,
  reference_ids UUID[] NOT NULL,
  object_path text NOT NULL,
  model text NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (session_id, request_id)
);

ALTER TABLE public.concepts ENABLE ROW LEVEL SECURITY;

CREATE INDEX IF NOT EXISTS idx_concepts_session ON public.concepts(session_id, created_at);

CREATE OR REPLACE FUNCTION public.match_portfolio_items(
  p_florist_id UUID,
  query_embedding vector(1536),
  match_count integer DEFAULT 3
)
RETURNS TABLE (
  id UUID,
  caption text,
  object_path text,
  distance float
)
LANGUAGE sql
STABLE
AS $$
  SELECT
    pi.id,
    COALESCE(pi.ai_description, '') AS caption,
    COALESCE(pi.object_path, pi.image_url) AS object_path,
    (pi.embedding <=> query_embedding) AS distance
  FROM public.portfolio_items pi
  WHERE pi.florist_id = p_florist_id
    AND pi.embedding IS NOT NULL
  ORDER BY pi.embedding <=> query_embedding
  LIMIT GREATEST(match_count, 1);
$$;

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES
  ('portfolio', 'portfolio', false, 52428800, ARRAY['image/jpeg', 'image/png', 'image/webp']),
  ('concepts', 'concepts', false, 52428800, ARRAY['image/jpeg', 'image/png', 'image/webp'])
ON CONFLICT (id) DO UPDATE
SET
  public = EXCLUDED.public,
  file_size_limit = EXCLUDED.file_size_limit,
  allowed_mime_types = EXCLUDED.allowed_mime_types;
