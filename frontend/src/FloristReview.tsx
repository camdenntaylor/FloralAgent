import { useState, type FormEvent } from 'react';
import {
  fetchConceptReview, fetchPendingMockupReviews, reviewConcept,
  type ConceptReview, type PendingMockupReview,
} from './api';
import { formatPriceRange, VisionDetails } from './VisionDetails';

export function FloristReview() {
  const [key, setKey] = useState('');
  const [queue, setQueue] = useState<PendingMockupReview[] | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [review, setReview] = useState<ConceptReview | null>(null);
  const [note, setNote] = useState('');
  const [lowPrice, setLowPrice] = useState('');
  const [highPrice, setHighPrice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const priceRange = { low: Number(lowPrice), high: Number(highPrice) };
  const validPriceRange = Number.isInteger(priceRange.low) && Number.isInteger(priceRange.high)
    && priceRange.low >= 1 && priceRange.high >= priceRange.low && priceRange.high <= 1_000_000_000;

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
      const pricing = next.concept.price_range ??
        (next.draft_estimate?.unpriced.length ? null : next.draft_estimate?.range);
      setLowPrice(pricing ? String(pricing.low) : '');
      setHighPrice(pricing ? String(pricing.high) : '');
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
    const approvingBoard = decision === 'approved' && Boolean(review.submitted_board);
    if (approvingBoard && !validPriceRange) return;
    setBusy(true);
    setError('');
    try {
      const concept = await reviewConcept(
        sessionId, review.concept.concept_id, key.trim(), decision, note,
        approvingBoard ? priceRange : undefined,
      );
      setReview({ ...review, concept });
      setQueue((current) => current?.filter((item) => item.session_id !== sessionId) ?? null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to save the decision.');
    } finally {
      setBusy(false);
    }
  }

  const vision = review?.concept.vision;
  const context = review?.submitted_board?.context;
  const chatHistory = review?.submitted_board?.chat_history;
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
                <button type="button" disabled={busy} onClick={loadQueue}>Back to review queue</button>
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
            <h2>Submitted vision board</h2>
            <VisionDetails vision={vision} details={review.submitted_board} />
            {context?.pinterest_url && (
              <p><a href={context.pinterest_url} target="_blank" rel="noreferrer">Open client’s Pinterest board</a></p>
            )}
            {context?.additional_details && (
              <>
                <h3>Additional details from the client</h3>
                <p className="submitted-note">{context.additional_details}</p>
              </>
            )}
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
          {!!chatHistory?.length && (
            <section className="brief-card">
              <details>
                <summary>Client chat history ({chatHistory.length} messages)</summary>
                <ol className="submitted-chat">
                  {chatHistory.map((message, index) => (
                    <li key={index}>
                      <strong>{message.role === 'user' ? 'Client' : 'Assistant'}</strong>
                      <p>{message.content}</p>
                    </li>
                  ))}
                </ol>
              </details>
            </section>
          )}
          {review.draft_estimate && (
            <section className="brief-card">
              <h2>Ballpark pricing</h2>
              <p className="fineprint">
                The benchmark covers the floral pieces listed below. Delivery, setup, and tax are excluded.
                Set a range you are comfortable sharing with the client.
                {' '}<a href={review.draft_estimate.source_url} target="_blank" rel="noreferrer">Pricing benchmark</a>
              </p>
              {review.draft_estimate.assumed_quantity && (
                <p className="fineprint">The benchmark assumes one piece because the client gave no quantities.</p>
              )}
              {review.draft_estimate.lines.length > 0 && (
                <ul>
                  {review.draft_estimate.lines.map((line, index) => (
                    <li key={index}>{line.quantity} × {line.label} · {formatPriceRange(line)}</li>
                  ))}
                </ul>
              )}
              {review.draft_estimate.unpriced.length > 0 && (
                <p>Include these unpriced items in your estimate before release. {review.draft_estimate.unpriced.join(', ')}.</p>
              )}
              {review.concept.status === 'pending_review' ? (
                <div className="vision-fields">
                  <label>
                    Low estimate (USD)
                    <input type="number" min="1" step="1" value={lowPrice} disabled={busy}
                      onChange={(event) => setLowPrice(event.target.value)} />
                  </label>
                  <label>
                    High estimate (USD)
                    <input type="number" min="1" step="1" value={highPrice} disabled={busy}
                      onChange={(event) => setHighPrice(event.target.value)} />
                  </label>
                  {!validPriceRange && (
                    <p className="fineprint">Enter valid dollar amounts with the high estimate at or above the low estimate.</p>
                  )}
                </div>
              ) : review.concept.price_range && (
                <p><strong>Released estimate</strong> {formatPriceRange(review.concept.price_range)}</p>
              )}
            </section>
          )}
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
                  <button type="button"
                    disabled={busy || review.placeholder || (Boolean(review.submitted_board) && !validPriceRange)}
                    onClick={() => decide('approved')}>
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
