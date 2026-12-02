import { Link } from 'react-router-dom';
import type { AgentName } from '../../api/types';
import { CoverageMeter, GradeHeadline, LedgerBar } from '../../components/Ledger';
import { Ring, toneFor, toneForRisk } from '../../components/Visuals';
import { FormatSummary } from './FormatTab';
import { FunctionalOverview } from './FunctionalEvidence';
import { AgentStatusBadge, Badge, More, ProvenanceBadge, Tip } from '../../components/ui';
import { AGENT_INFO, humanize } from '../../lib/labels';
import { pct, type ViewModel } from '../../lib/viewModel';

export interface AttentionItem { tone: 'warn' | 'bad' | 'info' | 'muted'; text: string; to: string; action: string }

export function attentionItems(vm: ViewModel, base: string): AttentionItem[] {
  const a = vm.assessment; const out: AttentionItem[] = [];
  const un = a.criteria.filter((c) => c.status === 'UNASSESSED');
  if (un.length) out.push({ tone: 'warn', text: `${un.length} ${un.length === 1 ? 'criterion needs' : 'criteria need'} a mark from you.`, to: `${base}/grading?criterion=${un[0].id}`, action: 'Assess now' });
  const prop = a.criteria.filter((c) => c.status === 'PROPOSED' || c.status === 'OBJECTIVE_PROVISIONAL');
  if (prop.length) out.push({ tone: 'info', text: `${prop.length} proposed mark${prop.length > 1 ? 's are' : ' is'} waiting for your approval.`, to: `${base}/grading`, action: 'Review marks' });
  for (const f of vm.rec.result.agent_failures) out.push({ tone: 'bad', text: `The ${AGENT_INFO[f].name} check did not finish. Related marks are left for you.`, to: `${base}/${f === 'summarizer' ? 'summary' : f}`, action: 'See details' });
  if (vm.provenance.acknowledgmentRequired) out.push({ tone: 'bad', text: 'Some imported results are not confirmed, so they cannot support marks.', to: `${base}/activity`, action: 'See provenance' });
  const ex = vm.executioner;
  const auto=ex?.automatic;
  if (auto && (auto.inventoryIssue || auto.status==='SECURITY_HOLD' || auto.status==='RUNTIME_INCOMPLETE' || auto.inventory?.failed || auto.inventory?.inconclusive || (auto.inventory?.workflow && auto.inventory.workflow.status!=='PASS'))) out.push({tone:'warn',text:'The automatic code run needs a look.',to:`${base}/executioner`,action:'See automatic evidence'});
  if (ex && ex.counts.FAILED) out.push({ tone: 'bad', text: `${ex.counts.FAILED} code test${ex.counts.FAILED > 1 ? 's' : ''} failed.`, to: `${base}/executioner`, action: 'See failed tests' });
  const blocked = ex?.suites.filter((s: any) => !s.vm_verified).length ?? 0;
  if (blocked) out.push({ tone: 'muted', text: `${blocked} test suite${blocked > 1 ? 's' : ''} could not run (a setup issue, not the student's fault).`, to: `${base}/executioner`, action: 'See why' });
  const high = vm.research?.report?.attention_items?.filter((x: any) => x.priority === 'high').length ?? 0;
  if (high) out.push({ tone: 'warn', text: `${high} reference${high > 1 ? 's' : ''} could not be verified.`, to: `${base}/research`, action: 'Check references' });
  const verb = vm.integrity?.byCategory?.verbatim;
  if (verb) out.push({ tone: 'warn', text: `${pct(verb)} of the text matches a reference word for word.`, to: `${base}/integrity`, action: 'Compare passages' });
  return out;
}

function agentFacts(vm: ViewModel, n: AgentName) {
  const card = vm.rec.result.agents[n];
  if (card.status === 'NOT_RUN') return <p className="small muted">{n === 'executioner' ? 'No repository was submitted, so the code was not inspected.' : n === 'research' ? 'Research is not part of this rubric.' : 'Not requested.'}</p>;
  if (card.status === 'FAILED') return <p className="small c-bad">{card.limitations[0] ?? 'The agent failed.'} {card.error_code && <code>{card.error_code}</code>}</p>;
  if (n === 'executioner' && vm.executioner) {
    const e = vm.executioner;
    if (e.automatic) return <FunctionalOverview f={e.automatic} />;
    const run = (e.counts.PASSED ?? 0) + (e.counts.FAILED ?? 0);
    const rv = e.reviewed.length; const rvPass = e.reviewedCounts.PASSED ?? 0;
    return (
      <div className="vis-row">
        <Ring value={run ? e.counts.PASSED ?? 0 : null} max={run || 1} size={88} suffix="" display={run ? `${e.counts.PASSED ?? 0}/${run}` : undefined} label="Planned tests passed" sub={run ? 'Verified runs' : 'None executed'} tone={toneFor(run ? ((e.counts.PASSED ?? 0) / run) * 100 : null)} />
        <Ring value={rv ? rvPass : null} max={rv || 1} size={88} display={rv ? `${rvPass}/${rv}` : undefined} label="Reviewed scenarios" sub={rv ? 'Passed' : 'None run'} tone={toneFor(rv ? (rvPass / rv) * 100 : null)} />
        <Ring value={e.intelligence.features_discovered ?? null} max={Math.max(1, e.intelligence.features_discovered ?? 1)} size={88} display={String(e.intelligence.features_discovered ?? 0)} tone="info" label="Features found" sub={`${e.intelligence.server_endpoint_count ?? 0} endpoints`} />
      </div>
    );
  }
  if (n === 'research' && vm.research?.report) {
    const p = vm.research.report; const total = p.phase_1.reference_entries || 0;
    const ver = p.phase_2.status_counts?.verified ?? 0;
    const rel = (p.phase_3.classification_counts?.directly_relevant ?? 0) + (p.phase_3.classification_counts?.methodologically_relevant ?? 0);
    return (
      <div className="vis-row">
        <Ring value={total ? ver : null} max={total || 1} size={88} display={`${ver}/${total}`} label="Verified" sub="Identity confirmed" tone={toneFor(total ? (ver / total) * 100 : null)} />
        <Ring value={total ? rel : null} max={total || 1} size={88} display={`${rel}/${total}`} label="Relevant" sub="Direct or method" tone={toneFor(total ? (rel / total) * 100 : null)} />
        <Ring value={p.phase_4.recent_reliable_percent ?? null} size={88} label="Recent" sub="Last 5 years" tone="info" />
      </div>
    );
  }
  if (n === 'integrity' && vm.integrity) {
    const i = vm.integrity; const ai = i.ai;
    const aiPct = ai?.status === 'COMPLETED' ? ai.estimated_percent : null;
    return (
      <div className="vis-row">
        <Ring value={i.overlap} size={88} label="Reference overlap" sub={i.overlap === null ? 'No references' : 'Confirmed only'} tone={toneForRisk(i.overlap)} />
        <Ring value={aiPct} size={88} label="AI-like writing" sub={aiPct === null ? 'Not available' : 'Advisory'} tone={toneForRisk(aiPct, 15, 35)} />
      </div>
    );
  }
  if (n === 'summarizer' && vm.summary) return <p className="small" style={{ margin: 0 }}>{vm.summary.summary?.slice(0, 220)}{(vm.summary.summary?.length ?? 0) > 220 ? '…' : ''}</p>;
  return null;
}

export default function Overview({ vm, base }: { vm: ViewModel; base: string }) {
  const a = vm.assessment;
  const items = attentionItems(vm, base);
  const [next, ...rest] = items;
  const notRun = vm.agentOrder.filter((n) => vm.rec.result.agents[n].status === 'NOT_RUN');
  const tabOf: Record<AgentName, string> = { executioner: 'executioner', research: 'research', integrity: 'integrity', summarizer: 'summary' };
  return (
    <>
      <section className={`next-step ${next ? next.tone : 'good'}`} aria-label="Next step">
        <div>
          <span className="next-kicker">Next step</span>
          <p className="next-text">{next ? next.text : 'All marks are approved. The report is ready to share.'}</p>
        </div>
        {next ? <Link className="btn primary lg" to={next.to}>{next.action}</Link> : <Link className="btn primary lg" to={`${base}/report`} target="_blank">Open report</Link>}
      </section>

      <section className="panel" aria-label="Grade">
        <div className="ledger">
          <div className="grade-block">
            <GradeHeadline a={a} />
            <div style={{ marginTop: 'auto', paddingTop: 14 }}><CoverageMeter a={a} /></div>
          </div>
          <div>
            <div className="panel-head" style={{ marginBottom: 12 }}>
              <h2>Marks by criterion <Tip text="Each block is a criterion. Its width is its share of the grade and the filled part is the mark. Select a block to review it." /></h2>
              <span className="small muted">{a.max_points} marks in total</span>
            </div>
            <LedgerBar a={a} linkBase={`${base}/grading`} />
          </div>
        </div>
      </section>

      {rest.length > 0 && (
        <section className="panel" aria-label="Also check">
          <div className="panel-head"><h2>Also check</h2></div>
          <ul className="todo">
            {rest.map((it, i) => (
              <li key={i} className={it.tone}>
                <span>{it.text}</span>
                <Link className="btn sm" to={it.to}>{it.action}</Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <h2 className="mt-l" style={{ marginBottom: 12 }}>Checks</h2>
      <div className="grid g2">
        {vm.agentOrder.filter((n) => vm.rec.result.agents[n].status !== 'NOT_RUN').map((n) => {
          const card = vm.rec.result.agents[n];
          return (
            <section key={n} className="panel" style={{ marginTop: 0 }}>
              <div className="panel-head" style={{ marginBottom: 10 }}>
                <h3>{AGENT_INFO[n].name} <Tip text={AGENT_INFO[n].role} /></h3>
                {n === 'executioner' && card.status === 'PARTIAL' && vm.executioner?.automatic?.inventory ? <Tip text="Automatic observations are available, but coverage and reviewed grading evidence remain limited."><Badge tone="info">Scoped evidence</Badge></Tip> : <AgentStatusBadge status={card.status} />}
              </div>
              {agentFacts(vm, n)}
              <div className="mt"><Link to={`${base}/${tabOf[n]}`} className="btn sm">View details</Link></div>
            </section>
          );
        })}
        <section className="panel" style={{ marginTop: 0 }}>
          <div className="panel-head" style={{ marginBottom: 10 }}>
            <h3>Format check <Tip text="Compares the report with IEEE paper conventions. Advisory only." /></h3>
          </div>
          <FormatSummary f={vm.rec.result.ieee_format} size={88} />
          <div className="mt"><Link to={`${base}/format`} className="btn sm">View details</Link></div>
        </section>
      </div>

      {notRun.length > 0 && (
        <p className="small muted mt">Not run: {notRun.map((n) => `${AGENT_INFO[n].name} (${n === 'executioner' ? 'no repository' : n === 'research' ? 'not in this rubric' : 'not requested'})`).join(', ')}.</p>
      )}

      <More summary="Technical details: where the evidence comes from">
        <p className="small muted">Marks may cite only evidence that is eligible and verified against its saved receipt.</p>
        <table className="t">
          <thead><tr><th>Check</th><th>This run</th><th>Provenance</th></tr></thead>
          <tbody>
            {(vm.agentOrder).map((n) => {
              const p = vm.provenance.perAgent[n];
              return (
                <tr key={n}>
                  <td><strong>{AGENT_INFO[n].name}</strong></td>
                  <td><Badge tone={p.action === 'COLLECTED' || p.action === 'COLLECTED_THIS_RUN' ? 'good' : p.action === 'REUSED' ? 'info' : 'muted'}>{humanize(p.action)}</Badge></td>
                  <td>{p.provenance ? <ProvenanceBadge p={p.provenance as any} /> : <span className="small muted">{p.check === 'MATCHED' ? 'Matched' : humanize(p.check)}</span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {vm.provenance.acknowledged && <p className="small muted mt">An operator confirmed that the imported results belong to this submission. This is recorded but is not independent authentication.</p>}
      </More>
    </>
  );
}
