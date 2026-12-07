import { useState, type FormEvent } from 'react';
import {
  fetchConceptReview, fetchPendingMockupReviews, reviewConcept,
  type ConceptReview, type PendingMockupReview,
} from './api';

export function FloristReview() {
  const [key, setKey] = useState('');
  const [queue, setQueue] = useState<PendingMockupReview[] | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [review, setReview] = useState<ConceptReview | null>(null);
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function loadQueue() {
    setSessionId(null);
    setReview(null);
    setBusy(true);
    setError('');
    try {
      setQueue(await fetchPendingMockupReviews(key.trim()));
    } catch (cause) {
      setQueue(null);
      setError(cause instanceof Error ? cause.message : 'Unable to load pending mockups.');
    } finally {
      setBusy(false);
    }
  }

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void loadQueue();
  }

  function signOut() {
    setKey('');
    setQueue(null);
    setSessionId(null);
    setReview(null);
    setNote('');
    setError('');
  }

  async function openReview(id: string) {
    setBusy(true);
    setError('');
    try {
      const next = await fetchConceptReview(id, key.trim());
      setSessionId(id);
      setReview(next);
      setNote(next.concept.review_note);
    } catch (cause) {
      setSessionId(null);
      setReview(null);
      setError(cause instanceof Error ? cause.message : 'Unable to load the mockup.');
    } finally {
      setBusy(false);
    }
  }

  async function decide(decision: 'approved' | 'changes_requested') {
    if (!review || !sessionId) return;
    setBusy(true);
    setError('');
    try {
      const concept = await reviewConcept(sessionId, review.concept.concept_id, key.trim(), decision, note);
      setReview({ ...review, concept });
      setQueue((current) => current?.filter((item) => item.session_id !== sessionId) ?? null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save the decision.');
    } finally {
      setBusy(false);
    }
  }

  const vision = review?.concept.vision;
  return (
    <main className="brief-body florist-review">
      <section className="brief-card">
        <h1>Florist review</h1>
        {queue === null ? (
          <form onSubmit={signIn} className="vision-fields">
            <label>
              Florist review key
              <input type="password" required value={key} autoComplete="off" disabled={busy}
                onChange={(event) => {
                  setKey(event.target.value);
                  setError('');
                }}
              />
            </label>
            <button disabled={busy || !key.trim()}>Sign in</button>
          </form>
        ) : (
          <div className="actions">
            {review ? (
              <>
                <button type="button" disabled={busy} onClick={loadQueue}>Back to pending mockups</button>
                <button type="button" className="secondary" disabled={busy}
                  onClick={() => sessionId && openReview(sessionId)}>Reload mockup</button>
              </>
            ) : (
              <button type="button" disabled={busy} onClick={loadQueue}>Refresh queue</button>
            )}
            <button type="button" className="secondary" disabled={busy} onClick={signOut}>Sign out</button>
          </div>
        )}
        {error && !review && <p role="alert" className="error">{error}</p>}
      </section>
      {queue !== null && !review && (
        <section className="brief-card" aria-busy={busy}>
          <h2>Pending mockups</h2>
          {queue.length ? (
            <ul className="review-queue">
              {queue.map((item) => (
                <li key={item.session_id}>
                  <div>
                    <strong>{item.client_name || 'Unnamed client'}</strong>
                    {item.venue && <div>{item.venue}</div>}
                    <time dateTime={item.submitted_at} className="fineprint">
                      {new Date(item.submitted_at).toLocaleString()}
                    </time>
                  </div>
                  <button type="button" disabled={busy} onClick={() => openReview(item.session_id)}
                    aria-label={`Review mockup for ${item.client_name || item.venue || 'unnamed client'}`}>
                    Review mockup
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p>No mockups are waiting for review.</p>
          )}
        </section>
      )}
      {review && vision && (
        <>
          <section className="brief-card">
            <div className="review-images">
              {review.venue_photo_url && (
                <figure>
                  <img src={review.venue_photo_url} alt="Original venue photo" />
                  <figcaption>Original venue photo</figcaption>
                </figure>
              )}
              <figure>
                <img src={review.draft_url} alt="Generated floral mockup" />
                <figcaption>{review.placeholder ? 'Placeholder image' : 'Generated floral mockup'}</figcaption>
              </figure>
            </div>
            <h2>Client preferences</h2>
            <dl className="brief-meta">
              <div><dt>Setting</dt><dd>{vision.venue || 'Unspecified'}</dd></div>
              <div><dt>Mood</dt><dd>{vision.mood || 'Unspecified'}</dd></div>
              <div><dt>Arrangement</dt><dd>{vision.arrangement || 'Unspecified'}</dd></div>
              <div><dt>Palette</dt><dd>{vision.palette.join(', ') || 'Unspecified'}</dd></div>
              <div><dt>Flowers</dt><dd>{vision.flowers.join(', ') || 'Unspecified'}</dd></div>
            </dl>
            <h2>Selected portfolio references</h2>
            <div className="source-grid">
              {review.references.map((reference) => (
                <figure key={reference.item_id}>
                  <img src={reference.display_url} alt={reference.caption || 'Portfolio reference'} />
                  <figcaption>{reference.caption}</figcaption>
                </figure>
              ))}
            </div>
          </section>
          <section className="brief-card">
            <h2>Review decision</h2>
            {review.concept.status === 'pending_review' ? (
              <>
                <label>
                  Note to client (optional)
                  <textarea value={note} onChange={(event) => setNote(event.target.value)}
                    maxLength={1000} disabled={busy} />
                </label>
                <div className="actions">
                  <button type="button" disabled={busy || review.placeholder} onClick={() => decide('approved')}>
                    Approve and release
                  </button>
                  <button type="button" className="secondary" disabled={busy}
                    onClick={() => decide('changes_requested')}>
                    Request changes
                  </button>
                </div>
              </>
            ) : (
              <>
                <p role="status">
                  {review.concept.status === 'approved' ? 'Approved and released to the client.' : 'Changes requested.'}
                </p>
                {review.concept.review_note && <p>{review.concept.review_note}</p>}
              </>
            )}
            {error && <p role="alert" className="error">{error}</p>}
          </section>
        </>
      )}
    </main>
  );
}
