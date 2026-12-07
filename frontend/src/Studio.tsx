import { useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import {
  approveProposal,
  createMockup,
  createSession,
  fetchMockupStatus,
  getSession,
  rejectProposal,
  sendMessage,
  type PortfolioMatch,
  type Session,
  type Vision,
} from './api';
import { BrandHeader } from './BrandHeader';
import { HERO_IMAGE, MOSAIC_IMAGES } from './marketing';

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
  const [pendingMessage, setPendingMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [selectedRefs, setSelectedRefs] = useState<string[]>([]);
  const [visionDraft, setVisionDraft] = useState<Vision>(emptyVision());
  const [paletteText, setPaletteText] = useState('');
  const [flowersText, setFlowersText] = useState('');
  const [removedRefs, setRemovedRefs] = useState<Record<string, string[]>>({});
  const [venuePhoto, setVenuePhoto] = useState<File | null>(null);
  const [generating, setGenerating] = useState(false);
  const [mockupError, setMockupError] = useState('');
  const messagesRef = useRef<HTMLDivElement>(null);
  const messages = session?.messages;
  const concept = session?.concepts[0];
  const sessionId = session?.id;
  const conceptId = concept?.concept_id;
  const reviewStatus = concept?.status;

  // While a mockup waits for the florist, check for a decision every few seconds.
  useEffect(() => {
    if (!sessionId || reviewStatus !== 'pending_review') return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const updated = await fetchMockupStatus(sessionId);
        if (cancelled) return;
        setSession((current) =>
          current?.id === sessionId &&
          current.concepts[0]?.concept_id === conceptId &&
          current.concepts[0]?.status === 'pending_review'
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

  useLayoutEffect(() => {
    const log = messagesRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [messages, pendingMessage]);

  const allSources = useMemo(() => {
    const map = new Map<string, PortfolioMatch>();
    for (const entry of messages || []) {
      for (const source of entry.sources || []) map.set(source.item_id, source);
    }
    return [...map.values()];
  }, [messages]);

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
    const draft = message.trim();
    if (session && (busy || !draft)) return;

    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError('');
    try {
      if (session) {
        setPendingMessage(draft);
        syncFromSession(await sendMessage(session.id, draft));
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
      setPendingMessage('');
      setBusy(false);
    }
  }

  const pendingProposal = session?.proposals?.find((item) => item.status === 'pending');
  const removedForPending = pendingProposal ? removedRefs[pendingProposal.proposal_id] || [] : [];
  const keptReferences = (pendingProposal?.references || []).filter(
    (source) => !removedForPending.includes(source.item_id),
  );

  function removeProposalRef(itemId: string) {
    if (!pendingProposal || keptReferences.length <= 1) return;
    setRemovedRefs((current) => ({
      ...current,
      [pendingProposal.proposal_id]: [...(current[pendingProposal.proposal_id] || []), itemId],
    }));
  }

  async function decideProposal(approve: boolean) {
    if (!session || !pendingProposal) return;
    setBusy(true);
    setError('');
    try {
      if (approve) {
        await approveProposal(
          session.id,
          pendingProposal.proposal_id,
          keptReferences.map((source) => source.item_id),
        );
      } else {
        await rejectProposal(session.id, pendingProposal.proposal_id);
      }
      // Reload so the card disappears and the new concept appears; keeps unsaved board edits.
      setSession(await getSession(session.id));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not record your decision.');
      try {
        setSession(await getSession(session.id));
      } catch {
        /* keep the current view */
      }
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
      const created = await createMockup(session.id, {
        vision,
        reference_ids: selectedRefs,
        request_id: crypto.randomUUID(),
        venue_photo_base64: await encodePhoto(venuePhoto),
      });
      setSession({ ...session, concepts: [created], vision });
    } catch (cause) {
      setMockupError(cause instanceof Error ? cause.message : 'Mockup generation failed.');
    } finally {
      setGenerating(false);
      setBusy(false);
    }
  }

  return (
    <>
      <BrandHeader />
      <main className="page-shell">
        {!session && (
          <section className="hero" aria-labelledby="hero-title">
            <div className="hero-content">
              <span className="eyebrow">Floral Vision Studio</span>
              <h1 id="hero-title">Imagine your wedding flowers.</h1>
              <p className="hero-copy">
                Explore real arrangements, find a palette you love, and bring your ideas together in a brief for your florist.
              </p>
              <a href="#studio" className="primary-link">Start your vision <span aria-hidden="true">↓</span></a>
            </div>
            <div className="hero-visual">
              <img src={HERO_IMAGE} alt="A bridal bouquet of coral roses and colorful garden flowers" />
            </div>
          </section>
        )}

        <div className="studio" id="studio">
          {session && (
            <div className="studio-heading">
              <h1>Floral Vision Studio</h1>
              {session.mode === 'demo' && <span className="status-label">Demo mode</span>}
            </div>
          )}

          <div className="workspace">
            <section className={session ? 'panel chat-panel' : 'panel'} aria-labelledby="conversation-title">
              <h2 id="conversation-title">{session ? 'Your conversation' : 'Tell us about your day'}</h2>
              {!session ? (
                <form onSubmit={submit} className="intake-form">
                  <label>
                    Your name
                    <input name="name" placeholder="Alex" maxLength={200} />
                  </label>
                  <label>
                    Email
                    <input name="email" type="email" placeholder="you@example.com" maxLength={320} />
                  </label>
                  <label className="form-wide">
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
                  <button disabled={busy} className="form-wide">{busy ? 'Starting…' : 'Open the studio →'}</button>
                </form>
              ) : (
                <>
                  <div className="messages" ref={messagesRef} role="log" aria-labelledby="conversation-title" tabIndex={0}>
                    <p className="bubble assistant">
                      Welcome! Tell us about the colors, flowers, and feeling you have in mind.
                    </p>
                    {session.messages.map((entry, index) => (
                      <div key={index} className={`bubble ${entry.role}`}>
                        <p>{entry.content}</p>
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
                    {pendingMessage && <p className="bubble user">{pendingMessage}</p>}
                  </div>
                  {pendingProposal && (
                    <div className="proposal-card" role="region" aria-label="Concept image approval">
                      <span className="eyebrow">Needs your approval</span>
                      <h3>Create an AI concept image?</h3>
                      <p>
                        {pendingProposal.rationale ||
                          'The assistant suggests a concept image based on your vision board.'}
                      </p>
                      <ul className="proposal-vision">
                        {pendingProposal.vision.venue && <li>Setting: {pendingProposal.vision.venue}</li>}
                        <li>Palette: {pendingProposal.vision.palette.join(', ')}</li>
                        {!!pendingProposal.vision.flowers.length && (
                          <li>Flowers: {pendingProposal.vision.flowers.join(', ')}</li>
                        )}
                        <li>Arrangement: {pendingProposal.vision.arrangement}</li>
                        {pendingProposal.vision.mood && <li>Mood: {pendingProposal.vision.mood}</li>}
                      </ul>
                      <div className="source-grid">
                        {keptReferences.map((source) => (
                          <figure key={source.item_id}>
                            <img src={source.display_url} alt={source.caption} />
                            <figcaption>{source.caption}</figcaption>
                            <button
                              type="button"
                              className="ghost"
                              disabled={busy || keptReferences.length <= 1}
                              onClick={() => removeProposalRef(source.item_id)}
                            >
                              Remove photo
                            </button>
                          </figure>
                        ))}
                      </div>
                      <p className="fineprint">
                        Nothing is generated until you approve. The result is inspiration for the florist
                        to review, not an exact product promise.
                      </p>
                      <div className="actions">
                        <button type="button" disabled={busy} onClick={() => decideProposal(true)}>
                          {busy ? 'Working…' : 'Approve and generate'}
                        </button>
                        <button
                          type="button"
                          className="secondary"
                          disabled={busy}
                          onClick={() => decideProposal(false)}
                        >
                          Not now
                        </button>
                      </div>
                    </div>
                  )}
                  <form onSubmit={submit} className="chat-form">
                    <label>
                      Your message
                      <textarea
                        value={message}
                        onChange={(event) => setMessage(event.target.value)}
                        placeholder="Type a message…"
                        rows={2}
                        readOnly={Boolean(pendingMessage)}
                        required
                        maxLength={4000}
                      />
                    </label>
                    <button disabled={busy || !message.trim()}>
                      {pendingMessage ? 'Thinking…' : 'Send message →'}
                    </button>
                  </form>
                </>
              )}
              {error && (
                <p role="alert" className="error">
                  {error}
                </p>
              )}
            </section>

            <aside className={session ? 'panel' : 'panel portfolio-preview'} aria-labelledby="board-title">
              <h2 id="board-title">{session ? 'Your vision board' : 'From the portfolio'}</h2>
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
                      <p>Ask about a color, flower, or style to find arrangements for your board.</p>
                      <div className="marketing-mosaic" aria-hidden="true">
                        {MOSAIC_IMAGES.map(({ src }) => (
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
                        <input
                          type="file"
                          accept="image/jpeg,image/png,image/webp"
                          disabled={busy}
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
                        Upload a JPEG, PNG, or WebP up to 8 MB (AVIF and HEIC aren't supported) and select 1–3 portfolio references.
                      </p>
                      <div className="actions">
                        <button
                          type="button"
                          disabled={busy || !venuePhoto || !selectedRefs.length}
                          onClick={generateConcept}
                        >
                          {generating
                            ? 'Generating mockup…'
                            : concept
                              ? 'Generate a new mockup'
                              : 'Generate venue mockup'}
                        </button>
                      </div>
                      {mockupError && (
                        <p className="error" role="alert">
                          {mockupError}
                        </p>
                      )}
                      {concept && (
                        <div className="mockup-result">
                          <p role="status">
                            {concept.status === 'pending_review' && 'Waiting for florist review'}
                            {concept.status === 'changes_requested' && 'Your florist requested changes'}
                            {concept.status === 'approved' && 'Approved by your florist'}
                          </p>
                          {concept.placeholder && concept.status === 'pending_review' && (
                            <p className="fineprint">
                              The image service was unavailable, so this draft is only a placeholder and
                              cannot be approved. Ask for another concept to try again.
                            </p>
                          )}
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
                <div className="marketing-mosaic">
                  {MOSAIC_IMAGES.map(({ src, alt }) => (
                    <img key={src} src={src} alt={alt} loading="lazy" />
                  ))}
                </div>
              )}
              {session?.mode === 'live' && (
                <p className="fineprint">Generated concepts are inspiration for florist review.</p>
              )}
            </aside>
          </div>
        </div>
      </main>
    </>
  );
}
