// AI-assistance settings: which model (if any) rewords questions the planner doesn't recognise.
// Kept in this browser only. The key travels to the Aegis server with each question, is used for
// that request, and is never stored or logged there.

export type Provider = 'off' | 'local' | 'ollama' | 'openai' | 'anthropic' | 'server';

export interface LLMSettings {
  provider: Provider;
  preset: string;      // which cloud preset filled base_url (openai provider only)
  base_url: string;
  model: string;
  api_key: string;
  remember: boolean;   // localStorage (this device) vs sessionStorage (this tab)
}

export const DEFAULT_SETTINGS: LLMSettings = { provider: 'off', preset: 'openai', base_url: '', model: '', api_key: '', remember: true };

export interface Preset { id: string; label: string; base_url: string; model: string; keyUrl: string; note: string }

// Model names are suggestions only: providers rename models, so "Load models" asks the provider itself.
export const PRESETS: Preset[] = [
  { id: 'openai', label: 'OpenAI', base_url: 'https://api.openai.com/v1', model: 'gpt-4o-mini', keyUrl: 'https://platform.openai.com/api-keys', note: 'Paid, pay per use.' },
  { id: 'groq', label: 'Groq', base_url: 'https://api.groq.com/openai/v1', model: 'llama-3.3-70b-versatile', keyUrl: 'https://console.groq.com/keys', note: 'Free tier available. Open models, very fast.' },
  { id: 'openrouter', label: 'OpenRouter', base_url: 'https://openrouter.ai/api/v1', model: '', keyUrl: 'https://openrouter.ai/keys', note: 'One key for many models, including free ones (names end in :free).' },
  { id: 'gemini', label: 'Google Gemini', base_url: 'https://generativelanguage.googleapis.com/v1beta/openai', model: '', keyUrl: 'https://aistudio.google.com/apikey', note: 'Free tier available.' },
  { id: 'together', label: 'Together AI', base_url: 'https://api.together.xyz/v1', model: '', keyUrl: 'https://api.together.ai/settings/api-keys', note: 'Open models, pay per use.' },
  { id: 'mistral', label: 'Mistral', base_url: 'https://api.mistral.ai/v1', model: '', keyUrl: 'https://console.mistral.ai/api-keys', note: 'Free tier available.' },
  { id: 'custom', label: 'Other (OpenAI-compatible)', base_url: '', model: '', keyUrl: '', note: 'LM Studio, vLLM, a llama.cpp server or any endpoint that speaks the OpenAI chat API.' },
];

export const CLAUDE_DEFAULT_MODEL = 'claude-opus-5-5';

const KEY = 'aegis-llm';

export function loadSettings(): LLMSettings {
  for (const store of [() => sessionStorage, () => localStorage]) {
    try {
      const raw = store().getItem(KEY);
      if (raw) return { ...DEFAULT_SETTINGS, ...JSON.parse(raw) };
    } catch { /* storage unavailable */ }
  }
  return DEFAULT_SETTINGS;
}

export function saveSettings(s: LLMSettings) {
  try {
    localStorage.removeItem(KEY);
    sessionStorage.removeItem(KEY);
    (s.remember ? localStorage : sessionStorage).setItem(KEY, JSON.stringify(s));
  } catch { /* storage unavailable: settings last until the page is closed */ }
}

/** What is sent to the server with a question. */
export function wireConfig(s: LLMSettings): Record<string, string> {
  if (s.provider === 'off') return { provider: 'off' };
  if (s.provider === 'server') return { provider: 'server' };
  return { provider: s.provider, base_url: s.base_url, model: s.model, api_key: s.api_key };
}

export function providerLabel(s: LLMSettings): string {
  switch (s.provider) {
    case 'off': return 'Off';
    case 'local': return 'Local model';
    case 'ollama': return s.model ? `Ollama · ${s.model}` : 'Ollama';
    case 'openai': return `${PRESETS.find(p => p.id === s.preset)?.label || 'API'}${s.model ? ' · ' + s.model : ''}`;
    case 'anthropic': return `Claude · ${s.model || CLAUDE_DEFAULT_MODEL}`;
    case 'server': return 'Server default';
  }
}
