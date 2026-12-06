import { useState, type FormEvent } from 'react';
import { generateImage } from './api';

export function GeneratePage() {
  const [prompt, setPrompt] = useState('A loose garden bouquet of pink roses and blue delphinium');
  const [imageUrl, setImageUrl] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = prompt.trim();
    if (!trimmed) return;
    setBusy(true);
    setError('');
    try {
      const result = await generateImage(trimmed);
      setImageUrl(result.data_url);
    } catch (cause) {
      setImageUrl('');
      setError(cause instanceof Error ? cause.message : 'Could not generate an image.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="generate-page">
      <header className="generate-hero">
        <a className="generate-back" href="/">
          ← Vision Studio
        </a>
        <p className="eyebrow">Try a picture</p>
        <h1>Generate an arrangement</h1>
        <p>
          Describe the flowers you want to see. This sends your words to Gemini Nano Banana and shows the image
          it returns.
        </p>
      </header>
      <section className="panel generate-panel">
        <form onSubmit={onSubmit}>
          <label>
            What should the arrangement look like?
            <textarea
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              maxLength={2000}
              required
            />
          </label>
          <button disabled={busy || !prompt.trim()}>{busy ? 'Generating…' : 'Generate image'}</button>
        </form>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        {imageUrl && (
          <figure className="generated-figure">
            <img src={imageUrl} alt="Generated floral arrangement" />
            <figcaption>Generated from your description. Not a photo of finished florist work.</figcaption>
          </figure>
        )}
      </section>
    </main>
  );
}
