import { useEffect, useMemo, useState } from 'react';
import type { Conflict, DocRow, Fact } from '../api';
import { useApp } from '../context';
import {
  claimTypeLabel,
  docTitle,
  humanize,
  loadConflictsCached,
  parseExplanationFallback,
  shortUnit,
} from '../lib';

function rowOrder(f: Fact): number {
  if (f.status === 'superseded') return 4;
  if (f.kind === 'statement') return 3;
  if (f.kind === 'observation') return 2;
  if (f.status === 'historical') return 1;
  return 0; // current specification
}

function fallbackOrder(kind: string, status: string): number {
  if (status === 'superseded') return 4;
  if (kind === 'statement') return 3;
  if (kind === 'observation') return 2;
  if (status === 'historical') return 1;
  return 0;
}

function stripBrackets(text: string): string {
  return text.replace(/\s*\[[^\]]{6,}\]/g, '').replace(/\s{2,}/g, ' ').trim();
}

function firstSentenceClean(text: string): { first: string; hasMore: boolean } {
  const clean = stripBrackets(text);
  const m = /^.+?[.!?](?=\s|$)/.exec(clean);
  const first = m ? m[0] : clean;
  return { first, hasMore: text.trim() !== first };
}

function isDisjointExplanation(explanation: string): boolean {
  if (!explanation) return false;
  const [, pairwisePart = ''] = explanation.split(' || ');
  const items = pairwisePart.replace(/^pairwise:\s*/i, '').split(';').map(s => s.trim()).filter(Boolean);
  const disjointCount = items.filter(p => /disjoint applicability/i.test(p)).length;
  return disjointCount > 0 && items.every(p => /disjoint applicability|unknown software revision/i.test(p));
}

export function ConflictRecord({ conflict, facts: propFacts, docs }: {
  conflict: Conflict;
  facts?: Fact[];
  docs: Record<string, DocRow>;
  onOpen?: (segId: string) => void;
}) {
  const { toast, openSource } = useApp();
  const [loadedFacts, setLoadedFacts] = useState<Fact[] | null>(propFacts ?? null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [showFullWording, setShowFullWording] = useState(false);

  useEffect(() => {
    if (propFacts) {
      setLoadedFacts(propFacts);
      return;
    }
    let live = true;
    loadConflictsCached()
      .then(list => {
        if (!live) return;
        const found = list.find(x => x.conflict_id === conflict.conflict_id);
        if (found?.facts) setLoadedFacts(found.facts);
        else setLoadFailed(true);
      })
      .catch(() => {
        if (live) setLoadFailed(true);
      });
    return () => { live = false; };
  }, [conflict.conflict_id, propFacts]);

  const sortedFacts = useMemo(() => {
    if (!loadedFacts) return null;
    return [...loadedFacts].sort((a, b) => {
      const valCmp = String(b.value).localeCompare(String(a.value), undefined, { numeric: true });
      return rowOrder(a) - rowOrder(b) || valCmp;
    });
  }, [loadedFacts]);

  const fallback = useMemo(() => {
    if (!loadFailed && loadedFacts !== null) return null;
    return parseExplanationFallback(conflict.explanation || '');
  }, [loadFailed, loadedFacts, conflict.explanation]);

  const { first: resFirst, hasMore: resHasMore } = firstSentenceClean(conflict.resolution);
  const showDisjoint = sortedFacts
    ? isDisjointExplanation(conflict.explanation || '')
    : Boolean(fallback?.allDisjoint);

  const unknownClaims = useMemo(() => {
    if (!sortedFacts) return [];
    return sortedFacts.filter(f => !f.scope_range?.known);
  }, [sortedFacts]);

  const allUnknownAreReadings = unknownClaims.length > 0 && unknownClaims.every(f => f.kind === 'observation' || f.kind === 'statement');

  const copyTech = () => {
    navigator.clipboard?.writeText(conflict.explanation || '')
      .then(() => toast('Technical detail copied', 'ok'), () => toast('Copy failed', 'bad'));
  };

  return (
    <div className="cr-wrap">
      {/* 1. What this means */}
      <div className="cr-sec">
        <div className="cr-label">What this means</div>
        <p className="cr-text">{showFullWording ? conflict.resolution : resFirst}</p>
        {resHasMore && (
          <button type="button" className="link-btn small" onClick={() => setShowFullWording(s => !s)}>
            {showFullWording ? 'Hide full wording' : 'Show full wording'}
          </button>
        )}
      </div>

      {/* 2. All values recorded */}
      {sortedFacts && sortedFacts.length > 0 && (
        <div className="cr-sec">
          <div className="cr-label">All values recorded ({sortedFacts.length})</div>
          <div className="cr-table-wrap">
            <table className="cr-table">
              <thead>
                <tr>
                  <th>Value</th>
                  <th>Applies to</th>
                  <th>Type</th>
                  <th>Source</th>
                  <th>Status</th>
                  <th aria-label="Action" />
                </tr>
              </thead>
              <tbody>
                {sortedFacts.map(f => {
                  const su = shortUnit(f.unit);
                  const unit = su.short ? ` ${su.short}` : '';
                  const scope = f.scope_range?.known ? f.scope : 'Revision not stated';
                  const ev = f.evidence[0];
                  return (
                    <tr key={f.claim_id}>
                      <td className="tabular" data-label="Value" title={su.note}><b>{String(f.value)}{unit}</b></td>
                      <td data-label="Applies to">{scope}</td>
                      <td data-label="Type">{claimTypeLabel(f, docs) || '—'}</td>
                      <td data-label="Source">{docTitle(docs, f.source)}</td>
                      <td data-label="Status">{humanize(f.status)}</td>
                      <td className="cr-act">
                        {ev && (
                          <button type="button" className="link-btn small" onClick={() => openSource(ev.seg_id)}>
                            View in source
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Fallback table if /api/conflicts could not be loaded */}
      {loadFailed && fallback && !fallback.fallbackRaw && (
        <div className="cr-sec">
          <div className="cr-label">All values recorded ({fallback.rows.length})</div>
          <div className="cr-table-wrap">
            <table className="cr-table">
              <thead>
                <tr>
                  <th>Value</th>
                  <th>Applies to</th>
                  <th>Type</th>
                  <th>Source</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {[...fallback.rows].sort((a, b) => fallbackOrder(a.kind, a.status) - fallbackOrder(b.kind, b.status)).map((r, i) => {
                  const fakeFact = { kind: r.kind, status: r.status } as Fact;
                  const scope = /not stated|unknown/i.test(r.scope) || !r.scope ? 'Revision not stated' : r.scope;
                  return (
                    <tr key={i}>
                      <td className="tabular" data-label="Value"><b>{r.value}</b></td>
                      <td data-label="Applies to">{scope}</td>
                      <td data-label="Type">{claimTypeLabel(fakeFact)}</td>
                      <td data-label="Source">{docTitle(docs, r.docId)}</td>
                      <td data-label="Status">{humanize(r.status)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 3. How the values relate */}
      {showDisjoint && (
        <div className="cr-sec">
          <div className="cr-label">How the values relate</div>
          <p className="cr-text">The values for different revisions don&apos;t overlap, so they don&apos;t contradict each other.</p>
        </div>
      )}

      {/* 4. Why some can't be compared */}
      {unknownClaims.length > 0 && (
        <div className="cr-sec">
          <div className="cr-label">Why some can&apos;t be compared</div>
          <ul className="cr-unknown-list">
            {unknownClaims.map(f => {
              const unit = f.unit && f.unit.length < 8 ? ` ${f.unit}` : '';
              return (
                <li key={f.claim_id}>
                  {docTitle(docs, f.source)}: {String(f.value)}{unit}, revision not recorded
                </li>
              );
            })}
          </ul>
          {allUnknownAreReadings && (
            <p className="cr-text muted">Without a software revision, a reading can&apos;t be matched to a specification.</p>
          )}
        </div>
      )}

      {/* 5. Technical detail (collapsed by default) */}
      <details className="cr-tech">
        <summary>
          Technical detail
          {loadFailed && fallback && fallback.pairsChecked > 0 ? ` · ${fallback.pairsChecked} pairs checked` : ''}
        </summary>
        <div className="cr-tech-box">
          <div className="cr-tech-head">
            <span className="mono muted">Conflict ID: {conflict.conflict_id}</span>
            <button type="button" className="link-btn small" onClick={copyTech}>Copy</button>
          </div>
          <pre className="cr-tech-pre">{conflict.explanation}</pre>
        </div>
      </details>
    </div>
  );
}
