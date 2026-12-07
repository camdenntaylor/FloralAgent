import { useMemo, useState, type FormEvent } from 'react';
import {
  approveProposal,
  createBrief,
  createMockup,
  createSession,
  getSession,
  rejectProposal,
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

export function Studio() {
  const [session, setSession] = useState<Session | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [selectedRefs, setSelectedRefs] = useState<string[]>([]);
  const [visionDraft, setVisionDraft] = useState<Vision>(emptyVision());
  const [paletteText, setPaletteText] = useState('');
  const [flowersText, setFlowersText] = useState('');
  const [briefLink, setBriefLink] = useState('');
  const [conceptNote, setConceptNote] = useState('');
  const [removedRefs, setRemovedRefs] = useState<Record<string, string[]>>({});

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
    setConceptNote('');
    try {
      if (approve) {
        const concept = await approveProposal(
          session.id,
          pendingProposal.proposal_id,
          keptReferences.map((source) => source.item_id),
        );
        setConceptNote(
          concept.placeholder
            ? 'The image service was unavailable, so this is a placeholder, not a real concept. You can ask for another.'
            : concept.label || 'AI concept — inspiration requiring florist review',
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
    if (!session || selectedRefs.length < 1) return;
    setBusy(true);
    setError('');
    setConceptNote('');
    try {
      const vision = visionForRequest();
      setVisionDraft(vision);
      const concept = await createMockup(session.id, {
        vision,
        reference_ids: selectedRefs,
        request_id: crypto.randomUUID(),
      });
      setSession({ ...session, concepts: [...(session.concepts || []), concept], vision });
      setConceptNote(
        concept.placeholder
          ? 'The image service was unavailable, so this is a placeholder, not a real concept.'
          : concept.label || 'AI concept — inspiration requiring florist review',
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Concept generation failed.');
    } finally {
      setBusy(false);
    }
  }

  async function sendVisionBrief() {
    if (!session) return;
    setBusy(true);
    setError('');
    try {
      setVisionDraft(visionForRequest());
      const brief = await createBrief(session.id, {
        client_name: session.intake.client_name,
        client_email: session.intake.client_email,
        approved: true,
      });
      setBriefLink(`/brief/${brief.share_token}`);
      setSession({ ...session, brief_share_token: brief.share_token });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not create vision brief.');
    } finally {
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
              Explore real portfolio pieces, shape a shared floral direction, and send a brief your florist can
              actually use.
            </p>
            <button type="button" className="hero-cta" onClick={scrollToStudio}>
              Start your vision →
            </button>
            <p className="hero-aside">
              <a href="/generate">Generate an arrangement image</a>
            </p>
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
                  Email for the brief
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
                  <div className="actions">
                    <button type="button" disabled={busy || selectedRefs.length < 1} onClick={generateConcept}>
                      {busy ? 'Working…' : 'Generate my concept'}
                    </button>
                    <button type="button" className="secondary" disabled={busy} onClick={sendVisionBrief}>
                      Send vision brief
                    </button>
                  </div>
                )}
                {conceptNote && <p className="fineprint">{conceptNote}</p>}
                {briefLink && (
                  <p className="fineprint">
                    Brief ready:{' '}
                    <a href={briefLink} target="_blank" rel="noreferrer">
                      Open share page
                    </a>
                  </p>
                )}

                {!!session.concepts?.length && (
                  <>
                    <h3 className="subhead">AI concepts</h3>
                    <div className="source-grid">
                      {session.concepts.map((concept) => (
                        <figure key={concept.concept_id}>
                          <img src={concept.display_url} alt="AI concept" />
                          <figcaption>
                            {concept.placeholder
                              ? 'Placeholder only: the image service was unavailable'
                              : 'AI concept — inspiration requiring florist review'}
                          </figcaption>
                        </figure>
                      ))}
                    </div>
                  </>
                )}
              </>
            ) : (
              <div className="placeholder">
                Your inspiration starts here.
                <p>Approved portfolio photos and saved concepts appear once you begin.</p>
                <div className="marketing-mosaic" aria-hidden="true">
                  {MOSAIC_IMAGES.map((src) => (
                    <img key={src} src={src} alt="" />
                  ))}
                </div>
              </div>
            )}
            <p className="fineprint">
              Generated concepts are inspiration for florist review, never an exact product promise.
            </p>
          </aside>
        </div>
      </div>
    </>
  );
}
