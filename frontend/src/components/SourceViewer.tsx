import { useEffect, useRef, useState } from 'react';
import { api, type SegmentView } from '../api';
import { useApp } from '../context';
import { FORMAT_LABEL, docName, go } from '../lib';
import { Icon } from './Icon';
import { ErrorBox, Loading, TierTag } from './ui';

/** Right-hand drawer: the evidence shown where it lives — the rendered source page with the cited
 *  region highlighted (PDFs, scans, screenshots, drawings) and the passage in its surrounding text. */
export function SourceViewer({ segId, onClose }: { segId: string; onClose: () => void }) {
  const { docs } = useApp();
  const [view, setView] = useState<SegmentView | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [zoom, setZoom] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setView(null); setErr(null); setLoaded(false);
    api.segment(segId).then(setView).catch(e => setErr(e.message));
  }, [segId]);
  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  useEffect(() => {
    if (loaded) boxRef.current?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }, [loaded, zoom]);

  return (
    <div className="drawer-wrap" onClick={onClose}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="Source viewer" onClick={e => e.stopPropagation()}>
        <header className="drawer-head">
          <span className="drawer-icon"><Icon name="file" size={18} /></span>
          <div className="grow">
            <span className="eyebrow-sm">Source</span>
            <h3>{view ? docName(docs, view.doc.doc_id) : '…'}</h3>
            {view && <div className="muted small">{view.doc.title}</div>}
          </div>
          <button ref={closeRef} type="button" className="icon-btn" onClick={onClose} aria-label="Close source viewer"><Icon name="x" /></button>
        </header>
        {err && <div className="drawer-body"><ErrorBox>Couldn't open this source: {err}</ErrorBox></div>}
        {!view && !err && <Loading text="Opening the source…" />}
        {view && (
          <div className="drawer-body">
            <div className="src-meta">
              <TierTag tier={view.doc.trust_tier} />
              <span className="tag">{FORMAT_LABEL[view.doc.fmt] || view.doc.fmt}</span>
              <span className="mono muted">{view.doc.path} › {view.segment.locator || '—'}</span>
            </div>
            <div className="src-meta">
              <span className="tag">{view.segment.kind.replace(/_/g, ' ')}</span>
              <span className="mono muted">extracted by {view.segment.method} · confidence {view.segment.confidence}</span>
            </div>

            {view.image && (
              <>
                <div className="page-tools">
                  <span className="small muted">Page {view.image.page} of {view.image.pages} · cited region highlighted</span>
                  <button type="button" className="btn btn-ghost sm" onClick={() => setZoom(z => !z)}><Icon name={zoom ? 'zoomOut' : 'zoomIn'} size={15} />{zoom ? 'Fit to width' : 'Actual size'}</button>
                </div>
                <div className={`page-frame${zoom ? ' zoomed' : ''}`}>
                  <div className="page" style={zoom ? { width: view.image.width } : undefined}>
                    <img src={view.image.url} alt={`Page ${view.image.page} of ${view.doc.path}`} onLoad={() => setLoaded(true)} />
                    {view.image.boxes.map((b, i) => (
                      <div key={i} ref={i === 0 ? boxRef : undefined} className={`hl${i === 0 ? ' hl-main' : ''}`}
                        style={{
                          left: `${(b[0] / view.image!.width) * 100}%`, top: `${(b[1] / view.image!.height) * 100}%`,
                          width: `${((b[2] - b[0]) / view.image!.width) * 100}%`, height: `${((b[3] - b[1]) / view.image!.height) * 100}%`,
                        }} />
                    ))}
                  </div>
                </div>
              </>
            )}
            {!view.image && <p className="muted small">This format has no page layout, so the passage is shown in its surrounding text.</p>}

            <h4 className="drawer-sub">In context</h4>
            <ol className="context">
              {view.context.map(c => (
                <li key={c.seg_id} className={c.focus ? 'focus' : ''}>
                  <span className="mono muted">{c.locator || c.kind}</span>
                  <div>{c.text}</div>
                </li>
              ))}
            </ol>
            {view.segment.raw_text && view.segment.raw_text !== view.segment.text && (
              <div className="ocr mono">Raw OCR before repair: {view.segment.raw_text}</div>
            )}
            <button type="button" className="btn btn-secondary" style={{ marginTop: 18 }}
              onClick={() => { onClose(); go('documents', view.doc.doc_id); }}>Open the whole document<Icon name="arrowRight" size={15} /></button>
          </div>
        )}
      </aside>
    </div>
  );
}
