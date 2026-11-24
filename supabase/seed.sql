-- Fictional local fixture; replace only with florist-approved business information.
INSERT INTO public.florists (id, name, contact_email, style_summary)
VALUES (
  '00000000-0000-0000-0000-000000000001',
  'Demo florist — style not yet configured',
  'demo@example.invalid',
  'Placeholder. Ask the florist for an approved style summary before using live AI.'
) ON CONFLICT (id) DO NOTHING;
