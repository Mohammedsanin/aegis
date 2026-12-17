import { useEffect, useMemo, useState } from 'react';
import { api, type ConflictDetail, type DocRow, type Fact } from '../api';
import { ConflictRecord } from '../components/ConflictRecord';
import { ConflictStory, buildStory } from '../components/ConflictStory';
import { Icon } from '../components/Icon';
import { Empty, ErrorBox, Loading, PageHead } from '../components/ui';
import { useApp } from '../context';
import { CONFLICT_KIND, claimTypeLabel, conflictDisplay, docTitle, go, humanize } from '../lib';

function rowOrder(f: Fact): number {
  if (f.status === 'superseded') return 4;
  if (f.kind === 'statement') return 3;
  if (f.kind === 'observation') return 2;
  if (f.status === 'historical') return 1;
  return 0; // current specification
}

function stripSquareBrackets(text: string): string {
  return text.replace(/\s*\[[^\]]{10,}\]/g, '').replace(/\s{2,}/g, ' ').trim();
}

function ValueColumn({ valLabel, facts, docs, openSource }: {
  valLabel: string;
  facts: Fact[];
  docs: Record<string, DocRow>;
  openSource: (segId: string) => void;
}) {
  const [showAll, setShowAll] = useState(false);
  const sorted = useMemo(() => [...facts].sort((a, b) => rowOrder(a) - rowOrder(b)), [facts]);
  const visible = showAll ? sorted : sorted.slice(0, 3);
  const remaining = sorted.length - visible.length;

  return (
    <div className="cf-col">
      <div className="cf-col-head tabular">
        <b>{valLabel}</b>
        <span className="muted small">{sorted.length} claim{sorted.length === 1 ? '' : 's'}</span>
      </div>
      <ul className="cf-col-list">
        {visible.map(f => {
          const ev = f.evidence[0];
          const scope = f.scope && !/^applicability not stated$/i.test(f.scope) ? f.scope : 'Revision not stated';
          return (
            <li key={f.claim_id} className="cf-col-row">
              <div className="cf-row-top">
                <span className="cf-row-type">{claimTypeLabel(f, docs) || humanize(f.kind)}</span>
                <span className="cf-row-scope muted small">{scope}</span>
              </div>
              <div className="cf-row-bot">
                <button type="button" className="link-btn small" onClick={() => go('documents', f.source)}>
                  {docTitle(docs, f.source)}
                </button>
                {ev && (
                  <button type="button" className="link-btn small" onClick={() => openSource(ev.seg_id)}>
                    View in source
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {remaining > 0 && (
        <button type="button" className="link-btn small cf-more-btn" onClick={() => setShowAll(true)}>
          Show {remaining} more
        </button>
      )}
      {showAll && sorted.length > 3 && (
        <button type="button" className="link-btn small cf-more-btn" onClick={() => setShowAll(false)}>
          Show fewer
        </button>
      )}
    </div>
  );
}

function ReferenceMismatchBody({ x, docs, openSource }: {
  x: ConflictDetail;
  docs: Record<string, DocRow>;
  openSource: (segId: string) => void;
}) {
  const f = x.facts[0];
  if (!f) return null;
  const citingDoc = docTitle(docs, f.source);
  const targetDoc = Object.values(docs).find(d => d.doc_number === x.subject || d.doc_id === x.subject);
  const pkgRev = targetDoc?.revision ? `Rev ${targetDoc.revision}` : null;
  const citedRev = f.value ? String(f.value) : null;
  const citedLabel = citedRev
    ? (citedRev.startsWith(x.subject) ? citedRev : `${x.subject} ${citedRev}`)
    : null;
  const ev = f.evidence[0];

  return (
    <div className="cf-ref-chain">
      {citedLabel && pkgRev ? (
        <div className="cf-chain-row">
          <span><b>{citingDoc}</b></span>
          <span className="muted">→ cites</span>
          <span><b>{citedLabel}</b> <span className="muted">(not provided in package)</span></span>
          <span className="muted">→ package has</span>
          <span><b>{pkgRev}</b> <span className="muted">instead</span></span>
        </div>
      ) : (
        <p className="small">{f.statement}</p>
      )}
      {ev && (
        <button type="button" className="link-btn small" onClick={() => openSource(ev.seg_id)}>
          View in source
        </button>
      )}
    </div>
  );
}

export function ConflictsView() {
  const { docs, openSource } = useApp();
  const [list, setList] = useState<ConflictDetail[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [kindFilter, setKindFilter] = useState<string>('all');

  useEffect(() => { api.conflicts().then(setList).catch(e => setErr(e.message)); }, []);

  const kinds = useMemo(() => {
    if (!list) return [];
    const counts: Record<string, number> = {};
    list.forEach(c => { counts[c.kind] = (counts[c.kind] || 0) + 1; });
    return Object.entries(counts);
  }, [list]);

  const shown = useMemo(() => {
    if (!list) return [];
    return kindFilter === 'all' ? list : list.filter(c => c.kind === kindFilter);
  }, [list, kindFilter]);

  if (err) return <ErrorBox>Couldn't load conflicts: {err}</ErrorBox>;
  if (!list) return <Loading text="Loading conflict records…" />;

  return (
    <>
      <PageHead
        icon="split"
        title="Conflicts"
        sub={`${list.length} conflict records. Every value stays in the knowledge base — each record explains the disagreement and groups conflicting claims by value.`}
      />

      <div className="conflict-filters">
        <button type="button" className={`filter-pill${kindFilter === 'all' ? ' on' : ''}`} onClick={() => setKindFilter('all')}>
          All <em>{list.length}</em>
        </button>
        {kinds.map(([k, count]) => {
          const meta = CONFLICT_KIND[k] || { title: humanize(k), tone: 'muted' };
          return (
            <button key={k} type="button" className={`filter-pill tone-${meta.tone}${kindFilter === k ? ' on' : ''}`} onClick={() => setKindFilter(k)}>
              {meta.title} <em>{count}</em>
            </button>
          );
        })}
      </div>

      {!shown.length ? (
        <Empty>No conflicts match the selected filter.</Empty>
      ) : (
        <div className="conflicts">
          {shown.map((x, idx) => {
            const d = conflictDisplay(x, x.facts);
            const groupsMap = new Map<string, { label: string; facts: Fact[] }>();
            for (const f of x.facts) {
              const unit = f.unit && f.unit.length < 8 ? f.unit : '';
              const label = `${String(typeof f.value === 'object' ? JSON.stringify(f.value) : f.value)}${unit ? ` ${unit}` : ''}`;
              const key = `${String(f.value)}|${unit}`;
              if (!groupsMap.has(key)) groupsMap.set(key, { label, facts: [] });
              groupsMap.get(key)!.facts.push(f);
            }
            const valueGroups = [...groupsMap.values()];
            const cleanRes = stripSquareBrackets(x.resolution);
            const story = d.isReadingOnly ? buildStory(x.facts) : null;
            const columns = valueGroups.length > 0 && (
              <div className="cf-cols" role="region" aria-label="Claims grouped by value">
                {valueGroups.map(g => (
                  <ValueColumn key={g.label} valLabel={g.label} facts={g.facts} docs={docs} openSource={openSource} />
                ))}
              </div>
            );

            return (
              <details key={x.conflict_id} className="card cf-collapse" open={idx === 0}>
                <summary className="cf-summary">
                  <span className="mono muted small">{x.conflict_id}</span>
                  <span className={`badge badge-${d.tone}`}>{d.title}</span>
                  <span className="cf-sum-subj">
                    <b>{x.subject}</b> · {humanize(x.predicate)}
                  </span>
                  <span className="muted small cf-sum-count">{x.facts.length} claim{x.facts.length === 1 ? '' : 's'}</span>
                  <Icon name="chevronDown" size={16} className="cf-chev" />
                </summary>

                <div className="cf-body">
                  {story ? (
                    <>
                      <ConflictStory story={story} docs={docs} onOpen={openSource} />
                      <details className="cbox-details">
                        <summary>Show all {x.facts.length} claims</summary>
                        {columns}
                      </details>
                    </>
                  ) : (
                    <>
                      <div className="cf-believe"><b>What to believe:</b> {cleanRes || x.resolution}</div>
                      {x.kind === 'reference_mismatch' ? <ReferenceMismatchBody x={x} docs={docs} openSource={openSource} /> : columns}
                    </>
                  )}

                  <details className="cbox-details">
                    <summary>Full conflict record</summary>
                    <ConflictRecord conflict={x} facts={x.facts} docs={docs} onOpen={openSource} />
                  </details>
                </div>
              </details>
            );
          })}
        </div>
      )}
    </>
  );
}
