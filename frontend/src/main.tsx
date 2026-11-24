import { StrictMode, useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { createSession, sendMessage, type Session } from './api';
import './style.css';

function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); setError('');
    try {
      if (session) {
        setSession(await sendMessage(session.id, message.trim()));
        setMessage('');
      } else {
        setSession(await createSession({
          venue_type: String(form.get('venue')), wedding_date: String(form.get('date')) || null,
          budget_range: String(form.get('budget')), needed_items: {},
        }));
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to reach the API. Start npm run dev:api.');
    } finally { setBusy(false); }
  }

  return <main>
    <header><span className="eyebrow">FLORAL AGENT / VISION STUDIO</span><span className="badge">Local demo</span></header>
    <h1>A little inspiration.<br /><em>A vision that feels like you.</em></h1>
    <p className="intro">Start a conversation about your wedding flowers, from the space you love to the colors you imagine.</p>
    <div className="workspace">
      <section className="panel" aria-labelledby="conversation-title">
        <h2 id="conversation-title">{session ? 'Your conversation' : 'Tell us about your day'}</h2>
        {!session ? <form onSubmit={submit}>
          <label>Venue or setting<input name="venue" placeholder="An outdoor garden, a ballroom…" required maxLength={200} /></label>
          <label>Wedding date<input name="date" type="date" /></label>
          <label>Flower budget<select name="budget"><option>Not sure yet</option><option>Under $2,000</option><option>$2,000–$5,000</option><option>$5,000–$10,000</option><option>$10,000+</option></select></label>
          <button disabled={busy}>{busy ? 'Starting…' : 'Start your vision →'}</button>
        </form> : <>
          <div className="messages" role="log" aria-live="polite">
            <p className="assistant">Welcome! Tell us about the colors, flowers, and feeling you have in mind.</p>
            {session.messages.map((entry, index) => <p className={entry.role} key={index}>{entry.content}</p>)}
          </div>
          <form onSubmit={submit} className="chat-form">
            <label>Your message<textarea value={message} onChange={event => setMessage(event.target.value)} required maxLength={4000} /></label>
            <button disabled={busy || !message.trim()}>{busy ? 'Thinking…' : 'Send message →'}</button>
          </form>
        </>}
        {error && <p role="alert" className="error">{error}</p>}
      </section>
      <aside className="panel board"><span className="eyebrow">THE BIG PICTURE</span><h2>Your vision board</h2>
        {session && <dl><dt>Setting</dt><dd>{session.intake.venue_type}</dd><dt>Date</dt><dd>{session.intake.wedding_date || 'Still exploring'}</dd><dt>Budget direction</dt><dd>{session.intake.budget_range}</dd></dl>}
        <div className="placeholder">Your inspiration starts here.<p>Approved portfolio photos and saved concepts will appear here once the team connects retrieval and image generation.</p></div>
        <p className="fineprint">This starter uses scripted responses and temporary memory. No florist portfolio, AI generation, pricing, or email delivery is connected. Future mockups are conceptual inspiration and require florist review.</p>
      </aside>
    </div>
  </main>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
