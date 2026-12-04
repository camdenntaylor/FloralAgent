CREATE OR REPLACE FUNCTION public.match_portfolio_items(
  p_florist_id UUID,
  query_embedding vector(1536),
  match_count integer,
  required_colors text[]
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
    AND (cardinality(required_colors) = 0 OR pi.color_tags @> required_colors)
  ORDER BY pi.embedding <=> query_embedding
  LIMIT GREATEST(match_count, 1);
$$;
