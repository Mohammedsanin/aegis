import { useEffect, useState } from 'react';
import { api, type Conflict, type ConflictDetail, type DocRow, type Fact } from './api';

export const TIERS: Record<string, { label: string; tone: 'high' | 'mid' | 'low' | 'out'; blurb: string }> = {
  change_notice: { label: 'Change notice', tone: 'high', blurb: 'Released engineering change notices — authoritative for what they change.' },
  controlled_doc: { label: 'Controlled doc', tone: 'high', blurb: 'Revision-numbered manuals, references and drawings.' },
  controlled_incomplete: { label: 'Controlled (partial)', tone: 'mid', blurb: 'Controlled, but states it is incomplete.' },
  machine_config: { label: 'Machine export', tone: 'mid', blurb: 'Configuration of one deployed unit.' },
  hmi_observation: { label: 'HMI observation', tone: 'mid', blurb: 'Screens from one unit at one moment — observations, not specifications.' },
  uncontrolled_record: { label: 'Uncontrolled record', tone: 'low', blurb: 'Records of an event, marked uncontrolled.' },
  derivative: { label: 'Training material', tone: 'low', blurb: 'Restates the manuals; explicitly not a procedure.' },
  superseded: { label: 'Superseded', tone: 'low', blurb: 'Valid only for the software revisions it states.' },
  unreviewed_field_note: { label: 'Field note (unreviewed)', tone: 'low', blurb: 'Informal, unreviewed, no revision control.' },
  out_of_scope: { label: 'Out of scope', tone: 'out', blurb: 'Not about this equipment. Never used as evidence.' },
};

export const STATUS: Record<string, { label: string; tone: string }> = {
  answered: { label: 'Answered', tone: 'ok' },
  answered_with_caveats: { label: 'Answered with caveats', tone: 'warn' },
  answered_with_conflicts: { label: 'Answered with conflicts', tone: 'warn' },
  not_determinable: { label: 'Not found in documents', tone: 'muted' },
  partially_answered: { label: 'Partially answered', tone: 'warn' },
};

export const CONFLICT_KIND: Record<string, { title: string; blurb: string; tone: 'ok' | 'warn' | 'bad' | 'info' | 'muted' }> = {
  observation_deviation: {
    title: 'Field reading differs from specification',
    blurb: 'A field observation disagrees with the specification, and its software revision is unknown.',
    tone: 'warn',
  },
  version_scoped: {
    title: 'Value changed between revisions',
    blurb: 'Different values apply to different software revisions — not a contradiction.',
    tone: 'info',
  },
  superseded_source: {
    title: 'Older document gives a different value',
    blurb: 'One side comes from a superseded document.',
    tone: 'muted',
  },
  reference_mismatch: {
    title: 'Documents reference different things',
    blurb: 'A document cites a revision of another document that is not in the package.',
    tone: 'warn',
  },
  unresolved: {
    title: 'Unresolved conflict',
    blurb: 'Comparable sources disagree within the same scope.',
    tone: 'bad',
  },
};

export const METHOD_LABEL: Record<string, string> = {
  native_text: 'Native PDF text',
  pdf_table: 'PDF table',
  vector_diagram: 'Vector schematic',
  ocr: 'OCR scan',
  image_ocr: 'Image / HMI',
  office_xml: 'Office document',
  dom: 'HTML document',
  json: 'JSON export',
  'rule:value_scope': 'Rule · value & scope',
};

export const FORMAT_LABEL: Record<string, string> = {
  pdf: 'PDF', 'pdf-scanned': 'Scanned PDF', png: 'PNG Image', xlsx: 'Excel', docx: 'Word', pptx: 'PowerPoint', html: 'HTML', json: 'JSON',
};

export function labelOf(map: Record<string, string>, key: string): string {
  return map[key] || key.replace(/_/g, ' ');
}

export function docName(docs: Record<string, DocRow>, id: string): string {
  const d = docs[id];
  if (!d) return id.replace(/_/g, ' ');
  const base = d.doc_number || d.title || d.path.split('/').pop() || id;
  return base + (d.revision && !base.startsWith('ECN') ? ` Rev ${d.revision}` : '');
}

export const READABLE_NAMES: Record<string, string> = {
  ...Object.fromEntries(Object.entries(TIERS).map(([k, v]) => [k, v.label])),
  legacy_manual_v1: 'Operator manual v1 (superseded)',
};

export function docTitle(docs: Record<string, DocRow>, id: string): string {
  const d = docs[id];
  if (!d) return READABLE_NAMES[id] || id.replace(/_/g, ' ');
  let t = (d.title || '').trim();
  if (!t || /^[a-z0-9_]+$/.test(t)) {
    const raw = t || d.path.split('/').pop()?.replace(/\.[^.]+$/, '') || id;
    const spaced = raw.replace(/_/g, ' ');
    t = spaced.charAt(0).toUpperCase() + spaced.slice(1);
  }
  if (d.doc_number) {
    const numEsc = d.doc_number.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const stripped = t.replace(new RegExp(`^${numEsc}\\s*[—–:-]?\\s*`, 'i'), '').trim();
    if (stripped) t = stripped;
  }
  return t;
}

export function docFile(docs: Record<string, DocRow>, id: string): string {
  const d = docs[id];
  if (!d) return '';
  return d.path.split('/').pop() || d.path;
}

export const PREDICATE_LABEL: Record<string, string> = {
  change_introduced_by: 'change introduced by',
  supersedes: 'replaces',
  threshold_unchanged_by: 'threshold unchanged by',
  setpoint_rationale: 'setpoint rationale',
  normal_operating_pressure: 'normal operating pressure',
};

export function predicateLabel(pred: string): string {
  return PREDICATE_LABEL[pred] || humanize(pred);
}

export function shortUnit(unit?: string | null): { short: string; note?: string } {
  if (!unit) return { short: '' };
  const trimmed = unit.trim();
  if (trimmed.length < 8) return { short: trimmed };
  const m = /^([a-zA-Z%°/]+)\s*\((.+)\)$/.exec(trimmed);
  if (m && m[1].length < 8) return { short: m[1], note: trimmed };
  return { short: '' };
}

export function formatNumericValue(val: unknown, unit?: string | null): string | null {
  const su = shortUnit(unit);
  const u = su.short ? ` ${su.short}` : '';
  if (typeof val === 'number') return `${val}${u}`;
  if (val && typeof val === 'object' && 'value' in val && typeof (val as { value: unknown }).value === 'number') {
    const obj = val as { op?: string; value: number };
    return `${obj.op ? `${obj.op} ` : ''}${obj.value}${u}`;
  }
  if (typeof val === 'string' && /^\s*\d+(?:\.\d+)?(?:\s*[a-zA-Z%/:]+)?\s*$/.test(val)) {
    return `${val.trim()}${u}`;
  }
  return null;
}

export function claimTypeLabel(f: Fact, docs?: Record<string, DocRow>): string {
  if (f.kind === 'metadata') return '';
  if (f.status === 'superseded') return 'Superseded document';
  if (f.kind === 'observation') return 'Field observation';
  if (f.kind === 'statement' || f.kind === 'record') {
    const tier = docs?.[f.source]?.trust_tier;
    if (tier === 'unreviewed_field_note') return 'Value quoted in a note';
    if (docs && (tier === 'controlled_doc' || tier === 'change_notice' || tier === 'machine_config' || tier === 'controlled_incomplete')) {
      return `Stated in ${docTitle(docs, f.source)}`;
    }
    return 'Value quoted in a note';
  }
  if (f.status === 'historical') return 'Earlier revision';
  if (f.kind === 'spec' && f.status === 'current') return 'Current specification';
  return `${humanize(f.kind)}${f.status !== 'current' ? ` · ${humanize(f.status)}` : ''}`;
}

export interface VersionCard {
  heading: string;
  valueText: string;
  scope: string;
  status: string;
  fact: Fact;
  fromRecord?: boolean;
}

export interface ConflictDisplayInfo {
  kind: string;
  title: string;
  blurb: string;
  tone: 'ok' | 'warn' | 'bad' | 'info' | 'muted';
  matched: Fact[];
  hasFieldReading: boolean;
  isReadingOnly: boolean;
  versionCards: VersionCard[];
  changedIn: string | null;
}

function formatRevisionHeading(f: Fact, changedIn: string | null): string {
  const sr = f.scope_range;
  if (sr?.known) {
    if (!sr.min && sr.max) return `Before software revision ${sr.max}`;
    if (sr.min && !sr.max) return `Software revision ${sr.min} and later`;
    if (sr.min && sr.max) return `Software revision ${sr.min} to ${sr.max}`;
  }
  if (changedIn && f.status === 'historical') return `Before software revision ${changedIn}`;
  if (changedIn && f.status === 'current') return `Software revision ${changedIn} and later`;
  const s = (f.scope || '').replace(/^software\s+rev(?:ision)?\s+/i, 'Software revision ').trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : (f.status === 'historical' ? 'Earlier revision' : 'Current');
}

export function conflictDisplay(conflict: Conflict, facts: Fact[], recordFacts?: Fact[]): ConflictDisplayInfo {
  const matchFn = (list: Fact[]) => list.filter(f => f.subject === conflict.subject
    && (f.predicate === conflict.predicate || (conflict.kind === 'observation_deviation' && f.kind === 'observation')));

  const matched = matchFn(facts);
  const matchedIds = new Set(matched.map(f => f.claim_id));
  const extraRecord = recordFacts ? matchFn(recordFacts).filter(f => !matchedIds.has(f.claim_id)) : [];
  const hasFieldReading = matched.some(f => f.kind === 'observation');
  const effectiveKind = conflict.kind === 'observation_deviation' && !hasFieldReading ? 'version_scoped' : conflict.kind;
  const meta = CONFLICT_KIND[effectiveKind] || { title: humanize(effectiveKind), blurb: '', tone: 'warn' as const };
  const isReadingOnly = conflict.kind === 'observation_deviation' && hasFieldReading;

  const allSpecPool = [...matched, ...extraRecord];
  const currentSpecs = allSpecPool.filter(f => f.kind === 'spec' && f.status === 'current' && f.scope_range?.known);
  const earlierSpecs = allSpecPool.filter(f => f.kind === 'spec' && f.status === 'historical' && f.scope_range?.known);
  const starts = new Set(currentSpecs.map(f => f.scope_range.min).filter(Boolean));
  const ends = new Set(earlierSpecs.map(f => f.scope_range.max).filter(Boolean));
  const start = [...starts][0] || null;
  const changedIn = earlierSpecs.length && start && starts.size === 1 && ends.size === 1 && ends.has(start) ? start : null;

  const versionCards: VersionCard[] = [];
  if (!hasFieldReading && allSpecPool.length > 0) {
    const seen = new Set<string>();
    const combined = [
      ...matched.map(f => ({ f, fromRecord: false })),
      ...extraRecord.map(f => ({ f, fromRecord: true })),
    ].sort((a, b) => (a.f.status === 'historical' ? 0 : 1) - (b.f.status === 'historical' ? 0 : 1));

    for (const { f, fromRecord } of combined) {
      if (f.status === 'superseded' || f.kind === 'observation' || f.kind === 'statement') continue;
      const unit = f.unit && f.unit.length < 8 ? ` ${f.unit}` : '';
      const valueText = `${String(f.value)}${unit}`;
      const heading = formatRevisionHeading(f, changedIn);
      const key = `${heading}|${valueText}`;
      if (seen.has(key)) continue;
      seen.add(key);
      versionCards.push({ heading, valueText, scope: f.scope, status: f.status, fact: f, fromRecord });
    }
  }

  return {
    kind: effectiveKind,
    title: meta.title,
    blurb: meta.blurb,
    tone: meta.tone,
    matched,
    hasFieldReading,
    isReadingOnly,
    versionCards: versionCards.length >= 2 ? versionCards : [],
    changedIn,
  };
}

let conflictsCache: Promise<ConflictDetail[]> | null = null;
export function loadConflictsCached(): Promise<ConflictDetail[]> {
  if (!conflictsCache) {
    conflictsCache = api.conflicts().catch(err => {
      conflictsCache = null;
      throw err;
    });
  }
  return conflictsCache;
}

export interface FallbackRow {
  value: string;
  docId: string;
  scope: string;
  kind: string;
  status: string;
}

export function parseExplanationFallback(explanation: string): {
  rows: FallbackRow[];
  pairsChecked: number;
  allDisjoint: boolean;
  fallbackRaw: boolean;
} {
  if (!explanation) return { rows: [], pairsChecked: 0, allDisjoint: false, fallbackRaw: true };
  const [valuesPart, pairwisePart = ''] = explanation.split(' || ');
  const rows: FallbackRow[] = [];
  if (valuesPart) {
    for (const grp of valuesPart.split(' | ')) {
      const colon = grp.indexOf(':');
      if (colon <= 0) continue;
      const val = grp.slice(0, colon).trim();
      const body = grp.slice(colon + 1).trim();
      const re = /([A-Za-z0-9_-]+)\[([^\]]+)\]/g;
      let m: RegExpExecArray | null;
      while ((m = re.exec(body))) {
        const parts = m[2].split(';').map(s => s.trim());
        rows.push({
          value: val,
          docId: m[1].trim(),
          scope: parts[0] || '',
          kind: parts[1] || '',
          status: parts[2] || '',
        });
      }
    }
  }
  const pairItems = pairwisePart.replace(/^pairwise:\s*/i, '').split(';').map(s => s.trim()).filter(Boolean);
  const disjointCount = pairItems.filter(p => /disjoint applicability/i.test(p)).length;
  const allDisjoint = disjointCount > 0 && pairItems.every(p => /disjoint applicability|unknown software revision/i.test(p));
  return {
    rows,
    pairsChecked: pairItems.length,
    allDisjoint,
    fallbackRaw: rows.length === 0,
  };
}

// Real evaluation questions from eval/questions.json
export const EXAMPLES: [string, string][] = [
  ['Scope & Conflict', 'What is the current normal operating pressure for the HPU, and under what conditions does that apply?'],
  ['Identity', 'Is PS-04 the same as PS-40?'],
  ['Schematic', 'Which components connect directly to the HCS controller, according to the hydraulic schematic?'],
  ['Screenshot', 'What sensor ID appears on the diagnostics screenshot, and does it match a known component?'],
  ['Procedure', 'What action is required if alarm A17 persists for more than 10 seconds?'],
  ['Revision History', 'What was the operating pressure threshold before software revision 3.2, and what changed it?'],
  ['OCR / Calibration', 'What is the calibration interval for the electrical system diagram\'s voltage sensor?'],
  ['Not Determinable', 'What is the mean time between failures for the isolation valve IV-21?'],
];

export const humanize = (s: string) => s.replace(/_/g, ' ');

export function revCmp(a: string, b: string): number {
  const x = a.split('.').map(Number), y = b.split('.').map(Number);
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    const d = (x[i] || 0) - (y[i] || 0);
    if (d) return d;
  }
  return 0;
}

// ---------------------------------------------------------------- hash router
export interface Route { view: 'ask' | 'documents' | 'entities' | 'conflicts' | 'guide'; id?: string; params: URLSearchParams }

function parse(): Route {
  const raw = location.hash.replace(/^#\/?/, '');
  const [path, query = ''] = raw.split('?');
  const [view, ...rest] = path.split('/');
  const v = (['ask', 'documents', 'entities', 'conflicts', 'guide'].includes(view) ? view : 'ask') as Route['view'];
  const hashParams = new URLSearchParams(query);
  if (!raw && typeof location !== 'undefined' && location.search) {
    const searchParams = new URLSearchParams(location.search);
    if (searchParams.has('q') && !hashParams.has('q')) {
      hashParams.set('q', searchParams.get('q') || '');
    }
  }
  return { view: v, id: rest.length ? decodeURIComponent(rest.join('/')) : undefined, params: hashParams };
}

export function useRoute(): Route {
  const [r, setR] = useState(parse);
  useEffect(() => {
    const on = () => setR(parse());
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return r;
}

export function go(view: Route['view'], id?: string, params?: Record<string, string>) {
  const qs = params ? '?' + new URLSearchParams(params).toString() : '';
  location.hash = `#/${view}${id ? '/' + encodeURIComponent(id) : ''}${qs}`;
}

// ---------------------------------------------------------------- answer text formatting
export type AnswerToken =
  | { t: 'text'; v: string }
  | { t: 'bold'; v: string }
  | { t: 'doc'; v: string; docId: string };

export interface AnswerSentence {
  tokens: AnswerToken[];
  citations: { label: string; docId: string | null }[];
}

export interface AnswerBlock {
  label: string | null;
  sentences: AnswerSentence[];
}

export function splitSentencesSafe(text: string): string[] {
  const out: string[] = [];
  let buf = '';
  let depthParen = 0;
  let depthBracket = 0;
  let inSingle = false;
  let inDouble = false;

  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    const prev = i > 0 ? text[i - 1] : '';
    const next = i + 1 < text.length ? text[i + 1] : '';
    buf += ch;

    if (ch === '"' && prev !== '\\' && !inSingle) inDouble = !inDouble;
    else if (ch === '\'' && prev !== '\\' && !inDouble && (inSingle ? !/[a-zA-Z0-9]/.test(next) : !/[a-zA-Z0-9]/.test(prev))) inSingle = !inSingle;
    else if (!inSingle && !inDouble) {
      if (ch === '(') depthParen++;
      else if (ch === ')' && depthParen > 0) depthParen--;
      else if (ch === '[') depthBracket++;
      else if (ch === ']' && depthBracket > 0) depthBracket--;
    }

    if (
      !inSingle && !inDouble && depthParen === 0 && depthBracket === 0 &&
      ch === '.' && text[i + 1] === ' ' && /[A-Z]/.test(text[i + 2] || '')
    ) {
      const before = text.slice(Math.max(0, i - 10), i + 1);
      if (!/\d\.$/.test(before) && !/\b(?:Rev|No|Fig|vs|e\.g|i\.e)\.$/.test(before)) {
        out.push(buf.trim());
        buf = '';
        i++; // skip the space
      }
    }
  }
  if (buf.trim()) out.push(buf.trim());
  return out.length ? out : [text];
}

function buildDocMatchers(docs: Record<string, DocRow>): { key: string; label: string; docId: string }[] {
  const entries: { key: string; label: string; docId: string }[] = [];
  const seenKey = new Set<string>();
  const add = (key: string | null | undefined, label: string, docId: string) => {
    const k = (key || '').trim();
    if (!k || k.length < 3 || seenKey.has(k)) return;
    seenKey.add(k);
    entries.push({ key: k, label, docId });
  };
  for (const d of Object.values(docs)) {
    const readable = docTitle(docs, d.doc_id);
    const numRev = d.doc_number && d.revision && !d.doc_number.startsWith('ECN')
      ? `${d.doc_number} Rev ${d.revision}`
      : d.doc_number;
    if (numRev) add(numRev, numRev, d.doc_id);
    if (d.doc_number) add(d.doc_number, d.doc_number, d.doc_id);
    add(d.doc_id, readable, d.doc_id);
    if (d.title) add(d.title, readable, d.doc_id);
  }
  entries.sort((a, b) => b.key.length - a.key.length);
  return entries;
}

function replaceRevRangesAndTiers(s: string): string {
  // Display "rev X to <Y" as "rev X up to, but not including, Y"
  let out = s.replace(/\brev\s+([0-9]+(?:\.[0-9]+)*)\s+to\s+<\s*([0-9]+(?:\.[0-9]+)*)/gi, 'rev $1 up to, but not including, $2');
  // Replace trust tier snake_case keys using TIERS
  for (const [tierKey, info] of Object.entries(TIERS)) {
    if (!tierKey.includes('_')) continue;
    const re = new RegExp(`\\b${tierKey.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'g');
    out = out.replace(re, info.label);
  }
  return out;
}

function tokenizeSentenceText(
  text: string,
  matchers: { key: string; label: string; docId: string }[],
  boldMainValue: boolean,
): AnswerToken[] {
  const processed = replaceRevRangesAndTiers(text);
  // Find non-overlapping doc matches (longest first)
  const docTokens: AnswerToken[] = [];
  if (matchers.length === 0) {
    docTokens.push({ t: 'text', v: processed });
  } else {
    let i = 0;
    let buf = '';
    while (i < processed.length) {
      let hit: { key: string; label: string; docId: string } | null = null;
      const prevOk = i === 0 || !/[A-Za-z0-9_-]/.test(processed[i - 1]);
      if (prevOk) {
        for (const m of matchers) {
          if (processed.slice(i, i + m.key.length).toLowerCase() === m.key.toLowerCase()) {
            const after = processed[i + m.key.length] || '';
            if (!after || !/[A-Za-z0-9_-]/.test(after)) {
              hit = m;
              break;
            }
          }
        }
      }
      if (hit) {
        if (buf) { docTokens.push({ t: 'text', v: buf }); buf = ''; }
        docTokens.push({ t: 'doc', v: hit.label, docId: hit.docId });
        i += hit.key.length;
      } else {
        buf += processed[i];
        i++;
      }
    }
    if (buf) docTokens.push({ t: 'text', v: buf });
  }

  if (!boldMainValue) return docTokens;

  // Bold the first numeric + unit value in Current value
  let boldDone = false;
  const out: AnswerToken[] = [];
  const valRe = /\b(\d+(?:\.\d+)?\s*(?:bar|psi|V|A|Hz|°C|C|mm|L\/min|s|ms|kW|MPa))\b/i;
  for (const tok of docTokens) {
    if (tok.t === 'text' && !boldDone) {
      const m = valRe.exec(tok.v);
      if (m) {
        boldDone = true;
        if (m.index > 0) out.push({ t: 'text', v: tok.v.slice(0, m.index) });
        out.push({ t: 'bold', v: m[1] });
        const rest = tok.v.slice(m.index + m[0].length);
        if (rest) out.push({ t: 'text', v: rest });
        continue;
      }
    }
    out.push(tok);
  }
  return out;
}

const SECTION_RULES: { test: RegExp; label: string; stripLead?: RegExp }[] = [
  { test: /^Current\s+normal\b/i, label: 'Current value' },
  { test: /^Earlier\s+value:\s*/i, label: 'Earlier value', stripLead: /^Earlier\s+value:\s*/i },
  { test: /^Conflicting\s+field\s+evidence:\s*/i, label: 'Field evidence', stripLead: /^Conflicting\s+field\s+evidence:\s*/i },
  { test: /^Superseded\s+source\b\s*/i, label: 'Superseded document', stripLead: /^Superseded\s+source\b\s*/i },
];

export function parseFullAnswer(answer: string, docs: Record<string, DocRow>): AnswerBlock[] {
  const clean = (answer || '').replace(/^\(Interpreted as: ".*?"\) /, '').trim();
  if (!clean) return [];
  const rawSentences = splitSentencesSafe(clean);
  const matchers = buildDocMatchers(docs);

  const resolveChip = (rawLbl: string): { label: string; docId: string | null } => {
    const trimmed = rawLbl.trim();
    const hit = Object.values(docs).find(d => {
      const numRev = d.doc_number && d.revision && !d.doc_number.startsWith('ECN')
        ? `${d.doc_number} Rev ${d.revision}`
        : d.doc_number;
      return d.doc_id === trimmed || d.doc_number === trimmed || numRev === trimmed || docName(docs, d.doc_id) === trimmed;
    });
    if (!hit) return { label: trimmed, docId: null };
    // Keep document numbers (ECN-1042, AEG-OM-700 Rev 4) as they are; convert doc_id (revision_history) via docTitle
    const isDocNum = hit.doc_number && trimmed.startsWith(hit.doc_number);
    return { label: isDocNum ? trimmed : docTitle(docs, hit.doc_id), docId: hit.doc_id };
  };

  const parseSentence = (sent: string, boldVal: boolean): AnswerSentence => {
    const citations: { label: string; docId: string | null }[] = [];
    // Extract trailing or inline [Doc1, Doc2] citation brackets only when at least one item resolves to a doc
    const stripped = sent.replace(/\s*\[([^\]]{2,140})\]/g, (all, inner: string) => {
      const chips = inner.split(',').map(part => resolveChip(part));
      if (!chips.some(c => c.docId !== null)) return all;
      for (const chip of chips) {
        if (chip.label && !citations.some(c => c.label === chip.label)) {
          citations.push(chip);
        }
      }
      return '';
    }).replace(/\s+([.,;!?])/g, '$1').trim();
    return {
      tokens: tokenizeSentenceText(stripped, matchers, boldVal),
      citations,
    };
  };

  const hasStructured = rawSentences.some(s => SECTION_RULES.some(r => r.test.test(s)));
  if (hasStructured) {
    const blocks: AnswerBlock[] = [];
    for (const s of rawSentences) {
      const rule = SECTION_RULES.find(r => r.test.test(s));
      if (rule) {
        let body = rule.stripLead ? s.replace(rule.stripLead, '').trim() : s;
        if (body) body = body.charAt(0).toUpperCase() + body.slice(1);
        const isCurrent = rule.label === 'Current value';
        blocks.push({ label: rule.label, sentences: [parseSentence(body, isCurrent)] });
      } else if (blocks.length > 0) {
        const cur = blocks[blocks.length - 1];
        const parsed = parseSentence(s, false);
        // Deduplicate chips within the same block
        const existingChips = new Set(cur.sentences.flatMap(x => x.citations.map(c => c.label)));
        parsed.citations = parsed.citations.filter(c => !existingChips.has(c.label));
        cur.sentences.push(parsed);
      } else {
        blocks.push({ label: null, sentences: [parseSentence(s, false)] });
      }
    }
    return blocks;
  }

  // Fallback for other question types: group into paragraphs of 1-2 sentences
  const blocks: AnswerBlock[] = [];
  for (let i = 0; i < rawSentences.length; i += 2) {
    const chunk = rawSentences.slice(i, i + 2);
    blocks.push({
      label: null,
      sentences: chunk.map(s => parseSentence(s, false)),
    });
  }
  return blocks;
}

export function formatLocator(loc: string, docTitleStr?: string): string {
  if (!loc) return '—';
  const parts = loc.split(/,\s*(?=[a-z_]+=)/i);
  const kv = new Map<string, string>();
  let allKv = true;
  for (const part of parts) {
    const idx = part.indexOf('=');
    if (idx <= 0) { allKv = false; break; }
    kv.set(part.slice(0, idx).trim().toLowerCase(), part.slice(idx + 1).trim());
  }
  if (!allKv || kv.size === 0) {
    return /^region\s+px\[/i.test(loc.trim()) ? 'Image region' : loc;
  }

  // Spreadsheet: "sheet=Components, cell=A12:F12" -> "Components sheet, row 12"
  if (kv.has('sheet')) {
    const sheet = kv.get('sheet')!;
    const row = kv.get('row') || (/^[A-Z]+(\d+)/i.exec(kv.get('cell') || '')?.[1]);
    return row ? `${sheet} sheet, row ${row}` : `${sheet} sheet${kv.has('cell') ? `, ${kv.get('cell')}` : ''}`;
  }

  const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, '');
  const titleNorm = docTitleStr ? norm(docTitleStr) : '';

  // Page + Section + Region
  const out: string[] = [];
  for (const [k, v] of kv.entries()) {
    if (k === 'page') {
      out.push(`${/^\d+-\d+$/.test(v) ? 'Pages' : 'Page'} ${v}`);
    } else if (k === 'section') {
      if (titleNorm && norm(v) === titleNorm) continue;
      const sec = v.replace(/^(\d+(?:\.\d+)*)\.\s+/, '$1: ');
      out.push(`Section ${sec}`);
    } else if (k === 'json_path') {
      out.push(`JSON path ${v}`);
    } else if (k === 'region' && /^px\[/i.test(v)) {
      out.push('Image region');
    } else {
      const label = k.replace(/_/g, ' ');
      out.push(`${label.charAt(0).toUpperCase() + label.slice(1)} ${v}`);
    }
  }
  // Only a section that repeats the title: still better than the raw locator
  return out.length ? out.join(', ') : kv.has('section') ? `Section ${kv.get('section')}` : loc;
}

export function formatPassageReason(reason: string): { label: string; detail: string } {
  const r = (reason || '').trim();
  if (/^lexically related but does not state the requested fact$/i.test(r)) {
    return { label: 'Uses similar words, but does not answer the question', detail: '' };
  }
  const ex = /^excluded:\s*out-of-scope document\s*\((.+)\)$/i.exec(r);
  if (ex) {
    return { label: 'Not about this equipment', detail: ex[1].trim() };
  }
  return { label: r, detail: '' };
}

export function isTitleOnlyMatch(text: string, docTitleStr: string): boolean {
  const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, '');
  const a = norm(text);
  const b = norm(docTitleStr);
  if (!a || !b) return false;
  return a === b || b.includes(a);
}

export function formatPassageQuote(quote: string): string {
  const q = (quote || '').trim();
  if (q.length >= 40 && /[a-z0-9-]$/i.test(q) && !/[.!?:)]$/.test(q)) {
    return `${q}…`;
  }
  return q;
}

// ---------------------------------------------------------------- local history (per-viewer convenience only)
const HKEY = 'aegis-history';
export function loadHistory(): string[] {
  try { return JSON.parse(localStorage.getItem(HKEY) || '[]'); } catch { return []; }
}
export function pushHistory(q: string): string[] {
  const h = [q, ...loadHistory().filter(x => x !== q)].slice(0, 8);
  try { localStorage.setItem(HKEY, JSON.stringify(h)); } catch { /* storage unavailable */ }
  return h;
}
