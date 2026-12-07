import type { FormEvent } from 'react';
import type { PriceRange, Session, SubmissionDetails, Vision, VisionBoardUpdate } from './api';

const dollars = new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD', maximumFractionDigits: 0,
});

export function formatPriceRange({ low, high }: PriceRange): string {
  return low === high ? dollars.format(low) : `${dollars.format(low)}–${dollars.format(high)}`;
}

export function VisionDetails({ vision, details, venueFallback }: {
  vision: Vision;
  details?: SubmissionDetails | null;
  venueFallback?: string;
}) {
  const items = Object.entries(details?.needed_items ?? vision.needed_items ?? {});
  return (
    <dl className="brief-meta">
      <div><dt>Setting</dt><dd>{vision.venue || venueFallback || '—'}</dd></div>
      <div><dt>Mood</dt><dd>{vision.mood || '—'}</dd></div>
      <div><dt>Arrangement focus</dt><dd>{vision.arrangement || '—'}</dd></div>
      <div><dt>Palette</dt><dd>{vision.palette.join(', ') || '—'}</dd></div>
      <div><dt>Flowers</dt><dd>{vision.flowers.join(', ') || '—'}</dd></div>
      {details && (
        <>
          <div><dt>Wedding date</dt><dd>{details.wedding_date || 'To be determined'}</dd></div>
          <div><dt>Budget</dt><dd>{details.budget_range || 'Unspecified'}</dd></div>
        </>
      )}
      {items.length > 0 && (
        <div>
          <dt>Requested quantities</dt>
          <dd>{items.map(([name, count]) => `${count} × ${name}`).join(', ')}</dd>
        </div>
      )}
    </dl>
  );
}

export function VisionBoardEditor({ session, busy, error, onSave, onCancel }: {
  session: Session;
  busy: boolean;
  error: string;
  onSave: (board: VisionBoardUpdate) => void;
  onCancel: () => void;
}) {
  const { vision, intake } = session;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const field = (name: string) => String(form.get(name) ?? '').trim();
    const tags = (name: string) => field(name).split(',').map((tag) => tag.trim()).filter(Boolean);
    onSave({
      venue: field('venue'),
      mood: field('mood'),
      arrangement: field('arrangement'),
      palette: tags('palette'),
      flowers: tags('flowers'),
      wedding_date: field('wedding_date') || null,
      budget_range: field('budget_range'),
    });
  }

  return (
    <form className="vision-board-editor" onSubmit={submit}>
      <fieldset className="vision-fields" disabled={busy}>
        <label>
          Setting
          <input name="venue" defaultValue={vision.venue || intake.venue_type} required maxLength={200} />
        </label>
        <label>
          Mood
          <input name="mood" defaultValue={vision.mood} maxLength={500} />
        </label>
        <label>
          Arrangement focus
          <input name="arrangement" defaultValue={vision.arrangement} maxLength={500} />
        </label>
        <label>
          Palette (comma separated)
          <input name="palette" defaultValue={vision.palette.join(', ')} maxLength={3000} />
        </label>
        <label>
          Flowers (comma separated)
          <input name="flowers" defaultValue={vision.flowers.join(', ')} maxLength={3000} />
        </label>
        <label>
          Wedding date
          <input name="wedding_date" type="date" defaultValue={intake.wedding_date ?? ''} />
        </label>
        <label>
          Budget
          <input name="budget_range" defaultValue={intake.budget_range} maxLength={100} />
        </label>
      </fieldset>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions">
        <button type="submit" disabled={busy}>Save changes</button>
        <button type="button" className="secondary" disabled={busy} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
