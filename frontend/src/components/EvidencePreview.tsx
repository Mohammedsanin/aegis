import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { api, type DocRow, type DocumentDetail, type SegmentView } from '../api';
import { METHOD_LABEL, docTitle, formatLocator, labelOf } from '../lib';
import { SheetTable, isSheet, locatorTag } from './SheetPreview';

const docCache = new Map<string, Promise<DocumentDetail>>();
function loadDocument(id: string): Promise<DocumentDetail> {
  let p = docCache.get(id);
  if (!p) {
    p = api.document(id);
    p.catch(() => docCache.delete(id));
    docCache.set(id, p);
  }
  return p;
}

/** Side panel: the cited source, drawn the same way for every file type, with the cited part highlighted. */
export function EvidencePreview({ segId, value, onOpenFull, docs }: {
  segId: string | null;
  /** The cited value, used to bring its spreadsheet cell into view. */
  value?: string;
  onOpenFull: (segId: string) => void;
  docs: Record<string, DocRow>;
}) {
  const [view, setView] = useState<SegmentView | null>(null);
  const [sheet, setSheet] = useState<DocumentDetail | null>(null);
  const [state, setState] = useState<'idle' | 'loading' | 'error'>('idle');

  useEffect(() => {
    if (!segId) { setView(null); setState('idle'); return; }
    let live = true;
    setState('loading');
    api.segment(segId)
      .then(async v => {
        // Excel needs the sheet's other rows; without them the context rows are used instead.
        const detail = v.doc.fmt === 'xlsx' ? await loadDocument(v.doc.doc_id).catch(() => null) : null;
        if (live) { setSheet(detail); setView(v); setState('idle'); }
      })
      .catch(() => { if (live) { setView(null); setState('error'); } });
    return () => { live = false; };
  }, [segId]);

  if (!segId) {
    return (
      <section className="ev-side-panel">
        <div className="ev-side-head"><span>Evidence preview</span></div>
        <div className="ev-side-empty muted small">Select any citation, value, or source to inspect the original page.</div>
      </section>
    );
  }

  const title = view ? docTitle(docs, view.doc.doc_id) : '';
  const pageRange = view?.image ? /^(\d+)-(\d+)$/.exec(locatorTag(view.segment.locator, 'page')) : null;

  return (
    <section className="ev-side-panel" aria-label="Selected evidence preview" aria-busy={state === 'loading'}>
      <div className="ev-side-head">
        <span>Evidence preview</span>
        <button type="button" className="link-btn small" onClick={() => onOpenFull(segId)}>Open full document</button>
      </div>

      <div className={`ev-side-body${state === 'loading' && view ? ' is-loading' : ''}`}>
        {!view && (
          <div className="ev-frame ev-frame-msg muted small">
            {state === 'error' ? "This source couldn't be loaded." : 'Loading source…'}
          </div>
        )}

        {view && (
          <>
            <div className="ev-side-meta">
              <b>{title}</b>
              <span className="muted small" title={view.segment.locator}>
                {view.segment.locator ? formatLocator(view.segment.locator, title) : view.doc.path}
              </span>
              <span className="muted small">{labelOf(METHOD_LABEL, view.segment.method)}</span>
            </div>

            <Frame focusKey={view.segment.seg_id} label={`Open ${title} at the cited place`} onOpen={() => onOpenFull(view.segment.seg_id)}>
              {view.image ? <PageImage view={view} /> : <Reconstructed view={view} sheet={sheet} value={value} />}
            </Frame>

            {view.image
              ? (
                <>
                  {!view.image.boxes.length && (
                    <div className="ev-side-fallback">Exact region not available. Showing page {view.image.page}.</div>
                  )}
                  {pageRange && view.image.boxes.length > 0 && (
                    <div className="ev-side-note">Passage continues on the next page. The highlight marks where it starts.</div>
                  )}
                </>
              )
              : <div className="ev-side-note">Reconstructed from the file's content</div>}

            <blockquote className="ev-side-quote">
              {view.doc.fmt === 'xlsx' ? view.segment.text.split(' | ').join('\n') : view.segment.text}
            </blockquote>

            {view.segment.raw_text && view.segment.raw_text !== view.segment.text && (
              <div className="ocr mono"><b>Raw OCR:</b> {view.segment.raw_text}</div>
            )}
          </>
        )}
      </div>
    </section>
  );
}

/** Fixed-height scroll area. Centres the cited part by scrolling only itself, never the page. */
function Frame({ focusKey, label, onOpen, children }: { focusKey: string; label: string; onOpen: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const frame = ref.current;
    if (!frame) return;
    const centre = () => {
      const hit = frame.querySelector<HTMLElement>('[data-cited], tr.focus');
      if (!hit) { frame.scrollTop = 0; return; }
      const f = frame.getBoundingClientRect(), h = hit.getBoundingClientRect();
      const overflow = Math.max(0, h.height - f.height);   // taller than the frame: align to its top
      frame.scrollTop += h.top - f.top - (f.height - h.height) / 2 - overflow / 2;
    };
    frame.scrollLeft = 0;
    centre();
    const cell = frame.querySelector<HTMLElement>('td[data-value]');
    if (cell) frame.scrollLeft = Math.max(0, cell.getBoundingClientRect().right - frame.getBoundingClientRect().right + 2);
    const ro = new ResizeObserver(centre);
    ro.observe(frame);
    return () => ro.disconnect();
  }, [focusKey]);
  return (
    <div
      ref={ref}
      className="ev-frame"
      role="button"
      tabIndex={0}
      aria-label={label}
      title="Open in the full document viewer"
      onClick={onOpen}
      onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpen(); } }}
    >
      {children}
    </div>
  );
}

/** The rendered page. The wrapper has exactly the image's size, so percentage boxes land on the cited region. */
function PageImage({ view }: { view: SegmentView }) {
  const im = view.image!;
  return (
    <div className="ev-frame-page" style={{ aspectRatio: `${im.width} / ${im.height}` }}>
      <img key={im.url} src={im.url} alt={`Page ${im.page} of ${view.doc.path}`} />
      {im.boxes.map((b, i) => (
        <div
          key={`${view.segment.seg_id}-${i}`}
          data-cited={i === 0 ? '' : undefined}
          className={`ev-hl-box${i === 0 ? ' primary' : ''}`}
          style={{
            left: `${(b[0] / im.width) * 100}%`,
            top: `${(b[1] / im.height) * 100}%`,
            width: `${((b[2] - b[0]) / im.width) * 100}%`,
            height: `${((b[3] - b[1]) / im.height) * 100}%`,
          }}
        />
      ))}
    </div>
  );
}

/** Formats without pages: the cited part among its neighbours, laid out like the source. */
function Reconstructed({ view, sheet, value }: { view: SegmentView; sheet: DocumentDetail | null; value?: string }) {
  const { fmt } = view.doc;
  const id = view.segment.seg_id;

  if (fmt === 'xlsx') {
    const segs = sheet?.segments_list || view.context;
    if (isSheet(segs)) {
      return (
        <div className="ev-mini-sheet">
          <SheetTable segments={segs} activeSegId={id} around={2} value={value} />
          <div className="ev-mini-tab"><span className="ev-sheet-tab on">{locatorTag(view.segment.locator, 'sheet') || 'Sheet'}</span></div>
        </div>
      );
    }
  }

  if (fmt === 'pptx') {
    const slide = locatorTag(view.segment.locator, 'slide');
    return (
      <div className="ev-mini-slide">
        <span className="ev-slide-num">Slide {slide || '—'}</span>
        {view.context.filter(c => locatorTag(c.locator, 'slide') === slide).map(c => (
          <div key={c.seg_id} data-cited={c.focus ? '' : undefined} className={`ev-mini-line k-${c.kind}${c.focus ? ' focus' : ''}`}>{c.text}</div>
        ))}
      </div>
    );
  }

  if (fmt === 'json') {
    return (
      <div className="ev-mini-json mono">
        {view.context.map(c => {
          const eq = c.text.indexOf(' = ');
          return (
            <div key={c.seg_id} data-cited={c.focus ? '' : undefined} className={`ev-mini-line${c.focus ? ' focus' : ''}`}>
              {eq > 0 ? <><span className="k">{c.text.slice(0, eq)}</span><span className="v">{c.text.slice(eq + 3)}</span></> : c.text}
            </div>
          );
        })}
      </div>
    );
  }

  return (
    <div className="ev-mini-doc">
      {view.context.map(c => (
        <div key={c.seg_id} data-cited={c.focus ? '' : undefined} className={`ev-mini-line k-${c.kind}${c.focus ? ' focus' : ''}`}>{c.text}</div>
      ))}
    </div>
  );
}
