import { useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  createMockup,
  createSession,
  fetchMockupStatus,
  sendMessage,
  type PortfolioMatch,
  type Session,
  type Vision,
} from './api';
import { MOSAIC_IMAGES, STRIP_IMAGES } from './marketing';

function emptyVision(venue = ''): Vision {
  return { venue, palette: [], flowers: [], arrangement: '', mood: '' };
}

function parseTagList(raw: string): string[] {
  return raw
    .split(',')
    .map((part) => part.trim())
    .filter(Boolean);
}

function encodePhoto(photo: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1]);
    reader.onerror = () => reject(new Error('Could not read the venue photo.'));
    reader.readAsDataURL(photo);
  });
}

export function Studio() {
  const [session, setSession] = useState<Session | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [selectedRefs, setSelectedRefs] = useState<string[]>([]);
  const [visionDraft, setVisionDraft] = useState<Vision>(emptyVision());
  const [paletteText, setPaletteText] = useState('');
  const [flowersText, setFlowersText] = useState('');
  const [venuePhoto, setVenuePhoto] = useState<File | null>(null);
  const [generating, setGenerating] = useState(false);
  const [mockupError, setMockupError] = useState('');
  const concept = session?.concepts[0];
  const sessionId = session?.id;
  const conceptId = concept?.concept_id;
  const reviewStatus = concept?.status;

  useEffect(() => {
    if (!sessionId || reviewStatus !== 'pending_review') return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const updated = await fetchMockupStatus(sessionId);
        if (cancelled) return;
        setSession((current) =>
          current?.id === sessionId && current.concepts[0]?.concept_id === conceptId
            && current.concepts[0]?.status === 'pending_review'
            ? { ...current, concepts: [updated] }
            : current,
        );
      } catch {
        // Keep the current status and retry at the next interval.
      }
    }, 4000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [sessionId, conceptId, reviewStatus]);

  const allSources = useMemo(() => {
    const map = new Map<string, PortfolioMatch>();
    for (const entry of session?.messages || []) {
      for (const source of entry.sources || []) map.set(source.item_id, source);
    }
    return [...map.values()];
  }, [session]);

  function syncFromSession(next: Session) {
    setSession(next);
    const vision = next.vision || emptyVision(next.intake.venue_type);
    setVisionDraft(vision);
    setPaletteText(vision.palette.join(', '));
    setFlowersText(vision.flowers.join(', '));
  }

  function commitPalette(raw: string) {
    setPaletteText(raw);
    setVisionDraft((current) => ({ ...current, palette: parseTagList(raw) }));
  }

  function commitFlowers(raw: string) {
    setFlowersText(raw);
    setVisionDraft((current) => ({ ...current, flowers: parseTagList(raw) }));
  }

  function scrollToStudio() {
    document.getElementById('studio')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError('');
    try {
      if (session) {
        syncFromSession(await sendMessage(session.id, message.trim()));
        setMessage('');
      } else {
        const next = await createSession({
          venue_type: String(form.get('venue')),
          wedding_date: String(form.get('date')) || null,
          budget_range: String(form.get('budget')),
          needed_items: {},
          client_name: String(form.get('name') || ''),
          client_email: String(form.get('email') || ''),
        });
        syncFromSession(next);
        window.setTimeout(scrollToStudio, 80);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to reach the API. Start npm run dev:api.');
    } finally {
      setBusy(false);
    }
  }

  function toggleRef(id: string) {
    setSelectedRefs((current) => {
      if (current.includes(id)) return current.filter((item) => item !== id);
      if (current.length >= 3) return current;
      return [...current, id];
    });
  }

  function visionForRequest(): Vision {
    return {
      ...visionDraft,
      palette: parseTagList(paletteText),
      flowers: parseTagList(flowersText),
    };
  }

  async function generateConcept() {
    if (!session || !venuePhoto || selectedRefs.length < 1) return;
    setBusy(true);
    setGenerating(true);
    setMockupError('');
    try {
      const vision = visionForRequest();
      setVisionDraft(vision);
      const concept = await createMockup(session.id, {
        vision,
        reference_ids: selectedRefs,
        request_id: crypto.randomUUID(),
        venue_photo_base64: await encodePhoto(venuePhoto),
      });
      setSession({ ...session, concepts: [concept], vision });
    } catch (cause) {
      setMockupError(cause instanceof Error ? cause.message : 'Mockup generation failed.');
    } finally {
      setGenerating(false);
      setBusy(false);
    }
  }

  return (
    <>
      {!session && (
        <section className="hero" aria-label="Meadow and Stem introduction">
          <div className="hero-media" aria-hidden="true" />
          <div className="hero-inner">
            <div className="brand-lockup">
              <div className="brand">
                Meadow &amp; Stem
                <span>Vision Studio</span>
              </div>
              <span className="badge">Local live studio</span>
            </div>
            <h1>A vision that feels like you.</h1>
            <p className="hero-copy">
              Explore real portfolio work and see how your flowers could look at your venue.
            </p>
            <button type="button" className="hero-cta" onClick={scrollToStudio}>
              Start your vision →
            </button>
          </div>
        </section>
      )}

      {session && (
        <header className="topbar">
          <div className="brand">
            Meadow &amp; Stem
            <span>Vision Studio</span>
          </div>
          <span className="badge">{session.mode === 'live' ? 'Live studio' : 'Local demo'}</span>
        </header>
      )}

      <div className="studio" id="studio">
        <div className="photo-strip" aria-hidden="true">
          {STRIP_IMAGES.map((src) => (
            <img key={src} src={src} alt="" />
          ))}
        </div>

        <div className="workspace">
          <section className="panel" aria-labelledby="conversation-title">
            <span className="eyebrow">Conversation</span>
            <h2 id="conversation-title">{session ? 'Your conversation' : 'Tell us about your day'}</h2>
            {!session ? (
              <form onSubmit={submit}>
                <label>
                  Your name
                  <input name="name" placeholder="Alex" maxLength={200} />
                </label>
                <label>
                  Email
                  <input name="email" type="email" placeholder="you@example.com" maxLength={320} />
                </label>
                <label>
                  Venue or setting
                  <input name="venue" placeholder="An outdoor garden, a ballroom…" required maxLength={200} />
                </label>
                <label>
                  Wedding date
                  <input name="date" type="date" />
                </label>
                <label>
                  Flower budget
                  <select name="budget">
                    <option>Not sure yet</option>
                    <option>Under $2,000</option>
                    <option>$2,000–$5,000</option>
                    <option>$5,000–$10,000</option>
                    <option>$10,000+</option>
                  </select>
                </label>
                <button disabled={busy}>{busy ? 'Starting…' : 'Start your vision →'}</button>
              </form>
            ) : (
              <>
                <div className="messages" role="log" aria-live="polite">
                  <p className="assistant">
                    Welcome! Tell us about the colors, flowers, and feeling you have in mind.
                  </p>
                  {session.messages.map((entry, index) => (
                    <div key={index} className={`bubble ${entry.role}`}>
                      <p className={entry.role}>{entry.content}</p>
                      {!!entry.sources?.length && (
                        <div className="source-grid">
                          {entry.sources.map((source) => (
                            <figure key={source.item_id}>
                              <img src={source.display_url} alt={source.caption} />
                              <figcaption>{source.caption}</figcaption>
                              <button type="button" className="ghost" onClick={() => toggleRef(source.item_id)}>
                                {selectedRefs.includes(source.item_id) ? 'Selected' : 'Use as reference'}
                              </button>
                            </figure>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
                <form onSubmit={submit} className="chat-form">
                  <label>
                    Your message
                    <textarea
                      value={message}
                      onChange={(event) => setMessage(event.target.value)}
                      required
                      maxLength={4000}
                    />
                  </label>
                  <button disabled={busy || !message.trim()}>{busy ? 'Thinking…' : 'Send message →'}</button>
                </form>
              </>
            )}
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
          </section>

          <aside className="panel board">
            <span className="eyebrow">The big picture</span>
            <h2>Your vision board</h2>
            {session ? (
              <>
                <div className="vision-fields">
                  <label>
                    Setting
                    <input
                      value={visionDraft.venue}
                      onChange={(event) => setVisionDraft({ ...visionDraft, venue: event.target.value })}
                    />
                  </label>
                  <label>
                    Mood
                    <input
                      value={visionDraft.mood}
                      onChange={(event) => setVisionDraft({ ...visionDraft, mood: event.target.value })}
                      placeholder="Airy, romantic, meadow…"
                    />
                  </label>
                  <label>
                    Arrangement focus
                    <input
                      value={visionDraft.arrangement}
                      onChange={(event) => setVisionDraft({ ...visionDraft, arrangement: event.target.value })}
                      placeholder="Loose bridal bouquet, garden centerpieces…"
                    />
                  </label>
                  <label>
                    Palette (comma separated)
                    <input
                      value={paletteText}
                      onChange={(event) => setPaletteText(event.target.value)}
                      onBlur={(event) => commitPalette(event.target.value)}
                      placeholder="peach, blush, ivory"
                    />
                  </label>
                  <label>
                    Flowers (comma separated)
                    <input
                      value={flowersText}
                      onChange={(event) => setFlowersText(event.target.value)}
                      onBlur={(event) => commitFlowers(event.target.value)}
                      placeholder="garden rose, eucalyptus"
                    />
                  </label>
                </div>

                <h3 className="subhead">Portfolio references</h3>
                {allSources.length ? (
                  <div className="source-grid">
                    {allSources.map((source) => (
                      <figure
                        key={source.item_id}
                        className={selectedRefs.includes(source.item_id) ? 'selected' : ''}
                      >
                        <img src={source.display_url} alt={source.caption} />
                        <figcaption>{source.caption}</figcaption>
                        <button type="button" className="ghost" onClick={() => toggleRef(source.item_id)}>
                          {selectedRefs.includes(source.item_id) ? 'Selected' : 'Select'}
                        </button>
                      </figure>
                    ))}
                  </div>
                ) : (
                  <div className="placeholder">
                    Your inspiration starts here.
                    <p>Ask about airy garden looks or peach palettes to surface real portfolio photos.</p>
                    <div className="marketing-mosaic" aria-hidden="true">
                      {MOSAIC_IMAGES.map((src) => (
                        <img key={src} src={src} alt="" />
                      ))}
                    </div>
                  </div>
                )}

                {session.mode === 'live' && (
                  <>
                    <h3 className="subhead">Venue mockup</h3>
                    <label>
                      Venue photo
                      <input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy}
                        aria-describedby="venue-photo-help"
                        onChange={(event) => {
                          const file = event.target.files?.[0] ?? null;
                          if (file && file.size > 8 * 1024 * 1024) {
                            event.target.value = '';
                            setVenuePhoto(null);
                            setMockupError('Choose a venue photo under 8 MB.');
                            return;
                          }
                          setVenuePhoto(file);
                          setMockupError('');
                        }}
                      />
                    </label>
                    <p id="venue-photo-help" className="fineprint">
                      Upload a JPEG, PNG, or WebP up to 8 MB and select 1–3 portfolio references.
                    </p>
                    <div className="actions">
                      <button type="button" disabled={busy || !venuePhoto || !selectedRefs.length}
                        onClick={generateConcept}>
                        {generating ? 'Generating mockup…'
                          : concept ? 'Generate a new mockup' : 'Generate venue mockup'}
                      </button>
                    </div>
                    {mockupError && <p className="error" role="alert">{mockupError}</p>}
                    {concept && (
                      <div className="mockup-result">
                        <p role="status">
                          {concept.status === 'pending_review' && 'Waiting for florist review'}
                          {concept.status === 'changes_requested' && 'Your florist requested changes'}
                          {concept.status === 'approved' && 'Approved by your florist'}
                        </p>
                        {concept.review_note && <p>{concept.review_note}</p>}
                        {concept.display_url && (
                          <figure>
                            <img src={concept.display_url} alt="Approved floral mockup in your venue" />
                            <figcaption>AI-generated floral inspiration</figcaption>
                          </figure>
                        )}
                      </div>
                    )}
                  </>
                )}
              </>
            ) : (
              <div className="placeholder">
                Your inspiration starts here.
                <p>Start a vision to find portfolio photos for your venue mockup.</p>
                <div className="marketing-mosaic" aria-hidden="true">
                  {MOSAIC_IMAGES.map((src) => (
                    <img key={src} src={src} alt="" />
                  ))}
                </div>
              </div>
            )}
          </aside>
        </div>
      </div>
    </>
  );
}
