import { useEffect, useRef, useState } from 'react';
import type { Evidence, Fact } from '../api';
import { useApp } from '../context';
import { METHOD_LABEL, TIERS, claimTypeLabel, docFile, docTitle, formatLocator, formatNumericValue, labelOf, shortUnit } from '../lib';
import { Icon } from './Icon';

export function formatClaimStatement(fact: Fact): string {
  const m = /^config\s+([a-z0-9_]+)\.([a-z0-9_.]+)\s*=\s*(.+)$/i.exec(fact.statement);
  if (m) {
    const clean = (s: string) => s.replace(/[_.]/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
    return `${clean(m[1])} — ${clean(m[2])}: ${m[3]}`;
  }
  const topo = /^(.+?)\s+--\s+(.+?)\s+\(([^)]+)\)\s+per\s+(.+)$/i.exec(fact.statement);
  if (topo) {
    return `${topo[1]} ↔ ${topo[2]} (${topo[3]}, per ${topo[4]})`;
  }
  return fact.statement;
}

function parseTableQuote(quote: string): { k: string; v: string }[] | null {
  if (!quote.includes(' | ')) return null;
  const parts = quote.split(' | ');
  const out: { k: string; v: string }[] = [];
  for (const part of parts) {
    const idx = part.indexOf(': ');
    if (idx <= 0) return null;
    out.push({ k: part.slice(0, idx).trim(), v: part.slice(idx + 2).trim() });
  }
  return out.length ? out : null;
}

function QuoteBody({ e, claimValue }: { e: Evidence; claimValue: unknown }) {
  const fields = parseTableQuote(e.quote);
  const valStr = claimValue !== null && claimValue !== undefined ? String(claimValue) : '';
  const [showAllFields, setShowAllFields] = useState(false);

  // Check if plain text quote is long and whether the claim's value sits beyond ~180 chars
  const valIdx = valStr ? e.quote.toLowerCase().indexOf(valStr.toLowerCase()) : -1;
  const mustExpand = valIdx >= 160;
  const isLong = e.quote.length > 220;
  const [expanded, setExpanded] = useState(mustExpand);

  if (fields) {
    // Put field containing claim's value first; then up to 2 more non-empty fields
    const matchIdx = valStr
      ? fields.findIndex(f => f.v.toLowerCase().includes(valStr.toLowerCase()) || f.k.toLowerCase().includes(valStr.toLowerCase()))
      : -1;
    const ordered = matchIdx > 0
      ? [fields[matchIdx], ...fields.slice(0, matchIdx), ...fields.slice(matchIdx + 1)]
      : fields;
    const primary = ordered[0];
    const restNonEmpty = ordered.slice(1).filter(f => f.v && f.v !== '—' && f.v !== '-');
    const visible = showAllFields ? ordered : [primary, ...restNonEmpty.slice(0, 2)];
    const hiddenCount = ordered.length - visible.length;

    return (
      <div className="fc-fields-wrap">
        <dl className="fc-fields">
          {visible.map((f, i) => {
            const isMatch = i === 0 && matchIdx >= 0;
            return (
              <div key={i} className={`fc-field-row${isMatch ? ' match' : ''}`}>
                <dt>{f.k}</dt>
                <dd>{f.v}</dd>
              </div>
            );
          })}
        </dl>
        {(hiddenCount > 0 || showAllFields) && ordered.length > visible.length + (showAllFields ? 0 : 0) && (
          <button type="button" className="link-btn small" onClick={() => setShowAllFields(s => !s)}>
            {showAllFields ? 'Show fewer fields' : `Show all ${ordered.length} fields`}
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="fc-quote-wrap">
      <blockquote className={`fc-quote${expanded ? ' expanded' : ''}`}>{e.quote}</blockquote>
      {isLong && !mustExpand && (
        <button type="button" className="link-btn small" onClick={() => setExpanded(x => !x)}>
          {expanded ? 'Show less' : 'Show more'}
        </button>
      )}
    </div>
  );
}

function ConfidenceBadge({ fact }: { fact: Fact }) {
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
    <span className="fc-conf-wrap" ref={ref}>
      <button
        type="button"
        className="fc-conf-btn"
        onClick={() => setOpen(o => !o)}
        aria-expanded={open}
        title="Extraction confidence × source trust"
      >
        Confidence <span className="tabular">{Math.round(fact.confidence * 100)}%</span>
      </button>
      {open && (
        <span className="fc-conf-pop" role="dialog" aria-label="Confidence breakdown">
          Extraction confidence × source trust: <b className="tabular">{fact.extraction_confidence} × {fact.trust}</b>
        </span>
      )}
    </span>
  );
}

function formatScope(fact: Fact): string {
  if (fact.scope_range?.known) return fact.scope;
  const s = (fact.scope || '').trim();
  if (!s || /^applicability not stated$/i.test(s) || /^revision not recorded$/i.test(s)) {
    return 'Revision not stated';
  }
  return s;
}

function stripLeadingSubject(stmt: string, subject: string): string {
  if (!subject) return stmt;
  const esc = subject.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const m = new RegExp(`^${esc}(?:\\s*:\\s*|\\s+)`, 'i').exec(stmt);
  if (m && stmt.length - m[0].length >= 4) {
    const rest = stmt.slice(m[0].length);
    return rest.charAt(0).toUpperCase() + rest.slice(1);
  }
  return stmt;
}

export function FactCard({ fact, index = 0, onSelectSeg, related, citationNum, groupedFacts }: {
  fact: Fact;
  index?: number;
  onSelectSeg?: (segId: string) => void;
  related?: boolean;
  citationNum?: number;
  groupedFacts?: { fact: Fact; citationNum?: number }[];
}) {
  const { docs, openSource } = useApp();
  const handleOpen = onSelectSeg || openSource;
  const ev = fact.evidence || [];
  const mainEv = ev[0];

  const su = shortUnit(fact.unit);
  const numFormatted = formatNumericValue(fact.value, fact.unit);
  const hasShortVal = Boolean(numFormatted) || (typeof fact.value === 'string' && fact.value.length > 0 && fact.value.length < 24);
  const formattedStmt = formatClaimStatement(fact);
  const bodyStmt = stripLeadingSubject(formattedStmt, fact.subject);

  const statusLabel = related ? 'Related record' : claimTypeLabel(fact, docs);
  const statusTone = related ? 'related' : (fact.kind === 'spec' ? fact.status : fact.kind);
  const hasOcr = ev.some(e => Boolean(e.raw_ocr));

  const docObj = docs[fact.source];
  const docTitleStr = docTitle(docs, fact.source);
  const tierLabel = docObj ? (TIERS[docObj.trust_tier]?.label || docObj.trust_tier) : '';
  const fileName = docFile(docs, fact.source);
  const rawOcr = ev.find(e => e.raw_ocr)?.raw_ocr;
  const allGroup = groupedFacts && groupedFacts.length > 1 ? groupedFacts : null;

  return (
    <article className="fc-card" style={{ animationDelay: `${Math.min(index, 12) * 20}ms` }}>
      {/* Header */}
      <header className="fc-head">
        <div className="fc-head-main">
          {hasShortVal ? (
            <>
              <span className="fc-val tabular" title={su.note}>
                {numFormatted || (
                  <>
                    {String(fact.value)}
                    {su.short ? <small> {su.short}</small> : null}
                  </>
                )}
              </span>
              {fact.subject && <span className="fc-subj">{fact.subject}</span>}
            </>
          ) : (
            <span className="fc-stmt-head">{formattedStmt}</span>
          )}
        </div>
        <div className="fc-head-tags">
          {hasOcr && <span className="pill pill-ocr">Read by OCR</span>}
          {statusLabel && <span className={`pill pill-${statusTone}`}>{statusLabel}</span>}
        </div>
      </header>

      {/* Statement & Scope */}
      <div className="fc-body">
        {hasShortVal && <div className="fc-stmt" title={fact.statement}>{bodyStmt}</div>}
        <div className="fc-scope">
          <Icon name="layers" size={13} />
          <span>{formatScope(fact)}</span>
        </div>

        {mainEv && <QuoteBody e={mainEv} claimValue={fact.value} />}

        {allGroup && (
          <div className="fc-grouped-sources">
            <span className="fc-grouped-lbl">{allGroup.length} sources:</span>
            <div className="fc-grouped-list">
              {allGroup.map(({ fact: gf, citationNum: gNum }) => {
                const gEv = gf.evidence[0];
                const title = docTitle(docs, gf.source);
                const dupSrc = allGroup.filter(x => x.fact.source === gf.source).length > 1;
                const locLabel = dupSrc && gEv?.locator ? formatLocator(gEv.locator, title) : '';
                return (
                  <span key={gf.claim_id} className="fc-grouped-item">
                    {gNum !== undefined && <span className="fc-cite tabular">[{gNum}]</span>}
                    <span>{title}{locLabel ? ` · ${locLabel}` : ''}</span>
                    {gEv && (
                      <button type="button" className="link-btn small" onClick={() => handleOpen(gEv.seg_id)}>
                        View in source
                      </button>
                    )}
                  </span>
                );
              })}
            </div>
          </div>
        )}

        {ev.length > 1 && (
          <details className="fc-more">
            <summary><Icon name="chevronRight" size={13} />{ev.length - 1} more source location{ev.length > 2 ? 's' : ''}</summary>
            <div className="fc-more-list">
              {ev.slice(1).map(e => (
                <div key={e.seg_id} className="fc-more-item">
                  <QuoteBody e={e} claimValue={fact.value} />
                  <div className="fc-more-loc">
                    <span className="muted small" title={e.locator}>{formatLocator(e.locator)}</span>
                    <button type="button" className="link-btn small" onClick={() => handleOpen(e.seg_id)}>
                      View in source
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </details>
        )}
      </div>

      {/* Footer: one line that may wrap */}
      <footer className="fc-foot">
        {citationNum !== undefined && <span className="fc-cite tabular">[{citationNum}]</span>}
        <span className="fc-doc">{docTitleStr}</span>
        {mainEv?.locator && (
          <>
            <span className="fc-sep" aria-hidden="true">·</span>
            <span className="fc-loc" title={mainEv.locator}>{formatLocator(mainEv.locator, docTitleStr)}</span>
          </>
        )}
        {tierLabel && (
          <>
            <span className="fc-sep" aria-hidden="true">·</span>
            <span className="fc-tier">{tierLabel}</span>
          </>
        )}
        <span className="fc-sep" aria-hidden="true">·</span>
        <ConfidenceBadge fact={fact} />
        {mainEv && (
          <button
            type="button"
            className="link-btn small fc-view-btn"
            onClick={() => handleOpen(mainEv.seg_id)}
          >
            View in source
          </button>
        )}
      </footer>

      {/* Details disclosure */}
      <details className="fc-details">
        <summary>Details</summary>
        <dl className="fc-details-grid">
          <div><dt>Claim ID</dt><dd className="mono">{allGroup ? allGroup.map(g => g.fact.claim_id).join(', ') : fact.claim_id}</dd></div>
          <div><dt>Extraction</dt><dd>{labelOf(METHOD_LABEL, mainEv?.method || fact.method)}</dd></div>
          {fileName && <div><dt>File</dt><dd className="mono">{fileName}</dd></div>}
          {rawOcr && <div className="fc-ocr-row"><dt>Raw OCR</dt><dd className="mono">{rawOcr}</dd></div>}
        </dl>
      </details>
    </article>
  );
}
