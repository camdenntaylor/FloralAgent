// Live integration: extend session responses and add the concept request in docs/API.md.
export interface Intake {
  venue_type: string;
  wedding_date: string | null;
  budget_range: string;
  needed_items: Record<string, number>;
}
export interface Session {
  id: string;
  intake: Intake;
  mode: 'demo';
  messages: { role: 'user' | 'assistant'; content: string }[];
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  if (!response.ok) {
    if (response.status === 404) throw new Error('Session expired. Reload to start a new vision.');
    throw new Error(`Request failed (${response.status}). Check your inputs and API server.`);
  }
  return response.json() as Promise<T>;
}
export const createSession = (intake: Intake) => post<Session>('/sessions', intake);
export const sendMessage = (id: string, message: string) => post<Session>(`/sessions/${id}/chat`, { message });
