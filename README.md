# Aegis — Provenance-Preserving Knowledge Base & Evidence-Backed Q&A

[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](requirements.txt)
[![Frontend: React + TypeScript](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-61DAFB?logo=react&logoColor=black)](frontend/README.md)
[![Eval: 23/23 Strict](https://img.shields.io/badge/Eval-23%2F23%20Strict-2ea44f)](eval/results/report.md)
[![Hallucinations: 0](https://img.shields.io/badge/Forbidden%20Assertions-0-2ea44f)](eval/results/report.md)

**Aegis** turns the 20-file **Aegis Series-7 HCS** documentation package (8 file formats: born-digital PDF, scanned PDF, PNG, DOCX, XLSX, PPTX, HTML, JSON) into a **typed, version-scoped, provenance-preserving knowledge base** (`build/kb.json`), paired with a deterministic Q&A agent, an interactive React + TypeScript web interface, and server-rendered PDF/DOCX/Markdown evidence reports.

Every answer returns:
- the **answer** with revision applicability,
- **every claim** it relies on, traced to exact **evidence** (file, page/sheet/cell/slide/DOM path/JSON path/pixel bbox, extraction method, and raw OCR text),
- **conflicts, caveats, gaps**, and any sources deliberately **excluded** (e.g. out-of-scope Safety Data Sheets).

---

## Table of Contents

- [Quick Start](#quick-start)
- [Web Interface](#web-interface)
- [Deliverables & PDF Reports](#deliverables--pdf-reports)
- [Documentation](#documentation)
- [1. Architecture at a Glance](#1-architecture-at-a-glance)
- [2. The Intermediate Representation](#2-the-intermediate-representation)
- [3. Entity Resolution: Decisions & Justifications](#3-entity-resolution-decisions--justifications)
- [4. Evaluation Results](#4-evaluation-results)
- [5. Loss & Confidence Analysis](#5-loss--confidence-analysis)
- [6. What Was Intentionally Omitted (and Why)](#6-what-was-intentionally-omitted-and-why)
- [7. Known Limitations](#7-known-limitations)
- [Repository Map](#repository-map)

---

## Quick Start

### Prerequisites
- **Python 3.11** (OCR runs via RapidOCR on ONNX Runtime — no system Tesseract binary required)
- **Node.js / npm** (only needed if rebuilding `frontend/dist`; prebuilt assets are already committed)

### Installation & Usage

```bash
# 1. Install Python dependencies
pip install -r requirements.txt

# 2. (Optional) Rebuild the knowledge base from the 20 source files (~20s, CPU only)
python -m aegis build

# 3. Start the Web UI + JSON API at http://127.0.0.1:8000
python -m aegis serve
```

### CLI Commands

```bash
python -m aegis ask "Is PS-04 the same as PS-40?"   # Answer + claims + evidence + conflicts + gaps
python -m aegis ask "..." --json                    # Same output as structured JSON
python -m aegis entity "P.S.04-A"                   # Resolution trace, aliases (with rules), claims, mentions
python -m aegis conflicts                           # Every conflict record and how it is explained
python -m eval.run_eval [--rebuild]                 # Run evaluation harness -> eval/results/
python -m pytest -q                                 # Run invariant unit tests
```

### Optional AI Modes

```bash
python -m aegis ask "..." --oss    # + open-source local LLM normaliser (Qwen2.5-1.5B, llama.cpp, CPU, offline)
python -m eval.run_eval --oss      # Evaluation including the open-source LLM paraphrase run
python -m aegis ask "..." --llm    # Optional Claude tool-use agent (needs `ant auth login` or ANTHROPIC_API_KEY)
```

> **Note on AI & GitHub:** Every supported question is answered **without AI**. In **Settings → AI assistance** in the web UI, you can optionally configure a local model (guided download / Ollama), any OpenAI-compatible API (OpenAI, Groq, Gemini, OpenRouter), or Claude to reword unrecognised questions. API keys stay in the visitor's browser and are sent only with their requests. See [docs/AI_SETUP.md](docs/AI_SETUP.md).

The dataset path defaults to `task-data/task-data/aegis-dataset/aegis-dataset` and can be overridden with the `AEGIS_DATASET` environment variable.

---

## Web Interface

The React + TypeScript app (`frontend/`) is served directly by `python -m aegis serve` at `http://127.0.0.1:8000/` and includes five views:

- **Ask**: Evidence-backed answers, a **Revision Ruler**, source list, grouped **Claims & Evidence**, rejected passages, and lookup trace (shareable links via `/?q=...`).
- **Documents**: Document register, trust tiers, per-document pages, extracted facts, and segments.
- **Components**: Interactive component ID resolver, aliases with rule reasons, `distinct_from` guards, and component facts.
- **Conflicts**: Structured 5-part breakdown for every conflict record.
- **Guide**: Built-in reference guide.

Clicking any evidence item or source name opens the original page with the cited region highlighted. Any answer can be exported as a **PDF** or **Word (`.docx`)** evidence report (with highlighted source-page crops rendered on the server) or as **Markdown**. Press `Ctrl K` to search questions, documents, and components.

To rebuild the frontend from source:

```bash
cd frontend && npm install && npm run build
```

---

## Deliverables & PDF Reports

All project reports, transcripts, and explainer media are collected in [`deliverables/`](deliverables/README.md):

| Deliverable | Description |
| --- | --- |
| [`Aegis_Project_Report.pdf`](deliverables/Aegis_Project_Report.pdf) | Full project report covering ingestion, KB construction, Q&A pipeline, UI, and evaluation. |
| [`Aegis_Short_Project_Report.pdf`](deliverables/Aegis_Short_Project_Report.pdf) | Concise executive summary report. |
| [`Architecture_Design_Report.pdf`](deliverables/Architecture_Design_Report.pdf) | System architecture and design report (PDF edition of [`ARCHITECTURE.md`](ARCHITECTURE.md)). |
| [`Evaluation_Results_Report.pdf`](deliverables/Evaluation_Results_Report.pdf) | Evaluation metrics, accuracy, and verification results. |
| [`Evaluation_Transcripts.pdf`](deliverables/Evaluation_Transcripts.pdf) | Readable transcripts of all 23 evaluation questions and answers. |
| [`aegis_explainer.mp4`](deliverables/aegis_explainer.mp4) | 1920x1080, 30 fps, 15-chapter explainer video ([`.srt`](deliverables/aegis_explainer.srt), [script](deliverables/aegis_voiceover_script.txt), [scene list](deliverables/aegis_scene_list.md), [delivery note](deliverables/aegis_delivery_note.md)). |

---

## Documentation

- [`ARCHITECTURE.md`](ARCHITECTURE.md) — Full system design report
- [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) — How to read an answer
- [`docs/API.md`](docs/API.md) — Every JSON & export endpoint (interactive OpenAPI docs at `/docs`)
- [`docs/AI_SETUP.md`](docs/AI_SETUP.md) — Optional AI setup, local model configuration, and BYOK API keys
- [`frontend/README.md`](frontend/README.md) — Frontend structure and design system
- [`eval/results/report.md`](eval/results/report.md) & [`eval/results/transcripts.txt`](eval/results/transcripts.txt) — Generated evaluation report and transcripts

---

## 1. Architecture at a Glance

```text
 files ─► INGEST (per format) ─► Segments ─► CLASSIFY docs ─► RESOLVE entities ─► EXTRACT claims ─► DETECT conflicts ─► kb.json
          pdf text/tables/vectors    (addressable    (trust tier,     (register = ID        (tables, kv, json,     (typed, never
          scanned pdf → OCR           evidence with   status, scope    authority; format-    graph edges, prose     overwrites)
          png → OCR + geometry        locators)       from content     only ID matching;     rules w/ clause-level
          docx/xlsx/pptx/html/json                    signals)         stated aliases only)  version scope)
                                                                                                         │
                       ┌─────────────────────────────────────────────────────────────────────────────────┘
                       ▼
            KB query API (resolve · get_claims · neighbors · docs_mentioning · conflicts_for · search)
                       ▼
            Agent: question shape → tool calls → Answer{answer, claims+evidence, conflicts, caveats, gaps, excluded, trace}
                       ▲ deterministic planner (scored)
                       ▲ + open-source LLM question normaliser, only when the planner didn't understand (scored, --oss)
                       ▲ optional Claude tool-use loop over the same tools (not scored: no credentials)
```

| Step | Deterministic or Model-Based | Why |
| --- | --- | --- |
| Born-digital PDF text, headings, lists, cross-page paragraphs | Deterministic (PyMuPDF font/geometry) | Exact text and coordinates are available, so a model can only lose information. |
| Tables (PDF ruled tables, DOCX/XLSX/PPTX/HTML tables) | Deterministic | The structure is explicit. Multi-line cells are kept together with their header. |
| Vector diagrams (hydraulic schematic, wiring diagram) | Deterministic geometry | Nodes are filled rectangles, edges are stroked lines whose endpoints touch node borders, and each line's meaning comes from the legend text whose **colour equals the stroke colour**. Crossings without a shared node are recorded as non-connections. |
| Scanned PDF, PNG screenshots, raster diagram | **Model-based OCR** (RapidOCR: DBNet detector + CRNN recogniser), then deterministic layout | These sources contain no text layer. Everything after OCR (deskew estimate, rows, label/value pairing, panel detection, Hough lines) is rule-based and auditable. |
| OCR repair | Deterministic | Narrow glyph rules (`Obar`→`0 bar`, `DlAG`→`DIAG`) plus dictionary re-spacing, with the vocabulary and identifier lexicon taken from the born-digital documents of the same corpus. A run is split only if every piece is a known word. Raw OCR text is always kept. |
| Document trust / status / scope | Deterministic, from **content signals** | Examples: `"Status: Released"`, `"(superseded)"`, `"not reviewed"`, `"uncontrolled copy"`, `"does not describe the operation…"`, `"Applies to software revision 3.2 and later"`. Each decision stores its reason. |
| Entity resolution | Deterministic | See §3. Identifiers are never fuzzy-matched. |
| Claim extraction | Deterministic rules (each claim records its rule) | Values that matter are formulaic (numbers + units + revision phrases + IDs). Rules are exact, testable, and reproducible. The cost is recall on unanticipated prose, measured in evaluation. |
| Config key ↔ documentation term alignment | Deterministic scoring | Value, unit, revision applicability, entity (directly or via relations such as *A17 is evaluated on PS-04A*), and concept terms must agree. The key's own name is **not trusted**. |
| Question planning | Deterministic; **open-source LLM** (`Qwen2.5-1.5B-Instruct`, Apache-2.0, via `llama.cpp` on CPU) as fallback normaliser | The planner is reproducible and free, but brittle on rephrasing. When it reports it did not understand a question, the LLM rewrites the question into one of the planner's supported forms, and the planner answers from the KB. The LLM never sees documents and never produces facts. |

---

## 2. The Intermediate Representation

There are five layers. Each layer references the layer below it by ID, so any answer can be traced back to a byte range, cell, or pixel bounding box ([`aegis/model.py`](aegis/model.py)).

| Layer | Holds | Key Fields |
| --- | --- | --- |
| **Document** | One per file | `doc_number`, `revision`, `doc_class`, `trust_tier`/`trust`, `status` (`current` / `superseded` / `uncontrolled` / `unreviewed` / `out_of_scope`), `normative`, document-level `scope`, `classification_reasons`, ingest stats (OCR confidence, skew, page modes) |
| **Segment** | Addressable evidence | `kind` (`paragraph`, `list_item`, `table_row`, `kv`, `graph_node`, `graph_edge`, `json_leaf`, `ocr` …), `loc` (page/section/bbox, sheet/cell, slide/shape, DOM path, JSON path, pixel region), `method`, `confidence`, `raw_text` (pre-repair OCR), structured `data` |
| **Entity** | A real-world thing | Canonical ID (register ID when one exists), `aliases[]` (each with `rule` + `evidence` + `confidence`), `distinct_from[]` (stated or confusable), `part_of` |
| **Claim** | One typed fact | `subject`, `predicate` (controlled vocabulary, [`aegis/config.py`](aegis/config.py)), `value`, `unit`, `qualifiers`, **`scope`** (`[min_rev, max_rev)` + unit-population qualifier + `"known"` flag), `kind` (`spec` / `observation` / `statement` / `config` / `record` / `topology` / `mapping` / `absence`), `status` (`current` / `historical` / `superseded` / `unverified` / `planned`), `evidence[]`, `method`, `extraction_conf`, `trust` |
| **Conflict** | A disagreement | Typed `kind`: `version_scoped` · `superseded_source` · `observation_deviation` · `reference_mismatch` · `unresolved`; carries member claims, a `resolution`, and an `explanation`. **Claims are never deleted or overwritten.** |

Key design choices:
- **Scope is a first-class field, not text.** `"180 bar"` and `"200 bar"` are two true claims with disjoint applicability (`[-∞, 3.2)` vs `[3.2, ∞)`), not a contradiction. Scope is bound at the **clause** level, and `"unknown scope"` is kept distinct from `"applies to all revisions"`.
- **Kind separates what a source *is* from what it *says*.** An HMI reading, a training slide, and an unreviewed field note cannot silently override a normative specification—they are kept and surfaced with their tier.
- **Absence is representable.** `"No calibration interval is specified for PS-04A on this form"` is an `absence` claim, allowing the system to cite the document stating a value is missing.
- **Single-file JSON storage.** [`build/kb.json`](build/kb.json) is loaded into in-memory indexes; at 20 documents and 266 claims, this avoids database overhead while mapping 1:1 to relational tables if needed.

---

## 3. Entity Resolution: Decisions & Justifications

The policy is conservative: a wrong merge silently corrupts every answer touching either entity, while a missed link remains visible as an unresolved mention.

| Decision | Rule | Evidence / Justification |
| --- | --- | --- |
| Component register is identifier authority | Each row becomes a canonical entity; `Known Aliases` become aliases | It is the only source that defines IDs and lists aliases explicitly. |
| `P.S.04-A` = **PS-04A** | `id_format_variant`: uppercase and drop punctuation → `PS04A` | Screen states it shows the tag "as printed on the physical unit label", corroborated by firmware 3.2.1. |
| **PS-04 ≠ PS-04A** | Separate register rows; `supersedes` relation instead of alias | ECN-1042: "replaced by", "not a form-fit-function replacement", requires firmware ≥ 3.2. |
| **PS-04 ≠ PS-40** | Never fuzzy-match IDs; 1-edit near-collisions flagged `confusable` | Register explicitly warns "NOT related … Do not confuse with PS-04 / PS-04A"; PS-40 is in Coolant Loop, Skid B. |
| `PRESSURE XDCR (field device)` on `AEG-DWG-W03` = **PS-04A** | `stated_cross_reference` | Drawing note identifies the device wired at J-14 / TB-7 as the transducer "described elsewhere as PS-04A". |
| Hydraulic Power Pack / HP unit / Hydraulic Unit = **HPU** | Register alias + operator manual wording | Glossary lacks "HP unit" and explicitly states absence is not evidence. |
| `"hydraulic pack"` = HPU; `"the unit"` *contextual only* | Training slide link | Linked with derivative trust; generic `"the unit"` is never used for corpus-wide linking. |
| `IV-21 SOLENOID`, `IV-21 VALVE DRIVER`, `PLC-03 I/O RACK`, `PLC-03 24VDC POWER SUPPLY` | `part_of`, not the same entity | Extra words identify sub-components; merging would misattribute port connections. |
| `Terminal Block TB-7`, `MAIN DISCONNECT Q1`, `CONTROL XFMR T1 480:120V` | Same entity | Extra words match the register's common name (`XFMR` → transformer). |
| `Main Reservoir`, `Press Circuit`, `Auxiliary Reservoir`, `J-14`, `J-15`, `KA1` | Unregistered entities | Diagram nodes without register entries are kept as distinct entities rather than guessed. |
| `AEG-OM-700` → current operator manual only | Collision guard | Rev 1 (legacy) and Rev 4 share the document number; the second link is refused and logged. |

Every decision is logged in `kb.json → resolution_decisions`, and `python -m aegis entity <surface>` displays the full trace.

---

## 4. Evaluation Results

Run with `python -m eval.run_eval` (gold in [`eval/gold.json`](eval/gold.json), stage gold in [`eval/component_gold.json`](eval/component_gold.json)):

### Question Answering (23 Evaluation Questions)

| Metric | Value |
| --- | --- |
| Strict accuracy (all facts, right status, no forbidden assertion, required citations, required flags) | **23/23** |
| Fact recall · Citation recall · Citation precision | **1.00 · 1.00 · 1.00** |
| Abstention precision / recall (`Q19`–`Q23` must be `"not determinable"`) | **1.00 / 1.00** |
| Forbidden-assertion (hallucination) rate | **0.00** |
| Flagging on questions requiring it (`Q2`, `Q9`, `Q16`, `Q18`) | **4/4** |
| Answers whose every claim has locatable evidence | **100%** |
| Noise leakage (SDS used as evidence) | **0** |
| Latency (deterministic planner) | **~2 ms / question** |

> **Note on interpreting this score:** The planner was built alongside these 23 questions, making 23/23 an **in-sample** score. The held-out paraphrase set below measures generalisation.

### Held-Out Paraphrases (15 Questions)

- **Deterministic planner only:** **11/15 (73%)** strict accuracy, **0%** forbidden assertions. All 4 failures are *safe abstentions* (`"not determinable"`).
- **With open-source LLM normaliser (`--oss`):** **15/15 (100%)** strict accuracy, **0** forbidden assertions. The LLM ran only on the 4 unrecognised paraphrases (0.8–2.6s each on CPU), returns `"Interpreted as: …"`, and reduces answer confidence by 15% for interpretation risk.

### Pipeline Stage Benchmarks

| Stage | Result |
| --- | --- |
| Ingestion | 20/20 files, 8 formats, 321 segments, 49 entities, 266 claims, 5 conflict records |
| OCR (scanned calibration page) | CER **11.2% raw → 1.5% after repair**; word-F1 `0.23 → 0.93`; 9/9 critical values exact |
| OCR (screenshots & raster diagram) | 25/25 critical tokens recovered (`P.S.04-A`, `200.3 bar`, `3.2.1`, `00:00:14` …) |
| Diagram topology (vector ×2, raster ×1) | Precision **1.0** / Recall **1.0** on 21 hand-traced edges (incl. non-junction crossing) |
| Entity resolution (29 labelled pairs) | Precision **1.0** / Recall **1.0**, **0** false merges |
| Key-fact extraction (28 hand-listed facts) | Recall **1.0**, version-scope accuracy **1.0** |
| Claim precision audit | **21/21** audited claims consistent with sources |

---

## 5. Loss & Confidence Analysis

**Bounded sources of information loss:**
1. **OCR:** Spaces dropped or glyphs confused (`Obar`, `DlAGNOSTICS`); missing red row index `"3"` on the alarm screen is recorded as `ocr_missing_cells` rather than guessed. `raw_text` is always preserved.
2. **Rule recall on prose:** Facts phrased outside anticipated patterns remain in searchable segments rather than becoming claims.
3. **Planner coverage:** 73% on paraphrases without LLM, 100% with `--oss`. Failure mode is safe abstention, not hallucination.
4. **Ambiguous diagram styling:** The `PLC-03`–`HPU` grey line conflicts with the legend's purple controller colour; reported as a direct connection with an ambiguity flag.
5. **Open specification scope:** ECN-1042 ties `200 bar` to software `3.2` *and* `"units manufactured after 2024"`; whether older upgraded units also move to `200 bar` is explicitly reported as a gap.

**Confidence scoring:** Each claim's confidence is `extraction_conf × source_trust`. Answer confidence is a noisy-OR over the best *normative* claim per independent source document (observations and superseded/unverified claims do not raise it; unresolved conflicts multiply by `0.6`; partial answers by `0.75`; `"not determinable"` reports `0.75` absence confidence).

---

## 6. What Was Intentionally Omitted (and Why)

- **No LLM in extraction:** Provenance must be byte-for-byte reproducible with an auditable rule per claim.
- **No vector store / embeddings:** 321 segments are small enough for BM25 fallback and near-miss gap reporting.
- **No picking a winner in conflicts:** All values are preserved; resolution advice is attached alongside scope, source, and trust.
- **No fuzzy identifier matching:** `PS-04`, `PS-40`, and `PS-04A` are each one edit apart.
- **No ingestion of SDS into claims:** Classified `out_of_scope` (0 claims), surfaced only in `excluded` when relevant.
- **No graph database:** 42 `connects_to` claims are trivial to query in memory.
- **Narrow LLM role:** The optional 1.5B local model only normalises unrecognised question phrasings and never touches source documents or invents facts.

---

## 7. Known Limitations

- The deterministic planner covers **8 question shapes** via a phrase lexicon; questions outside those 8 shapes are not answered even with `--oss`.
- Extraction rules are tailored to this corpus's document types and table semantics.
- Trust weights are a policy choice (they rank evidence but never delete it).
- Raster-diagram geometry depends on the box fill and line colours of the current drawing style.

---

## Repository Map

```text
aegis/
  model.py            IKR dataclasses (Document, Segment, Entity/Alias, Claim, RevScope, Conflict)
  config.py           Paths, trust tiers, predicate vocabulary, question phrasings
  scope.py            Revision-scope phrase parser and clause-level scope binding
  ingest/             pdf.py, image.py, office.py, common.py (OCR + repair), __init__.py
  extract/            entities.py (resolver), claims.py (rules + config alignment), conflicts.py
  kb.py               Build pipeline, persisted KB, query tools
  agent.py            Deterministic planner + claim-grounded answer renderer
  oss_llm.py          Optional open-source LLM question normaliser
  llm_providers.py    Providers (llama.cpp, Ollama, OpenAI-compatible APIs, Claude)
  llm_agent.py        Optional Claude tool-use agent with grounding validation
  server.py, cli.py   FastAPI JSON API (+ serves frontend/dist) and CLI
  render.py           Source-page rendering + highlight boxes for evidence
  report.py           Server-rendered PDF (PyMuPDF), DOCX, and Markdown evidence reports
frontend/             React + TypeScript web UI (Ask, Documents, Components, Conflicts, Guide)
deliverables/         PDF reports, explainer video (.mp4/.srt), scripts, and delivery note
docs/                 USER_GUIDE.md, API.md, AI_SETUP.md
eval/                 Questions, gold sets, paraphrases, run_eval.py, results/
tests/                Invariant tests (scope binding, ID non-merging, OCR repair, provenance)
build/                Persisted knowledge base (kb.json)
task-data/            20-file Aegis Series-7 HCS source dataset (used by build, render, and report)
```
