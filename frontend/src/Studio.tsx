import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  createSession,
  fetchMockupStatus,
  sendMessage,
  submitVisionBoard,
  updateVisionBoard,
  type PortfolioMatch,
  type Session,
  type VisionBoardUpdate,
} from "./api";
import { BrandHeader } from "./BrandHeader";
import { HERO_IMAGE, MOSAIC_IMAGES } from "./marketing";
import { formatPriceRange, VisionBoardEditor, VisionDetails } from "./VisionDetails";

export function Studio() {
  const [session, setSession] = useState<Session | null>(null);
  const [message, setMessage] = useState("");
  const [pendingMessage, setPendingMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [selectedReferenceIds, setSelectedReferenceIds] = useState<string[]>(
    [],
  );
  const [submittingBoard, setSubmittingBoard] = useState(false);
  const [pinterestUrl, setPinterestUrl] = useState("");
  const [additionalDetails, setAdditionalDetails] = useState("");
  const [submissionError, setSubmissionError] = useState("");
  const [editingBoard, setEditingBoard] = useState(false);
  const [boardError, setBoardError] = useState("");
  const submissionRequest = useRef<{ snapshot: string; id: string } | null>(
    null,
  );
  const messagesRef = useRef<HTMLDivElement>(null);
  const messages = session?.messages;
  const concept = session?.concepts[0];
  const sessionId = session?.id;
  const conceptId = concept?.concept_id;
  const reviewStatus = concept?.status;
  const waitingForReview =
    reviewStatus === "pending_review" && !concept?.placeholder;
  const completeVision = Boolean(
    session?.vision.palette.length && session.vision.arrangement.trim(),
  );
  const visionItems = session?.vision.needed_items;
  const neededItems =
    visionItems && Object.keys(visionItems).length
      ? visionItems
      : (session?.intake.needed_items ?? {});

  // While a mockup waits for the florist, check for a decision every few seconds.
  useEffect(() => {
    if (!sessionId || reviewStatus !== "pending_review") return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const updated = await fetchMockupStatus(sessionId);
        if (cancelled) return;
        setSession((current) =>
          current?.id === sessionId &&
          current.concepts[0]?.concept_id === conceptId &&
          current.concepts[0]?.status === "pending_review"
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

  function scrollToStudio() {
    document
      .getElementById("studio")
      ?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const draft = message.trim();
    if (session && (busy || !draft)) return;

    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      if (session) {
        setPendingMessage(draft);
        setSession(await sendMessage(session.id, draft));
        setMessage("");
      } else {
        const next = await createSession({
          venue_type: String(form.get("venue")),
          wedding_date: String(form.get("date")) || null,
          budget_range: String(form.get("budget")),
          needed_items: {},
          client_name: String(form.get("name") || ""),
          client_email: String(form.get("email") || ""),
        });
        setSession(next);
        window.setTimeout(scrollToStudio, 80);
      }
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Unable to reach the API. Start npm run dev:api.",
      );
    } finally {
      setPendingMessage("");
      setBusy(false);
    }
  }

  function referenceButton(itemId: string) {
    const selected = selectedReferenceIds.includes(itemId);
    return (
      <button
        type="button"
        className="ghost reference-toggle"
        aria-pressed={selected}
        disabled={busy || (!selected && selectedReferenceIds.length >= 3)}
        onClick={() =>
          setSelectedReferenceIds(
            selected
              ? selectedReferenceIds.filter((id) => id !== itemId)
              : [...selectedReferenceIds, itemId],
          )
        }
      >
        Use as reference
      </button>
    );
  }

  async function saveBoard(board: VisionBoardUpdate) {
    if (!session || busy) return;
    setBusy(true);
    setBoardError("");
    try {
      setSession(await updateVisionBoard(session.id, board));
      setEditingBoard(false);
    } catch (cause) {
      setBoardError(cause instanceof Error ? cause.message : "Could not save your vision board.");
    } finally {
      setBusy(false);
    }
  }

  async function submitBoard(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (
      !session ||
      busy ||
      editingBoard ||
      waitingForReview ||
      !completeVision ||
      !selectedReferenceIds.length
    )
      return;
    const context = {
      pinterest_url: pinterestUrl.trim() || null,
      additional_details: additionalDetails.trim(),
    };
    const snapshot = JSON.stringify([
      session.id,
      session.vision,
      session.intake.wedding_date,
      session.intake.budget_range,
      selectedReferenceIds,
      context,
    ]);
    if (submissionRequest.current?.snapshot !== snapshot) {
      submissionRequest.current = { snapshot, id: crypto.randomUUID() };
    }
    setBusy(true);
    setSubmittingBoard(true);
    setSubmissionError("");
    try {
      const submitted = await submitVisionBoard(
        session.id,
        submissionRequest.current.id,
        selectedReferenceIds,
        context,
      );
      setSession((current) =>
        current?.id === session.id
          ? { ...current, concepts: [submitted] }
          : current,
      );
      submissionRequest.current = null;
    } catch (cause) {
      setSubmissionError(
        cause instanceof Error
          ? cause.message
          : "Could not submit your vision board.",
      );
    } finally {
      setSubmittingBoard(false);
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
                Explore real arrangements, find a palette you love, and bring
                your ideas together in a brief for your florist.
              </p>
              <a href="#studio" className="primary-link">
                Start your vision <span aria-hidden="true">↓</span>
              </a>
            </div>
            <div className="hero-visual">
              <img
                src={HERO_IMAGE}
                alt="A bridal bouquet of coral roses and colorful garden flowers"
              />
            </div>
          </section>
        )}

        <div className="studio" id="studio">
          {session && (
            <div className="studio-heading">
              <h1>Floral Vision Studio</h1>
              {session.mode === "demo" && (
                <span className="status-label">Demo mode</span>
              )}
            </div>
          )}

          <div className="workspace">
            <section
              className={session ? "panel chat-panel" : "panel"}
              aria-labelledby="conversation-title"
            >
              <h2 id="conversation-title">
                {session ? "Your conversation" : "Tell us about your day"}
              </h2>
              {!session ? (
                <form onSubmit={submit} className="intake-form">
                  <label>
                    Your name
                    <input name="name" placeholder="Alex" maxLength={200} />
                  </label>
                  <label>
                    Email
                    <input
                      name="email"
                      type="email"
                      placeholder="you@example.com"
                      maxLength={320}
                    />
                  </label>
                  <label className="form-wide">
                    Venue or setting
                    <input
                      name="venue"
                      placeholder="An outdoor garden, a ballroom…"
                      required
                      maxLength={200}
                    />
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
                  <button disabled={busy} className="form-wide">
                    {busy ? "Starting…" : "Open the studio →"}
                  </button>
                </form>
              ) : (
                <>
                  <div
                    className="messages"
                    ref={messagesRef}
                    role="log"
                    aria-labelledby="conversation-title"
                    tabIndex={0}
                  >
                    <p className="bubble assistant">
                      Welcome! Tell us about the colors, flowers, and feeling
                      you have in mind.
                    </p>
                    {session.messages.map((entry, index) => (
                      <div key={index} className={`bubble ${entry.role}`}>
                        <p>{entry.content}</p>
                        {!!entry.sources?.length && (
                          <div className="source-grid">
                            {entry.sources.map((source) => (
                              <figure key={source.item_id}>
                                <img
                                  src={source.display_url}
                                  alt={source.caption}
                                />
                                <figcaption>{source.caption}</figcaption>
                                {referenceButton(source.item_id)}
                              </figure>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                    {pendingMessage && (
                      <p className="bubble user">{pendingMessage}</p>
                    )}
                  </div>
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
                      {pendingMessage ? "Thinking…" : "Send message →"}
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

            <aside
              className={session ? "panel" : "panel portfolio-preview"}
              aria-labelledby="board-title"
            >
              <h2 id="board-title">
                {session ? "Your vision board" : "From the portfolio"}
              </h2>
              {session ? (
                <>
                  {editingBoard ? (
                    <VisionBoardEditor
                      session={session}
                      busy={busy}
                      error={boardError}
                      onSave={saveBoard}
                      onCancel={() => setEditingBoard(false)}
                    />
                  ) : (
                    <>
                      <VisionDetails
                        vision={session.vision}
                        venueFallback={session.intake.venue_type}
                        details={{ ...session.intake, needed_items: neededItems }}
                      />
                      <button type="button" className="secondary" disabled={busy}
                        onClick={() => {
                          setBoardError("");
                          setEditingBoard(true);
                        }}>
                        Edit vision board
                      </button>
                    </>
                  )}
                  {session.mode === "live" && (
                    <p className="fineprint">
                      Use the chat to refine your vision and share any
                      quantities you know.
                    </p>
                  )}

                  {session.mode === "live" && (
                    <div className="submission-form submission-context">
                      <label>
                        Pinterest board URL (optional)
                        <input type="url" placeholder="https://www.pinterest.com/..."
                          form="vision-submission" value={pinterestUrl} maxLength={2083}
                          disabled={busy || waitingForReview}
                          onChange={(event) => setPinterestUrl(event.target.value)} />
                      </label>
                      <label>
                        Anything else you want your florist to know? (optional)
                        <textarea form="vision-submission" value={additionalDetails} maxLength={3000}
                          rows={4} disabled={busy || waitingForReview}
                          onChange={(event) => setAdditionalDetails(event.target.value)} />
                      </label>
                    </div>
                  )}

                  <h3 className="subhead">Portfolio references</h3>
                  {allSources.length ? (
                    <>
                      <p className="fineprint" role="status">
                        {selectedReferenceIds.length} of 3 photos selected
                      </p>
                      <p className="fineprint">
                        Choose the photos to share with your florist and use for
                        your concept.
                      </p>
                      <div className="source-grid">
                        {allSources.map((source) => (
                          <figure key={source.item_id}>
                            <img
                              src={source.display_url}
                              alt={source.caption}
                            />
                            <figcaption>{source.caption}</figcaption>
                            {referenceButton(source.item_id)}
                          </figure>
                        ))}
                      </div>
                    </>
                  ) : (
                    <div className="placeholder">
                      <p>
                        Ask about a color, flower, or style to find arrangements
                        for your board.
                      </p>
                      <div className="marketing-mosaic" aria-hidden="true">
                        {MOSAIC_IMAGES.map(({ src }) => (
                          <img key={src} src={src} alt="" />
                        ))}
                      </div>
                    </div>
                  )}

                  {session.mode === "live" && (
                    <section
                      className="mockup-result"
                      aria-labelledby="submission-title"
                    >
                      <h3 id="submission-title" className="subhead">
                        Florist review
                      </h3>
                      <p className="fineprint">
                        Your florist will receive this vision board, selected
                        photos, and the chat history up to the time you submit.
                        Once the florist
                        approves it, you’ll see the approved vision board, a
                        ballpark price estimate, and an AI-generated image to
                        help you visualize your flowers here.
                      </p>
                      {(!completeVision || !selectedReferenceIds.length) &&
                        !waitingForReview && (
                          <p className="fineprint">
                            Add a palette and arrangement focus, then select at
                            least one photo.
                          </p>
                        )}
                      {editingBoard && <p className="fineprint">Save your board edits before submitting.</p>}
                      <form id="vision-submission" className="submission-form" onSubmit={submitBoard}>
                        <button type="submit"
                          disabled={busy || editingBoard || waitingForReview || !completeVision || !selectedReferenceIds.length}>
                        {submittingBoard
                          ? "Submitting vision board…"
                          : "Submit vision board to florist for review"}
                        </button>
                      </form>
                      {submissionError && (
                        <p className="error" role="alert">
                          {submissionError}
                        </p>
                      )}
                    </section>
                  )}

                  {session.mode === "live" && concept && (
                    <section
                      className="mockup-result"
                      aria-labelledby="concept-title"
                    >
                      <h3 id="concept-title" className="subhead">
                        Floral concept
                      </h3>
                      <p role="status">
                        {concept.status === "pending_review" &&
                          "Waiting for florist review"}
                        {concept.status === "changes_requested" &&
                          "Your florist requested changes"}
                        {concept.status === "approved" &&
                          "Approved by your florist"}
                      </p>
                      {concept.placeholder &&
                        concept.status === "pending_review" && (
                          <p className="fineprint">
                            The image service was unavailable, so this draft is
                            only a placeholder and cannot be approved. Submit
                            your vision board again to retry.
                          </p>
                        )}
                      {concept.review_note && <p>{concept.review_note}</p>}
                      {concept.submitted_board && (
                        <details open>
                          <summary>Approved vision board</summary>
                          <VisionDetails
                            vision={concept.vision}
                            details={concept.submitted_board}
                          />
                          <div className="source-grid">
                            {allSources
                              .filter((photo) =>
                                concept.reference_ids.includes(photo.item_id),
                              )
                              .map((photo) => (
                                <figure key={photo.item_id}>
                                  <img
                                    src={photo.display_url}
                                    alt={photo.caption}
                                  />
                                  <figcaption>{photo.caption}</figcaption>
                                </figure>
                              ))}
                          </div>
                        </details>
                      )}
                      {concept.price_range && (
                        <>
                          <p>
                            <strong>Ballpark pricing</strong>{" "}
                            {formatPriceRange(concept.price_range)}
                          </p>
                          <p className="fineprint">
                            Your florist will confirm final pricing with you.
                          </p>
                        </>
                      )}
                      {concept.display_url && (
                        <figure>
                          <img
                            src={concept.display_url}
                            alt="Approved floral concept"
                          />
                          <figcaption>
                            AI-generated floral inspiration
                          </figcaption>
                        </figure>
                      )}
                    </section>
                  )}
                </>
              ) : (
                <div className="marketing-mosaic">
                  {MOSAIC_IMAGES.map(({ src, alt }) => (
                    <img key={src} src={src} alt={alt} loading="lazy" />
                  ))}
                </div>
              )}
              {session?.mode === "live" && (
                <p className="fineprint">
                  Generated concepts are inspiration for florist review.
                </p>
              )}
            </aside>
          </div>
        </div>
      </main>
    </>
  );
}
