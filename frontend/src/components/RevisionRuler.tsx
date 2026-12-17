import type { Fact } from '../api';
import { useApp } from '../context';
import { claimTypeLabel, docName, humanize, revCmp, shortUnit } from '../lib';

type Cls = 'current' | 'historical' | 'observed' | 'superseded';

function classify(f: Fact): Cls {
  if (f.status === 'superseded') return 'superseded';
  if (f.kind === 'observation' || f.kind === 'statement') return 'observed';
  return f.status === 'historical' ? 'historical' : 'current';
}

const CLS_LABEL: Record<Cls, string> = {
  current: 'Current',
  historical: 'Earlier',
  superseded: 'Superseded',
  observed: 'Observed',
};

interface ValueGroup {
  key: string;
  valueLabel: string;
  unitLabel: string;
  known: Fact[];
  unknown: Fact[];
  bestOrder: number;
  numVal: number;
}

const ORDER: Record<Cls, number> = { current: 0, historical: 1, observed: 2, superseded: 3 };

function rangeChipLabel(f: Fact): string {
  const sr = f.scope_range;
  if (!sr?.known) return '';
  if (!sr.min && sr.max) return `Before ${sr.max}`;
  if (sr.min && !sr.max) return `${sr.min} and later`;
  if (sr.min && sr.max) {
    const lt = f.scope && f.scope.includes(`<${sr.max}`) ? '<' : '';
    return `${sr.min} to ${lt}${sr.max}`;
  }
  return '';
}

/** Plots each distinct numeric value across software revisions, with unknown-revision claims shown separately as hatched chips. */
export function RevisionRuler({ facts, extraFacts = [], onSelectSeg }: {
  facts: Fact[];
  extraFacts?: Fact[];
  onSelectSeg?: (segId: string) => void;
}) {
  const { meta, docs, openSource } = useApp();
  if (!meta) return null;

  const seenIds = new Set(facts.map(f => f.claim_id));
  const answerPreds = new Set(facts.filter(f => typeof f.value === 'number').map(f => f.predicate));
  const merged = [
    ...facts,
    ...extraFacts.filter(f => !seenIds.has(f.claim_id) && typeof f.value === 'number' && answerPreds.has(f.predicate) && f.status !== 'superseded' && f.kind === 'spec'),
  ];

  const numericFacts = merged.filter(f => typeof f.value === 'number');
  if (!numericFacts.some(f => f.scope_range?.known)) return null;

  const revs = meta.revisions;
  const n = revs.length;
  const predicates = Array.from(new Set(numericFacts.map(f => humanize(f.predicate))));

  const groupsMap = new Map<string, ValueGroup>();
  for (const f of numericFacts) {
    const unit = shortUnit(f.unit).short;
    const key = `${f.value}|${unit}`;
    if (!groupsMap.has(key)) {
      groupsMap.set(key, {
        key,
        valueLabel: String(f.value),
        unitLabel: unit,
        known: [],
        unknown: [],
        bestOrder: 9,
        numVal: Number(f.value),
      });
    }
    const g = groupsMap.get(key)!;
    const cls = classify(f);
    g.bestOrder = Math.min(g.bestOrder, ORDER[cls]);
    if (f.scope_range?.known) g.known.push(f);
    else g.unknown.push(f);
  }

  const groups = [...groupsMap.values()].sort((a, b) => a.bestOrder - b.bestOrder || b.numVal - a.numVal);

  const pos = (rev: string | null, isMax: boolean) => {
    if (!rev) return isMax ? n : 0;
    const i = revs.findIndex(r => revCmp(r.rev, rev) >= 0);
    return i < 0 ? n : i;
  };

  const handleClick = (f: Fact) => {
    const segId = f.evidence[0]?.seg_id;
    if (!segId) return;
    if (onSelectSeg) onSelectSeg(segId);
    else openSource(segId);
  };

  return (
    <section className="ruler-sec" aria-label="Software revision applicability">
      <div className="sec-head-inline">
        <h3>Software revision applicability</h3>
        {predicates.length > 0 && <span className="muted small">{predicates.join(' · ')}</span>}
      </div>

      <div className="ruler-box" style={{ ['--cols' as string]: n }}>
        <div className="ruler-axis">
          <div className="ruler-axis-title">Software revision</div>
          {revs.map(r => (
            <div key={r.rev} className={`ruler-tick${r.planned ? ' planned' : ''}`}>
              {r.rev}{r.planned && <small>planned</small>}
            </div>
          ))}
        </div>

        {groups.map(g => {
          // Deduplicate identical (min, max, cls) spans into sub-lanes while keeping first representative claim
          const laneMap = new Map<string, { f: Fact; cls: Cls; a: number; b: number; count: number }>();
          for (const f of g.known) {
            const sr = f.scope_range;
            const cls = classify(f);
            let a = pos(sr.min, false);
            let b = pos(sr.max, true);
            if (b <= a) b = a + 1;
            const lKey = `${a}|${b}|${cls}`;
            if (!laneMap.has(lKey)) laneMap.set(lKey, { f, cls, a, b, count: 0 });
            laneMap.get(lKey)!.count += 1;
          }
          const lanes = [...laneMap.values()];

          const rowRange = g.known[0] ? rangeChipLabel(g.known[0]) : '';
          return (
            <div className="ruler-row" key={g.key}>
              <div className="ruler-val tabular">
                <b>{g.valueLabel}{g.unitLabel ? ` ${g.unitLabel}` : ''}</b>
                {rowRange && <small>{rowRange}</small>}
              </div>

              <div className="ruler-lanes">
                {lanes.map((ln, idx) => {
                  const srcName = docName(docs, ln.f.source);
                  const tip = `${g.valueLabel}${g.unitLabel ? ' ' + g.unitLabel : ''} · ${ln.f.scope} · ${claimTypeLabel(ln.f)} · ${srcName}${ln.count > 1 ? ` (+${ln.count - 1} more)` : ''}`;
                  return (
                    <div className="ruler-lane" key={idx}>
                      <button
                        type="button"
                        className={`ruler-bar bar-${ln.cls}`}
                        title={tip}
                        onClick={() => handleClick(ln.f)}
                        style={{
                          left: `${(ln.a / n) * 100}%`,
                          width: `${((ln.b - ln.a) / n) * 100}%`,
                        }}
                      >
                        <span className="ruler-bar-lbl">{CLS_LABEL[ln.cls]} · {srcName}</span>
                      </button>
                    </div>
                  );
                })}

                {g.unknown.length > 0 && (
                  <div className="ruler-unknown-row">
                    {g.unknown.map(f => {
                      const srcName = docName(docs, f.source);
                      return (
                        <button
                          key={f.claim_id}
                          type="button"
                          className="ruler-unknown-chip"
                          title={`${g.valueLabel}${g.unitLabel ? ' ' + g.unitLabel : ''} · Revision not recorded · ${srcName}`}
                          onClick={() => handleClick(f)}
                        >
                          Revision not recorded · {srcName}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          );
        })}

        <div className="legend">
          <span><i className="lg-current" />Current specification</span>
          <span><i className="lg-historical" />Earlier revision</span>
          <span><i className="lg-superseded" />Superseded document</span>
          <span><i className="lg-observed" />Field observation</span>
          <span><i className="lg-unknown" />Revision not recorded</span>
        </div>
      </div>
    </section>
  );
}
