import { useEffect, useMemo, useRef, useState } from 'react';
import { api, type EntityRow } from '../api';
import { useApp } from '../context';
import { EXAMPLES, docName, go, loadHistory } from '../lib';
import { Icon, type IconName } from './Icon';

interface Item { id: string; group: string; icon: IconName; title: string; sub?: string; run: () => void }

function HighlightMatch({ text, query }: { text: string; query: string }) {
  const q = query.trim();
  if (!q) return <>{text}</>;
  const idx = text.toLowerCase().indexOf(q.toLowerCase());
  if (idx < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, idx)}
      <mark className="cmd-hl">{text.slice(idx, idx + q.length)}</mark>
      {text.slice(idx + q.length)}
    </>
  );
}

/** Ctrl/⌘-K: ask a question, jump to a document, a component or a page. */
export function CommandPalette({ onClose }: { onClose: () => void }) {
  const { meta, docs, openSettings } = useApp();
  const [q, setQ] = useState('');
  const [sel, setSel] = useState(0);
  const [ents, setEnts] = useState<EntityRow[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => { input.current?.focus(); api.entities().then(setEnts).catch(() => {}); }, []);

  const items = useMemo(() => {
    const t = q.trim().toLowerCase();
    const has = (s: string) => !t || s.toLowerCase().includes(t);
    const out: Item[] = [];
    const done = (f: () => void) => () => { onClose(); f(); };
    if (t) out.push({ id: 'ask', group: 'Ask', icon: 'ask', title: `Ask “${q.trim()}”`, sub: 'Query the knowledge base', run: done(() => go('ask', undefined, { q: q.trim() })) });
    const hist = loadHistory();
    (t ? hist.filter(has) : hist.slice(0, 3)).slice(0, 4).forEach(h => out.push({ id: 'h' + h, group: 'Recent', icon: 'clock', title: h, run: done(() => go('ask', undefined, { q: h })) }));
    if (!t) EXAMPLES.slice(0, 4).forEach(([k, e]) => out.push({ id: 'e' + e, group: 'Evaluation Examples', icon: 'sparkle', title: e, sub: k, run: done(() => go('ask', undefined, { q: e })) }));
    if (t) {
      (meta?.docs || []).filter(d => has(`${d.doc_number || ''} ${d.title} ${d.path} ${d.doc_id}`)).slice(0, 5)
        .forEach(d => out.push({ id: 'd' + d.doc_id, group: 'Documents', icon: 'doc', title: docName(docs, d.doc_id), sub: d.title, run: done(() => go('documents', d.doc_id)) }));
      ents.filter(e => has(`${e.entity_id} ${e.name}`)).slice(0, 5)
        .forEach(e => out.push({ id: 'c' + e.entity_id, group: 'Components', icon: 'cube', title: e.entity_id, sub: e.name, run: done(() => go('entities', e.entity_id)) }));
    }
    const pages: [string, IconName, () => void][] = [
      ['Ask', 'ask', () => go('ask')],
      ['Documents', 'doc', () => go('documents')],
      ['Components', 'cube', () => go('entities')],
      ['Conflicts', 'split', () => go('conflicts')],
      ['Guide', 'book', () => go('guide')],
      ['AI settings', 'gear', () => openSettings('ai')],
      ['Appearance', 'sun', () => openSettings('appearance')],
    ];
    pages.filter(([l]) => has(l)).forEach(([l, ic, f]) => out.push({ id: 'p' + l, group: 'Go to', icon: ic, title: l, run: done(f) }));
    return out;
  }, [q, meta, docs, ents, onClose, openSettings]);

  useEffect(() => { setSel(0); }, [q]);
  useEffect(() => { list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' }); }, [sel]);

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setSel(s => Math.min(items.length - 1, s + 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setSel(s => Math.max(0, s - 1)); }
    else if (e.key === 'Enter') { e.preventDefault(); items[sel]?.run(); }
    else if (e.key === 'Escape') onClose();
  };

  let lastGroup = '';
  return (
    <div className="modal-wrap palette-wrap" onMouseDown={onClose}>
      <div className="palette" role="dialog" aria-modal="true" aria-label="Search and commands" onMouseDown={e => e.stopPropagation()}>
        <div className="palette-input">
          <Icon name="search" size={16} />
          <input
            ref={input}
            value={q}
            onChange={e => setQ(e.target.value)}
            onKeyDown={onKey}
            placeholder="Ask a question, or jump to a document, component, or page…"
            aria-controls="palette-list"
            aria-activedescendant={items[sel] ? `pi-${sel}` : undefined}
            role="combobox"
            aria-expanded="true"
          />
          <kbd className="kbd">Esc</kbd>
        </div>
        <div className="palette-list" id="palette-list" role="listbox" ref={list}>
          {items.map((it, i) => {
            const head = it.group !== lastGroup ? it.group : null;
            lastGroup = it.group;
            return (
              <div key={it.id}>
                {head && <div className="palette-group">{head}</div>}
                <div
                  id={`pi-${i}`}
                  role="option"
                  aria-selected={i === sel}
                  className={`palette-item${i === sel ? ' on' : ''}`}
                  onMouseMove={() => setSel(i)}
                  onClick={it.run}
                >
                  <Icon name={it.icon} size={15} />
                  <span className="pi-title"><HighlightMatch text={it.title} query={q} /></span>
                  {it.sub && <span className="pi-sub"><HighlightMatch text={it.sub} query={q} /></span>}
                  {i === sel && <Icon name="arrowRight" size={14} className="pi-go" />}
                </div>
              </div>
            );
          })}
          {!items.length && <div className="palette-empty">Nothing matches. Press Enter to ask it as a question.</div>}
        </div>
        <div className="palette-foot">
          <span><kbd className="kbd">↑</kbd><kbd className="kbd">↓</kbd> navigate</span>
          <span><kbd className="kbd">Enter</kbd> select</span>
        </div>
      </div>
    </div>
  );
}
