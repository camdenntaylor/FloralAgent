import { useEffect, useState } from "react";
import { fetchBrief, type BriefDisplay } from "./api";
import { BrandHeader } from "./BrandHeader";

export function BriefPage({ token }: { token: string }) {
  const [brief, setBrief] = useState<BriefDisplay | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    fetchBrief(token)
      .then((data) => {
        if (!cancelled) setBrief(data);
      })
      .catch((cause) => {
        if (!cancelled)
          setError(cause instanceof Error ? cause.message : "Brief not found.");
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  if (error) {
    return (
      <>
        <BrandHeader />
        <main className="brief-body brief-status">
          <div className="brief-card">
            <p className="error" role="alert">
              {error}
            </p>
            <a href="/">Return to Vision Studio</a>
          </div>
        </main>
      </>
    );
  }

  if (!brief) {
    return (
      <>
        <BrandHeader />
        <main className="brief-body brief-status">
          <div className="brief-card" role="status">
            Loading vision brief…
          </div>
        </main>
      </>
    );
  }

  return (
    <>
      <BrandHeader />
      <main className="brief-body">
        <header className="brief-hero">
          <h1>Vision brief for {brief.client_name || "your celebration"}</h1>
          <p>Floral inspiration for your florist to review.</p>
        </header>
        <section className="brief-card">
          <h2>Style snapshot</h2>
          <dl className="brief-meta">
            <div>
              <dt>Setting</dt>
              <dd>{brief.vision.venue || "—"}</dd>
            </div>
            <div>
              <dt>Mood</dt>
              <dd>{brief.vision.mood || "—"}</dd>
            </div>
            <div>
              <dt>Arrangement focus</dt>
              <dd>{brief.vision.arrangement || "—"}</dd>
            </div>
            <div>
              <dt>Wedding date</dt>
              <dd>{brief.wedding_date || "TBD"}</dd>
            </div>
            <div>
              <dt>Color Palette</dt>
              <dd>{brief.vision.palette.join(", ") || "—"}</dd>
            </div>
            <div>
              <dt>Flowers</dt>
              <dd>{brief.vision.flowers.join(", ") || "—"}</dd>
            </div>
          </dl>
          <div className="brief-actions">
            <a className="primary-link" href={brief.pdf_path} download>
              Download PDF
            </a>
            <a className="secondary" href="/">
              Back to studio
            </a>
          </div>
        </section>

        {!!brief.references.length && (
          <section className="brief-card">
            <h2>Portfolio references</h2>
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
            <h2>AI inspiration</h2>
            <div className="source-grid">
              {brief.concepts.map((concept) => (
                <figure key={concept.concept_id}>
                  <img
                    src={concept.display_url ?? undefined}
                    alt="Approved floral mockup"
                  />
                  <figcaption>
                    AI-generated concept approved by the florist
                  </figcaption>
                </figure>
              ))}
            </div>
          </section>
        )}

        <section className="brief-card">
          <h2>Notes</h2>
          <div className="brief-notes">{brief.summary_markdown}</div>
          <p className="fineprint">{brief.disclaimer}</p>
        </section>
      </main>
    </>
  );
}
