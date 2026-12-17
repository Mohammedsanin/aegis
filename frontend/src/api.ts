// Typed client for the Python API (aegis/server.py). Every type mirrors a JSON shape the server returns.

export interface ScopeRange { min: string | null; max: string | null; known: boolean; units: string | null }

export interface Evidence {
  seg_id: string; doc_id: string; path: string; doc_number: string | null; revision: string | null;
  trust_tier: string; locator: string; bbox: number[] | null; method: string; quote: string; raw_ocr: string | null;
}

export interface Fact {
  claim_id: string; statement: string; subject: string; predicate: string;
  value: unknown; unit: string | null; scope: string; scope_range: ScopeRange;
  kind: string; status: string; source: string; trust: number; extraction_confidence: number; confidence: number;
  method: string; qualifiers: Record<string, unknown>; evidence: Evidence[];
}

export interface Conflict { conflict_id: string; kind: string; subject: string; predicate: string; resolution: string; explanation: string }

export interface Passage { doc_id: string; locator: string; quote: string; reason: string; score?: number }

export interface Answer {
  question: string; original_question?: string; interpreted_as?: string;
  shape: string; status: 'answered' | 'answered_with_caveats' | 'answered_with_conflicts' | 'not_determinable' | 'partially_answered';
  answer: string; confidence: number; understood?: boolean;
  claims: Fact[]; conflicts: Conflict[]; caveats?: string[]; gaps: string[];
  excluded: Passage[]; related_not_answering?: Passage[];
  trace: Record<string, unknown>[];
  llm?: { used: boolean; accepted?: boolean; rewrite?: string; backend?: string; seconds?: number; reason?: string; error?: string };
}

export interface DocRow {
  doc_id: string; title: string; doc_number: string | null; revision: string | null; fmt: string; path: string;
  doc_class: string; trust_tier: string; trust: number; status: string; normative: boolean; scope: string;
  segments: number; facts: number; reason: string;
}

export interface Meta {
  documents: number; segments: number; entities: number; claims: number; conflicts: number; built: string;
  revisions: { rev: string; planned: boolean }[]; docs: DocRow[];
}

export interface SegmentView {
  segment: { seg_id: string; kind: string; text: string; raw_text: string | null; locator: string; method: string; confidence: number };
  doc: { doc_id: string; title: string; doc_number: string | null; revision: string | null; path: string; fmt: string; trust_tier: string; status: string };
  context: { seg_id: string; kind: string; text: string; locator: string; focus: boolean }[];
  image: { url: string; width: number; height: number; page: number; pages: number; boxes: number[][] } | null;
}

export interface DocumentDetail extends DocRow {
  classification_reasons: string[]; ingest: Record<string, unknown>; pages: number;
  segments_list: { seg_id: string; kind: string; text: string; locator: string; method: string; confidence: number }[];
  claims: Fact[];
}

export interface EntityRow { entity_id: string; etype: string; name: string; registered: boolean; aliases: number; facts: number; part_of: string | null; distinct: number }

export interface Alias { surface: string; key: string; rule: string; evidence: string[]; confidence: number; note: string }

export interface EntityDetail {
  entity_id: string; etype: string; name: string; registered: boolean; part_of: string | null;
  aliases: Alias[]; distinct_from: { entity: string; reason: string; evidence: string[]; kind: string }[];
  mentioned_in: string[]; facts: Fact[];
}

export interface EntityLookup {
  resolution: { surface: string; id_key: string; matches: { entity: string; name: string }[]; near_misses: { entity: string; key: string; why: string }[] };
  entities: Record<string, EntityDetail>;
}

export interface ConflictDetail extends Conflict { claim_ids: string[]; facts: Fact[] }

export interface LLMStatus {
  locked: boolean;
  server_default: { provider: string; model: string; base_url: string; has_key: boolean };
  local: { installed: boolean; downloaded: boolean; size_mb: number | null; repo: string; file: string; cache_dir: string; loaded: boolean;
    install_cmd: string; download: { state: 'idle' | 'downloading' | 'done' | 'error'; done_mb: number; total_mb: number | null; error: string | null } };
  ollama: { running: boolean; url: string; models: string[] };
  packages: { openai: boolean; anthropic: boolean };
}

export type WireLLM = Record<string, string>;

async function errorOf(r: Response): Promise<Error> {
  let detail = '';
  try { detail = (await r.json()).detail; } catch { /* not JSON */ }
  return new Error(typeof detail === 'string' && detail ? detail : `The server answered ${r.status}`);
}

async function get<T>(path: string, params: Record<string, string | boolean | number> = {}): Promise<T> {
  const qs = new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])).toString();
  const r = await fetch(path + (qs ? '?' + qs : ''));
  if (!r.ok) throw await errorOf(r);
  return r.json() as Promise<T>;
}

// POST keeps API keys out of URLs, server logs and browser history.
async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!r.ok) throw await errorOf(r);
  return r.json() as Promise<T>;
}

async function download(q: string, format: 'pdf' | 'docx' | 'md', llm: WireLLM) {
  const r = await fetch('/api/export', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ q, format, llm }) });
  if (!r.ok) throw await errorOf(r);
  const blob = await r.blob();
  const name = /filename="([^"]+)"/.exec(r.headers.get('Content-Disposition') || '')?.[1] || `aegis-evidence.${format}`;
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
  return name;
}

export const api = {
  meta: () => get<Meta>('/api/meta'),
  ask: (q: string, llm: WireLLM) => post<Answer>('/api/ask', { q, llm }),
  segment: (id: string) => get<SegmentView>('/api/segment', { id }),
  document: (id: string) => get<DocumentDetail>('/api/document', { id }),
  entities: () => get<EntityRow[]>('/api/entities'),
  entity: (s: string) => get<EntityLookup>('/api/entity', { s }),
  conflicts: () => get<ConflictDetail[]>('/api/conflicts'),
  download,
  llmStatus: () => get<LLMStatus>('/api/llm/status'),
  llmTest: (llm: WireLLM) => post<{ ok: boolean; error?: string; backend?: string; question?: string; rewrite?: string; seconds?: number }>('/api/llm/test', { llm }),
  llmModels: (llm: WireLLM) => post<{ ok: boolean; models: string[]; error?: string }>('/api/llm/models', { llm }),
  llmDownload: () => post<LLMStatus['local']['download']>('/api/llm/download', {}),
};
