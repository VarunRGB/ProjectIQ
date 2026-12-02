import { useEffect, useRef } from 'react';
import { Link, NavLink, useParams } from 'react-router-dom';
import type { BackendCapabilities } from '../../api';
import { Callout, Spinner } from '../../components/ui';
import { useEvaluation } from '../../lib/useEvaluation';
import Overview from './Overview';
import Grading from './Grading';
import ExecutionerTab from './ExecutionerTab';
import ResearchTab from './ResearchTab';
import IntegrityTab from './IntegrityTab';
import SummaryTab from './SummaryTab';
import EvidenceTab from './EvidenceTab';
import ActivityTab from './ActivityTab';
import FormatTab from './FormatTab';

export default function ResultsPage({ caps }: { caps: BackendCapabilities | null }) {
  const { id, tab = 'overview' } = useParams();
  const { rec, vm, error, setReview, reload } = useEvaluation(id);
  const tabsRef = useRef<HTMLElement>(null);
  // On narrow screens the tab row scrolls sideways; keep the current tab in view.
  useEffect(() => { tabsRef.current?.querySelector('a.active')?.scrollIntoView({ block: 'nearest', inline: 'center' }); }, [tab, rec]);
  if (error) return <div className="page"><Callout tone="bad" title="This evaluation could not be opened">{error}</Callout></div>;
  if (!rec || !vm) return <div className="page"><Spinner label="Loading evaluation…" /></div>;
  const r = rec.result;
  const sub = r.submission;
  const a = vm.assessment;
  const toReview = a.criteria.filter((c) => c.status !== 'EXCLUDED' && c.status !== 'TEACHER_REVIEWED').length;
  const base = `/evaluations/${id}`;
  const tabs: [string, string, number | null, boolean?][] = [
    ['overview', 'Overview', null],
    ['grading', 'Grading', toReview, toReview > 0],
    // Report-only submissions have no code to run, so the Executioner tab would only say so.
    ...(sub.repository_url || tab === 'executioner' ? [['executioner', 'Executioner', null] as [string, string, number | null]] : []),
    ['research', 'Research', null],
    ['integrity', 'Integrity', null],
    ['format', 'Format', null],
    ['summary', 'Summary', null],
    ['evidence', 'Evidence', rec.evidence?.items.length ?? null],
    ['activity', 'Activity', null],
  ];
  return (
    <div className="page">
      {rec.source === 'MOCK_FIXTURE' && (
        <div className="banner"><strong>Demo data.</strong> A sample project, not one of your uploads.</div>
      )}
      <div className="page-head">
        <div style={{ minWidth: 0 }}>
          <Link to="/" className="back-link">← Evaluations</Link>
          <h1>{sub.project_title} <span className="title-meta">({[...(rec.meta.students ?? []), sub.id].filter(Boolean).join(', ')})</span></h1>
          {rec.meta.evaluated_utc && <p className="muted">Evaluated: {new Date(rec.meta.evaluated_utc).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}</p>}
        </div>
        <div className="row">
          <Link className="btn" to={`${base}/report`} target="_blank">Open report</Link>
          {tab !== 'overview' && tab !== 'grading' && <Link className="btn primary" to={`${base}/grading`}>{toReview ? `Review ${toReview} criteria` : 'View grading'}</Link>}
        </div>
      </div>

      <nav className="tabs" aria-label="Evaluation sections" ref={tabsRef}>
        {tabs.map(([key, label, count, warn]) => (
          <NavLink key={key} to={key === 'overview' ? base : `${base}/${key}`} end className={() => (tab === key ? 'active' : '')}>
            {label}{count !== null && count > 0 && <span className={`tab-count ${warn ? 'warn' : ''}`}>{count}</span>}
          </NavLink>
        ))}
      </nav>

      {tab === 'overview' && <Overview vm={vm} base={base} />}
      {tab === 'grading' && <Grading vm={vm} setReview={setReview} caps={caps} reload={reload} />}
      {tab === 'executioner' && <ExecutionerTab vm={vm} />}
      {tab === 'research' && <ResearchTab vm={vm} />}
      {tab === 'integrity' && <IntegrityTab vm={vm} />}
      {tab === 'format' && <FormatTab f={r.ieee_format} />}
      {tab === 'summary' && <SummaryTab vm={vm} />}
      {tab === 'evidence' && <EvidenceTab vm={vm} />}
      {tab === 'activity' && <ActivityTab vm={vm} />}
    </div>
  );
}
