-- Rank by color overlap instead of requiring every requested color on one photo.
--
-- Before: color_tags @> required_colors (AND). A request like "peach, blush and ivory" matched
-- only photos tagged with all three, which is often none.
-- After: any photo sharing at least one requested color is a candidate. Candidates are ordered by
-- how many requested colors they carry (most first), then by embedding distance. The caller sees
-- color_overlap and decides how much distance to tolerate for partial matches.
-- With no required colors every photo is a candidate, ordered by distance as before.

DROP FUNCTION IF EXISTS public.match_portfolio_items(UUID, vector, integer, text[]);

CREATE FUNCTION public.match_portfolio_items(
  p_florist_id UUID,
  query_embedding vector(1536),
  match_count integer,
  required_colors text[]
)
RETURNS TABLE (
  id UUID,
  caption text,
  object_path text,
  distance float,
  color_overlap integer
)
LANGUAGE sql
STABLE
AS $$
  SELECT ranked.id, ranked.caption, ranked.object_path, ranked.distance, ranked.color_overlap
  FROM (
    SELECT
      pi.id,
      COALESCE(pi.ai_description, '') AS caption,
      COALESCE(pi.object_path, pi.image_url) AS object_path,
      (pi.embedding <=> query_embedding) AS distance,
      (
        SELECT count(DISTINCT tag)::integer
        FROM unnest(COALESCE(pi.color_tags, ARRAY[]::text[])) AS tag
        WHERE tag = ANY (required_colors)
      ) AS color_overlap
    FROM public.portfolio_items pi
    WHERE pi.florist_id = p_florist_id
      AND pi.embedding IS NOT NULL
  ) AS ranked
  WHERE cardinality(required_colors) = 0 OR ranked.color_overlap > 0
  ORDER BY ranked.color_overlap DESC, ranked.distance ASC
  LIMIT GREATEST(match_count, 1);
$$;
