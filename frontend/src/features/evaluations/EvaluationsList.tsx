import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { backend, type BackendCapabilities, type EvaluationSummary } from '../../api';
import { Badge, Callout, Empty, Spinner, Tip, fmtDate } from '../../components/ui';
import { WORKFLOW_STATUS } from '../../lib/labels';
import { fmtPoints } from '../../lib/viewModel';
import { filterEvaluations, type QueueFilter } from '../../lib/facultyExperience';

function GradeCell({ e }: { e: EvaluationSummary }) {
  if (e.reviewed_points !== null) return <div className="mini-grade ink">{fmtPoints(e.reviewed_points)}<span className="muted small"> / {fmtPoints(e.max_points)}</span><div className="tiny c-muted" style={{ fontFamily: 'var(--sans)', fontWeight: 600 }}>Approved</div></div>;
  if (e.proposed_points !== null) return <div className="mini-grade pencil">{fmtPoints(e.proposed_points)}<span className="muted small"> / {fmtPoints(e.max_points)}</span><div className="tiny" style={{ fontFamily: 'var(--sans)', fontWeight: 600 }}>AI proposed</div></div>;
  return <div className="mini-grade withheld">Grade withheld<div className="tiny c-muted">{e.assessed_weight_percent}% assessed</div></div>;
}

/** A short first-visit guide. Hidden for good once dismissed. */
function HowItWorks() {
  const KEY = 'projectiq.howitworks.hidden';
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(KEY) === '1'; } catch { return false; } });
  if (hidden) return null;
  const close = () => { setHidden(true); try { localStorage.setItem(KEY, '1'); } catch { /* storage blocked */ } };
  return (
    <section className="howto" aria-label="How ProjectIQ works">
      <ol>
        <li><strong>Upload</strong><span>Add the student report, and the code repository if there is one.</span></li>
        <li><strong>Automatic checks</strong><span>ProjectIQ checks format, references, similarity and the code, and proposes marks.</span></li>
        <li><strong>You decide</strong><span>Approve or change each proposed mark. Nothing is final until you approve it.</span></li>
      </ol>
      <button className="btn ghost" onClick={close} aria-label="Hide this guide">Got it</button>
    </section>
  );
}

export default function EvaluationsList({ caps }: { caps: BackendCapabilities | null }) {
  const [rows, setRows] = useState<EvaluationSummary[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<QueueFilter>('ALL');
  const load = () => { setErr(null); backend.listEvaluations().then(setRows).catch((e) => setErr(String(e.message || e))); };
  useEffect(load, []);
  const needs = rows?.filter((r) => r.assessment_status !== 'TEACHER_REVIEWED').length ?? 0;
  const visible = filterEvaluations(rows ?? [], query, filter);
  const queue: {id: QueueFilter; label: string; count: number}[] = [{id:'ALL',label:'All evaluations',count:rows?.length ?? 0},{id:'REVIEW',label:'Needs review',count:needs},{id:'APPROVED',label:'Approved',count:(rows?.length ?? 0)-needs}];
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Evaluations</h1>
          <p>{rows ? (needs ? `${needs} of ${rows.length} evaluations still need your review before their marks are final.` : 'Every evaluation has been reviewed.') : 'Loading evaluations…'}</p>
        </div>
        <Link to="/new" className="btn primary">New evaluation</Link>
      </div>
      {caps?.kind === 'mock' && (
        <div className="banner"><strong>Demo data.</strong> Sample projects to try things out. Your approvals are saved in this browser only.</div>
      )}
      <HowItWorks />
      {!rows && !err && <Spinner label="Loading evaluations…" />}
      {err && (
        <Callout tone="bad" title="Evaluations could not be loaded">
          {/fetch|network/i.test(err) ? 'The ProjectIQ backend did not answer. Check that the bridge is running in its terminal, then try again.' : err}
          <div className="mt"><button className="btn" onClick={load}>Try again</button></div>
        </Callout>
      )}
      {rows && <><div className="f3-queue" role="group" aria-label="Filter evaluations">{queue.map(q => <button key={q.id} aria-pressed={filter===q.id} onClick={()=>setFilter(q.id)}><strong>{q.count}</strong><span>{q.label}</span></button>)}</div>
        <div className="f3-search"><label><span className="small muted">Search evaluations</span><input className="in" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Project, submission ID, student or course" /></label>{(query||filter!=='ALL') && <span className="small muted" aria-live="polite">{visible.length} of {rows.length} shown</span>}{(query||filter!=='ALL')&&<button className="btn sm" onClick={()=>{setQuery('');setFilter('ALL')}}>Clear filters</button>}</div></>}
      <div className="panel" style={{ padding: 0 }}>
        <div className="eval-row f3-list-head" style={{ paddingTop: 10, paddingBottom: 10, background: 'var(--surface-2)', borderTopLeftRadius: 14, borderTopRightRadius: 14 }}>
          <span className="small muted">Project and students</span><span className="small muted">Status</span><span className="small muted" style={{ textAlign: 'right' }}>Grade</span>
        </div>
        {rows && !rows.length && <Empty title="No evaluations yet">Start one from <Link to="/new">New evaluation</Link>.</Empty>}
        {rows && rows.length>0 && !visible.length && <Empty title="No matching evaluations">Try a different search or clear the filters.</Empty>}
        {visible.map((e) => {
          const ws = WORKFLOW_STATUS[e.workflow_status] ?? { label: e.workflow_status, tone: 'muted', explain: '' };
          const reviewed = e.assessment_status === 'TEACHER_REVIEWED';
          return (
            <Link key={e.id} to={`/evaluations/${e.id}`} className="eval-row">
              <div>
                <h3 style={{ fontSize: 16.5 }}>{e.title}</h3>
                <div className="small muted">{e.students.join(', ') || 'Students not recorded'}{e.course ? `, ${e.course}` : ''}</div>
                <div className="small c-muted">{fmtDate(e.evaluated_utc)}{!e.has_repository && ', report only'}</div>
              </div>
              <div className="stack" style={{ gap: 6 }}>
                <span>{reviewed ? <Badge tone="ink">Marks approved</Badge> : <Tip text={ws.explain}><Badge tone={ws.tone}>{ws.label}</Badge></Tip>}</span>
                {!reviewed && <span className="small muted">{e.reviewed_weight_percent ? `${e.reviewed_weight_percent}% approved` : 'Not reviewed yet'}</span>}
              </div>
              <GradeCell e={e} />
            </Link>
          );
        })}
      </div>
    </div>
  );
}
