import { useEffect, useState, type ReactNode } from 'react';
import type { AgentStatus, Provenance } from '../api/types';
import { AGENT_STATUS, CRITERION_STATUS, PROVENANCE, TEST_OUTCOME, type Tone } from '../lib/labels';

export function Badge({ tone = 'muted', children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return <span className={`badge ${tone}`} title={title}>{children}</span>;
}

/** Keep the bubble inside the viewport: open it leftwards or rightwards near an edge. */
function placeTip(el: HTMLElement) {
  const r = el.getBoundingClientRect(); const half = 160; const w = window.innerWidth;
  el.classList.toggle('tip-r', r.left + r.width / 2 + half > w - 12);
  el.classList.toggle('tip-l', r.left + r.width / 2 - half < 12);
}

export function Tip({ text, children, label = 'More information' }: { text: ReactNode; children?: ReactNode; label?: string }) {
  return (
    <span className="tip" tabIndex={0} aria-label={label} onMouseEnter={(e) => placeTip(e.currentTarget)} onFocus={(e) => placeTip(e.currentTarget)}>
      {children ?? <span className="tip-i" aria-hidden>i</span>}
      <span className="tip-body" role="tooltip">{text}</span>
    </span>
  );
}

export function AgentStatusBadge({ status }: { status: AgentStatus }) {
  const s = AGENT_STATUS[status];
  return <Tip text={s.explain}><Badge tone={s.tone}><span className="dot" />{s.label}</Badge></Tip>;
}

export function CriterionStatusBadge({ status }: { status: keyof typeof CRITERION_STATUS }) {
  const s = CRITERION_STATUS[status];
  return <Tip text={s.explain}><Badge tone={s.tone}>{s.label}</Badge></Tip>;
}

export function ProvenanceBadge({ p }: { p: Provenance | null | undefined }) {
  if (!p) return null;
  const s = PROVENANCE[p];
  return <Tip text={s.explain}><Badge tone={s.tone}>{s.label}</Badge></Tip>;
}

export function OutcomeBadge({ outcome }: { outcome: string }) {
  const s = TEST_OUTCOME[outcome] ?? { label: outcome, tone: 'muted' as Tone, explain: '' };
  return <Tip text={s.explain}><Badge tone={s.tone}>{s.label}</Badge></Tip>;
}

/** A measured value or an explicit "Unavailable" — never a fake zero. */
export function Fact({ value, label, scope, unit = '', tip }: { value: number | string | null | undefined; label: ReactNode; scope?: ReactNode; unit?: string; tip?: ReactNode }) {
  const missing = value === null || value === undefined;
  return (
    <div className="fact">
      {missing ? <span className="fact-v unavail">Unavailable</span> : <span className="fact-v">{value}{unit}</span>}
      <span className="fact-l">{label}{tip && <Tip text={tip} />}</span>
      {scope && <span className="fact-scope">{scope}</span>}
    </div>
  );
}

export function Callout({ tone = 'info', title, children, icon }: { tone?: 'info' | 'warn' | 'bad' | 'good' | 'muted'; title?: ReactNode; children?: ReactNode; icon?: string }) {
  const glyph = icon ?? { info: 'i', warn: '!', bad: '!', good: '✓', muted: '·' }[tone];
  return (
    <div className={`callout ${tone}`} role={tone === 'bad' ? 'alert' : undefined}>
      <span className="ci" aria-hidden>{glyph}</span>
      <div>{title && <strong>{title}</strong>}{title && children ? <div>{children}</div> : children}</div>
    </div>
  );
}

export function More({ summary, children, open }: { summary: ReactNode; children: ReactNode; open?: boolean }) {
  return (
    <details className="more" open={open}>
      <summary>{summary}</summary>
      <div className="more-body">{children}</div>
    </details>
  );
}

export function HBar({ label, value, max = 100, tone = 'info', display }: { label: ReactNode; value: number | null; max?: number; tone?: string; display?: string }) {
  return (
    <div className="hbar">
      <span>{label}</span>
      <span className="track">{value !== null && <span className={`tone-${tone}`} style={{ width: `${Math.min(100, (value / max) * 100)}%` }} />}</span>
      <span className="v">{value === null ? <span className="c-muted">n/a</span> : display ?? value}</span>
    </div>
  );
}

export function StackBar({ parts, label }: { parts: { value: number; tone: string; label: string }[]; label: string }) {
  const total = parts.reduce((a, p) => a + p.value, 0);
  return (
    <div className="stackbar" role="img" aria-label={label + ': ' + parts.map((p) => `${p.label} ${p.value}`).join(', ')}>
      {total > 0 && parts.filter((p) => p.value > 0).map((p) => <span key={p.label} className={`tone-${p.tone}`} style={{ width: `${(p.value / total) * 100}%` }} title={`${p.label}: ${p.value}`} />)}
    </div>
  );
}

export function Drawer({ onClose, head, children, foot, label }: { onClose: () => void; head: ReactNode; children: ReactNode; foot?: ReactNode; label: string }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', k);
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { window.removeEventListener('keydown', k); document.body.style.overflow = prev; };
  }, [onClose]);
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={label}>
        <div className="drawer-head">{head}</div>
        <div className="drawer-body">{children}</div>
        {foot && <div className="drawer-foot">{foot}</div>}
      </aside>
    </>
  );
}

export function SourceLoc({ path, line }: { path?: string | null; line?: number | null }) {
  if (!path) return null;
  return <span className="loc">{path}{line ? `:${line}` : ''}</span>;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><h3>{title}</h3>{children && <div className="small">{children}</div>}</div>;
}

export function Unavailable({ children }: { children: ReactNode }) {
  return <span className="fact-v unavail" style={{ display: 'inline-block' }}>{children}</span>;
}

export function shortSha(s?: string | null) { return s ? s.slice(0, 10) : '—'; }

export function fmtDate(iso?: string | null) {
  if (!iso) return '—';
  const d = new Date(iso);
  return d.toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export function fmtDuration(sec?: number | null) {
  if (sec === null || sec === undefined) return '—';
  const m = Math.floor(sec / 60), s = Math.round(sec % 60);
  return m ? `${m} min ${s} s` : `${s} s`;
}

/** Page through a long list instead of rendering it all at once. */
export function usePaged<T>(items: T[], size: number, resetKey: unknown) {
  const [page, setPage] = useState(0);
  useEffect(() => { setPage(0); }, [resetKey]);
  const pages = Math.max(1, Math.ceil(items.length / size));
  const p = Math.min(page, pages - 1);
  return { rows: items.slice(p * size, p * size + size), page: p, pages, setPage, total: items.length, size };
}

export function Pager({ page, pages, setPage, total, size, noun = 'items' }: { page: number; pages: number; setPage: (n: number) => void; total: number; size: number; noun?: string }) {
  if (total <= size) return null;
  const from = page * size + 1; const to = Math.min(total, from + size - 1);
  return (
    <nav className="pager" aria-label="Pages">
      <span className="small muted">Showing {from} to {to} of {total} {noun}</span>
      <span className="row" style={{ gap: 6 }}>
        <button className="btn sm" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
        {Array.from({ length: pages }, (_, i) => (
          <button key={i} className={`btn sm pager-n ${i === page ? 'primary' : ''}`} aria-current={i === page ? 'page' : undefined} onClick={() => setPage(i)}>{i + 1}</button>
        ))}
        <button className="btn sm" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>Next</button>
      </span>
    </nav>
  );
}

/** Section switcher inside a tab, so one long page becomes a few short ones. */
export function SubNav<K extends string>({ items, value, onChange, label }: { items: { key: K; label: string; count?: number; warn?: boolean }[]; value: K; onChange: (k: K) => void; label: string }) {
  return (
    <div className="subnav" role="tablist" aria-label={label}>
      {items.map((it) => (
        <button key={it.key} role="tab" aria-selected={value === it.key} className={value === it.key ? 'on' : ''} onClick={() => onChange(it.key)}>
          {it.label}{it.count !== undefined && <span className={`tab-count ${it.warn ? 'warn' : ''}`}>{it.count}</span>}
        </button>
      ))}
    </div>
  );
}

/** Status message pinned to the bottom of the screen, so feedback is visible wherever the user is scrolled. */
export type SnackMsg = { text: string; tone?: 'good' | 'bad'; action?: { label: string; run: () => void | Promise<void> } };

export function Snackbar({ msg, onClose }: { msg: SnackMsg | null; onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(onClose, msg.action ? 8000 : 4000);
    return () => clearTimeout(t);
  }, [msg, onClose]);
  if (!msg) return null;
  return (
    <div className={`snackbar ${msg.tone === 'bad' ? 'bad' : ''}`} role={msg.tone === 'bad' ? 'alert' : 'status'} aria-live="polite">
      <span>{msg.text}</span>
      {msg.action && (
        <button className="snack-action" disabled={busy} onClick={async () => { setBusy(true); try { await msg.action!.run(); } finally { setBusy(false); } }}>
          {busy ? 'Working…' : msg.action.label}
        </button>
      )}
      <button className="snack-close" aria-label="Dismiss message" onClick={onClose}>×</button>
    </div>
  );
}

export function Spinner({ label }: { label: string }) {
  return <div className="loading" role="status"><span className="spinner" aria-hidden />{label}</div>;
}
