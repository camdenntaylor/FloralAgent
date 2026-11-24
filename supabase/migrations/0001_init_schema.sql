-- Enable pgvector
CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Florist configuration & guardrails (multi-tenant ready)
CREATE TABLE florists (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    contact_email TEXT NOT NULL,
    style_summary TEXT,             -- Injected into the agent's system prompt
    seasonal_rules JSONB,           -- e.g., {"november": {"avoid": ["peonies"], "suggest": ["garden roses", "ranunculus"]}}
    pricing_tiers JSONB,            -- Rough ranges so the agent sets realistic expectations
    created_at TIMESTAMPTZ DEFAULT now()
);

-- 2. Florist's past work (Multimodal RAG index)
CREATE TABLE portfolio_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    florist_id UUID REFERENCES florists(id) ON DELETE CASCADE,
    image_url TEXT NOT NULL,
    arrangement_type TEXT NOT NULL, -- 'bridal_bouquet', 'ceremony_arch', 'centerpiece', etc.
    season TEXT[],                  -- e.g., {'spring', 'summer'}
    color_tags TEXT[],              -- e.g., {'terracotta', 'blush', 'ivory'}
    flower_tags TEXT[],             -- e.g., {'garden rose', 'sweet pea', 'eucalyptus'}
    ai_description TEXT,            -- Auto-generated caption for hybrid text/vector search
    embedding VECTOR(1536),         -- Multimodal embedding of image + description
    created_at TIMESTAMPTZ DEFAULT now()
);

-- HNSW index for fast cosine similarity search
CREATE INDEX idx_portfolio_embedding ON portfolio_items
USING hnsw (embedding vector_cosine_ops);

-- 3. Client intake & active session state
CREATE TABLE vision_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    florist_id UUID REFERENCES florists(id) ON DELETE CASCADE,
    client_name TEXT,
    client_email TEXT,
    wedding_date DATE,
    venue_type TEXT,                -- 'outdoor_garden', 'ballroom', 'barn', etc.
    budget_range TEXT,
    needed_items JSONB,             -- e.g., {"bridal_bouquet": 1, "bridesmaids": 5, "centerpieces": 12}
    pinned_item_ids UUID[],         -- Portfolio items the client "hearted"
    status TEXT DEFAULT 'active',   -- 'active', 'submitted'
    created_at TIMESTAMPTZ DEFAULT now()
);

-- 4. Chat transcript
CREATE TABLE session_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID REFERENCES vision_sessions(id) ON DELETE CASCADE,
    role TEXT NOT NULL,             -- 'user', 'assistant', 'tool'
    content TEXT NOT NULL,
    attached_item_ids UUID[],       -- Photos surfaced in this specific turn
    created_at TIMESTAMPTZ DEFAULT now()
);

-- 5. Final compiled quote handoff
CREATE TABLE vision_briefs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID REFERENCES vision_sessions(id) ON DELETE CASCADE,
    share_token TEXT UNIQUE NOT NULL,
    summary_markdown TEXT NOT NULL, -- Agent-synthesized style direction & item breakdown
    selected_item_ids UUID[],
    pdf_url TEXT,
    sent_to_florist_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now()
);