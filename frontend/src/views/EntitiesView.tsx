import { useEffect, useMemo, useRef, useState } from 'react';
import { api, type DocRow, type EntityDetail as EntityDetailType, type EntityLookup, type EntityRow, type Fact } from '../api';
import { FactCard } from '../components/FactCard';
import { Icon } from '../components/Icon';
import { ErrorBox, Loading, PageHead, SectionHead, Skeleton } from '../components/ui';
import { useApp } from '../context';
import { docTitle, go, humanize } from '../lib';

const RULE_LABEL: Record<string, string> = {
  canonical_id: 'Register ID',
  canonical_name: 'Register name',
  register_alias: 'Listed alias in the register',
  register_common_name: 'Register common name',
  id_format_variant: 'Same ID, different punctuation',
  textual_equivalence: 'A document says they are the same',
  glossary_definition: 'Glossary definition',
  apposition: 'Written as "Name (ID)"',
  diagram_label: 'Label on a drawing',
  stated_cross_reference: 'Drawing note cross-reference',
  doc_number: 'Document number',
};

export function EntitiesView({ id }: { id?: string }) {
  const { meta } = useApp();
  const [list, setList] = useState<EntityRow[] | null>(null);
  const [query, setQuery] = useState('');
  const [resolution, setResolution] = useState<EntityLookup['resolution'] | null>(null);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => { api.entities().then(setList).catch(() => setList([])); }, []);

  useEffect(() => {
    if (!id || !listRef.current) return;
    listRef.current.querySelector('.ent-row.on')?.scrollIntoView({ block: 'nearest' });
  }, [id, list]);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (list || []).filter(e => !q || `${e.entity_id} ${e.name}`.toLowerCase().includes(q));
  }, [list, query]);

  const grouped = useMemo(() => {
    const map = new Map<string, EntityRow[]>();
    for (const e of shown) {
      if (!map.has(e.etype)) map.set(e.etype, []);
      map.get(e.etype)!.push(e);
    }
    return [...map.entries()];
  }, [shown]);

  const runResolve = (val = query) => {
    const v = val.trim();
    if (!v) { setResolution(null); return; }
    api.entity(v).then(x => setResolution(x.resolution)).catch(() => setResolution(null));
  };

  return (
    <>
      <PageHead
        icon="cube"
        title="Components"
        sub={list ? `${list.length} listed${meta?.entities && meta.entities !== list.length ? ` (${meta.entities} total tracked)` : ''}. Differences in case, spacing and punctuation are matched. Typos and look-alike IDs are never merged.` : 'Every name and ID a component goes by, why each was linked, and which look-alike IDs were deliberately kept apart.'}
      />
      <div className={`split${id ? ' has-detail' : ''}`}>
        <aside className="split-list card" aria-label="Component list and resolver">
          <form className="ent-search-form" onSubmit={e => { e.preventDefault(); runResolve(); }}>
            <div className="search-field">
              <Icon name="search" size={15} />
              <input
                placeholder="Filter or press Enter to resolve…"
                value={query}
                onChange={e => { setQuery(e.target.value); if (!e.target.value.trim()) setResolution(null); }}
                aria-label="Filter or resolve component"
              />
              {query && (
                <button type="button" className="icon-btn xs" onClick={() => { setQuery(''); setResolution(null); }} aria-label="Clear">
                  <Icon name="x" size={12} />
                </button>
              )}
            </div>
          </form>

          <div className="chips">
            {['P.S.04-A', 'PS40', 'hydraulic pack', 'IV21'].map(x => (
              <button key={x} type="button" className="chip-opt" onClick={() => { setQuery(x); runResolve(x); }}>
                {x}
              </button>
            ))}
          </div>

          {resolution && (
            <div className="resolution">
              <div className="small muted">Normalised key: <span className="mono">{resolution.id_key}</span></div>
              {resolution.matches.length > 0 ? resolution.matches.map(m => (
                <button key={m.entity} type="button" className="res-hit" onClick={() => go('entities', m.entity)}>
                  <Icon name="check" size={15} />
                  <b className="mono">{m.entity}</b>
                  <span>{m.name}</span>
                  <Icon name="arrowRight" size={14} />
                </button>
              )) : (
                <div className="res-miss"><Icon name="minus" size={15} />No entity goes by this name.</div>
              )}
              {resolution.near_misses.map(n => (
                <div key={n.entity} className="near">
                  <Icon name="alert" size={15} />
                  <span>Near miss, not merged: <b className="mono">{n.entity}</b> — {n.why}</span>
                </div>
              ))}
            </div>
          )}

          <div className="ent-list" ref={listRef}>
            {!list && <Loading text="Loading…" />}
            {grouped.map(([etype, rows]) => (
              <div key={etype} className="ent-group">
                <div className="ent-group-head">{humanize(etype)} <em>{rows.length}</em></div>
                {rows.map(e => {
                  const idNorm = e.entity_id.toLowerCase().replace(/[^a-z0-9]/g, '');
                  const nameNorm = (e.name || '').toLowerCase().replace(/[^a-z0-9]/g, '');
                  const sameAsId = !e.name || idNorm === nameNorm;
                  const displayName = sameAsId && e.entity_id.includes('_') ? humanize(e.entity_id) : (e.name || e.entity_id);
                  const showCode = !sameAsId;
                  return (
                    <button
                      type="button"
                      key={e.entity_id}
                      className={`ent-row${e.entity_id === id ? ' on' : ''}`}
                      onClick={() => go('entities', e.entity_id)}
                      title={`${e.entity_id} · ${e.registered ? 'In component register' : 'Not in component register'} · ${e.facts} ${e.facts === 1 ? 'claim' : 'claims'}`}
                    >
                      <span
                        className={`ent-dot${e.registered ? ' reg' : ''}`}
                        aria-label={e.registered ? 'Registered' : 'Unregistered'}
                      />
                      <span className="ent-main">
                        {showCode && <span className="ent-id mono">{e.entity_id}</span>}
                        <span className="ent-name">{displayName}</span>
                      </span>
                      <span className="ent-count tabular">{e.facts}</span>
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        </aside>

        <div className="split-main">
          {id ? (
            <>
              <button type="button" className="back ent-back-mob" onClick={() => go('entities')}>
                <Icon name="arrowLeft" size={15} />All components
              </button>
              <EntityDetail id={id} />
            </>
          ) : (
            <DistinctOverview list={list} />
          )}
        </div>
      </div>
    </>
  );
}

function formatDistinctReason(reason: string, docs: Record<string, DocRow>): string {
  if (/^confusable identifier \(one edit apart\); different register rows$/i.test(reason.trim())) {
    return 'Similar IDs (1 character apart), listed as separate components';
  }
  const m = /^([a-z0-9_-]+)\s+states\s+"([\s\S]+)"$/i.exec(reason.trim());
  if (m) {
    const title = docTitle(docs, m[1]);
    let quote = m[2].trim();
    const inner = /^[a-z0-9_]+\s*=\s*"([\s\S]+)"$/i.exec(quote);
    if (inner) quote = inner[1].trim();
    quote = quote.replace(/^Notes:\s*/i, '');
    return `${title}: “${quote}”`;
  }
  return reason;
}

function DistinctOverview({ list }: { list: EntityRow[] | null }) {
  const { docs, openSource } = useApp();
  const [details, setDetails] = useState<EntityDetailType[] | null>(null);
  const [failed, setFailed] = useState(false);

  const distinctIds = useMemo(() => (list || []).filter(e => e.distinct > 0).map(e => e.entity_id), [list]);

  useEffect(() => {
    if (!list) return;
    if (!distinctIds.length) { setDetails([]); return; }
    let live = true;
    Promise.all(distinctIds.map(eid => api.entity(eid).then(r => r.entities[eid] || Object.values(r.entities)[0])))
      .then(res => { if (live) setDetails(res.filter(Boolean)); })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [list, distinctIds]);

  if (!list || (details === null && !failed)) {
    return (
      <section className="card" style={{ padding: 18 }}>
        <SectionHead title="Look-alike IDs kept apart" aside="loading pairs…" />
        <Skeleton />
      </section>
    );
  }

  if (failed) {
    return (
      <div className="empty">
        <span className="empty-icon"><Icon name="cube" size={22} /></span>
        <div>Select a component from the list to inspect its aliases, distinct look-alike IDs, and extracted claims.</div>
      </div>
    );
  }

  // Deduplicate symmetric pairs (A-B and B-A)
  const seenPairs = new Set<string>();
  const pairs: { a: string; b: string; reason: string; kind: string; evidence: string[] }[] = [];
  for (const d of details || []) {
    for (const x of d.distinct_from) {
      const key = [d.entity_id, x.entity].sort().join('|');
      if (seenPairs.has(key)) continue;
      seenPairs.add(key);
      pairs.push({ a: d.entity_id, b: x.entity, reason: x.reason, kind: x.kind, evidence: x.evidence });
    }
  }

  return (
    <section className="card" style={{ padding: 18 }}>
      <SectionHead title="Look-alike IDs kept apart" aside={`${pairs.length} pairs · never merged`} />
      <p className="muted small" style={{ marginBottom: 12 }}>
        Components with similar names or numbers are kept strictly separate unless a document proves identity.
      </p>
      <div className="table">
        {pairs.map(p => {
          const isStated = p.kind === 'stated';
          const kindLabel = p.kind === 'confusable' ? 'Look-alike ID' : p.kind === 'stated' ? 'Documented rule' : humanize(p.kind);
          return (
            <div className="tr" key={`${p.a}-${p.b}`}>
              <span className="distinct-pair">
                <button type="button" className="distinct-id mono" onClick={() => go('entities', p.a)}>{p.a}</button>
                <span className="distinct-neq" aria-label="not equal to">≠</span>
                <button type="button" className="distinct-id mono" onClick={() => go('entities', p.b)}>{p.b}</button>
              </span>
              <span title={p.reason}>{formatDistinctReason(p.reason, docs)}</span>
              <span className={`pill ${isStated ? 'pill-info' : 'pill-warn'}`}>{kindLabel}</span>
              <span className="tr-act">
                {p.evidence[0] && (
                  <button type="button" className="view-src" onClick={() => openSource(p.evidence[0])}>
                    <Icon name="eye" size={13} />View in source
                  </button>
                )}
              </span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function EntityDetail({ id }: { id: string }) {
  const { docs, openSource } = useApp();
  const [data, setData] = useState<EntityLookup | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => { setData(null); setErr(null); api.entity(id).then(setData).catch(e => setErr(e.message)); }, [id]);
  if (err) return <ErrorBox>Couldn't load {id}: {err}</ErrorBox>;
  if (!data) return <Loading text={`Loading ${id}…`} />;
  const e = data.entities[id] || Object.values(data.entities)[0];
  if (!e) return <ErrorBox>{id} isn't a known entity.</ErrorBox>;

  const seenRepl = new Set<string>();
  const replacedFacts = e.facts.filter(f => {
    if (!/supersed|replac/i.test(f.predicate)) return false;
    const k = `${f.predicate}|${f.statement}`;
    if (seenRepl.has(k)) return false;
    seenRepl.add(k);
    return true;
  });
  const byPred: Record<string, Fact[]> = {};
  e.facts.forEach(f => (byPred[f.predicate] ||= []).push(f));

  return (
    <>
      {/* 1. Name and ID + 2. part-of / replaced-by relations */}
      <section className="card ent-hero">
        <span className="eyebrow-sm">{humanize(e.etype)}{e.registered ? ' · in the component register' : ' · not in the register'}</span>
        <h1 className="doc-title"><span className="mono">{e.entity_id}</span> <span className="muted">{e.name}</span></h1>
        {e.part_of && (
          <p className="small">
            Part of <button type="button" className="link-btn mono" onClick={() => go('entities', e.part_of!)}>{e.part_of}</button> — modelled separately so its connections aren&apos;t attributed to the whole.
          </p>
        )}
        {replacedFacts.length > 0 && (
          <div className="ent-rels">
            {replacedFacts.map(rf => (
              <div key={rf.claim_id} className="small">
                <b>{humanize(rf.predicate)}:</b> {rf.statement}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* 3. Not the same as */}
      {e.distinct_from.length > 0 && (
        <>
          <SectionHead title="Not the same as" aside="never merged, even when IDs look alike" />
          <div className="table card">
            {e.distinct_from.map(x => {
              const isStated = x.kind === 'stated';
              const kindLabel = x.kind === 'confusable' ? 'Look-alike ID' : x.kind === 'stated' ? 'Documented rule' : humanize(x.kind);
              return (
                <div className="tr" key={x.entity}>
                  <button type="button" className="distinct-id mono" onClick={() => go('entities', x.entity)}>{x.entity}</button>
                  <span title={x.reason}>{formatDistinctReason(x.reason, docs)}</span>
                  <span className={`pill ${isStated ? 'pill-info' : 'pill-warn'}`}>{kindLabel}</span>
                  <span className="tr-act">
                    {x.evidence.slice(0, 2).map((ev, ei) => (
                      <button key={ev} type="button" className="view-src" onClick={() => openSource(ev)}>
                        <Icon name="eye" size={13} />{x.evidence.length > 1 ? `source ${ei + 1}` : 'source'}
                      </button>
                    ))}
                  </span>
                </div>
              );
            })}
          </div>
        </>
      )}

      {/* 4. Names and why each is linked */}
      <SectionHead title="Names it goes by" aside={`${e.aliases.length} · every link has a reason`} />
      <div className="table card">
        {e.aliases.map(a => (
          <div className="tr" key={a.surface}>
            <span className="mono"><b>{a.surface}</b></span>
            <span>{RULE_LABEL[a.rule] || humanize(a.rule)}{a.note && <span className="muted small"> — {a.note}</span>}</span>
            <span className="tabular small muted">{a.confidence.toFixed(2)}</span>
            <span className="tr-act">
              {a.evidence.slice(0, 2).map((ev, ei) => (
                <button key={ev} type="button" className="view-src" onClick={() => openSource(ev)}>
                  <Icon name="eye" size={13} />{a.evidence.length > 1 ? `source ${ei + 1}` : 'source'}
                </button>
              ))}
            </span>
          </div>
        ))}
      </div>

      {/* 5. Facts grouped by property */}
      <SectionHead title="Facts" aside={`${e.facts.length} across ${Object.keys(byPred).length} properties`} />
      {Object.entries(byPred).map(([p, fs]) => (
        <div key={p} className="pred-group">
          <h3 className="pred-title">{humanize(p)} <em>{fs.length}</em></h3>
          <div className="facts">{fs.map((f, i) => <FactCard key={f.claim_id} fact={f} index={i} />)}</div>
        </div>
      ))}

      {/* 6. Documents that mention it */}
      {e.mentioned_in.length > 0 && (
        <>
          <SectionHead title="Documents that mention it" aside={`${e.mentioned_in.length} documents`} />
          <div className="pill-row">
            {e.mentioned_in.map(d => (
              <button key={d} type="button" className="pill pill-btn" onClick={() => go('documents', d)}>
                {docTitle(docs, d)}
              </button>
            ))}
          </div>
        </>
      )}
    </>
  );
}
