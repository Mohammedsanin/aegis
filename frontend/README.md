# Aegis frontend

React 18 + TypeScript single-page app for the Aegis documentation query system. It is a client of the Python API in
[`aegis/server.py`](../aegis/server.py) and holds no facts of its own: everything on screen comes from the API.

## Run it

```bash
# 1. the API (from the repo root)
pip install -r requirements.txt
python -m aegis build          # once, builds build/kb.json
python -m aegis serve          # http://127.0.0.1:8000

# 2a. use the built app — served by the Python server at http://127.0.0.1:8000/
cd frontend && npm install && npm run build

# 2b. or develop with hot reload at http://127.0.0.1:5173 (API calls are proxied to :8000)
cd frontend && npm install && npm run dev
```

`npm run typecheck` runs the TypeScript compiler in strict mode without emitting files.

If `frontend/dist/` does not exist, the Python server falls back to the single-file page in `aegis/static/index.html`.

## Views

| Route | View | What it is for |
|---|---|---|
| `#/ask?q=…&src=…&settings=ai` | **Ask** | Ask a question; read the answer, the revision ruler, sources, evidence (tabs: Evidence · Checked, not used · How it was answered); copy, share and export the answer as PDF, Word or Markdown. `src=<segment id>` opens a piece of evidence directly; `settings=ai` opens AI setup. |
| `#/documents` · `#/documents/<doc_id>` | **Documents** | The 20-file register grouped by trust level; per document: why it got its trust level, rendered pages, every extracted fact and segment. |
| `#/entities` · `#/entities/<id>` | **Components** | Every component, alarm and wiring reference; all the names each goes by and why each was linked; what it is *not* the same as; all facts. Includes a resolver for any name or ID. |
| `#/conflicts` | **Conflicts** | Every place the documents disagree, typed and explained, with the member facts. |
| `#/guide` | **Guide** | How to read an answer (mirrors [docs/USER_GUIDE.md](../docs/USER_GUIDE.md)). |

All routes are hash routes, so any screen is a shareable link and the Python server needs no routing rules.

## Structure

```
src/
  main.tsx                 entry
  App.tsx                  shell: sidebar, mobile top bar, theme, toasts, Ctrl-K palette, settings, source viewer
  api.ts                   typed API client: one interface per JSON shape; POST for questions (keys never in URLs)
  context.tsx              app context: corpus metadata, document index, openSource(), AI settings, toast()
  llm.ts                   AI settings (browser storage only), cloud presets, what is sent to the server
  lib.ts                   labels (trust tiers, statuses, formats), hash router, answer-text parsing, local history
  styles.css               design tokens + all component styles, dark mode, responsive, print stylesheet
  components/
    RevisionRuler.tsx      the signature element: plots numeric facts across software revisions
    FactCard.tsx           one fact: statement, scope, status, quote, file › location, "View in source"
    SourceViewer.tsx       drawer: rendered source page with the cited region highlighted + text context
    SettingsDialog.tsx     AI assistance (provider cards, guided local setup + download, keys, Load models,
                           Test connection) and Appearance (light / dark / system)
    CommandPalette.tsx     Ctrl/⌘-K: ask, recent questions, documents, components, pages
    Icon.tsx               inline SVG icon set (no icon dependency)
    ui.tsx                 TierTag, Stamp, Ring, PageHead, SectionHead, Menu, Skeleton, Loading, ErrorBox, Empty
  views/
    AskView.tsx  DocumentsView.tsx  EntitiesView.tsx  ConflictsView.tsx  GuideView.tsx
```

## Design system

White and modern by default, with a dark theme in Settings → Appearance. **Signature: the highlighter.** The amber
mark that highlights a cited region on a source page is the one accent used for emphasis everywhere else: the hero
word, citation chips in answers, quote rules and the focused passage in the source viewer. Everything else stays
quiet: white surfaces, hairline borders, ink-black primary buttons, and teal for links, focus and "current".

| Token | Light | Dark | Used for |
|---|---|---|---|
| `--bg` / `--bg-soft` | `#FFFFFF` / `#F8F9FB` | `#0A0E15` / `#0D121B` | page / sidebar and wells |
| `--ink` | `#0C1322` | `#EDF0F5` | text, primary buttons |
| `--accent` | `#0B7A64` | `#3CC7A3` | links, focus ring, current specification |
| `--hl` | `#FFC93C` | `#FFC93C` | the highlighter: cited regions, citations, field observations |
| `--violet` | `#6A48C9` | `#A78BFA` | earlier-revision values on the ruler |
| `--ok` / `--warn` / `--bad` | green / amber / red | lighter variants | result badges, callouts |

Type: **Geist** for UI and headings (tight tracking on display sizes), **Geist Mono** for IDs, locators and
citations.

## Accessibility and quality

- Keyboard: `/` focuses the question; `Ctrl K` opens search; `Esc` closes dialogs and the source viewer; visible focus rings; skip link.
- The source viewer is a labelled modal dialog. Its close button receives focus when it opens.
- Responsive down to 360 px. The ruler, fact grid, tables and drawer all reflow.
- Exports are generated by the server (PDF, DOCX, Markdown), so they work in embedded browsers that have no print
  preview. A print stylesheet remains as a fallback.
- Browser storage holds only per-viewer conveniences (theme, recent questions) and is wrapped in try/catch.
