CREATE FUNCTION public.pending_mockup_reviews(p_florist_id uuid)
RETURNS TABLE (session_id uuid, client_name text, venue text, submitted_at timestamptz)
LANGUAGE sql
STABLE
SET search_path = ''
AS $$
  SELECT s.id, COALESCE(s.client_name, ''),
         COALESCE(NULLIF(c.vision ->> 'venue', ''), s.venue_type, ''),
         c.created_at
  FROM public.vision_sessions AS s
  CROSS JOIN LATERAL (
    SELECT vision, review_status, created_at
    FROM public.concepts
    WHERE concepts.session_id = s.id
    ORDER BY created_at DESC, id DESC
    LIMIT 1
  ) AS c
  WHERE s.florist_id = p_florist_id AND c.review_status = 'pending_review'
  ORDER BY c.created_at DESC, s.id;
$$;

REVOKE EXECUTE ON FUNCTION public.pending_mockup_reviews(uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.pending_mockup_reviews(uuid) TO service_role;
