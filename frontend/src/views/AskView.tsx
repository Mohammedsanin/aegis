import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { api, type Answer, type Conflict, type DocRow, type Fact } from '../api';
import { ConflictRecord } from '../components/ConflictRecord';
import { ConflictStory, buildStory } from '../components/ConflictStory';
import { EvidencePreview } from '../components/EvidencePreview';
import { FactCard } from '../components/FactCard';
import { Icon, type IconName } from '../components/Icon';
import { RevisionRuler } from '../components/RevisionRuler';
import { ConfidenceLine, Empty, ErrorBox, Kbd, Menu, Skeleton, Stamp } from '../components/ui';
import { useApp } from '../context';
import {
  EXAMPLES,
  TIERS,
  claimTypeLabel,
  conflictDisplay,
  docFile,
  docName,
  docTitle,
  formatLocator,
  formatNumericValue,
  formatPassageQuote,
  formatPassageReason,
  go,
  humanize,
  isTitleOnlyMatch,
  loadConflictsCached,
  loadHistory,
  parseFullAnswer,
  predicateLabel,
  pushHistory,
  type Route,
} from '../lib';
import { providerLabel, wireConfig } from '../llm';

const KIND_ICON: Record<string, IconName> = {
  'Scope & Conflict': 'layers',
  Identity: 'cube',
  Schematic: 'git',
  Screenshot: 'monitor',
  Procedure: 'alert',
  'Revision History': 'clock',
  'OCR / Calibration': 'eye',
  'Not Determinable': 'minus',
};

export function AskView({ route }: { route: Route }) {
  const { llm } = useApp();
  const q0 = route.params.get('q') || '';
  const [q, setQ] = useState(q0);
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [history, setHistory] = useState<string[]>(loadHistory);
  const [nonce, setNonce] = useState(0);
  const wire = JSON.stringify(wireConfig(llm));

  useEffect(() => {
    setQ(q0);
    if (!q0) { setAnswer(null); setErr(null); return; }
    let live = true;
    setBusy(true); setErr(null);
    api.ask(q0, JSON.parse(wire))
      .then(a => { if (live) { setAnswer(a); setHistory(pushHistory(q0)); } })
      .catch(e => live && setErr(e.message))
      .finally(() => live && setBusy(false));
    return () => { live = false; };
  }, [q0, wire, nonce]);

  const submit = (text = q) => {
    const t = text.trim();
    if (!t) return;
    if (t === q0) setNonce(n => n + 1); else go('ask', undefined, { q: t });
  };

  if (!q0) return <Home q={q} setQ={setQ} submit={submit} history={history} />;
  return (
    <div className="ask-page">
      <div className="ask-sticky-bar">
        <QuestionComposer q={q} setQ={setQ} submit={submit} busy={busy} compact />
      </div>
      {busy && (
        <div className="thinking" role="status">
          <span className="spinner" />
          <span>{llm.provider !== 'off' ? `Querying knowledge base · ${providerLabel(llm)} rewords only if unrecognized…` : 'Querying knowledge base…'}</span>
        </div>
      )}
      {busy && <Skeleton />}
      {err && !busy && (
        <ErrorBox>
          <div>The question couldn't be answered: {err}.</div>
          <button type="button" className="btn btn-secondary sm" style={{ marginTop: 8 }} onClick={() => setNonce(n => n + 1)}>
            <Icon name="refresh" size={14} />Retry
          </button>
        </ErrorBox>
      )}
      {answer && !busy && !err && (
        <AnswerPanel a={answer} searchMatches={q.trim() === (answer.original_question || answer.question).trim()} />
      )}
    </div>
  );
}

function QuestionComposer({ q, setQ, submit, busy, compact }: {
  q: string; setQ: (s: string) => void; submit: (s?: string) => void; busy?: boolean; compact?: boolean;
}) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName)) {
        e.preventDefault(); ref.current?.focus(); ref.current?.select();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  return (
    <form className={`askbox${compact ? ' compact' : ''}`} onSubmit={e => { e.preventDefault(); submit(); }} autoComplete="off" role="search">
      <Icon name="search" size={compact ? 16 : 18} className="askbox-ic" />
      <label htmlFor="q" className="visually-hidden">Question</label>
      <input
        id="q"
        ref={ref}
        value={q}
        onChange={e => setQ(e.target.value)}
        autoFocus={!compact}
        placeholder="Ask about pressures, alarms, components, revisions, or schematics…"
      />
      {q && (
        <button type="button" className="icon-btn sm askbox-clear" onClick={() => { setQ(''); ref.current?.focus(); }} aria-label="Clear question" title="Clear question">
          <Icon name="x" size={15} />
        </button>
      )}
      <button className="askbox-go" type="submit" disabled={busy || !q.trim()} aria-label="Ask" title="Ask question">
        {busy ? <span className="spinner sm light" /> : <Icon name="arrowUp" size={16} />}
      </button>
    </form>
  );
}

function AIStatus() {
  const { llm, openSettings } = useApp();
  return (
    <div className="ai-line">
      <span className={`ai-dot${llm.provider !== 'off' ? ' on' : ''}`} />
      {llm.provider === 'off'
        ? <span>AI rewording is off — supported questions are answered from the documents alone.</span>
        : <span>AI rewording: <b>{providerLabel(llm)}</b> — used only when the wording isn't recognized.</span>}
      <button type="button" className="link-btn" onClick={() => openSettings('ai')}>{llm.provider === 'off' ? 'Configure AI' : 'Change'}</button>
    </div>
  );
}

function Home({ q, setQ, submit, history }: { q: string; setQ: (s: string) => void; submit: (s?: string) => void; history: string[] }) {
  const { meta } = useApp();
  return (
    <div className="home">
      <section className="hero">
        <span className="eyebrow">
          <Icon name="shield" size={13} />
          Series-7 HCS Documentation Intelligence
        </span>
        <h1>Evidence-backed answers from the <span className="hero-accent">Aegis documentation</span>.</h1>
        <p>Every answer states its software revision scope, cites clickable source pages with exact bounding boxes, and surfaces conflicts or gaps.</p>
        <QuestionComposer q={q} setQ={setQ} submit={submit} />
        <div className="hero-hints">
          <span><Kbd>/</Kbd> focus input</span>
          <span><Kbd>Enter</Kbd> submit</span>
          <span><Kbd>Ctrl</Kbd><Kbd>K</Kbd> search corpus</span>
        </div>
        <AIStatus />
      </section>

      {meta && (
        <section className="corpus-strip" aria-label="Knowledge base overview">
          <button type="button" className="stat-tile" onClick={() => go('documents')}>
            <span className="stat-ic"><Icon name="doc" size={16} /></span>
            <div><b className="tabular">{meta.documents}</b><small>Documents</small></div>
          </button>
          <div className="stat-tile static tone-ok">
            <span className="stat-ic"><Icon name="check" size={16} /></span>
            <div><b className="tabular">{meta.claims}</b><small>Extracted Claims</small></div>
          </div>
          <button type="button" className="stat-tile tone-slate" onClick={() => go('entities')}>
            <span className="stat-ic"><Icon name="cube" size={16} /></span>
            <div><b className="tabular">{meta.entities}</b><small>Components</small></div>
          </button>
          <button type="button" className="stat-tile tone-warn" onClick={() => go('conflicts')}>
            <span className="stat-ic"><Icon name="split" size={16} /></span>
            <div><b className="tabular">{meta.conflicts}</b><small>Conflicts</small></div>
          </button>
        </section>
      )}

      <section className="home-sec">
        <h2 className="sec-title">Evaluation questions</h2>
        <div className="examples">
          {EXAMPLES.map(([k, t], i) => (
            <button key={t} type="button" className="example" style={{ animationDelay: `${i * 25}ms` }} onClick={() => submit(t)}>
              <span className="example-kind"><Icon name={KIND_ICON[k] || 'ask'} size={13} />{k}</span>
              <span className="example-q">{t}</span>
              <Icon name="arrowRight" size={15} className="example-go" />
            </button>
          ))}
        </div>
      </section>

      {history.length > 0 && (
        <section className="home-sec">
          <h2 className="sec-title">Recent queries <small>stored locally</small></h2>
          <ul className="recent">
            {history.slice(0, 6).map(h => (
              <li key={h}>
                <button type="button" onClick={() => submit(h)}>
                  <Icon name="clock" size={14} /><span>{h}</span><Icon name="arrowRight" size={14} />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

interface SourceEntry {
  num: number;
  docId: string;
  title: string;
  file: string;
  revision: string | null;
  tier: string;
  locator: string;
  claimCount: number;
  firstSegId: string | null;
  quote: string;
}

interface ChangeItem {
  kind: 'change_notice' | 'supersedes' | 'rationale' | 'other';
  label: string;
  linkText?: string;
  text?: string;
  segId: string | null;
  sourceDocId: string;
  scopeText?: string | null;
}

interface PrimaryResult {
  value: string;
  unit: string;
  predicate: string;
  condition: string;
  qualifiers: string[];
  measuredBy: string | null;
  changedBy: { label: string; segId: string | null } | null;
  transition: { value: string; unit: string; condition: string; measuredBy: string | null } | null;
  changeItems: ChangeItem[];
  isChangeLayout: boolean;
  isDocHeadline: boolean;
  claims: Fact[];
}

function fullScopeLabel(scope: string): string {
  const raw = (scope || '').split(';')[0].trim();
  if (!raw) return '';
  let s = raw
    .replace(/^software\s+rev(?:ision)?\s+before\s+(\S+)/i, 'Before software revision $1')
    .replace(/^software\s+rev(?:ision)?\s+(\S+)\s+and\s+later/i, 'Software revision $1 and later')
    .replace(/^from\s+software\s+rev(?:ision)?\s+(\S+)/i, 'Software revision $1 and later')
    .replace(/^software\s+rev(?:ision)?\s+(\S+)/i, 'Software revision $1');
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : '';
}

function measuredByFromClaims(claims: Fact[]): string | null {
  for (const f of claims) {
    if (f.qualifiers && typeof f.qualifiers === 'object' && 'measured_by' in f.qualifiers) {
      const v = f.qualifiers.measured_by;
      const str = Array.isArray(v) ? v.join(', ') : String(v || '');
      if (str) return str;
    }
  }
  return null;
}

/**
 * Build numeric headline ONLY from numeric spec claims matching the question's revision intent
 * and verified against the first sentence of the API answer.
 */
function extractPrimaryResult(
  facts: Fact[],
  question: string,
  answerText: string,
  conflicts: Conflict[],
  recordFactsPool?: Fact[],
): PrimaryResult | null {
  // Q5-style "which document..." questions keep the document as headline, not a number
  if (/^\s*which\s+document\b/i.test(question)) {
    const docClaim = facts.find(f => f.predicate === 'change_introduced_by' && f.value);
    if (docClaim) {
      return {
        value: String(docClaim.value),
        unit: '',
        predicate: predicateLabel(docClaim.predicate),
        condition: fullScopeLabel(docClaim.scope),
        qualifiers: [],
        measuredBy: null,
        changedBy: null,
        transition: null,
        changeItems: [],
        isChangeLayout: false,
        isDocHeadline: true,
        claims: [docClaim],
      };
    }
    return null;
  }

  const numericSpecs = facts.filter(f => f.kind === 'spec' && typeof f.value === 'number');
  if (!numericSpecs.length) return null;

  // Choose predicate: first conflict's (subject, predicate) if numeric specs exist for it, else most frequent numeric predicate
  let primaryPred: string | null = null;
  let primarySubject: string | null = null;
  if (conflicts.length) {
    const c0 = conflicts[0];
    if (numericSpecs.some(f => f.subject === c0.subject && f.predicate === c0.predicate)) {
      primaryPred = c0.predicate;
      primarySubject = c0.subject;
    }
  }
  if (!primaryPred) {
    const counts = new Map<string, number>();
    for (const f of numericSpecs) counts.set(f.predicate, (counts.get(f.predicate) || 0) + 1);
    primaryPred = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] || null;
  }
  if (!primaryPred) return null;

  const predSpecs = numericSpecs.filter(f => f.predicate === primaryPred);
  const wantsHistorical = /\b(?:before|prior\s+to|earlier|previous)\b/i.test(question) && /\brev(?:ision)?\b/i.test(question);
  const preferredStatus = wantsHistorical ? 'historical' : 'current';
  const fallbackStatus = wantsHistorical ? 'current' : 'historical';

  let group = predSpecs.filter(f => f.status === preferredStatus);
  let chosenStatus = preferredStatus;
  if (!group.length) {
    group = predSpecs.filter(f => f.status === fallbackStatus);
    chosenStatus = fallbackStatus;
  }
  if (!group.length) return null;

  const first = group[0];
  const allSame = group.every(f => String(f.value) === String(first.value) && (f.unit || '') === (first.unit || ''));
  if (!allSame) return null;
  if (!primarySubject) primarySubject = first.subject;

  // Guard: headline number must match the first sentence of the API answer (or be the value asked about in the question)
  const lead = firstSentence(answerText);
  if (!lead.includes(String(first.value)) && !question.includes(String(first.value))) return null;

  const scopes = Array.from(new Set(group.map(f => f.scope).filter(Boolean)));
  const mainScope = scopes[0] || '';
  const condition = mainScope.split(';')[0].trim();
  const extraQuals: string[] = [];
  for (const sc of scopes) {
    for (const part of sc.split(/;\s*/)) {
      const p = part.trim();
      if (p && p !== condition && !extraQuals.includes(p)) extraQuals.push(p);
    }
  }
  const measuredBy = measuredByFromClaims(group);
  for (const f of group) {
    if (f.qualifiers && typeof f.qualifiers === 'object') {
      for (const [k, v] of Object.entries(f.qualifiers)) {
        const valStr = Array.isArray(v) ? v.join(', ') : String(v);
        if (!valStr || k === 'measured_by') continue;
        extraQuals.push(`${humanize(k)}: ${valStr}`);
      }
    }
  }

  const CHANGE_PREDS = new Set(['change_introduced_by', 'supersedes', 'setpoint_rationale']);
  const changeClaims = facts.filter(f => CHANGE_PREDS.has(f.predicate) && f.value != null);
  const asksChangeRegex = /\b(chang\w*|replac\w*|introduc\w*|updat\w*|why)\b/i.test(question);
  const isChangeLayout = changeClaims.length > 0 && asksChangeRegex;
  const asksBeforeAfter = /\b(?:what\s+changed|when\s+did\s+it\s+change|before\s+and\s+after)\b/i.test(question);

  let transition: PrimaryResult['transition'] = null;
  if (isChangeLayout || asksBeforeAfter) {
    const otherStatus = chosenStatus === 'historical' ? 'current' : 'historical';
    const combinedPredSpecs = [
      ...predSpecs,
      ...(recordFactsPool || []).filter(
        f => f.kind === 'spec' && typeof f.value === 'number' && f.predicate === primaryPred && (!primarySubject || f.subject === primarySubject)
      ),
    ];
    const otherGroup = combinedPredSpecs.filter(
      f => f.status === otherStatus && (String(f.value) !== String(first.value) || (f.unit || '') !== (first.unit || ''))
    );
    if (otherGroup.length) {
      const o0 = otherGroup[0];
      if (otherGroup.every(f => String(f.value) === String(o0.value) && (f.unit || '') === (o0.unit || ''))) {
        transition = {
          value: String(o0.value),
          unit: o0.unit && o0.unit.length < 10 ? o0.unit : '',
          condition: fullScopeLabel(o0.scope),
          measuredBy: measuredByFromClaims(otherGroup),
        };
      }
    }
  }

  const changeItems: ChangeItem[] = [];
  if (isChangeLayout) {
    for (const cf of changeClaims) {
      const segId = cf.evidence[0]?.seg_id || null;
      const scopeText = cf.scope_range?.known ? fullScopeLabel(cf.scope) : null;
      if (cf.predicate === 'change_introduced_by') {
        changeItems.push({
          kind: 'change_notice',
          label: 'Change notice',
          linkText: String(cf.value),
          segId,
          sourceDocId: cf.source,
          scopeText,
        });
      } else if (cf.predicate === 'supersedes') {
        changeItems.push({
          kind: 'supersedes',
          label: `Sensor ${String(cf.value)} replaced by ${cf.subject}`,
          segId,
          sourceDocId: cf.source,
          scopeText,
        });
      } else if (cf.predicate === 'setpoint_rationale') {
        changeItems.push({
          kind: 'rationale',
          label: 'Reason',
          text: String(cf.value),
          segId,
          sourceDocId: cf.source,
          scopeText,
        });
      }
    }
  }

  const changedByFact = facts.find(f => f.predicate === 'change_introduced_by' && f.value);
  const changedBy = !isChangeLayout && changedByFact
    ? { label: String(changedByFact.value), segId: changedByFact.evidence[0]?.seg_id || null }
    : null;

  return {
    value: String(first.value),
    unit: first.unit && first.unit.length < 10 ? first.unit : '',
    predicate: predicateLabel(first.predicate),
    condition: fullScopeLabel(condition),
    qualifiers: Array.from(new Set(extraQuals)),
    measuredBy,
    changedBy,
    transition,
    changeItems,
    isChangeLayout,
    isDocHeadline: false,
    claims: group,
  };
}

function firstSentence(text: string): string {
  const clean = text.replace(/^\(Interpreted as: ".*?"\) /, '').replace(/\s?\[[^\]]{2,110}\]/g, '').trim();
  const m = /^.+?[.!?](?=\s|$)/.exec(clean);
  return m ? m[0] : clean;
}

function AnswerPanel({ a, searchMatches }: { a: Answer; searchMatches: boolean }) {
  const { docs, openSource, openSettings, llm, toast } = useApp();
  const facts = a.claims || [];
  const rejected = [...(a.excluded || []), ...(a.related_not_answering || [])];
  const absent = a.status === 'not_determinable';
  const question = a.original_question || a.question;
  const interpretedAs = a.interpreted_as || (a.llm?.used && a.llm.accepted ? a.llm.rewrite : undefined);
  const [tab, setTab] = useState<'evidence' | 'rejected' | 'trace'>(facts.length ? 'evidence' : 'rejected');
  const [showAllRelated, setShowAllRelated] = useState(false);
  const [expandedRationale, setExpandedRationale] = useState<Record<number, boolean>>({});
  const caveatSectionRef = useRef<HTMLElement>(null);
  const [recordFactsMap, setRecordFactsMap] = useState<Record<string, Fact[]>>({});
  useEffect(() => {
    if (!a.conflicts?.length) { setRecordFactsMap({}); return; }
    let live = true;
    loadConflictsCached()
      .then(list => {
        if (!live) return;
        const next: Record<string, Fact[]> = {};
        for (const c of a.conflicts) {
          const found = list.find(x => x.conflict_id === c.conflict_id);
          if (found?.facts) next[c.conflict_id] = found.facts;
        }
        setRecordFactsMap(next);
      })
      .catch(() => { /* fallback handled by ConflictRecord */ });
    return () => { live = false; };
  }, [a.conflicts]);

  const notUnderstood = a.understood === false && !a.llm?.accepted;
  const conflictDisplays = useMemo(() => (a.conflicts || []).map(c => conflictDisplay(c, facts, recordFactsMap[c.conflict_id])), [a.conflicts, facts, recordFactsMap]);
  const onlyReading = conflictDisplays.length > 0 && conflictDisplays.every(d => d.isReadingOnly);
  const hasUnresolved = conflictDisplays.some(d => d.kind === 'unresolved');
  const onlyVersionScoped = conflictDisplays.length > 0 && conflictDisplays.every(d => d.kind === 'version_scoped');
  const stampStatus = a.status === 'answered_with_conflicts' && onlyVersionScoped
    ? (a.caveats?.length ? 'answered_with_caveats' : 'answered')
    : a.status;
  const cleanAnswerText = a.answer.replace(/^\(Interpreted as: ".*?"\) /, '').trim();
  const absentLead = absent ? firstSentence(cleanAnswerText) : '';
  const hideFullAnswer = absent && cleanAnswerText === absentLead;

  const allRecordFacts = useMemo(() => Object.values(recordFactsMap).flat(), [recordFactsMap]);
  const primary = useMemo(() => extractPrimaryResult(facts, question, a.answer, a.conflicts || [], allRecordFacts), [facts, question, a.answer, a.conflicts, allRecordFacts]);
  const primaryIds = useMemo(() => new Set((primary?.claims || []).map(c => c.claim_id)), [primary]);

  const fullBlocks = useMemo(() => parseFullAnswer(a.answer, docs), [a.answer, docs]);
  const openDocRef = (docId: string | null) => {
    if (!docId) return;
    const src = sources.find(s => s.docId === docId);
    if (src?.firstSegId) selectEvidence(src.firstSegId);
    else go('documents', docId);
  };
  const renderSentence = (s: import('../lib').AnswerSentence, si: number) => (
    <span key={si} className="full-ans-sent">
      {si > 0 ? ' ' : ''}
      {s.tokens.map((tok, ti) => {
        if (tok.t === 'bold') return <strong key={ti} className="ans-main-val">{tok.v}</strong>;
        if (tok.t === 'doc') {
          const src = sources.find(x => x.docId === tok.docId);
          return (
            <button
              key={ti}
              type="button"
              className="inline-ref-btn"
              onClick={() => openDocRef(tok.docId)}
              title={src ? `${src.title} · ${src.locator || '—'}` : docTitle(docs, tok.docId)}
            >
              {tok.v}
            </button>
          );
        }
        return <span key={ti}>{tok.v}</span>;
      })}
      {s.citations.length > 0 && (
        <span className="ans-src-chips">
          {s.citations.map((c, ci) => {
            const src = c.docId ? sources.find(x => x.docId === c.docId) : undefined;
            return c.docId ? (
              <button
                key={ci}
                type="button"
                className="ans-src-chip"
                onClick={() => openDocRef(c.docId)}
                title={src ? `${src.title} · ${src.locator || '—'}` : c.label}
              >
                {c.label}
              </button>
            ) : (
              <span key={ci} className="ans-src-chip static">{c.label}</span>
            );
          })}
        </span>
      )}
    </span>
  );

  // Build numbered Sources table (1..N) from claims so [1] [2] match Sources used
  const sources = useMemo<SourceEntry[]>(() => {
    const map = new Map<string, SourceEntry>();
    for (const f of facts) {
      const ev = f.evidence[0];
      if (!map.has(f.source)) {
        const d = docs[f.source];
        const title = d?.title || docName(docs, f.source);
        const file = docFile(docs, f.source);
        map.set(f.source, {
          num: map.size + 1,
          docId: f.source,
          title,
          file: file && file !== title ? file : '',
          revision: d?.revision || ev?.revision || null,
          tier: d?.trust_tier || ev?.trust_tier || '',
          locator: ev?.locator || '',
          claimCount: 0,
          firstSegId: ev?.seg_id || null,
          quote: ev?.quote || f.statement,
        });
      }
      map.get(f.source)!.claimCount += 1;
    }
    return [...map.values()];
  }, [facts, docs]);

  // Preselect first evidence of the main claim (or first claim)
  const defaultSegId = useMemo(() => {
    return primary?.claims[0]?.evidence[0]?.seg_id || facts.find(f => f.evidence[0])?.evidence[0]?.seg_id || null;
  }, [primary, facts]);
  const [selectedSegId, setSelectedSegId] = useState<string | null>(defaultSegId);
  useEffect(() => { setSelectedSegId(defaultSegId); }, [defaultSegId]);

  const citedFact = facts.find(f => f.evidence.some(e => e.seg_id === selectedSegId));
  const citedValue = citedFact && (typeof citedFact.value === 'number' || typeof citedFact.value === 'string') ? String(citedFact.value) : undefined;

  const selectEvidence = (segId: string | null | undefined) => {
    if (!segId) return;
    if (typeof window !== 'undefined' && window.innerWidth >= 1280) {
      setSelectedSegId(segId);
    } else {
      openSource(segId);
    }
  };

  const hasAmbiguousCaveat = (a.caveats || []).some(c => /^'[^']+'\s+is\s+ambiguous/i.test(c));
  const caveatMentionsAlarm = (a.caveats || []).some(c => /\balarm/i.test(c));

  // Partition non-headline claims into: numeric other values, alarm values (when caveat mentions alarms), and related facts
  const { otherNumericValues, alarmValues, relatedFacts } = useMemo(() => {
    const otherNum: { fact: Fact; formatted: string }[] = [];
    const alarms: { fact: Fact; formatted: string }[] = [];
    const rel: Fact[] = [];
    for (const f of facts) {
      if (primaryIds.has(f.claim_id)) continue;
      const fmtVal = formatNumericValue(f.value, f.unit);
      if (fmtVal) {
        if (caveatMentionsAlarm && (f.kind === 'alarm' || /\balarm/i.test(f.predicate) || /^A\d+$/i.test(f.subject))) {
          alarms.push({ fact: f, formatted: fmtVal });
        } else {
          otherNum.push({ fact: f, formatted: fmtVal });
        }
      } else if (f.kind !== 'metadata') {
        rel.push(f);
      }
    }
    return { otherNumericValues: otherNum, alarmValues: alarms, relatedFacts: rel };
  }, [facts, primaryIds, caveatMentionsAlarm]);

  // Group Claims & Evidence tab by (value, unit, scope, predicate), ordered: headline -> change -> rest
  const groupedClaims = useMemo(() => {
    const CHANGE_PREDS = new Set(['change_introduced_by', 'supersedes', 'setpoint_rationale']);
    const buckets = new Map<string, Fact[]>();
    for (const f of facts) {
      const valKey = typeof f.value === 'object' && f.value !== null ? JSON.stringify(f.value) : String(f.value ?? '');
      const key = `${f.predicate}|${valKey}|${f.unit || ''}|${f.scope || ''}`;
      const list = buckets.get(key) || [];
      list.push(f);
      buckets.set(key, list);
    }
    const groups = [...buckets.values()];
    const rank = (g: Fact[]) => {
      if (g.some(f => primaryIds.has(f.claim_id))) return 0;
      if (g.some(f => CHANGE_PREDS.has(f.predicate))) return 1;
      return 2;
    };
    groups.sort((aG, bG) => rank(aG) - rank(bG));
    return groups;
  }, [facts, primaryIds]);

  const plain = `${question}\n\n${a.answer.replace(/^\(Interpreted as: ".*?"\) /, '')}`;
  const copy = (text: string, msg: string) => navigator.clipboard?.writeText(text).then(() => toast(msg, 'ok'), () => toast('Copy failed', 'bad'));
  const exportAs = async (fmt: 'pdf' | 'docx' | 'md') => {
    toast(`Preparing ${fmt === 'md' ? 'Markdown' : fmt.toUpperCase()} report…`);
    try { const name = await api.download(question, fmt, wireConfig(llm)); toast(`Downloaded ${name}`, 'ok'); }
    catch (e) { toast(`Export failed: ${(e as Error).message}`, 'bad'); }
  };

  return (
    <div className="ans-grid">
      {/* MAIN COLUMN: single clean surface divided by spacing and hairlines */}
      <div className="ans-main">
        {/* Question + Status + Confidence + Actions */}
        <header className="ans-head">
          <div className="ans-head-top">
            <div className="ans-status-row">
              <Stamp status={stampStatus} hasUnresolved={hasUnresolved} onlyReading={onlyReading} />
              <ConfidenceLine value={a.confidence} absent={absent} hasCaveats={stampStatus === 'answered_with_caveats'} />
            </div>
            <div className="ans-actions">
              <button type="button" className="icon-btn sm" onClick={() => copy(plain, 'Answer copied')} aria-label="Copy answer" title="Copy answer">
                <Icon name="copy" size={15} />
              </button>
              <button type="button" className="icon-btn sm" onClick={() => copy(location.href, 'Link copied')} aria-label="Copy share link" title="Copy share link">
                <Icon name="link" size={15} />
              </button>
              <Menu label="Export" icon="download">
                {close => (
                  <>
                    <button role="menuitem" type="button" onClick={() => { close(); exportAs('pdf'); }}>
                      <Icon name="file" size={16} /><span><b>PDF report</b><small>Answer, facts &amp; highlighted source images</small></span>
                    </button>
                    <button role="menuitem" type="button" onClick={() => { close(); exportAs('docx'); }}>
                      <Icon name="doc" size={16} /><span><b>Word document</b><small>Editable .docx with cropped evidence</small></span>
                    </button>
                    <button role="menuitem" type="button" onClick={() => { close(); exportAs('md'); }}>
                      <Icon name="terminal" size={16} /><span><b>Markdown</b><small>Plain text for tickets &amp; wikis</small></span>
                    </button>
                    <button role="menuitem" type="button" onClick={() => { close(); window.print(); }}>
                      <Icon name="doc" size={16} /><span><b>Print / Save as PDF</b><small>Browser-formatted report with source boxes</small></span>
                    </button>
                  </>
                )}
              </Menu>
            </div>
          </div>

          {!searchMatches && <h1 className="ans-question">{question}</h1>}

          {interpretedAs && (
            <div className="interp">
              <Icon name="ask" size={14} />
              <span>
                Interpreted as: <b>“{interpretedAs}”</b>
                {a.llm?.backend && <span className="muted"> · {a.llm.backend}</span>}
              </span>
            </div>
          )}
        </header>

        {/* RESULT BLOCK */}
        <section className="ans-section ans-result" aria-label="Result">
          {absent ? (
            <div className="result-absent">
              <p className="result-prose-lead">{absentLead}</p>
            </div>
          ) : primary ? (
            <div className="result-hero">
              <div className="result-kicker muted small">{primary.predicate}</div>
              {hasAmbiguousCaveat && (
                <button
                  type="button"
                  className="result-read-as link-btn small"
                  onClick={() => caveatSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
                >
                  Read as: normal operating setpoint
                </button>
              )}
              {primary.transition ? (
                <div className="result-transition">
                  <div className="result-tr-part">
                    <div className="result-tr-scope">{primary.condition}</div>
                    <div className="result-value tabular">
                      {primary.value}{primary.unit ? ` ${primary.unit}` : ''}
                    </div>
                    {primary.measuredBy && <div className="result-tr-meas muted small">measured by {primary.measuredBy}</div>}
                  </div>
                  <span className="result-tr-arrow" aria-hidden="true">→</span>
                  <div className="result-tr-part">
                    <div className="result-tr-scope">{primary.transition.condition}</div>
                    <div className="result-value tabular">
                      {primary.transition.value}{primary.transition.unit ? ` ${primary.transition.unit}` : ''}
                    </div>
                    {primary.transition.measuredBy && <div className="result-tr-meas muted small">measured by {primary.transition.measuredBy}</div>}
                  </div>
                </div>
              ) : (
                <>
                  <div className={primary.isDocHeadline ? 'result-value result-value-doc' : 'result-value tabular'}>
                    {primary.value}{primary.unit ? ` ${primary.unit}` : ''}
                  </div>
                  {primary.condition && <div className="result-cond">{primary.condition}</div>}
                  {!primary.isChangeLayout && primary.measuredBy && (
                    <div className="result-tr-meas muted small">measured by {primary.measuredBy}</div>
                  )}
                </>
              )}
              {primary.isChangeLayout && primary.changeItems.length > 0 && (
                <div className="change-lines" aria-label="What changed it">
                  <div className="change-lines-title">What changed it</div>
                  {primary.changeItems.map((ci, idx) => {
                    const citNum = sources.find(s => s.docId === ci.sourceDocId)?.num;
                    const isLongRationale = ci.kind === 'rationale' && (ci.text?.length || 0) > 160;
                    const isOpen = !!expandedRationale[idx];
                    return (
                      <div key={idx} className="change-line">
                        <span>
                          {ci.kind === 'change_notice' && (
                            <>
                              {ci.label}:{' '}
                              <button type="button" className="link-btn" onClick={() => selectEvidence(ci.segId)}>
                                {ci.linkText}
                              </button>
                              {ci.scopeText && <span className="muted"> · {ci.scopeText}</span>}
                            </>
                          )}
                          {ci.kind === 'supersedes' && ci.label}
                          {ci.kind === 'rationale' && (
                            <>
                              <b>{ci.label}:</b>{' '}
                              <span className={isLongRationale && !isOpen ? 'clamp-3' : undefined}>{ci.text}</span>
                              {isLongRationale && (
                                <button
                                  type="button"
                                  className="link-btn small"
                                  style={{ marginLeft: 6 }}
                                  onClick={() => setExpandedRationale(m => ({ ...m, [idx]: !m[idx] }))}
                                >
                                  {isOpen ? 'Show less' : 'Show more'}
                                </button>
                              )}
                            </>
                          )}
                          {citNum && (
                            <>
                              {' '}
                              <button
                                type="button"
                                className="cite-num"
                                onClick={() => selectEvidence(ci.segId)}
                                title={`Open source [${citNum}]`}
                              >
                                [{citNum}]
                              </button>
                            </>
                          )}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
              {(primary.changedBy || primary.qualifiers.length > 0) && (
                <div className="result-quals">
                  {primary.changedBy && (
                    <button
                      type="button"
                      className="qual-chip qual-link"
                      onClick={() => selectEvidence(primary.changedBy!.segId)}
                      title="Inspect change notice"
                    >
                      Changed by {primary.changedBy.label}
                    </button>
                  )}
                  {primary.qualifiers.map((ql, i) => <span key={i} className="qual-chip">{ql}</span>)}
                </div>
              )}
            </div>
          ) : (
            <div className="result-prose-lead">{firstSentence(a.answer)}</div>
          )}

          {notUnderstood && !a.llm?.used && (
            <div className="callout callout-info">
              <Icon name="ask" />
              <div>
                This wording wasn't recognized, so no facts were looked up. Rephrase it like one of the examples, or configure an AI model to reword unrecognized phrasing.
                <div className="callout-act">
                  <button type="button" className="btn btn-primary sm" onClick={() => openSettings('ai')}>Configure AI rewording</button>
                </div>
              </div>
            </div>
          )}

          {a.llm?.used && !a.llm.accepted && (
            <div className="callout callout-warn">
              <Icon name="alert" />
              <div>
                {a.llm.error ? <>AI rewording failed: {a.llm.error}</> : <>The AI model couldn't map this wording to a supported question ({a.llm.reason}).</>} Showing the document-only result.
              </div>
            </div>
          )}
        </section>

        {/* CONFLICT SUMMARY + CAVEATS + GAPS */}
        <ConflictAndNotes a={a} facts={facts} recordFactsMap={recordFactsMap} docs={docs} onSelectSeg={selectEvidence} caveatRef={caveatSectionRef} />

        {/* FULL ANSWER */}
        {!hideFullAnswer && (
          <section className="ans-section" aria-label="Full answer">
            <div className="sec-head-inline">
              <h3>Full answer</h3>
            </div>
            {fullBlocks.length === 0 ? (
              <p className="full-answer-text">{a.answer}</p>
            ) : fullBlocks.some(b => b.label !== null) ? (
              <div className="full-ans-list">
                {fullBlocks.map((b, bi) => (
                  <div key={bi} className="full-ans-row">
                    <div className="full-ans-lbl">{b.label || ''}</div>
                    <div className="full-ans-body">
                      {b.sentences.map((s, si) => renderSentence(s, si))}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="full-answer-text">
                {fullBlocks.map((b, bi) => (
                  <p key={bi} className="full-answer-para">
                    {b.sentences.map((s, si) => renderSentence(s, si))}
                  </p>
                ))}
              </div>
            )}
          </section>
        )}

        {/* OTHER RECORDED VALUES / RELATED INFORMATION TABLE */}
        {otherNumericValues.length > 0 && (
          <section className="ans-section" aria-label={absent ? 'Related information found (does not answer the question)' : 'Other recorded values'}>
            <div className="sec-head-inline">
              <h3>{absent ? 'Related information found (does not answer the question)' : 'Other recorded values'}</h3>
              <span className="muted small">{otherNumericValues.length} recorded</span>
            </div>
            <div className="ov-table-wrap">
              <table className="ov-table">
                <thead>
                  <tr>
                    <th>Value</th>
                    <th>{absent ? 'Component & quote' : 'Applies to'}</th>
                    <th>Type</th>
                    <th>Source</th>
                  </tr>
                </thead>
                <tbody>
                  {otherNumericValues.map(({ fact: f, formatted }) => {
                    const segId = f.evidence[0]?.seg_id;
                    const relatedQuote = f.statement || f.evidence[0]?.quote || '';
                    const relatedText = relatedQuote && !relatedQuote.startsWith(f.subject)
                      ? `${f.subject}: ${relatedQuote}`
                      : (relatedQuote || f.subject);
                    const typeLbl = absent ? 'Related record' : claimTypeLabel(f, docs);
                    return (
                      <tr
                        key={f.claim_id}
                        className={segId ? `clickable-row${segId === selectedSegId ? ' is-open' : ''}` : undefined}
                        onClick={() => selectEvidence(segId)}
                      >
                        <td className="tabular ov-val"><b>{formatted}</b></td>
                        <td>{absent ? relatedText : (f.scope_range?.known === false ? 'No revision stated' : f.scope)}</td>
                        <td>{typeLbl && <span className="type-lbl">{typeLbl}</span>}</td>
                        <td>
                          {segId ? (
                            <button type="button" className="link-btn" onClick={e => { e.stopPropagation(); selectEvidence(segId); }}>
                              {docTitle(docs, f.source)}
                            </button>
                          ) : docTitle(docs, f.source)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* IF YOU MEANT ALARM LIMITS */}
        {alarmValues.length > 0 && (
          <section className="ans-section" aria-label="If you meant alarm limits">
            <div className="sec-head-inline">
              <h3>If you meant alarm limits</h3>
              <span className="muted small">{alarmValues.length} recorded</span>
            </div>
            <div className="ov-table-wrap">
              <table className="ov-table">
                <thead>
                  <tr>
                    <th>Value</th>
                    <th>Applies to</th>
                    <th>Type</th>
                    <th>Source</th>
                  </tr>
                </thead>
                <tbody>
                  {alarmValues.map(({ fact: f, formatted }) => {
                    const segId = f.evidence[0]?.seg_id;
                    const typeLbl = claimTypeLabel(f, docs);
                    return (
                      <tr
                        key={f.claim_id}
                        className={segId ? `clickable-row${segId === selectedSegId ? ' is-open' : ''}` : undefined}
                        onClick={() => selectEvidence(segId)}
                      >
                        <td className="tabular ov-val"><b>{f.subject} {formatted}</b></td>
                        <td>{f.scope_range?.known === false ? 'No revision stated' : f.scope}</td>
                        <td>{typeLbl && <span className="type-lbl">{typeLbl}</span>}</td>
                        <td>
                          {segId ? (
                            <button type="button" className="link-btn" onClick={e => { e.stopPropagation(); selectEvidence(segId); }}>
                              {docTitle(docs, f.source)}
                            </button>
                          ) : docTitle(docs, f.source)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        )}

        {/* RELATED FACTS (non-numeric claims excluding metadata) */}
        {relatedFacts.length > 0 && (
          <section className="ans-section" aria-label="Related facts">
            <div className="sec-head-inline">
              <h3>Related facts</h3>
              <span className="muted small">{relatedFacts.length} {relatedFacts.length === 1 ? 'fact' : 'facts'}</span>
            </div>
            <ul className="related-facts-list">
              {(showAllRelated ? relatedFacts : relatedFacts.slice(0, 4)).map(f => {
                const segId = f.evidence[0]?.seg_id;
                const valStr = typeof f.value === 'object' && f.value !== null ? JSON.stringify(f.value) : String(f.value ?? f.statement);
                return (
                  <li key={f.claim_id} className="related-fact-row">
                    <span>
                      <b>{f.subject}</b> {predicateLabel(f.predicate)}: {valStr}
                    </span>
                    {segId ? (
                      <button type="button" className="link-btn small" onClick={() => selectEvidence(segId)}>
                        {docTitle(docs, f.source)}
                      </button>
                    ) : (
                      <span className="muted small">{docTitle(docs, f.source)}</span>
                    )}
                  </li>
                );
              })}
            </ul>
            {relatedFacts.length > 4 && (
              <button type="button" className="link-btn small" style={{ marginTop: 6 }} onClick={() => setShowAllRelated(v => !v)}>
                {showAllRelated ? 'Show fewer' : `Show ${relatedFacts.length - 4} more`}
              </button>
            )}
          </section>
        )}

        {/* REVISION CHART */}
        <RevisionRuler facts={facts} extraFacts={allRecordFacts} onSelectSeg={selectEvidence} />

        {/* TABS: Claims & Evidence | Excluded / Not Used | Lookup Trace */}
        <section className="ans-section">
          <div className="tabs" role="tablist" aria-label="Answer details">
            <button
              role="tab"
              aria-selected={tab === 'evidence'}
              className={tab === 'evidence' ? 'on' : ''}
              onClick={() => setTab('evidence')}
              title={`${facts.length} claims (${groupedClaims.length} groups)`}
            >
              Claims &amp; Evidence <em>{facts.length}</em>
            </button>
            <button role="tab" aria-selected={tab === 'rejected'} className={tab === 'rejected' ? 'on' : ''} onClick={() => setTab('rejected')}>
              {absent ? 'Closest passages not used' : 'Excluded / Not Used'} <em>{rejected.length}</em>
            </button>
            <button role="tab" aria-selected={tab === 'trace'} className={tab === 'trace' ? 'on' : ''} onClick={() => setTab('trace')}>
              Lookup Trace <em>{a.trace.length}</em>
            </button>
          </div>

          <div role="tabpanel" className="tabpanel">
            {tab === 'evidence' && (facts.length
              ? (
                <div className="ask-facts-list">
                  {groupedClaims.map((group, i) => {
                    const lead = group[0];
                    const cNum = sources.find(s => s.docId === lead.source)?.num;
                    const groupedFacts = group.length > 1
                      ? group.map(gf => ({ fact: gf, citationNum: sources.find(s => s.docId === gf.source)?.num }))
                      : undefined;
                    return (
                      <FactCard
                        key={lead.claim_id}
                        fact={lead}
                        index={i}
                        related={absent}
                        citationNum={cNum}
                        groupedFacts={groupedFacts}
                        onSelectSeg={id => { setSelectedSegId(id); openSource(id); }}
                      />
                    );
                  })}
                </div>
              )
              : <Empty icon="minus">No claim in the documents answers this question.</Empty>)}

            {tab === 'rejected' && (rejected.length
              ? <PassagesTab excluded={a.excluded || []} related={a.related_not_answering || []} docs={docs} />
              : <Empty icon="check">Every passage that was inspected was used.</Empty>)}

            {tab === 'trace' && (
              <div className="trace-wrap">
                <div className="trace-meta muted small">
                  <span>Question shape: <b className="mono">{humanize(a.shape)}</b></span>
                </div>
                <ol className="trace">
                  {a.trace.map((t, i) => {
                    const { tool, ...rest } = t as { tool?: string };
                    return (
                      <li key={i}>
                        <span className="trace-n">{i + 1}</span>
                        <div><b className="mono">{String(tool || 'step')}</b><pre>{JSON.stringify(rest, null, 1)}</pre></div>
                      </li>
                    );
                  })}
                </ol>
              </div>
            )}
          </div>
        </section>
      </div>

      {/* RIGHT COLUMN: Sticky Evidence Panel + Sources Used (>= 1280px) */}
      <aside className="ans-aside" aria-label="Evidence and sources">
        <div className="ans-aside-sticky">
          <EvidencePreview segId={selectedSegId} value={citedValue} onOpenFull={openSource} docs={docs} />
          <SourcesUsed sources={sources} selectedSegId={selectedSegId} onSelect={selectEvidence} />
        </div>
      </aside>
    </div>
  );
}

function ConflictAndNotes({ a, facts, recordFactsMap, docs, onSelectSeg, caveatRef }: {
  a: Answer;
  facts: Fact[];
  recordFactsMap: Record<string, Fact[]>;
  docs: Record<string, DocRow>;
  onSelectSeg: (segId: string | null | undefined) => void;
  caveatRef?: React.RefObject<HTMLElement>;
}) {
  const conflicts = a.conflicts || [];
  const caveats = a.caveats || [];
  const answerLower = a.answer.toLowerCase();
  const rawGaps = (a.gaps || []).filter(g => !answerLower.includes(g.toLowerCase()));

  // Merge caveat and gap when both are about the same thing (e.g. gap in caveat or both mention alarm)
  const usedGapIndices = new Set<number>();
  const mergedCaveats = caveats.map(c => {
    const cLow = c.toLowerCase();
    const extraGaps: string[] = [];
    rawGaps.forEach((g, gi) => {
      const gLow = g.toLowerCase();
      if (cLow.includes(gLow) || (/\balarm/i.test(c) && /\balarm/i.test(g))) {
        usedGapIndices.add(gi);
        extraGaps.push(g);
      }
    });
    return { text: c, extraGaps };
  });
  const remainingGaps = rawGaps.filter((_, gi) => !usedGapIndices.has(gi));

  if (!conflicts.length && !mergedCaveats.length && !remainingGaps.length) return null;

  return (
    <section id="caveats-sec" ref={caveatRef} className="ans-section ans-notes-sec" aria-label="Conflicts, caveats, and gaps">
      {conflicts.map((c: Conflict) => {
        const recFacts = recordFactsMap[c.conflict_id];
        const d = conflictDisplay(c, facts, recFacts);
        const story = d.isReadingOnly ? buildStory(d.matched) : null;
        // Pick one representative per distinct (value, kind/status) so conflicting values are always shown side by side
        const seen = new Set<string>();
        const sideBySide: Fact[] = [];
        for (const f of d.matched) {
          const key = `${f.value}|${f.unit || ''}|${f.kind}|${f.status}`;
          if (!seen.has(key)) {
            seen.add(key);
            sideBySide.push(f);
          }
        }
        return (
          <div key={c.conflict_id} className={`cbox cbox-${d.tone}`}>
            <div className="cbox-head">
              <Icon name={d.tone === 'bad' ? 'conflict' : d.tone === 'info' ? 'info' : 'alert'} size={16} />
              <b>{d.title}</b>
              <span className="muted small">
                {c.subject} · {humanize(c.predicate)}
                {d.changedIn && !d.hasFieldReading ? ` · updated in rev ${d.changedIn}` : ''}
              </span>
            </div>

            {story ? (
              <ConflictStory story={story} docs={docs} onOpen={onSelectSeg} />
            ) : d.versionCards.length > 0 ? (
              <div className="cbox-sides cbox-sides-arrow">
                {d.versionCards.map((vc, vi) => {
                  const segId = vc.fact.evidence[0]?.seg_id;
                  return (
                    <Fragment key={`${vc.heading}-${vc.valueText}`}>
                      {vi > 0 && <span className="cbox-side-arrow" aria-hidden="true">→</span>}
                      <button
                        type="button"
                        className="cbox-side"
                        onClick={() => onSelectSeg(segId)}
                        title="Inspect source"
                      >
                        <span className="cbox-side-val tabular">{vc.heading}: {vc.valueText}</span>
                        <span className="cbox-side-src">{docTitle(docs, vc.fact.source)}</span>
                        <span className="cbox-side-scope">
                          {vc.scope}
                          {vc.fromRecord && <span className="cbox-from-rec"> · from the conflict record</span>}
                        </span>
                      </button>
                    </Fragment>
                  );
                })}
              </div>
            ) : sideBySide.length > 0 && (
              <div className="cbox-sides">
                {sideBySide.map(f => {
                  const segId = f.evidence[0]?.seg_id;
                  const unit = f.unit && f.unit.length < 8 ? ` ${f.unit}` : '';
                  return (
                    <button
                      key={f.claim_id}
                      type="button"
                      className="cbox-side"
                      onClick={() => onSelectSeg(segId)}
                      title="Inspect source"
                    >
                      <span className="cbox-side-val tabular">{String(f.value)}{unit}</span>
                      <span className="cbox-side-src">{docTitle(docs, f.source)}</span>
                      <span className="cbox-side-scope">{f.scope}</span>
                    </button>
                  );
                })}
              </div>
            )}

            <details className="cbox-details">
              <summary>Full conflict record</summary>
              <ConflictRecord conflict={c} facts={recFacts} docs={docs} onOpen={segId => onSelectSeg(segId)} />
            </details>
          </div>
        );
      })}

      {mergedCaveats.map((mc, i) => (
        <CaveatBox key={`cav-${i}`} text={mc.text} extraGaps={mc.extraGaps} docs={docs} />
      ))}

      {remainingGaps.map((g, i) => (
        <div key={`gap-${i}`} className="cbox cbox-muted">
          <div className="cbox-head">
            <Icon name="minus" size={16} />
            <b>Gap in documentation</b>
          </div>
          <p className="cbox-body">{g}</p>
        </div>
      ))}
    </section>
  );
}

function renderCaveatInline(text: string, docs: Record<string, DocRow>) {
  const out: React.ReactNode[] = [];
  const re = /\[([^\]]+)\]/g;
  let last = 0, m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(<span key={`t-${last}`}>{text.slice(last, m.index)}</span>);
    const label = m[1].trim();
    const matched = Object.values(docs).find(
      d => docName(docs, d.doc_id) === label || d.doc_id === label || d.doc_number === label
    );
    if (matched) {
      out.push(
        <button
          key={`c-${m.index}`}
          type="button"
          className="cite-chip"
          onClick={() => go('documents', matched.doc_id)}
          title={`Open ${docTitle(docs, matched.doc_id)}`}
        >
          {docTitle(docs, matched.doc_id)}
        </button>
      );
    } else {
      out.push(<span key={`raw-${m.index}`}>{m[0]}</span>);
    }
    last = re.lastIndex;
  }
  if (last < text.length) out.push(<span key={`t-${last}`}>{text.slice(last)}</span>);
  return out;
}

function CaveatBox({ text, extraGaps = [], docs }: { text: string; extraGaps?: string[]; docs: Record<string, DocRow> }) {
  const [open, setOpen] = useState(false);
  const ifIdx = text.indexOf('. If ');
  const dotIdx = ifIdx >= 0 ? ifIdx : text.search(/\.\s+[A-Z]/);
  const hasMore = dotIdx > 0 && dotIdx + 1 < text.length - 1;
  const first = hasMore ? text.slice(0, dotIdx + 1) : text;
  const rest = hasMore ? text.slice(dotIdx + 2).trim() : '';
  const isAlarmMerged = extraGaps.length > 0 && /\balarm/i.test(text);

  const bullets = useMemo(() => {
    const list = rest
      ? rest.split(/;\s+|\.\s+(?=[A-Z0-9])/).map(s => s.trim()).filter(Boolean)
      : [];
    for (const eg of extraGaps) {
      if (!list.some(item => item.toLowerCase().includes(eg.toLowerCase()))) {
        list.push(eg);
      }
    }
    return list;
  }, [rest, extraGaps]);

  const showDetails = (hasMore && !!rest) || extraGaps.length > 0;

  return (
    <div className="cbox cbox-warn">
      <div className="cbox-head">
        <Icon name="alert" size={16} />
        <b>{isAlarmMerged ? 'If you meant alarm limits' : 'Caveat'}</b>
      </div>
      <p className="cbox-body">{renderCaveatInline(first, docs)}</p>
      {open && showDetails && (
        bullets.length >= 2 || extraGaps.length > 0 ? (
          <ul className="cav-bullets">
            {bullets.map((b, i) => <li key={i}>{renderCaveatInline(b, docs)}</li>)}
          </ul>
        ) : (
          <p className="cbox-body" style={{ marginTop: 6 }}>{renderCaveatInline(rest, docs)}</p>
        )
      )}
      {showDetails && (
        <button type="button" className="link-btn small" style={{ marginTop: 4 }} onClick={() => setOpen(o => !o)}>
          {open ? 'Hide details' : 'Show details'}
        </button>
      )}
    </div>
  );
}

function PassageRow({ p, docs }: { p: import('../api').Passage; docs: Record<string, DocRow> }) {
  const title = docTitle(docs, p.doc_id);
  const loc = formatLocator(p.locator, title);
  const { label, detail } = formatPassageReason(p.reason);
  const quote = formatPassageQuote(p.quote);
  return (
    <li className="passage-row">
      <div className="passage-top">
        <button type="button" className="link-btn passage-doc" onClick={() => go('documents', p.doc_id)}>
          {title}
        </button>
        {loc && loc !== '—' && <span className="muted small" title={p.locator}>{loc}</span>}
      </div>
      <blockquote className="passage-quote">{quote}</blockquote>
      <div className="passage-why" title={p.reason}>
        <span>{label}</span>
        {detail && <span className="muted small"> ({detail})</span>}
      </div>
    </li>
  );
}

function PassageGroup({ heading, items, docs }: { heading: string; items: import('../api').Passage[]; docs: Record<string, DocRow> }) {
  if (!items.length) return null;
  const substantive: typeof items = [];
  const titleOnly: typeof items = [];
  for (const p of items) {
    const title = docTitle(docs, p.doc_id);
    if (isTitleOnlyMatch(p.quote, title)) titleOnly.push(p);
    else substantive.push(p);
  }
  return (
    <div className="passage-group">
      <h4 className="passage-group-title">{heading} <em>{items.length}</em></h4>
      <ul className="passage-list">
        {substantive.map((p, i) => <PassageRow key={i} p={p} docs={docs} />)}
      </ul>
      {titleOnly.length > 0 && (
        <details className="passage-title-only">
          <summary>{titleOnly.length} title-only match{titleOnly.length === 1 ? '' : 'es'}</summary>
          <ul className="passage-list">
            {titleOnly.map((p, i) => <PassageRow key={`to-${i}`} p={p} docs={docs} />)}
          </ul>
        </details>
      )}
    </div>
  );
}

function PassagesTab({ excluded, related, docs }: {
  excluded: import('../api').Passage[];
  related: import('../api').Passage[];
  docs: Record<string, DocRow>;
}) {
  return (
    <div className="passages-wrap">
      <PassageGroup heading="Excluded documents" items={excluded} docs={docs} />
      <PassageGroup heading="Checked, but no answer found" items={related} docs={docs} />
    </div>
  );
}

function SourcesUsed({ sources, selectedSegId, onSelect }: {
  sources: SourceEntry[];
  selectedSegId: string | null;
  onSelect: (segId: string | null) => void;
}) {
  if (!sources.length) return null;
  return (
    <section className="sources-panel" aria-label="Sources used">
      <div className="ev-side-head">
        <span>Sources used ({sources.length})</span>
      </div>
      <ol className="sources-list">
        {sources.map(s => {
          const active = s.firstSegId && s.firstSegId === selectedSegId;
          const tierLabel = TIERS[s.tier]?.label || humanize(s.tier);
          return (
            <li key={s.docId}>
              <button
                type="button"
                className={`source-item${active ? ' on' : ''}`}
                onClick={() => (s.firstSegId ? onSelect(s.firstSegId) : go('documents', s.docId))}
              >
                <span className="source-num tabular">[{s.num}]</span>
                <span className="source-info">
                  <span className="source-title">
                    {s.title}{s.revision ? ` · Rev ${s.revision}` : ''}
                  </span>
                  {s.file && <span className="source-file mono">{s.file}</span>}
                  <span className="source-meta" title={s.locator}>
                    {tierLabel}{s.locator ? ` · ${formatLocator(s.locator)}` : ''} · {s.claimCount} claim{s.claimCount > 1 ? 's' : ''}
                  </span>
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
