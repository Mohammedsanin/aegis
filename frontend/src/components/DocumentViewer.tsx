import { useEffect, useMemo, useRef, useState } from 'react';
import { api, type DocumentDetail, type Fact, type SegmentView } from '../api';
import { useApp, type ViewerTarget } from '../context';
import { FORMAT_LABEL, METHOD_LABEL, docName, go, humanize, labelOf } from '../lib';
import { Icon } from './Icon';
import { SheetTable, isSheet, parseLocatorTags } from './SheetPreview';
import { ErrorBox, Loading, TierTag } from './ui';

type ZoomMode = 'fit-width' | 'fit-page' | number;

/** 3-panel Enterprise Evidence Viewer: PageNavigator | PageRenderer (+HighlightOverlay) | EvidenceInspector. */
export function DocumentViewer({ target, onClose, onNavigate }: {
  target: ViewerTarget;
  onClose: () => void;
  onNavigate: (next: ViewerTarget) => void;
}) {
  const { docs } = useApp();
  const [segView, setSegView] = useState<SegmentView | null>(null);
  const [docDetail, setDocDetail] = useState<DocumentDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const [activePage, setActivePage] = useState<number>(1);
  const [pageInput, setPageInput] = useState<string>('1');
  const [zoom, setZoom] = useState<ZoomMode>('fit-width');
  const [showHighlight, setShowHighlight] = useState<boolean>(true);
  const [fullscreen, setFullscreen] = useState<boolean>(false);
  const [leftOpen, setLeftOpen] = useState<boolean>(() => typeof window === 'undefined' ? true : window.innerWidth > 1080);
  const [rightOpen, setRightOpen] = useState<boolean>(() => typeof window === 'undefined' ? true : window.innerWidth > 900);
  const [mobilePane, setMobilePane] = useState<'page' | 'nav' | 'inspector'>('page');
  const [docSearch, setDocSearch] = useState<string>('');
  const [imgLoaded, setImgLoaded] = useState<boolean>(false);
  const [naturalSize, setNaturalSize] = useState<{ w: number; h: number } | null>(null);

  const closeRef = useRef<HTMLButtonElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const canvasWrapRef = useRef<HTMLDivElement>(null);

  const activeDocId = target.kind === 'segment' ? segView?.doc.doc_id : target.docId;

  // Load segment view when target is a segment
  useEffect(() => {
    setErr(null);
    setImgLoaded(false);
    if (target.kind === 'segment') {
      setSegView(null);
      api.segment(target.segId)
        .then(v => {
          setSegView(v);
          const p = v.image?.page || 1;
          setActivePage(p);
          setPageInput(String(p));
          if (v.image) setNaturalSize({ w: v.image.width, h: v.image.height });
        })
        .catch(e => setErr(e.message));
    } else {
      setSegView(null);
      setActivePage(target.page);
      setPageInput(String(target.page));
    }
  }, [target]);

  // Load full document detail (segments_list + claims + pages) for navigator & inspector
  useEffect(() => {
    if (!activeDocId) return;
    setDocDetail(prev => (prev?.doc_id === activeDocId ? prev : null));
    api.document(activeDocId)
      .then(d => setDocDetail(d))
      .catch(() => { /* fallback gracefully if document detail fails */ });
  }, [activeDocId]);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (fullscreen) setFullscreen(false);
        else onClose();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, fullscreen]);

  // Scroll highlight box into view when image loads or zoom changes
  useEffect(() => {
    if (imgLoaded && showHighlight && boxRef.current) {
      boxRef.current.scrollIntoView({ block: 'center', inline: 'center', behavior: 'smooth' });
    }
  }, [imgLoaded, zoom, showHighlight, activePage]);

  const docMeta = segView?.doc || (docDetail ? {
    doc_id: docDetail.doc_id,
    title: docDetail.title,
    doc_number: docDetail.doc_number,
    revision: docDetail.revision,
    path: docDetail.path,
    fmt: docDetail.fmt,
    trust_tier: docDetail.trust_tier,
    status: docDetail.status,
  } : null);

  const totalPages = segView?.image?.pages || docDetail?.pages || 0;
  const hasPages = totalPages > 0 && (docMeta?.fmt === 'pdf' || docMeta?.fmt === 'pdf-scanned' || docMeta?.fmt === 'png');
  const showLeftNav = leftOpen && hasPages;

  // Determine whether we are viewing the exact page where the segment's highlight lives
  const highlightPage = segView?.image?.page ?? null;
  const boxesOnCurrentPage = useMemo(() => {
    if (!segView?.image || !showHighlight) return [];
    if (activePage !== highlightPage) return [];
    return segView.image.boxes || [];
  }, [segView, showHighlight, activePage, highlightPage]);

  const pageImageUrl = docMeta && hasPages
    ? (segView?.image && activePage === segView.image.page
      ? segView.image.url
      : `/api/page.png?doc=${encodeURIComponent(docMeta.doc_id)}&page=${activePage}`)
    : null;

  const filteredSegments = useMemo(() => {
    const list = docDetail?.segments_list || [];
    const q = docSearch.trim().toLowerCase();
    if (!q) return list;
    return list.filter(s =>
      s.text.toLowerCase().includes(q) ||
      s.locator.toLowerCase().includes(q) ||
      s.kind.toLowerCase().includes(q) ||
      s.seg_id.toLowerCase().includes(q)
    );
  }, [docDetail, docSearch]);

  // Related claims for the current segment & document
  const { matchingClaims, otherClaims } = useMemo(() => {
    const all = docDetail?.claims || [];
    if (target.kind !== 'segment') return { matchingClaims: [] as Fact[], otherClaims: all };
    const matched: Fact[] = [];
    const rest: Fact[] = [];
    for (const c of all) {
      if (c.evidence.some(ev => ev.seg_id === target.segId)) matched.push(c);
      else rest.push(c);
    }
    return { matchingClaims: matched, otherClaims: rest };
  }, [docDetail, target]);

  const goPage = (p: number) => {
    if (!totalPages) return;
    const clamped = Math.max(1, Math.min(totalPages, p));
    setActivePage(clamped);
    setPageInput(String(clamped));
    setImgLoaded(false);
  };

  const commitPageInput = () => {
    const n = parseInt(pageInput, 10);
    if (!Number.isNaN(n)) goPage(n);
    else setPageInput(String(activePage));
  };

  const zoomPercent = typeof zoom === 'number' ? Math.round(zoom * 100) : null;
  const stepZoom = (delta: number) => {
    const base = typeof zoom === 'number' ? zoom : 1;
    const next = Math.max(0.4, Math.min(3, Math.round((base + delta) * 10) / 10));
    setZoom(next);
  };

  const pageWidthPx = useMemo(() => {
    if (typeof zoom === 'number' && naturalSize) return Math.round(naturalSize.w * zoom);
    return undefined;
  }, [zoom, naturalSize]);

  const activeSegId = target.kind === 'segment' ? target.segId : null;

  return (
    <div className="ev-backdrop" onMouseDown={onClose}>
      <div
        className={`ev-modal${fullscreen ? ' ev-full' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-label="Evidence viewer"
        onMouseDown={e => e.stopPropagation()}
      >
        {/* Top Bar */}
        <header className="ev-header">
          <div className="ev-header-l">
            {hasPages && (
              <button
                type="button"
                className={`icon-btn sm${leftOpen ? ' active' : ''}`}
                onClick={() => {
                  setLeftOpen(o => !o);
                  setMobilePane(p => (p === 'nav' ? 'page' : 'nav'));
                }}
                title="Toggle page navigator"
                aria-label="Toggle page navigator"
              >
                <Icon name="panelLeft" size={16} />
              </button>
            )}
            <div className="ev-title-group">
              <div className="ev-title-row">
                <span className="ev-doc-name">{docMeta ? docName(docs, docMeta.doc_id) : 'Loading source…'}</span>
                {docMeta && <TierTag tier={docMeta.trust_tier} />}
                {docMeta && <span className="tag">{FORMAT_LABEL[docMeta.fmt] || docMeta.fmt}</span>}
              </div>
              {docMeta && <div className="ev-doc-sub mono">{docMeta.title} · {docMeta.path}</div>}
            </div>
          </div>

          <div className="ev-header-r">
            {docMeta && (
              <button
                type="button"
                className="btn btn-ghost sm hide-sm"
                onClick={() => { onClose(); go('documents', docMeta.doc_id); }}
              >
                <Icon name="doc" size={14} />Open document
              </button>
            )}
            <button
              type="button"
              className="icon-btn sm hide-sm"
              onClick={() => setFullscreen(f => !f)}
              title={fullscreen ? 'Exit fullscreen' : 'Fullscreen'}
              aria-label={fullscreen ? 'Exit fullscreen' : 'Fullscreen'}
            >
              <Icon name={fullscreen ? 'minimize' : 'maximize'} size={16} />
            </button>
            <button
              type="button"
              className={`icon-btn sm${rightOpen ? ' active' : ''}`}
              onClick={() => {
                setRightOpen(o => !o);
                setMobilePane(p => (p === 'inspector' ? 'page' : 'inspector'));
              }}
              title="Toggle evidence inspector"
              aria-label="Toggle evidence inspector"
            >
              <Icon name="panelRight" size={16} />
            </button>
            <button ref={closeRef} type="button" className="icon-btn sm" onClick={onClose} aria-label="Close evidence viewer">
              <Icon name="x" size={17} />
            </button>
          </div>
        </header>

        {/* Mobile pane switcher */}
        <div className="ev-mobile-tabs" role="tablist" aria-label="Viewer panels">
          <button type="button" role="tab" aria-selected={mobilePane === 'nav'} className={mobilePane === 'nav' ? 'on' : ''} onClick={() => setMobilePane('nav')}>
            {hasPages ? `Pages (${totalPages})` : 'Outline'}
          </button>
          <button type="button" role="tab" aria-selected={mobilePane === 'page'} className={mobilePane === 'page' ? 'on' : ''} onClick={() => setMobilePane('page')}>
            Source
          </button>
          <button type="button" role="tab" aria-selected={mobilePane === 'inspector'} className={mobilePane === 'inspector' ? 'on' : ''} onClick={() => setMobilePane('inspector')}>
            Inspector
          </button>
        </div>

        {err && <div className="ev-err"><ErrorBox>Couldn't open this source: {err}</ErrorBox></div>}
        {!err && !docMeta && <div className="ev-loading"><Loading text="Loading original document…" /></div>}

        {!err && docMeta && (
          <div className={`ev-body${!showLeftNav ? ' no-left' : ''}${!rightOpen ? ' no-right' : ''}`}>
            {/* LEFT PANEL: PageNavigator + Search in Document */}
            <aside className={`ev-nav${mobilePane === 'nav' ? ' mob-show' : ''}`} aria-label="Document navigator">
              <div className="ev-nav-search">
                <Icon name="search" size={14} />
                <input
                  value={docSearch}
                  onChange={e => setDocSearch(e.target.value)}
                  placeholder="Search in document…"
                  aria-label="Search in document"
                />
                {docSearch && (
                  <button type="button" className="icon-btn xs" onClick={() => setDocSearch('')} aria-label="Clear search">
                    <Icon name="x" size={12} />
                  </button>
                )}
              </div>

              {docSearch.trim() ? (
                <div className="ev-nav-list">
                  <div className="ev-nav-label">{filteredSegments.length} matching segment{filteredSegments.length === 1 ? '' : 's'}</div>
                  {filteredSegments.map(s => (
                    <button
                      key={s.seg_id}
                      type="button"
                      className={`ev-seg-hit${s.seg_id === activeSegId ? ' on' : ''}`}
                      onClick={() => {
                        onNavigate({ kind: 'segment', segId: s.seg_id });
                        setMobilePane('page');
                      }}
                    >
                      <span className="ev-seg-hit-loc">{parseLocatorTags(s.locator).map(t => `${t.k} ${t.v}`).join(' · ') || humanize(s.kind)}</span>
                      <span className="ev-seg-hit-txt">{s.text.replace(/\s*\|\s*/g, ' · ')}</span>
                    </button>
                  ))}
                  {!filteredSegments.length && <div className="ev-empty-sm">No segments match “{docSearch}”.</div>}
                </div>
              ) : hasPages ? (
                <div className="ev-nav-pages">
                  <div className="ev-nav-label">Pages ({totalPages})</div>
                  <div className="ev-thumb-list">
                    {Array.from({ length: totalPages }, (_, i) => {
                      const p = i + 1;
                      const isCurrent = p === activePage;
                      const isCited = p === highlightPage;
                      return (
                        <button
                          key={p}
                          type="button"
                          className={`ev-thumb${isCurrent ? ' on' : ''}${isCited ? ' cited' : ''}`}
                          onClick={() => { goPage(p); setMobilePane('page'); }}
                        >
                          <div className="ev-thumb-img">
                            <img
                              loading="lazy"
                              src={`/api/page.png?doc=${encodeURIComponent(docMeta.doc_id)}&page=${p}`}
                              alt={`Page ${p}`}
                            />
                          </div>
                          <span className="ev-thumb-cap">
                            <span>Page {p}</span>
                            {isCited && <span className="ev-cited-dot" title="Contains cited evidence" />}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ) : (
                <div className="ev-nav-list">
                  <div className="ev-nav-label">Sections &amp; Locators ({docDetail?.segments_list.length ?? 0})</div>
                  {(docDetail?.segments_list || []).map(s => (
                    <button
                      key={s.seg_id}
                      type="button"
                      className={`ev-seg-hit${s.seg_id === activeSegId ? ' on' : ''}`}
                      onClick={() => {
                        onNavigate({ kind: 'segment', segId: s.seg_id });
                        setMobilePane('page');
                      }}
                    >
                      <span className="ev-seg-hit-loc">{parseLocatorTags(s.locator).map(t => `${t.k} ${t.v}`).join(' · ') || humanize(s.kind)}</span>
                      <span className="ev-seg-hit-txt">{s.text.replace(/\s*\|\s*/g, ' · ')}</span>
                    </button>
                  ))}
                </div>
              )}
            </aside>

            {/* CENTER PANEL: PageRenderer + HighlightOverlay OR Structured Non-PDF Preview */}
            <main className={`ev-center${mobilePane === 'page' ? ' mob-show' : ''}`}>
              {hasPages ? (
                <>
                  <div className="ev-toolbar">
                    <div className="ev-tb-group">
                      <button type="button" className="icon-btn sm" disabled={activePage <= 1} onClick={() => goPage(activePage - 1)} title="Previous page" aria-label="Previous page">
                        <Icon name="chevronLeft" size={16} />
                      </button>
                      <div className="ev-page-jump">
                        <input
                          type="text"
                          inputMode="numeric"
                          value={pageInput}
                          onChange={e => setPageInput(e.target.value)}
                          onBlur={commitPageInput}
                          onKeyDown={e => { if (e.key === 'Enter') commitPageInput(); }}
                          aria-label="Page number"
                        />
                        <span className="muted">/ {totalPages}</span>
                      </div>
                      <button type="button" className="icon-btn sm" disabled={activePage >= totalPages} onClick={() => goPage(activePage + 1)} title="Next page" aria-label="Next page">
                        <Icon name="chevronRight" size={16} />
                      </button>
                    </div>

                    <div className="ev-tb-group">
                      <button type="button" className="icon-btn sm" onClick={() => stepZoom(-0.2)} title="Zoom out" aria-label="Zoom out">
                        <Icon name="zoomOut" size={16} />
                      </button>
                      <span className="ev-zoom-readout mono">
                        {zoomPercent ? `${zoomPercent}%` : zoom === 'fit-width' ? 'Fit width' : 'Fit page'}
                      </span>
                      <button type="button" className="icon-btn sm" onClick={() => stepZoom(0.2)} title="Zoom in" aria-label="Zoom in">
                        <Icon name="zoomIn" size={16} />
                      </button>
                      <button type="button" className={`btn btn-ghost xs${zoom === 'fit-width' ? ' on' : ''}`} onClick={() => setZoom('fit-width')}>
                        Fit width
                      </button>
                      <button type="button" className={`btn btn-ghost xs${zoom === 'fit-page' ? ' on' : ''}`} onClick={() => setZoom('fit-page')}>
                        Fit page
                      </button>
                    </div>

                    <div className="ev-tb-group">
                      {segView?.image && (
                        <button
                          type="button"
                          className={`btn btn-ghost xs${showHighlight ? ' on' : ''}`}
                          onClick={() => setShowHighlight(h => !h)}
                          aria-pressed={showHighlight}
                        >
                          <span className={`ev-hl-swatch${showHighlight ? ' on' : ''}`} />
                          Highlight {showHighlight ? 'On' : 'Off'}
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Honest geometry banner when segment has no bbox */}
                  {segView && segView.image && activePage === highlightPage && segView.image.boxes.length === 0 && (
                    <div className="ev-no-bbox" role="status">
                      <Icon name="info" size={15} />
                      <span>Exact region not available for this segment — showing page {activePage} and section context.</span>
                    </div>
                  )}

                  {segView && highlightPage && activePage !== highlightPage && (
                    <div className="ev-no-bbox" role="status">
                      <Icon name="info" size={15} />
                      <span>
                        Cited evidence is on page {highlightPage}.{' '}
                        <button type="button" className="link-btn" onClick={() => goPage(highlightPage)}>Jump to page {highlightPage}</button>
                      </span>
                    </div>
                  )}

                  <div className={`ev-canvas-scroll zoom-${typeof zoom === 'string' ? zoom : 'custom'}`} ref={canvasWrapRef}>
                    {pageImageUrl && (
                      <div
                        className="ev-page-sheet"
                        style={pageWidthPx ? { width: `${pageWidthPx}px` } : undefined}
                      >
                        <img
                          src={pageImageUrl}
                          alt={`Page ${activePage} of ${docMeta.path}`}
                          onLoad={e => {
                            setImgLoaded(true);
                            const img = e.currentTarget;
                            if (img.naturalWidth && img.naturalHeight) {
                              setNaturalSize({ w: img.naturalWidth, h: img.naturalHeight });
                            }
                          }}
                        />
                        {segView?.image && boxesOnCurrentPage.map((b, i) => {
                          const w = segView.image!.width;
                          const h = segView.image!.height;
                          return (
                            <div
                              key={`${activePage}-${i}`}
                              ref={i === 0 ? boxRef : undefined}
                              className={`ev-hl-box${i === 0 ? ' primary' : ''}`}
                              style={{
                                left: `${(b[0] / w) * 100}%`,
                                top: `${(b[1] / h) * 100}%`,
                                width: `${((b[2] - b[0]) / w) * 100}%`,
                                height: `${((b[3] - b[1]) / h) * 100}%`,
                              }}
                              title={i === 0 ? 'Cited evidence region' : 'Connected diagram node'}
                            />
                          );
                        })}
                      </div>
                    )}
                  </div>
                </>
              ) : (
                /* Non-PDF / Non-paged structured preview (XLSX, DOCX, PPTX, HTML, JSON) */
                <NonPagedPreview
                  doc={docMeta}
                  segView={segView}
                  docDetail={docDetail}
                  activeSegId={activeSegId}
                  onSelectSegment={id => onNavigate({ kind: 'segment', segId: id })}
                />
              )}
            </main>

            {/* RIGHT PANEL: EvidenceInspector */}
            <aside className={`ev-inspector${mobilePane === 'inspector' ? ' mob-show' : ''}`} aria-label="Evidence inspector">
              <div className="ev-insp-head">
                <span className="eyebrow-sm">Evidence Inspector</span>
              </div>
              <div className="ev-insp-body">
                {segView && (
                  <>
                    <section className="ev-insp-sec">
                      <h4>Locator &amp; Extraction</h4>
                      <div className="ev-kv-grid">
                        <div><span>Segment</span><b className="mono">{segView.segment.seg_id}</b></div>
                        <div><span>Method</span><b>{labelOf(METHOD_LABEL, segView.segment.method)}</b></div>
                        <div><span>Confidence</span><b className="tabular">{Math.round(segView.segment.confidence * 100)}%</b></div>
                        <div><span>Kind</span><b>{humanize(segView.segment.kind)}</b></div>
                      </div>
                      <div className="ev-loc-pills">
                        {parseLocatorTags(segView.segment.locator).map((t, i) => (
                          <span key={i} className="ev-loc-pill">
                            <small>{t.k}</small>
                            <b className="mono">{t.v}</b>
                          </span>
                        ))}
                        {!segView.segment.locator && <span className="muted small">No locator recorded</span>}
                      </div>
                    </section>

                    <section className="ev-insp-sec">
                      <h4>Extracted Passage</h4>
                      {segView.segment.text.includes(' | ') ? (
                        <div className="ev-side-kv">
                          {segView.segment.text.split(/\s*\|\s*/).map((part, i) => {
                            const idx = part.indexOf(':');
                            return idx > 0 ? (
                              <div key={i} className="ev-side-kv-row">
                                <span>{part.slice(0, idx).trim()}</span>
                                <b>{part.slice(idx + 1).trim()}</b>
                              </div>
                            ) : <div key={i} className="ev-side-kv-row"><b>{part}</b></div>;
                          })}
                        </div>
                      ) : (
                        <blockquote className="ev-quote">{segView.segment.text}</blockquote>
                      )}
                      {segView.segment.raw_text && segView.segment.raw_text !== segView.segment.text && (
                        <div className="ocr mono">
                          <b>Raw OCR before repair:</b> {segView.segment.raw_text}
                        </div>
                      )}
                    </section>
                  </>
                )}

                {matchingClaims.length > 0 && (
                  <section className="ev-insp-sec">
                    <h4>Claims Supported by This Passage ({matchingClaims.length})</h4>
                    <div className="ev-claim-list">
                      {matchingClaims.map(c => (
                        <div key={c.claim_id} className="ev-claim-mini">
                          <div className="ev-claim-mini-top">
                            <span className="mono">{c.claim_id}</span>
                            <span className={`pill pill-${c.kind === 'spec' ? c.status : c.kind}`}>{c.status}</span>
                            <span className="mono faint">{Math.round(c.confidence * 100)}%</span>
                          </div>
                          <p>{c.statement}</p>
                          <div className="ev-claim-scope"><Icon name="layers" size={12} />{c.scope}</div>
                        </div>
                      ))}
                    </div>
                  </section>
                )}

                {segView && segView.context.length > 0 && (
                  <section className="ev-insp-sec">
                    <h4>Surrounding Context</h4>
                    <ol className="ev-context-list">
                      {segView.context.map(c => (
                        <li
                          key={c.seg_id}
                          className={c.focus ? 'focus' : ''}
                          onClick={() => !c.focus && onNavigate({ kind: 'segment', segId: c.seg_id })}
                        >
                          <span className="mono">{c.locator || c.kind}</span>
                          <div>{c.text}</div>
                        </li>
                      ))}
                    </ol>
                  </section>
                )}

                {otherClaims.length > 0 && (
                  <section className="ev-insp-sec">
                    <h4>Other Claims in {docName(docs, docMeta.doc_id)} ({otherClaims.length})</h4>
                    <div className="ev-claim-list">
                      {otherClaims.slice(0, 8).map(c => (
                        <button
                          key={c.claim_id}
                          type="button"
                          className="ev-claim-mini btn-like"
                          onClick={() => {
                            if (c.evidence[0]) {
                              onNavigate({ kind: 'segment', segId: c.evidence[0].seg_id });
                            }
                          }}
                        >
                          <div className="ev-claim-mini-top">
                            <span className="mono">{c.claim_id}</span>
                            <span className="mono faint">{Math.round(c.confidence * 100)}%</span>
                          </div>
                          <p>{c.statement}</p>
                        </button>
                      ))}
                    </div>
                  </section>
                )}
              </div>
            </aside>
          </div>
        )}
      </div>
    </div>
  );
}

/** Structured preview for non-page formats (XLSX, DOCX, PPTX, HTML, JSON). Never pretends they are PDF pages. */
function NonPagedPreview({ doc, segView, docDetail, activeSegId, onSelectSegment }: {
  doc: SegmentView['doc'];
  segView: SegmentView | null;
  docDetail: DocumentDetail | null;
  activeSegId: string | null;
  onSelectSegment: (segId: string) => void;
}) {
  const segments = docDetail?.segments_list || (segView?.context.map(c => ({
    seg_id: c.seg_id,
    kind: c.kind,
    text: c.text,
    locator: c.locator,
    method: segView.segment.method,
    confidence: segView.segment.confidence,
  })) ?? []);

  const fmtLabel = FORMAT_LABEL[doc.fmt] || doc.fmt;
  const activeRowRef = useRef<HTMLTableRowElement>(null);
  const activeDivRef = useRef<HTMLDivElement>(null);

  // If XLSX with pipe-separated Key: Value rows, render as a proper spreadsheet with column letters, row numbers, formula bar, and sheet tabs
  const isSheetTable = doc.fmt === 'xlsx' && isSheet(segments);
  const activeEntry = isSheetTable ? segments.find(x => x.seg_id === activeSegId) : undefined;
  const activeLocTags = activeEntry ? parseLocatorTags(activeEntry.locator) : [];
  const sheetName = activeLocTags.find(t => t.k.toLowerCase() === 'sheet')?.v || 'Sheet1';
  const activeCell = activeLocTags.find(t => t.k.toLowerCase() === 'cell')?.v || '';

  // Group JSON segments by top-level object key into clean key/value tables
  const jsonGroups = useMemo(() => {
    if (doc.fmt !== 'json') return null;
    const map = new Map<string, { group: string; rows: { seg: typeof segments[0]; key: string; val: string }[] }>();
    for (const s of segments) {
      const eq = s.text.indexOf(' = ');
      const fullPath = eq > 0 ? s.text.slice(0, eq).trim() : (parseLocatorTags(s.locator).find(t => t.k === 'json_path')?.v || s.seg_id);
      const val = eq > 0 ? s.text.slice(eq + 3).trim() : s.text;
      const dot = fullPath.indexOf('.');
      const top = dot > 0 ? fullPath.slice(0, dot) : 'General';
      const leaf = dot > 0 ? fullPath.slice(dot + 1) : fullPath;
      if (!map.has(top)) map.set(top, { group: top, rows: [] });
      map.get(top)!.rows.push({ seg: s, key: leaf, val });
    }
    return [...map.values()];
  }, [doc.fmt, segments]);
  // Group PPTX segments by slide number into clean slide cards
  const slides = useMemo(() => {
    if (doc.fmt !== 'pptx') return null;
    const map = new Map<string, { slideNum: string; title: string; items: typeof segments }>();
    for (const s of segments) {
      const tags = parseLocatorTags(s.locator);
      const slideNum = tags.find(t => t.k.toLowerCase() === 'slide')?.v || '1';
      const sec = tags.find(t => t.k.toLowerCase() === 'section')?.v || '';
      if (!map.has(slideNum)) map.set(slideNum, { slideNum, title: sec, items: [] });
      const entry = map.get(slideNum)!;
      if (!entry.title && sec) entry.title = sec;
      entry.items.push(s);
    }
    return [...map.values()];
  }, [doc.fmt, segments]);

  useEffect(() => {
    const t = setTimeout(() => {
      activeRowRef.current?.scrollIntoView({ block: 'center', behavior: 'smooth' });
      activeDivRef.current?.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }, 50);
    return () => clearTimeout(t);
  }, [activeSegId, docDetail, isSheetTable]);

  return (
    <div className="ev-nonpaged">
      {isSheetTable ? (
        <div className="ev-excel-bar">
          <span className="ev-excel-cell mono">{activeCell || 'A1'}</span>
          <span className="ev-excel-fx">fx</span>
          <span className="ev-excel-val">{activeEntry ? activeEntry.text.replace(/\s*\|\s*/g, '  ·  ') : 'Select a row to inspect'}</span>
        </div>
      ) : (
        <div className="ev-nonpaged-bar">
          <span className="pill">{fmtLabel}</span>
          <span className="small muted">
            Structured {fmtLabel} view — uses {doc.fmt === 'pptx' ? 'slide & section' : doc.fmt === 'json' ? 'JSON path' : 'section'} locators rather than fixed pages.
          </span>
        </div>
      )}
      <div className="ev-nonpaged-scroll">
        {isSheetTable ? (
          <div className="ev-sheet-wrap">
            <SheetTable segments={segments} activeSegId={activeSegId} onSelect={onSelectSegment} activeRef={activeRowRef} />
          </div>
        ) : slides ? (
          <div className="ev-slides">
            {slides.map(sl => (
              <section key={sl.slideNum} className="ev-slide-card" aria-label={`Slide ${sl.slideNum}`}>
                <header className="ev-slide-head">
                  <span className="ev-slide-num">Slide {sl.slideNum}</span>
                  {sl.title && <h3 className="ev-slide-title">{sl.title}</h3>}
                </header>
                <div className="ev-slide-body">
                  {sl.items.map((s, idx) => {
                    const isFocus = s.seg_id === activeSegId;
                    const isHeading = idx === 0 && s.text.trim() === sl.title.trim();
                    if (isHeading) return null;
                    const isNote = s.kind === 'note' || s.text.startsWith('Note:');
                    return (
                      <div
                        key={s.seg_id}
                        ref={isFocus ? activeDivRef : undefined}
                        className={`ev-slide-item${isNote ? ' is-note' : ''}${isFocus ? ' focus' : ''}`}
                        onClick={() => onSelectSegment(s.seg_id)}
                        role="button"
                        tabIndex={0}
                        onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelectSegment(s.seg_id); } }}
                      >
                        {!isNote && <span className="ev-slide-bullet" aria-hidden="true" />}
                        <span>{s.text}</span>
                      </div>
                    );
                  })}
                </div>
              </section>
            ))}
          </div>
        ) : jsonGroups ? (
          <div className="ev-json-groups">
            {jsonGroups.map(g => (
              <section key={g.group} className="ev-json-card">
                <header className="ev-json-head">{humanize(g.group)}</header>
                <table className="ev-json-table">
                  <tbody>
                    {g.rows.map(r => {
                      const isFocus = r.seg.seg_id === activeSegId;
                      return (
                        <tr
                          key={r.seg.seg_id}
                          ref={isFocus ? activeRowRef : undefined}
                          className={isFocus ? 'focus' : undefined}
                          onClick={() => onSelectSegment(r.seg.seg_id)}
                        >
                          <td className="ev-json-key mono">{r.key}</td>
                          <td className="ev-json-val mono">{r.val}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </section>
            ))}
          </div>
        ) : (
          <div className={`ev-doc-flow ev-fmt-${doc.fmt}`}>
            {segments.map((s, idx) => {
              const isFocus = s.seg_id === activeSegId;
              const tags = parseLocatorTags(s.locator);
              const secLabel = tags.map(t => (t.k === 'section' || t.k === 'slide' || t.k === 'json_path' ? `${t.k === 'slide' ? 'Slide ' : ''}${t.v}` : `${t.k}: ${t.v}`)).join(' · ');
              const prevTags = idx > 0 ? parseLocatorTags(segments[idx - 1].locator) : [];
              const prevLabel = prevTags.map(t => (t.k === 'section' || t.k === 'slide' || t.k === 'json_path' ? `${t.k === 'slide' ? 'Slide ' : ''}${t.v}` : `${t.k}: ${t.v}`)).join(' · ');
              const showHeading = secLabel && secLabel !== prevLabel;

              return (
                <div key={s.seg_id}>
                  {showHeading && <div className="ev-flow-heading">{secLabel}</div>}
                  <div
                    ref={isFocus ? activeDivRef : undefined}
                    className={`ev-flow-para${isFocus ? ' focus' : ''}`}
                    onClick={() => onSelectSegment(s.seg_id)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelectSegment(s.seg_id); } }}
                  >
                    {s.text}
                  </div>
                </div>
              );
            })}
            {!segments.length && <div className="ev-empty-sm">Loading document content…</div>}
          </div>
        )}
      </div>
      {isSheetTable && (
        <div className="ev-sheet-tabs">
          <span className="ev-sheet-tab on">{sheetName}</span>
          <span className="muted small">{segments.length} rows</span>
        </div>
      )}
    </div>
  );
}
