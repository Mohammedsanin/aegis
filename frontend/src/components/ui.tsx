import { useEffect, useRef, useState, type ReactNode } from 'react';
import { STATUS, TIERS } from '../lib';
import { Icon, type IconName } from './Icon';

export function TierTag({ tier }: { tier: string }) {
  const t = TIERS[tier] || { label: tier, tone: 'mid' };
  return <span className={`tier tier-${t.tone}`}><i />{t.label}</span>;
}

const STATUS_ICON: Record<string, IconName> = { ok: 'check', warn: 'alert', bad: 'conflict', muted: 'minus' };

export function Stamp({ status, small, hasUnresolved, onlyReading }: { status: string; small?: boolean; hasUnresolved?: boolean; onlyReading?: boolean }) {
  // The documents agree; only a field reading is off. Say so instead of calling the answer conflicted.
  if (status === 'answered_with_conflicts' && onlyReading) {
    return <><Stamp status="answered" small={small} /><span className={`stamp stamp-warn${small ? ' stamp-sm' : ''}`}><Icon name="alert" size={small ? 13 : 15} />Field reading differs</span></>;
  }
  const s = STATUS[status] || { label: status, tone: 'ok' };
  const tone = status === 'answered_with_conflicts' ? (hasUnresolved ? 'bad' : 'warn') : s.tone;
  return (
    <span className={`stamp stamp-${tone}${small ? ' stamp-sm' : ''}`}>
      <Icon name={STATUS_ICON[tone] || 'info'} size={small ? 13 : 15} />
      {s.label}
    </span>
  );
}

/** Quiet confidence readout with an accessible explanation popover. */
export function ConfidenceLine({ value, absent, hasCaveats }: { value: number; absent?: boolean; hasCaveats?: boolean }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const pct = Math.round(value * 100);
  useEffect(() => {
    if (!open) return;
    const off = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', off);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', off); document.removeEventListener('keydown', esc); };
  }, [open]);

  return (
    <div className="conf-line" ref={ref}>
      <span>
        {absent ? 'Confidence that this is absent from the documents: ' : 'Confidence '}
        <b className="tabular">{pct}%</b>
      </span>
      <button
        type="button"
        className="icon-btn xs"
        onClick={() => setOpen(o => !o)}
        aria-expanded={open}
        aria-label="How confidence is calculated"
        title="How confidence is calculated"
      >
        <Icon name="info" size={14} />
      </button>
      {open && (
        <div className="conf-pop" role="dialog" aria-label="Confidence explanation">
          {absent
            ? 'Measures how thoroughly the documents were checked without finding a supporting claim.'
            : hasCaveats
              ? 'This score reflects how well the sources agree. Read the caveats separately.'
              : 'Based on agreement between specification documents. Field observations are listed separately and do not change this score.'}
        </div>
      )}
    </div>
  );
}

export function SectionHead({ title, aside, icon }: { title: string; aside?: ReactNode; icon?: IconName }) {
  return (
    <div className="section-head">
      <h2>{icon && <Icon name={icon} size={18} />}{title}</h2>
      {aside && <span className="aside">{aside}</span>}
    </div>
  );
}

export function PageHead({ title, sub, icon, children }: { title: string; sub?: ReactNode; icon?: IconName; children?: ReactNode }) {
  return (
    <header className="page-head">
      <div>
        <h1>{icon && <span className="page-icon"><Icon name={icon} size={20} /></span>}{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
      {children && <div className="page-head-aside">{children}</div>}
    </header>
  );
}

export function Loading({ text }: { text: string }) {
  return (
    <div className="loading" role="status">
      <span className="spinner" />
      <span>{text}</span>
    </div>
  );
}

export function Skeleton() {
  return (
    <div className="skeleton-grid" aria-hidden="true">
      <div className="card sk-card"><div className="sk sk-w30" /><div className="sk sk-w90" /><div className="sk sk-w80" /><div className="sk sk-w60" /></div>
      <div className="card sk-card"><div className="sk sk-w40" /><div className="sk sk-bar" /><div className="sk sk-bar" /></div>
    </div>
  );
}

export function ErrorBox({ children }: { children: ReactNode }) {
  return <div className="callout callout-bad" role="alert"><Icon name="alert" /><div>{children}</div></div>;
}

export function Empty({ children, icon = 'search' }: { children: ReactNode; icon?: IconName }) {
  return <div className="empty"><span className="empty-icon"><Icon name={icon} size={22} /></span><div>{children}</div></div>;
}

/** Small dropdown menu anchored to a button. */
export function Menu({ label, icon, children, align = 'right' }: { label: ReactNode; icon?: IconName; children: (close: () => void) => ReactNode; align?: 'left' | 'right' }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const off = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', off);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', off); document.removeEventListener('keydown', esc); };
  }, [open]);
  return (
    <div className="menu" ref={ref}>
      <button type="button" className="btn btn-secondary" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        {icon && <Icon name={icon} size={16} />}{label}<Icon name="chevronDown" size={14} />
      </button>
      {open && <div className={`menu-pop menu-${align}`} role="menu">{children(() => setOpen(false))}</div>}
    </div>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="kbd">{children}</kbd>;
}
