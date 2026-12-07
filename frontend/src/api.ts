export interface Intake {
  venue_type: string;
  wedding_date: string | null;
  budget_range: string;
  needed_items: Record<string, number>;
  client_name?: string;
  client_email?: string;
}

export interface Vision {
  venue: string;
  palette: string[];
  flowers: string[];
  arrangement: string;
  mood: string;
  needed_items?: Record<string, number>;
}

export type VisionBoardUpdate = Pick<Vision, 'venue' | 'mood' | 'arrangement' | 'palette' | 'flowers'>
  & Pick<Intake, 'wedding_date' | 'budget_range'>;

export interface PriceRange {
  low: number;
  high: number;
}

export interface PricingEstimate {
  range: PriceRange | null;
  lines: { label: string; quantity: number; low: number; high: number }[];
  unpriced: string[];
  assumed_quantity: boolean;
  source_url: string;
}

export interface SubmissionDetails {
  wedding_date: string | null;
  budget_range: string;
  needed_items: Record<string, number>;
}

export interface SubmissionContext {
  pinterest_url: string | null;
  additional_details: string;
}

export interface PortfolioMatch {
  item_id: string;
  caption: string;
  display_url: string;
}

export interface Concept {
  concept_id: string;
  display_url: string | null;
  vision: Vision;
  reference_ids: string[];
  status: 'pending_review' | 'approved' | 'changes_requested';
  review_note: string;
  placeholder?: boolean;
  submitted_board?: SubmissionDetails | null;
  price_range?: PriceRange | null;
}

export interface ConceptProposal {
  proposal_id: string;
  status: 'pending' | 'approved' | 'rejected' | 'generated' | 'failed';
  vision: Vision;
  reference_ids: string[];
  references: PortfolioMatch[];
  rationale: string;
  concept_id: string | null;
}

export interface ConceptReview {
  concept: Concept;
  draft_url: string;
  venue_photo_url: string | null;
  references: PortfolioMatch[];
  placeholder: boolean;
  submitted_board?: (SubmissionDetails & {
    context: SubmissionContext;
    chat_history: { role: 'user' | 'assistant'; content: string }[];
  }) | null;
  draft_estimate?: PricingEstimate | null;
}

export interface PendingMockupReview {
  session_id: string;
  client_name: string;
  venue: string;
  submitted_at: string;
}

export interface Session {
  id: string;
  intake: Intake;
  mode: 'demo' | 'live';
  messages: { role: 'user' | 'assistant'; content: string; sources?: PortfolioMatch[] }[];
  vision: Vision;
  concepts: Concept[];
  proposals?: ConceptProposal[];
  pinned_item_ids: string[];
  brief_share_token?: string | null;
}

export interface VisionBrief {
  share_token: string;
  summary_markdown: string;
  share_path: string;
  share_url: string;
  pdf_path: string;
  emailed_to: string | null;
}

export interface BriefDisplay {
  share_token: string;
  client_name: string;
  wedding_date: string | null;
  budget_range: string;
  vision: Vision;
  summary_markdown: string;
  references: PortfolioMatch[];
  concepts: Concept[];
  pdf_path: string;
  share_url: string;
  disclaimer: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
  });
  if (!response.ok) {
    let detail = `Request failed (${response.status}).`;
    try {
      const body = await response.json();
      if (typeof body?.detail === 'string') detail = body.detail;
      else if (typeof body?.detail?.[0]?.msg === 'string') detail = body.detail[0].msg;
    } catch {
      /* ignore */
    }
    if (response.status === 404 && detail === 'Session not found') throw new Error('Session expired. Reload to start a new vision.');
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export const createSession = (intake: Intake) =>
  request<Session>('/sessions', { method: 'POST', body: JSON.stringify(intake) });

export const getSession = (id: string) => request<Session>(`/sessions/${id}`);

export const updateVisionBoard = (id: string, board: VisionBoardUpdate) =>
  request<Session>(`/sessions/${id}/vision-board`, { method: 'PUT', body: JSON.stringify(board) });

export const sendMessage = (id: string, message: string) =>
  request<Session>(`/sessions/${id}/chat`, {
    method: 'POST',
    body: JSON.stringify({ message }),
  });

export const submitVisionBoard = (
  sessionId: string, requestId: string, referenceIds: string[], context: SubmissionContext,
) =>
  request<Concept>(`/sessions/${sessionId}/vision-submissions`, {
    method: 'POST',
    body: JSON.stringify({ request_id: requestId, reference_ids: referenceIds, context }),
  });

export const fetchMockupStatus = (id: string) =>
  request<Concept>(`/sessions/${id}/mockup`, { cache: 'no-store' });

export const fetchPendingMockupReviews = (key: string) =>
  request<PendingMockupReview[]>('/florist/mockups', {
    headers: { Authorization: `Bearer ${key}` },
    cache: 'no-store',
  });

export const fetchConceptReview = (id: string, key: string) =>
  request<ConceptReview>(`/florist/sessions/${id}/mockup`, {
    headers: { Authorization: `Bearer ${key}` },
    cache: 'no-store',
  });

export const reviewConcept = (
  id: string, conceptId: string, key: string,
  decision: 'approved' | 'changes_requested', note: string, priceRange?: PriceRange,
) => request<Concept>(`/florist/sessions/${id}/mockups/${conceptId}/decision`, {
  method: 'POST',
  headers: { Authorization: `Bearer ${key}` },
  body: JSON.stringify({ decision, note, price_range: priceRange }),
});

export const createBrief = (
  id: string,
  body: { client_name?: string; client_email?: string; approved?: boolean },
) => request<VisionBrief>(`/sessions/${id}/brief`, { method: 'POST', body: JSON.stringify(body) });

export const fetchBrief = (token: string) => request<BriefDisplay>(`/briefs/${token}`);

export const generateImage = (prompt: string) =>
  request<{ mime_type: string; data_url: string }>('/generate-image', {
    method: 'POST',
    body: JSON.stringify({ prompt }),
  });
