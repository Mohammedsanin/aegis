import { useEffect, useMemo, useState } from 'react';
import { api, type DocRow, type DocumentDetail } from '../api';
import { formatClaimStatement } from '../components/FactCard';
import { Icon } from '../components/Icon';
import { Empty, ErrorBox, Loading, PageHead, SectionHead, TierTag } from '../components/ui';
import { useApp } from '../context';
import { FORMAT_LABEL, TIERS, claimTypeLabel, docFile, docName, docTitle, formatLocator, go, humanize } from '../lib';

type SortKey = 'document' | 'trust' | 'segments' | 'claims';

export function DocumentsView({ id }: { id?: string }) {
  return id ? <DocumentDetailView id={id} /> : <DocumentLibrary />;
}

function DocumentLibrary() {
  const { meta, docs } = useApp();
  const [query, setQuery] = useState('');
  const [fmtFilter, setFmtFilter] = useState('all');
  const [tierFilter, setTierFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [revFilter, setRevFilter] = useState('all');
  const [sortKey, setSortKey] = useState<SortKey>('trust');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  const options = useMemo(() => {
    const list = meta?.docs || [];
    const fmts = Array.from(new Set(list.map(d => d.fmt))).sort();
    const tiers = Object.keys(TIERS).filter(t => list.some(d => d.trust_tier === t));
    const statuses = Array.from(new Set(list.map(d => d.status))).sort();
    const revs = Array.from(new Set(list.map(d => d.revision).filter(Boolean) as string[])).sort();
    return { fmts, tiers, statuses, revs };
  }, [meta]);

  const toggleSort = (k: SortKey) => {
    if (sortKey === k) setSortDir(d => (d === 'asc' ? 'desc' : 'asc'));
    else {
      setSortKey(k);
      setSortDir(k === 'document' ? 'asc' : 'desc');
    }
  };

  const shown = useMemo(() => {
    const list = meta?.docs || [];
    const q = query.trim().toLowerCase();
    const filtered = list.filter(d => {
      if (fmtFilter !== 'all' && d.fmt !== fmtFilter) return false;
      if (tierFilter !== 'all' && d.trust_tier !== tierFilter) return false;
      if (statusFilter !== 'all' && d.status !== statusFilter) return false;
      if (revFilter !== 'all' && (d.revision || '') !== revFilter) return false;
      if (q && !`${d.doc_id} ${d.doc_number || ''} ${d.title} ${d.path} ${d.fmt} ${d.reason}`.toLowerCase().includes(q)) return false;
      return true;
    });

    const dir = sortDir === 'asc' ? 1 : -1;
    return [...filtered].sort((a, b) => {
      if (sortKey === 'document') return docTitle(docs, a.doc_id).localeCompare(docTitle(docs, b.doc_id)) * dir;
      if (sortKey === 'trust') return (a.trust - b.trust) * dir;
      if (sortKey === 'segments') return ((a.segments || 0) - (b.segments || 0)) * dir;
      return (a.facts - b.facts) * dir;
    });
  }, [meta, docs, query, fmtFilter, tierFilter, statusFilter, revFilter, sortKey, sortDir]);

  if (!meta) return <Loading text="Loading the document library…" />;

  const hasFilters = Boolean(query || fmtFilter !== 'all' || tierFilter !== 'all' || statusFilter !== 'all' || revFilter !== 'all');
  const clearFilters = () => { setQuery(''); setFmtFilter('all'); setTierFilter('all'); setStatusFilter('all'); setRevFilter('all'); };
  const countText = shown.length === meta.documents ? `${meta.documents} documents` : `${shown.length} of ${meta.documents} documents`;

  const sortArrow = (k: SortKey) => sortKey === k ? (sortDir === 'asc' ? ' ↑' : ' ↓') : '';

  return (
    <>
      <PageHead
        icon="doc"
        title="Documents"
        sub={<>{countText} across {options.fmts.length} formats. Trust comes from document metadata and revision control, never from numeric values.</>}
      />

      <div className="filter-bar card">
        <div className="search-field grow">
          <Icon name="search" size={15} />
          <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search by ID, title, path, or note…" aria-label="Search documents" />
        </div>
        <div className="filter-selects">
          <select aria-label="Filter by format" value={fmtFilter} onChange={e => setFmtFilter(e.target.value)}>
            <option value="all">All formats</option>
            {options.fmts.map(f => <option key={f} value={f}>{FORMAT_LABEL[f] || f}</option>)}
          </select>
          <select aria-label="Filter by trust tier" value={tierFilter} onChange={e => setTierFilter(e.target.value)}>
            <option value="all">All trust tiers</option>
            {options.tiers.map(t => <option key={t} value={t}>{TIERS[t]?.label || humanize(t)}</option>)}
          </select>
          <select aria-label="Filter by status" value={statusFilter} onChange={e => setStatusFilter(e.target.value)}>
            <option value="all">All statuses</option>
            {options.statuses.map(s => <option key={s} value={s}>{humanize(s)}</option>)}
          </select>
          <select aria-label="Filter by revision" value={revFilter} onChange={e => setRevFilter(e.target.value)}>
            <option value="all">All revisions</option>
            {options.revs.map(r => <option key={r} value={r}>Rev {r}</option>)}
          </select>
          {hasFilters && (
            <button type="button" className="btn btn-ghost sm" onClick={clearFilters}>
              <Icon name="x" size={14} />Reset
            </button>
          )}
        </div>
      </div>

      {!shown.length ? (
        <Empty>No documents match the current filters.</Empty>
      ) : (
        <div className="card doc-table-wrap">
          <table className="data-table doc-table">
            <thead>
              <tr>
                <th>
                  <button type="button" className="th-sort" onClick={() => toggleSort('document')}>
                    Document{sortArrow('document')}
                  </button>
                </th>
                <th>Type</th>
                <th>Revision</th>
                <th>
                  <button type="button" className="th-sort" onClick={() => toggleSort('trust')}>
                    Trust &amp; Status{sortArrow('trust')}
                  </button>
                </th>
                <th className="num">
                  <button type="button" className="th-sort num" onClick={() => toggleSort('segments')}>
                    Segments{sortArrow('segments')}
                  </button>
                </th>
                <th className="num">
                  <button type="button" className="th-sort num" onClick={() => toggleSort('claims')}>
                    Claims{sortArrow('claims')}
                  </button>
                </th>
                <th>Classification Note</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((d: DocRow) => {
                const title = docTitle(docs, d.doc_id);
                const file = docFile(docs, d.doc_id);
                const subParts = [d.doc_number, file].filter((v, i, arr) => v && arr.indexOf(v) === i && v.toLowerCase() !== title.toLowerCase());
                const note = d.reason || d.scope || '—';
                return (
                  <tr
                    key={d.doc_id}
                    className="clickable-row doc-row"
                    onClick={() => go('documents', d.doc_id)}
                    tabIndex={0}
                    onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go('documents', d.doc_id); } }}
                  >
                    <td>
                      <div className="td-doc-compact">
                        <b>{title}</b>
                        {subParts.length > 0 && <small className="muted">{subParts.join(' · ')}</small>}
                      </div>
                    </td>
                    <td><span className="tag">{FORMAT_LABEL[d.fmt] || d.fmt}</span></td>
                    <td className="tabular">
                      {d.revision ? `Rev ${d.revision}` : <span className="visually-hidden">No revision stated</span>}
                    </td>
                    <td>
                      <div className="td-trust-status" title={`Source trust ${d.trust.toFixed(2)}`}>
                        <TierTag tier={d.trust_tier} />
                        {d.status === 'current'
                          ? <span className="small muted">current</span>
                          : <span className={`pill pill-st-${d.status}`}>{humanize(d.status)}</span>}
                      </div>
                    </td>
                    <td className="num tabular">{d.segments}</td>
                    <td className="num tabular">{d.facts}</td>
                    <td className="td-reason-ellipsis" title={note}>{note}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function DocumentDetailView({ id }: { id: string }) {
  const { docs, openSource, openDocPage } = useApp();
  const [d, setD] = useState<DocumentDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tab, setTab] = useState<'facts' | 'segments'>('facts');
  const [filter, setFilter] = useState('');

  useEffect(() => { setD(null); setErr(null); api.document(id).then(setD).catch(e => setErr(e.message)); }, [id]);
  const segs = useMemo(() => (d?.segments_list || []).filter(s => !filter || `${s.text} ${s.locator} ${s.kind}`.toLowerCase().includes(filter.toLowerCase())), [d, filter]);

  if (err) return <ErrorBox>Couldn't load this document: {err}</ErrorBox>;
  if (!d) return <Loading text="Loading document details…" />;
  const ocr = (d.ingest as { ocr?: { mean_conf?: number; estimated_skew_deg?: number } }).ocr;
  const title = docTitle(docs, d.doc_id);

  return (
    <>
      <button type="button" className="back" onClick={() => go('documents')}>
        <Icon name="arrowLeft" size={15} />All documents
      </button>

      <section className="card doc-hero">
        <div className="doc-hero-main">
          <div className="pill-row" title={`Source trust ${d.trust.toFixed(2)}`}>
            <TierTag tier={d.trust_tier} />
            <span className="pill">{FORMAT_LABEL[d.fmt] || d.fmt}</span>
            <span className="pill">{humanize(d.status)}</span>
            {!d.normative && <span className="pill">non-normative</span>}
          </div>
          <h1 className="doc-title">{title}</h1>
          <p className="muted">{docName(docs, d.doc_id)}</p>
          <dl className="doc-facts">
            <div><dt>File</dt><dd>{d.path}</dd></div>
            <div><dt>Scope</dt><dd>{d.scope}</dd></div>
            <div><dt>Revision</dt><dd>{d.revision ? `Rev ${d.revision}` : 'No revision stated'}</dd></div>
            <div><dt>Extracted</dt><dd>{d.segments} segments · {d.facts} claims</dd></div>
            {ocr && (
              <div>
                <dt>OCR Stats</dt>
                <dd>
                  mean conf {ocr.mean_conf}
                  {ocr.estimated_skew_deg !== undefined ? ` · skew ${ocr.estimated_skew_deg}°` : ''}
                </dd>
              </div>
            )}
          </dl>
        </div>
        <div className="why-trust">
          <span className="eyebrow-sm"><Icon name="shield" size={13} />Trust Classification</span>
          <ul>{d.classification_reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
        </div>
      </section>

      {d.pages > 0 && (
        <>
          <SectionHead title="Source Pages" aside={`${d.pages} page${d.pages > 1 ? 's' : ''} · click any page to inspect`} />
          <div className="pages">
            {Array.from({ length: d.pages }, (_, i) => (
              <button
                key={i}
                type="button"
                className="page-thumb"
                onClick={() => openDocPage(d.doc_id, i + 1)}
              >
                <img loading="lazy" src={`/api/page.png?doc=${encodeURIComponent(d.doc_id)}&page=${i + 1}`} alt={`Page ${i + 1}`} />
                <span>Page {i + 1}<Icon name="eye" size={12} /></span>
              </button>
            ))}
          </div>
        </>
      )}

      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={tab === 'facts'} className={tab === 'facts' ? 'on' : ''} onClick={() => setTab('facts')}>
          Claims <em>{d.claims.length}</em>
        </button>
        <button role="tab" aria-selected={tab === 'segments'} className={tab === 'segments' ? 'on' : ''} onClick={() => setTab('segments')}>
          Extracted Segments <em>{d.segments_list.length}</em>
        </button>
      </div>

      <div className="tabpanel">
        {tab === 'facts' && (d.claims.length
          ? (
            <div className="card table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Claim</th>
                    <th>Applies to</th>
                    <th>Type</th>
                    <th className="num">Conf.</th>
                    <th>Source</th>
                  </tr>
                </thead>
                <tbody>
                  {d.claims.map(f => {
                    const ev = f.evidence[0];
                    return (
                      <tr key={f.claim_id}>
                        <td className="mono faint">{f.claim_id}</td>
                        <td>
                          <div className="doc-claim-text" title={f.statement}>{formatClaimStatement(f)}</div>
                          {ev?.raw_ocr && <div className="ocr mono" style={{ marginTop: 4 }}><b>Raw OCR:</b> {ev.raw_ocr}</div>}
                        </td>
                        <td className="small muted" title={f.scope}>{f.scope === 'applicability not stated' ? '—' : f.scope}</td>
                        <td><span className={`pill pill-${f.kind === 'spec' ? f.status : f.kind}`}>{claimTypeLabel(f, docs) || humanize(f.kind)}</span></td>
                        <td className="num tabular small muted">{Math.round(f.confidence * 100)}%</td>
                        <td>
                          {ev ? (
                            <button type="button" className="view-src" onClick={() => openSource(ev.seg_id)} title={ev.locator || ev.path}>
                              <Icon name="eye" size={13} />View in source
                            </button>
                          ) : '—'}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )
          : <Empty icon="minus">No claims were extracted from this document{d.status === 'out_of_scope' ? ' — it is out of scope and excluded from evidence' : ''}.</Empty>)}
        {tab === 'segments' && (
          <>
            <div className="search-field wide">
              <Icon name="search" size={16} />
              <input placeholder="Filter segments by text or locator…" value={filter} onChange={e => setFilter(e.target.value)} aria-label="Filter segments" />
            </div>
            <div className="seg-table card">
              {segs.map(s => (
                <button type="button" key={s.seg_id} className="seg-row" onClick={() => openSource(s.seg_id)}>
                  <span className="pill">{humanize(s.kind)}</span>
                  <span className="seg-text">{s.text}</span>
                  <span className="muted small hide-sm" title={s.locator}>{s.locator ? formatLocator(s.locator, title) : s.method}</span>
                </button>
              ))}
              {!segs.length && <Empty>Nothing matches “{filter}”.</Empty>}
            </div>
          </>
        )}
      </div>
    </>
  );
}
