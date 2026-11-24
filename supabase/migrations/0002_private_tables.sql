-- All data access goes through the backend. No browser Data API policies yet.
ALTER TABLE public.florists ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.portfolio_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.vision_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.session_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.vision_briefs ENABLE ROW LEVEL SECURITY;

ALTER TABLE public.vision_sessions
  ADD COLUMN palette text[] NOT NULL DEFAULT '{}',
  ADD COLUMN style_notes text NOT NULL DEFAULT '';

ALTER TABLE public.session_messages
  ADD CONSTRAINT valid_message_role CHECK (role IN ('user', 'assistant', 'tool'));
ALTER TABLE public.vision_sessions
  ADD CONSTRAINT valid_session_status CHECK (status IN ('active', 'submitted'));

CREATE INDEX idx_messages_session ON public.session_messages(session_id, created_at);
CREATE INDEX idx_portfolio_florist ON public.portfolio_items(florist_id);
