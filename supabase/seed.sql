-- Fictional local fixture; replace only with florist-approved business information.
INSERT INTO public.florists (
  id, name, contact_email, style_summary, seasonal_rules, pricing_tiers
)
VALUES (
  '00000000-0000-0000-0000-000000000001',
  'Meadow & Stem Studio',
  'hello@meadowandstem.example',
  'Romantic garden florist known for airy, loose arrangements with open spacing, trailing greenery, and soft seasonal palettes. Signature looks favor asymmetric silhouettes, mixed textures, and gathered meadow energy over stiff, tightly packed designs. Prefer garden roses, ranunculus, sweet peas, and eucalyptus when in season. Always label AI concepts as inspiration requiring florist review.',
  '{
    "january": {"avoid": ["peonies", "lilac"], "suggest": ["garden roses", "ranunculus", "anemones"]},
    "february": {"avoid": ["peonies"], "suggest": ["garden roses", "ranunculus", "tulips"]},
    "march": {"avoid": [], "suggest": ["ranunculus", "anemones", "sweet peas"]},
    "april": {"avoid": [], "suggest": ["peonies", "sweet peas", "lilac"]},
    "may": {"avoid": [], "suggest": ["peonies", "garden roses", "sweet peas"]},
    "june": {"avoid": [], "suggest": ["garden roses", "peonies", "delphinium"]},
    "july": {"avoid": ["peonies"], "suggest": ["garden roses", "cosmos", "eucalyptus"]},
    "august": {"avoid": ["peonies", "lilac"], "suggest": ["dahlias", "garden roses", "zinnias"]},
    "september": {"avoid": ["lilac"], "suggest": ["dahlias", "garden roses", "amaranthus"]},
    "october": {"avoid": ["peonies", "lilac"], "suggest": ["dahlias", "chrysanthemums", "eucalyptus"]},
    "november": {"avoid": ["peonies", "lilac", "sweet peas"], "suggest": ["garden roses", "ranunculus", "anemones"]},
    "december": {"avoid": ["peonies", "lilac"], "suggest": ["garden roses", "amaryllis", "evergreen accents"]}
  }'::jsonb,
  '{
    "under_2000": "Intimate package — bridal bouquet plus a few personal flowers.",
    "2000_5000": "Ceremony focal plus reception tables for a smaller guest count.",
    "5000_10000": "Full ceremony and reception coverage with statement pieces.",
    "10000_plus": "Large guest counts, installs, and layered design details."
  }'::jsonb
)
ON CONFLICT (id) DO UPDATE SET
  name = EXCLUDED.name,
  contact_email = EXCLUDED.contact_email,
  style_summary = EXCLUDED.style_summary,
  seasonal_rules = EXCLUDED.seasonal_rules,
  pricing_tiers = EXCLUDED.pricing_tiers;
