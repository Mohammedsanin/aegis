import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { api, type LLMStatus } from '../api';
import { useApp } from '../context';
import { CLAUDE_DEFAULT_MODEL, PRESETS, saveSettings, wireConfig, type LLMSettings, type Provider } from '../llm';
import { Icon, type IconName } from './Icon';

export type Theme = 'light' | 'dark' | 'system';

interface Props { tab: 'ai' | 'appearance'; onClose: () => void; theme: Theme; setTheme: (t: Theme) => void }

const CARDS: { id: Provider; icon: IconName; title: string; blurb: string }[] = [
  { id: 'off', icon: 'shield', title: 'Off', blurb: 'Documents only. Nothing to set up.' },
  { id: 'local', icon: 'cpu', title: 'Local model', blurb: 'Free and private. Runs on the server machine.' },
  { id: 'ollama', icon: 'terminal', title: 'Ollama', blurb: 'Use any model you run with Ollama.' },
  { id: 'openai', icon: 'cloud', title: 'Cloud API', blurb: 'OpenAI, Groq, Gemini, OpenRouter… with your key.' },
  { id: 'anthropic', icon: 'ask', title: 'Claude', blurb: 'Anthropic API key.' },
];

export function SettingsDialog({ tab: tab0, onClose, theme, setTheme }: Props) {
  const { llm, setLLM, toast } = useApp();
  const [tab, setTab] = useState(tab0);
  const [d, setD] = useState<LLMSettings>(llm);
  const [st, setSt] = useState<LLMStatus | null>(null);
  const [test, setTest] = useState<{ busy: boolean; ok?: boolean; msg?: ReactNode }>({ busy: false });
  const panel = useRef<HTMLDivElement>(null);

  const refresh = useCallback(() => api.llmStatus().then(setSt).catch(() => setSt(null)), []);
  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    panel.current?.focus();
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [onClose]);
  // poll while the local model downloads
  useEffect(() => {
    if (st?.local.download.state !== 'downloading') return;
    const t = setInterval(refresh, 800);
    return () => clearInterval(t);
  }, [st?.local.download.state, refresh]);

  const up = (p: Partial<LLMSettings>) => { setD(x => ({ ...x, ...p })); setTest({ busy: false }); };
  const pick = (p: Provider) => {
    if (p === 'openai' && !d.base_url) {
      const pr = PRESETS.find(x => x.id === d.preset) || PRESETS[0];
      up({ provider: p, base_url: pr.base_url, model: pr.model });
    } else if (p === 'anthropic') up({ provider: p, model: d.provider === 'anthropic' ? d.model : CLAUDE_DEFAULT_MODEL });
    else if (p === 'ollama') up({ provider: p, model: d.provider === 'ollama' ? d.model : (st?.ollama.models[0] || ''), base_url: '' });
    else up({ provider: p });
  };

  const runTest = async () => {
    setTest({ busy: true });
    try {
      const r = await api.llmTest(wireConfig(d));
      setTest(r.ok
        ? { busy: false, ok: true, msg: <>Working — {r.backend} reworded <q>{r.question}</q> as <q>{r.rewrite}</q> in {r.seconds} s.</> }
        : { busy: false, ok: false, msg: r.error });
    } catch (e) { setTest({ busy: false, ok: false, msg: (e as Error).message }); }
  };

  const save = () => {
    setLLM(d); saveSettings(d);
    toast(d.provider === 'off' ? 'AI assistance turned off' : 'AI settings saved', 'ok');
    onClose();
  };

  const locked = st?.locked;
  const serverHas = st && st.server_default.provider !== 'off';
  const cards = locked ? CARDS.filter(c => c.id === 'off') : CARDS;

  return (
    <div className="modal-wrap" onMouseDown={onClose}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="settings-title" ref={panel} tabIndex={-1} onMouseDown={e => e.stopPropagation()}>
        <header className="modal-head">
          <h2 id="settings-title">Settings</h2>
          <div className="seg" role="tablist">
            <button role="tab" aria-selected={tab === 'ai'} className={tab === 'ai' ? 'on' : ''} onClick={() => setTab('ai')}><Icon name="ask" size={15} />AI assistance</button>
            <button role="tab" aria-selected={tab === 'appearance'} className={tab === 'appearance' ? 'on' : ''} onClick={() => setTab('appearance')}><Icon name="sun" size={15} />Appearance</button>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close settings"><Icon name="x" /></button>
        </header>

        {tab === 'appearance' && (
          <div className="modal-body">
            <p className="lede">Choose how Aegis looks on this device.</p>
            <div className="theme-pick">
              {([['light', 'sun', 'Light'], ['dark', 'moon', 'Dark'], ['system', 'monitor', 'Match system']] as [Theme, IconName, string][]).map(([k, ic, l]) => (
                <button key={k} type="button" className={`theme-opt theme-${k}${theme === k ? ' on' : ''}`} onClick={() => setTheme(k)} aria-pressed={theme === k}>
                  <span className="theme-swatch"><i /><i /><i /></span>
                  <span><Icon name={ic} size={15} />{l}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {tab === 'ai' && (
          <>
            <div className="modal-body">
              <p className="lede">
                AI is optional. Answers always come from the documents — a model only <b>rewords questions the system doesn't recognise</b> into
                ones it does, and the answer shows how it was read. It never sees the documents and never supplies facts.
              </p>
              {locked && <div className="callout callout-info"><Icon name="shield" /><div>AI settings are managed by whoever runs this server{serverHas ? '' : ', and AI is turned off'}.</div></div>}

              <div className="provider-grid" role="radiogroup" aria-label="AI provider">
                {cards.map(c => (
                  <button key={c.id} type="button" role="radio" aria-checked={d.provider === c.id}
                    className={`provider${d.provider === c.id ? ' on' : ''}`} onClick={() => pick(c.id)}>
                    <span className="provider-icon"><Icon name={c.icon} size={18} /></span>
                    <span className="provider-title">{c.title}<ProviderBadge id={c.id} st={st} /></span>
                    <span className="provider-blurb">{c.blurb}</span>
                  </button>
                ))}
                {serverHas && (
                  <button type="button" role="radio" aria-checked={d.provider === 'server'} className={`provider${d.provider === 'server' ? ' on' : ''}`} onClick={() => pick('server')}>
                    <span className="provider-icon"><Icon name="layers" size={18} /></span>
                    <span className="provider-title">Server default<span className="badge badge-ok">Ready</span></span>
                    <span className="provider-blurb">{st!.server_default.provider}{st!.server_default.model ? ` · ${st!.server_default.model}` : ''}, set by the server's owner.</span>
                  </button>
                )}
              </div>

              <div className="provider-panel">
                {d.provider === 'off' && <OffPanel />}
                {d.provider === 'local' && <LocalPanel st={st} refresh={refresh} />}
                {d.provider === 'ollama' && <OllamaPanel st={st} d={d} up={up} refresh={refresh} />}
                {d.provider === 'openai' && <CloudPanel d={d} up={up} />}
                {d.provider === 'anthropic' && <ClaudePanel d={d} up={up} />}
                {d.provider === 'server' && <p className="muted">This server has its own AI settings. Your browser never sees its key.</p>}
              </div>

              {(d.provider === 'openai' || d.provider === 'anthropic') && (
                <>
                  <label className="check">
                    <input type="checkbox" checked={d.remember} onChange={e => up({ remember: e.target.checked })} />
                    <span>Remember on this device <small>Off: forgotten when this tab closes.</small></span>
                  </label>
                  <div className="privacy"><Icon name="shield" size={16} />
                    <span>Your key stays in this browser. It is sent to the Aegis server only together with a question, used for that one request, and never saved or logged.
                      The provider receives the question and a list of component names — never the documents.</span>
                  </div>
                </>
              )}

              {test.msg && (
                <div className={`callout ${test.ok ? 'callout-ok' : 'callout-bad'}`} role="status">
                  <Icon name={test.ok ? 'check' : 'alert'} /><div>{test.msg}</div>
                </div>
              )}
            </div>
            <footer className="modal-foot">
              {d.provider !== 'off'
                ? <button type="button" className="btn btn-secondary" onClick={runTest} disabled={test.busy}>
                    {test.busy ? <><span className="spinner sm" />Testing…</> : <><Icon name="zap" size={15} />Test connection</>}
                  </button>
                : <span />}
              <div className="row">
                <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
                <button type="button" className="btn btn-primary" onClick={save}>Save</button>
              </div>
            </footer>
          </>
        )}
      </div>
    </div>
  );
}

function ProviderBadge({ id, st }: { id: Provider; st: LLMStatus | null }) {
  if (!st) return null;
  if (id === 'local') {
    const ready = st.local.installed && st.local.downloaded;
    return <span className={`badge ${ready ? 'badge-ok' : 'badge-warn'}`}>{ready ? 'Ready' : 'Setup needed'}</span>;
  }
  if (id === 'ollama') return <span className={`badge ${st.ollama.running ? 'badge-ok' : 'badge-muted'}`}>{st.ollama.running ? 'Running' : 'Not running'}</span>;
  if (id === 'off') return <span className="badge badge-muted">Default</span>;
  return null;
}

function OffPanel() {
  return (
    <div className="muted">
      Every supported question is answered without AI. If you ask something in wording the system doesn't recognise, it says so and
      shows the kinds of question it can answer. Turn AI on to have such questions reworded automatically.
    </div>
  );
}

function Step({ n, done, title, children }: { n: number; done: boolean; title: string; children?: ReactNode }) {
  return (
    <li className={`step${done ? ' done' : ''}`}>
      <span className="step-n">{done ? <Icon name="check" size={14} /> : n}</span>
      <div><b>{title}</b>{children && <div className="step-body">{children}</div>}</div>
    </li>
  );
}

function CopyLine({ text }: { text: string }) {
  const { toast } = useApp();
  return (
    <div className="codeline">
      <code>{text}</code>
      <button type="button" className="icon-btn sm" aria-label="Copy command"
        onClick={() => navigator.clipboard?.writeText(text).then(() => toast('Command copied', 'ok'), () => toast('Copy failed — select the text instead', 'bad'))}>
        <Icon name="copy" size={15} />
      </button>
    </div>
  );
}

function LocalPanel({ st, refresh }: { st: LLMStatus | null; refresh: () => void }) {
  const { toast } = useApp();
  if (!st) return <div className="muted">Checking this server…</div>;
  const L = st.local, dl = L.download;
  const pct = dl.total_mb ? Math.min(100, Math.round((dl.done_mb / dl.total_mb) * 100)) : null;
  const start = () => api.llmDownload().then(refresh).catch(e => toast(e.message, 'bad'));
  return (
    <>
      <p className="muted">Qwen2.5-1.5B-Instruct (Apache-2.0), quantised to about 1 GB, running on the CPU of the machine that runs the Aegis server.
        It works offline once downloaded. The first question after a server restart takes about 10 s while it loads.</p>
      <ol className="steps">
        <Step n={1} done={L.installed} title="Install the llama.cpp runtime">
          {!L.installed && <>Run this where the server runs, then restart the server:<CopyLine text={L.install_cmd} /></>}
        </Step>
        <Step n={2} done={L.downloaded} title={L.downloaded ? `Model downloaded (${L.size_mb} MB)` : 'Download the model (about 1 GB, once)'}>
          {!L.downloaded && dl.state !== 'downloading' && (
            <button type="button" className="btn btn-secondary" onClick={start}><Icon name="download" size={15} />Download model</button>
          )}
          {dl.state === 'downloading' && (
            <div className="progress" aria-live="polite">
              <div className="progress-bar"><i style={{ width: pct !== null ? `${pct}%` : '30%' }} className={pct === null ? 'indet' : ''} /></div>
              <span className="mono small">{dl.done_mb} MB{dl.total_mb ? ` of ${dl.total_mb} MB` : ''}</span>
            </div>
          )}
          {dl.state === 'error' && <div className="text-bad small">Download failed: {dl.error}</div>}
          {!L.downloaded && <div className="small muted">Saved to <span className="mono">{L.cache_dir}</span></div>}
        </Step>
        <Step n={3} done={false} title="Test it">Use <b>Test connection</b> below.</Step>
      </ol>
    </>
  );
}

function OllamaPanel({ st, d, up, refresh }: { st: LLMStatus | null; d: LLMSettings; up: (p: Partial<LLMSettings>) => void; refresh: () => void }) {
  const running = st?.ollama.running;
  return (
    <>
      {!running && (
        <ol className="steps">
          <Step n={1} done={false} title="Install Ollama"><a href="https://ollama.com/download" target="_blank" rel="noreferrer">ollama.com/download <Icon name="external" size={13} /></a></Step>
          <Step n={2} done={false} title="Pull a model"><CopyLine text="ollama pull qwen2.5:7b" /></Step>
          <Step n={3} done={false} title="Make sure Ollama is running, then check again">
            <button type="button" className="btn btn-secondary" onClick={refresh}><Icon name="refresh" size={15} />Check again</button>
          </Step>
        </ol>
      )}
      {running && <p className="muted">Ollama is running at <span className="mono">{st!.ollama.url}</span> with {st!.ollama.models.length} model{st!.ollama.models.length === 1 ? '' : 's'}.</p>}
      <div className="field">
        <label htmlFor="ol-model">Model</label>
        {running && st!.ollama.models.length
          ? <select id="ol-model" value={d.model} onChange={e => up({ model: e.target.value })}>
              <option value="">Choose a model…</option>
              {st!.ollama.models.map(m => <option key={m}>{m}</option>)}
            </select>
          : <input id="ol-model" value={d.model} onChange={e => up({ model: e.target.value })} placeholder="qwen2.5:7b" />}
      </div>
    </>
  );
}

function KeyField({ value, onChange, id, placeholder }: { value: string; onChange: (v: string) => void; id: string; placeholder: string }) {
  const [show, setShow] = useState(false);
  return (
    <div className="input-group">
      <Icon name="key" size={16} />
      <input id={id} type={show ? 'text' : 'password'} value={value} onChange={e => onChange(e.target.value)} placeholder={placeholder}
        autoComplete="off" spellCheck={false} />
      <button type="button" className="icon-btn sm" onClick={() => setShow(s => !s)} aria-label={show ? 'Hide key' : 'Show key'}>
        <Icon name={show ? 'eyeOff' : 'eye'} size={16} />
      </button>
    </div>
  );
}

function ModelField({ d, up, placeholder }: { d: LLMSettings; up: (p: Partial<LLMSettings>) => void; placeholder: string }) {
  const [models, setModels] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const load = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api.llmModels(wireConfig(d));
      if (r.ok) { setModels(r.models); if (!r.models.length) setErr('The provider returned no models.'); } else setErr(r.error || 'Could not list models.');
    } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  return (
    <div className="field">
      <label htmlFor="model">Model</label>
      <div className="row">
        <input id="model" list="model-list" value={d.model} onChange={e => up({ model: e.target.value })} placeholder={placeholder} spellCheck={false} />
        <button type="button" className="btn btn-secondary" onClick={load} disabled={busy}>{busy ? <span className="spinner sm" /> : <Icon name="refresh" size={15} />}Load models</button>
      </div>
      <datalist id="model-list">{models.map(m => <option key={m} value={m} />)}</datalist>
      {models.length > 0 && <div className="small muted">{models.length} models available — start typing to pick one.</div>}
      {err && <div className="small text-bad">{err}</div>}
    </div>
  );
}

function CloudPanel({ d, up }: { d: LLMSettings; up: (p: Partial<LLMSettings>) => void }) {
  const pr = PRESETS.find(p => p.id === d.preset) || PRESETS[PRESETS.length - 1];
  return (
    <>
      <div className="field">
        <label>Provider</label>
        <div className="chips">
          {PRESETS.map(p => (
            <button key={p.id} type="button" className={`chip-opt${d.preset === p.id ? ' on' : ''}`}
              onClick={() => up({ preset: p.id, base_url: p.base_url, model: p.model })}>{p.label}</button>
          ))}
        </div>
        <div className="small muted">{pr.note}</div>
      </div>
      <div className="field">
        <label htmlFor="base">Base URL</label>
        <input id="base" value={d.base_url} onChange={e => up({ base_url: e.target.value, preset: d.preset === 'custom' ? 'custom' : d.preset })}
          placeholder="https://…/v1" spellCheck={false} readOnly={pr.id !== 'custom'} className={pr.id !== 'custom' ? 'ro' : ''} />
      </div>
      <div className="field">
        <label htmlFor="key">API key {pr.keyUrl && <a href={pr.keyUrl} target="_blank" rel="noreferrer">Get a key <Icon name="external" size={12} /></a>}</label>
        <KeyField id="key" value={d.api_key} onChange={v => up({ api_key: v })} placeholder={pr.id === 'custom' ? 'Leave empty if the endpoint needs none' : 'Paste your key'} />
      </div>
      <ModelField d={d} up={up} placeholder={pr.model || 'Load models, or type a model name'} />
    </>
  );
}

function ClaudePanel({ d, up }: { d: LLMSettings; up: (p: Partial<LLMSettings>) => void }) {
  return (
    <>
      <div className="field">
        <label htmlFor="ckey">Anthropic API key <a href="https://console.anthropic.com/settings/keys" target="_blank" rel="noreferrer">Get a key <Icon name="external" size={12} /></a></label>
        <KeyField id="ckey" value={d.api_key} onChange={v => up({ api_key: v })} placeholder="sk-ant-…" />
        <div className="small muted">Leave empty to use the server's own Anthropic credentials (<span className="mono">ANTHROPIC_API_KEY</span> or <span className="mono">ant auth login</span>), if it has them.</div>
      </div>
      <ModelField d={d} up={up} placeholder={CLAUDE_DEFAULT_MODEL} />
    </>
  );
}
