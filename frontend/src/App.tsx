import { useCallback, useEffect, useMemo, useState } from 'react';
import { api, type DocRow, type Meta } from './api';
import { CommandPalette } from './components/CommandPalette';
import { DocumentViewer } from './components/DocumentViewer';
import { Icon, type IconName } from './components/Icon';
import { SettingsDialog, type Theme } from './components/SettingsDialog';
import { Ctx, type Tone, type ViewerTarget } from './context';
import { docTitle, go, useRoute, type Route } from './lib';
import { loadSettings, providerLabel, type LLMSettings } from './llm';
import { AskView } from './views/AskView';
import { ConflictsView } from './views/ConflictsView';
import { DocumentsView } from './views/DocumentsView';
import { EntitiesView } from './views/EntitiesView';
import { GuideView } from './views/GuideView';

const NAV: { view: Route['view']; label: string; icon: IconName }[] = [
  { view: 'ask', label: 'Ask', icon: 'ask' },
  { view: 'documents', label: 'Documents', icon: 'doc' },
  { view: 'entities', label: 'Components', icon: 'cube' },
  { view: 'conflicts', label: 'Conflicts', icon: 'split' },
  { view: 'guide', label: 'Guide', icon: 'book' },
];

const VIEW_TITLE: Record<Route['view'], string> = {
  ask: 'Ask',
  documents: 'Documents',
  entities: 'Components',
  conflicts: 'Conflicts',
  guide: 'Guide',
};

function useTheme(): [Theme, (t: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(() => {
    try { const t = localStorage.getItem('aegis-theme'); return t === 'dark' || t === 'system' ? t : 'light'; } catch { return 'light'; }
  });
  useEffect(() => {
    const apply = () => {
      const dark = theme === 'dark' || (theme === 'system' && matchMedia('(prefers-color-scheme: dark)').matches);
      document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    };
    apply();
    try { localStorage.setItem('aegis-theme', theme); } catch { /* storage unavailable */ }
    if (theme !== 'system') return;
    const mq = matchMedia('(prefers-color-scheme: dark)');
    mq.addEventListener('change', apply);
    return () => mq.removeEventListener('change', apply);
  }, [theme]);
  return [theme, setTheme];
}

interface ToastMsg { id: number; text: string; tone: Tone }

export default function App() {
  const route = useRoute();
  const [theme, setTheme] = useTheme();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [metaErr, setMetaErr] = useState(false);
  const [viewerTarget, setViewerTarget] = useState<ViewerTarget | null>(null);
  const [llm, setLLM] = useState<LLMSettings>(loadSettings);
  const [settings, setSettings] = useState<null | 'ai' | 'appearance'>(null);
  const [palette, setPalette] = useState(false);
  const [navOpen, setNavOpen] = useState(false);
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try { return localStorage.getItem('aegis-side-collapsed') === '1'; } catch { return false; }
  });
  const [toasts, setToasts] = useState<ToastMsg[]>([]);

  useEffect(() => { api.meta().then(setMeta).catch(() => setMetaErr(true)); }, []);
  useEffect(() => { window.scrollTo({ top: 0 }); setNavOpen(false); }, [route.view, route.id]);

  const srcParam = route.params.get('src');
  useEffect(() => { if (srcParam) setViewerTarget({ kind: 'segment', segId: srcParam }); }, [srcParam]);

  const setParam = route.params.get('settings');
  useEffect(() => { if (setParam === 'ai' || setParam === 'appearance') setSettings(setParam); }, [setParam]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setPalette(p => !p); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const toggleCollapsed = () => {
    setCollapsed(c => {
      const next = !c;
      try { localStorage.setItem('aegis-side-collapsed', next ? '1' : '0'); } catch { /* ignore */ }
      return next;
    });
  };

  const docs = useMemo(() => Object.fromEntries((meta?.docs || []).map(d => [d.doc_id, d])) as Record<string, DocRow>, [meta]);
  const openSource = useCallback((segId: string) => setViewerTarget({ kind: 'segment', segId }), []);
  const openDocPage = useCallback((docId: string, page = 1) => setViewerTarget({ kind: 'page', docId, page }), []);
  const closeViewer = useCallback(() => setViewerTarget(null), []);
  const openSettings = useCallback((tab: 'ai' | 'appearance' = 'ai') => setSettings(tab), []);
  const closeSettings = useCallback(() => setSettings(null), []);
  const closePalette = useCallback(() => setPalette(false), []);
  const toast = useCallback((text: string, tone: Tone = 'info') => {
    const id = Date.now() + Math.random();
    setToasts(t => [...t, { id, text, tone }]);
    setTimeout(() => setToasts(t => t.filter(x => x.id !== id)), 3200);
  }, []);

  const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform);

  const crumbLabel = useMemo(() => {
    if (route.view === 'documents' && route.id) return docTitle(docs, route.id);
    if (route.view === 'entities' && route.id) return route.id;
    return null;
  }, [route.view, route.id, docs]);

  return (
    <Ctx.Provider value={{ meta, docs, openSource, openDocPage, llm, setLLM, openSettings, toast }}>
      <a className="skip" href="#main">Skip to content</a>
      <div className={`shell${navOpen ? ' nav-open' : ''}${collapsed ? ' side-collapsed' : ''}`}>
        <aside className="side" aria-label="Main navigation">
          <div className="side-top">
            <a className="brand" href="#/ask" aria-label="Aegis home">
              <span className="brand-mark" aria-hidden="true">
                <svg viewBox="0 0 32 32" width="28" height="28">
                  <rect width="32" height="32" rx="8" fill="currentColor" />
                  <path d="M9 22.5h14M11 22.5v-8.5m10 8.5V9.5" stroke="#ffffff" strokeWidth="2.5" strokeLinecap="round" />
                </svg>
              </span>
              <span className="brand-text"><b>Aegis</b><small>Series-7 HCS</small></span>
            </a>
            <button
              type="button"
              className="icon-btn sm side-collapse-btn"
              onClick={toggleCollapsed}
              title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            >
              <Icon name="panelLeft" size={16} />
            </button>
          </div>

          <nav className="side-nav" aria-label="Sections">
            {NAV.map(n => {
              const on = route.view === n.view;
              const count =
                n.view === 'documents' ? meta?.documents
                  : n.view === 'entities' ? meta?.entities
                    : n.view === 'conflicts' ? meta?.conflicts
                      : undefined;
              return (
                <a
                  key={n.view}
                  href={`#/${n.view}`}
                  className={on ? 'on' : ''}
                  aria-current={on ? 'page' : undefined}
                  title={collapsed ? n.label : undefined}
                >
                  <Icon name={n.icon} size={17} />
                  <span className="nav-label">{n.label}</span>
                  {count !== undefined && <em className="nav-count">{count}</em>}
                </a>
              );
            })}
          </nav>

          <div className="side-foot">
            <button
              type="button"
              className={`ai-card${llm.provider !== 'off' ? ' live' : ''}`}
              onClick={() => openSettings('ai')}
              title={collapsed ? `Settings · AI: ${providerLabel(llm)}` : 'AI & appearance settings'}
              aria-label="Open settings"
            >
              <span className="ai-dot" />
              <span className="ai-card-txt"><small>Settings</small><b>AI rewording: {providerLabel(llm)}</b></span>
              <Icon name="gear" size={15} className="ai-chev" />
            </button>
          </div>
        </aside>
        <div className="scrim" onClick={() => setNavOpen(false)} />

        <div className="main-col">
          <header className="topbar">
            <div className="topbar-l">
              <button type="button" className="icon-btn sm menu-btn" onClick={() => setNavOpen(true)} aria-label="Open menu">
                <Icon name="menu" size={18} />
              </button>
              {crumbLabel && (
                <nav className="breadcrumbs" aria-label="Breadcrumb">
                  <button
                    type="button"
                    className="crumb-root"
                    onClick={() => go(route.view)}
                  >
                    {VIEW_TITLE[route.view]}
                  </button>
                  <Icon name="chevronRight" size={14} className="crumb-sep" />
                  <span className="crumb-leaf">{crumbLabel}</span>
                </nav>
              )}
            </div>

            <div className="topbar-r">
              <button type="button" className="top-search" onClick={() => setPalette(true)}>
                <Icon name="search" size={14} />
                <span className="hide-sm">Search…</span>
                <kbd className="kbd">{isMac ? '⌘' : 'Ctrl'} K</kbd>
              </button>
              <button
                type="button"
                className="icon-btn sm"
                onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
                aria-label="Toggle dark mode"
                title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
              >
                <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={16} />
              </button>
              <a className="top-api-link hide-sm" href="/docs" target="_blank" rel="noreferrer" title="OpenAPI documentation (/docs)">
                API
              </a>
            </div>
          </header>

          <main id="main" className="content">
            {metaErr && (
              <div className="callout callout-bad" role="alert">
                <Icon name="alert" />
                <div>Couldn't reach the knowledge base. Start the server with <code>python -m aegis serve</code>, then reload this page.</div>
              </div>
            )}
            {route.view === 'ask' && <AskView route={route} />}
            {route.view === 'documents' && <DocumentsView id={route.id} />}
            {route.view === 'entities' && <EntitiesView id={route.id} />}
            {route.view === 'conflicts' && <ConflictsView />}
            {route.view === 'guide' && <GuideView />}
          </main>

          <footer className="foot">
            <span>All answers are grounded in extracted document claims with verifiable source locators.</span>
            <span className="mono">{meta ? `${meta.documents} docs · ${meta.claims} claims · KB ${meta.built}` : ''}</span>
          </footer>
        </div>
      </div>

      {viewerTarget && (
        <DocumentViewer
          target={viewerTarget}
          onClose={closeViewer}
          onNavigate={next => setViewerTarget(next)}
        />
      )}
      {settings && <SettingsDialog tab={settings} onClose={closeSettings} theme={theme} setTheme={setTheme} />}
      {palette && <CommandPalette onClose={closePalette} />}
      <div className="toasts" aria-live="polite">
        {toasts.map(t => (
          <div key={t.id} className={`toast toast-${t.tone}`}>
            <Icon name={t.tone === 'bad' ? 'alert' : t.tone === 'ok' ? 'check' : 'info'} size={16} />
            {t.text}
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}
