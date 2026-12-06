import { useEffect, useState } from 'react';
import { fetchBrief, type BriefDisplay } from './api';

export function BriefPage({ token }: { token: string }) {
  const [brief, setBrief] = useState<BriefDisplay | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    fetchBrief(token)
      .then((data) => {
        if (!cancelled) setBrief(data);
      })
      .catch((cause) => {
        if (!cancelled) setError(cause instanceof Error ? cause.message : 'Brief not found.');
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  if (error) {
    return (
      <div className="brief-page">
        <div className="brief-body">
          <div className="brief-card">
            <p className="error" role="alert">{error}</p>
            <a href="/">Return to Vision Studio</a>
          </div>
        </div>
      </div>
    );
  }

  if (!brief) {
    return (
      <div className="brief-page">
        <div className="brief-body">
          <div className="brief-card">Loading vision brief…</div>
        </div>
      </div>
    );
  }

  return (
    <div className="brief-page">
      <header className="brief-hero">
        <div className="brief-hero-media" aria-hidden="true" />
        <div className="brief-hero-inner">
          <span className="eyebrow" style={{ color: 'rgba(244,247,242,0.85)' }}>Meadow &amp; Stem</span>
          <h1>Vision brief for {brief.client_name || 'your celebration'}</h1>
          <p style={{ color: 'rgba(244,247,242,0.8)', maxWidth: '36rem', lineHeight: 1.6 }}>
            A shared floral direction for florist review — inspiration, not a product promise.
          </p>
        </div>
      </header>

      <div className="brief-body">
        <section className="brief-card">
          <span className="eyebrow">The vision</span>
          <h2>Style snapshot</h2>
          <dl className="brief-meta">
            <div>
              <dt>Setting</dt>
              <dd>{brief.vision.venue || '—'}</dd>
            </div>
            <div>
              <dt>Mood</dt>
              <dd>{brief.vision.mood || '—'}</dd>
            </div>
            <div>
              <dt>Arrangement focus</dt>
              <dd>{brief.vision.arrangement || '—'}</dd>
            </div>
            <div>
              <dt>Wedding date</dt>
              <dd>{brief.wedding_date || 'TBD'}</dd>
            </div>
            <div>
              <dt>Palette</dt>
              <dd>{brief.vision.palette.join(', ') || '—'}</dd>
            </div>
            <div>
              <dt>Flowers</dt>
              <dd>{brief.vision.flowers.join(', ') || '—'}</dd>
            </div>
          </dl>
          <div className="brief-actions">
            <a className="hero-cta" href={brief.pdf_path} download>
              Download PDF
            </a>
            <a className="secondary" href="/" style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center' }}>
              Back to studio
            </a>
          </div>
        </section>

        {!!brief.references.length && (
          <section className="brief-card">
            <span className="eyebrow">Portfolio references</span>
            <h2>Real studio work</h2>
            <div className="source-grid">
              {brief.references.map((item) => (
                <figure key={item.item_id}>
                  <img src={item.display_url} alt={item.caption} />
                  <figcaption>{item.caption}</figcaption>
                </figure>
              ))}
            </div>
          </section>
        )}

        {!!brief.concepts.length && (
          <section className="brief-card">
            <span className="eyebrow">Concepts</span>
            <h2>AI inspiration</h2>
            <div className="source-grid">
              {brief.concepts.map((concept) => (
                <figure key={concept.concept_id}>
                  <img src={concept.display_url ?? undefined} alt="Approved floral mockup" />
                  <figcaption>AI-generated concept approved by the florist</figcaption>
                </figure>
              ))}
            </div>
          </section>
        )}

        <section className="brief-card">
          <span className="eyebrow">Notes</span>
          <div className="fineprint" style={{ whiteSpace: 'pre-wrap' }}>
            {brief.summary_markdown}
          </div>
          <p className="fineprint">{brief.disclaimer}</p>
        </section>
      </div>
    </div>
  );
}
