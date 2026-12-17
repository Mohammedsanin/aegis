import { createContext, useContext } from 'react';
import type { DocRow, Meta } from './api';
import { DEFAULT_SETTINGS, type LLMSettings } from './llm';

export type Tone = 'ok' | 'bad' | 'info';

export type ViewerTarget =
  | { kind: 'segment'; segId: string }
  | { kind: 'page'; docId: string; page: number };

export interface AppCtx {
  meta: Meta | null;
  docs: Record<string, DocRow>;
  openSource: (segId: string) => void;
  openDocPage: (docId: string, page?: number) => void;
  llm: LLMSettings;
  setLLM: (s: LLMSettings) => void;
  openSettings: (tab?: 'ai' | 'appearance') => void;
  toast: (text: string, tone?: Tone) => void;
}

export const Ctx = createContext<AppCtx>({
  meta: null,
  docs: {},
  openSource: () => {},
  openDocPage: () => {},
  llm: DEFAULT_SETTINGS,
  setLLM: () => {},
  openSettings: () => {},
  toast: () => {},
});
export const useApp = () => useContext(Ctx);
