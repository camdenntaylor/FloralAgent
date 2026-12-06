import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BriefPage } from './BriefPage';
import { FloristReview } from './FloristReview';
import { Studio } from './Studio';
import './style.css';

function App() {
  const path = window.location.pathname.replace(/\/+$/, '') || '/';
  const briefMatch = path.match(/^\/brief\/([^/]+)$/);
  if (briefMatch) return <BriefPage token={decodeURIComponent(briefMatch[1])} />;
  if (path === '/florist/review') return <FloristReview />;
  return <Studio />;
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
