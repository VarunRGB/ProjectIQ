import { useEffect, useState } from 'react';
import { NavLink, Route, Routes, useLocation } from 'react-router-dom';
import { backend, type BackendCapabilities } from './api';
import EvaluationsList from './features/evaluations/EvaluationsList';
import NewEvaluation from './features/configure/NewEvaluation';
import RubricLibrary from './features/configure/RubricLibrary';
import RunProgress from './features/run/RunProgress';
import ResultsPage from './features/results/ResultsPage';
import ReportPage from './features/report/ReportPage';

function Mark() {
  return (
    <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" rx="7" fill="#2c3d6e" />
      <path d="M9 23V9h7.2a4.6 4.6 0 0 1 0 9.2H9" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinejoin="round" />
      <circle cx="23.2" cy="22.6" r="2.6" fill="#33b39b" />
    </svg>
  );
}

/** Simple line icons (list, plus, document) so the menu reads like other apps. */
function Icon({ d }: { d: string }) {
  return <svg className="nav-ico" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d={d} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>;
}

export default function App() {
  const loc = useLocation();
  const [caps, setCaps] = useState<BackendCapabilities | null>(null);
  // Sidebar starts collapsed (icons only) to leave room for content; the choice is remembered.
  const [open, setOpen] = useState(() => { try { return localStorage.getItem('projectiq.sidebar') === 'open'; } catch { return false; } });
  const toggle = () => setOpen((o) => { try { localStorage.setItem('projectiq.sidebar', o ? 'closed' : 'open'); } catch { /* storage blocked */ } return !o; });
  useEffect(() => { backend.capabilities().then(setCaps); }, []);
  if (/^\/evaluations\/[^/]+\/report/.test(loc.pathname)) {
    return <Routes><Route path="/evaluations/:id/report" element={<ReportPage />} /></Routes>;
  }
  return (
    <div className={`shell ${open ? '' : 'rail-collapsed'}`}>
      <aside className="rail">
        <button className="rail-toggle" onClick={toggle} aria-expanded={open} aria-label={open ? 'Collapse menu' : 'Expand menu'} title={open ? 'Collapse menu' : 'Expand menu'}>
          <Icon d={open ? 'M15 6l-6 6 6 6' : 'M9 6l6 6-6 6'} />
        </button>
        <NavLink to="/" className="brand" end>
          <Mark />
          <span className="brand-name">ProjectIQ<span className="brand-sub">Project evaluation for faculty</span></span>
        </NavLink>
        <nav aria-label="Main">
          <NavLink to="/" end title="Evaluations"><Icon d="M4 6h16M4 12h16M4 18h10" /><span className="nav-label">Evaluations</span></NavLink>
          <NavLink to="/new" title="New evaluation"><Icon d="M12 5v14M5 12h14" /><span className="nav-label">New evaluation</span></NavLink>
          <NavLink to="/rubrics" title="Rubric templates"><Icon d="M5 4h11l3 3v13H5zM9 10h6M9 14h6M9 18h3" /><span className="nav-label">Rubric templates</span></NavLink>
        </nav>
        {caps && (
          <div className="rail-foot">
            <strong>{caps.kind === 'mock' ? 'Demo data' : 'Local backend'}</strong>
            {caps.name}
          </div>
        )}
      </aside>
      <main className="main" id="main">
        <Routes>
          <Route path="/" element={<EvaluationsList caps={caps} />} />
          <Route path="/new" element={<NewEvaluation caps={caps} />} />
          <Route path="/rubrics" element={<RubricLibrary />} />
          <Route path="/runs/:runId" element={<RunProgress />} />
          <Route path="/evaluations/:id" element={<ResultsPage caps={caps} />} />
          <Route path="/evaluations/:id/:tab" element={<ResultsPage caps={caps} />} />
          <Route path="*" element={<div className="page"><h1>Page not found</h1></div>} />
        </Routes>
      </main>
    </div>
  );
}
