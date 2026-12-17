# Aegis Knowledge Ingestion — provenance-preserving KB + evidence-backed Q&A

This system turns the 20-file Aegis Series-7 HCS documentation package into a **typed, version-scoped,
provenance-preserving knowledge base**. A thin agent answers natural-language questions from it and returns:

- the answer,
- every claim the answer relies on, with its evidence (file, page/sheet/cell/slide/DOM path/JSON path/pixel bbox,
  extraction method, and raw OCR text where relevant),
- conflicts, caveats, gaps, and the sources it deliberately **excluded**.

The full design report is in [ARCHITECTURE.md](ARCHITECTURE.md). The generated evaluation report is in
[eval/results/report.md](eval/results/report.md), and the readable transcripts of all 23 answers are in
[eval/results/transcripts.txt](eval/results/transcripts.txt).

```
python -m aegis build                      # ingest 20 files -> build/kb.json (~20 s, CPU only)
python -m aegis ask "Is PS-04 the same as PS-40?"          # answer + claims + evidence + conflicts + gaps
python -m aegis ask "..." --json           # the same, as structured JSON
python -m aegis entity "P.S.04-A"          # resolution trace, aliases (with rules), claims, mentions
python -m aegis conflicts                  # every conflict record and how it is explained
python -m aegis serve                      # web UI + JSON API on http://127.0.0.1:8000 (shareable links: /?q=...)
python -m eval.run_eval [--rebuild]        # evaluation harness -> eval/results/
python -m pytest -q                        # invariant tests
python -m aegis ask "..." --oss            # + open-source local LLM (Qwen2.5-1.5B, llama.cpp, CPU, free, offline)
python -m eval.run_eval --oss              # evaluation incl. the open-source LLM run
python -m aegis ask "..." --llm            # optional Claude tool-use agent (needs `ant auth login` or ANTHROPIC_API_KEY)
```

**Interface.** A React + TypeScript web app (`frontend/`) has five sections:
- **Ask**: answer, a revision ruler, sources, evidence, rejected passages, and the lookup trace;
- **Documents**: register, per-document pages, facts and segments;
- **Components**: aliases with the reason for each link, what each thing is *not* the same as, and facts;
- **Conflicts**;
- **Guide**.

Clicking any piece of evidence, or any source name in an answer, opens the original page with the cited region
highlighted. Any answer exports as a **PDF** or **Word** evidence report (with highlighted source-page crops) or as
Markdown. The PDF is rendered on the server, so it works in any browser, including embedded ones with no print
preview. `Ctrl K` searches questions, documents and components. The UI has a white theme by default and a dark
theme in Settings. The built app is committed (`frontend/dist`); to rebuild it, run
`cd frontend && npm install && npm run build`. The Python server serves it at `http://127.0.0.1:8000/`.

**AI is optional, and it doesn't travel with a GitHub link.** Every supported question is answered without AI. In
**Settings → AI assistance** you can add a model that rewords unrecognised questions: a free local model (guided
download), Ollama, any OpenAI-compatible cloud API (OpenAI, Groq, Gemini, OpenRouter …) with your own key, or
Claude. A clone of this repo does **not** include the 1 GB local model, and GitHub does not run the app, so whoever
runs the server sets the model up once, and each visitor can bring their own API key. Keys stay in the visitor's
browser and are sent only with their questions. See [docs/AI_SETUP.md](docs/AI_SETUP.md).

Documentation:
- [docs/USER_GUIDE.md](docs/USER_GUIDE.md): how to read an answer;
- [docs/API.md](docs/API.md): every endpoint (interactive reference at `/docs`);
- [docs/AI_SETUP.md](docs/AI_SETUP.md): the optional AI, sharing via GitHub, API keys, local model setup;
- [frontend/README.md](frontend/README.md): frontend structure and design system.

Setup: `pip install -r requirements.txt` (Python 3.11). OCR uses RapidOCR on ONNX Runtime, so it needs no system
binary. The dataset path defaults to `task-data/task-data/aegis-dataset/aegis-dataset`; override it with `AEGIS_DATASET`.

---

## 1. Architecture at a glance

```
 files ─► INGEST (per format) ─► Segments ─► CLASSIFY docs ─► RESOLVE entities ─► EXTRACT claims ─► DETECT conflicts ─► kb.json
          pdf text/tables/vectors    (addressable    (trust tier,     (register = ID        (tables, kv, json,     (typed, never
          scanned pdf → OCR           evidence with   status, scope    authority; format-    graph edges, prose     overwrites)
          png → OCR + geometry        locators)       from content     only ID matching;     rules w/ clause-level
          docx/xlsx/pptx/html/json                    signals)         stated aliases only)  version scope)
                                                                                                        │
                       ┌────────────────────────────────────────────────────────────────────────────────┘
                       ▼
            KB query API (resolve · get_claims · neighbors · docs_mentioning · conflicts_for · search)
                       ▼
            Agent: question shape → tool calls → Answer{answer, claims+evidence, conflicts, caveats, gaps, excluded, trace}
                       ▲ deterministic planner (scored)
                       ▲ + open-source LLM question normaliser, only when the planner didn't understand (scored, --oss)
                       ▲ optional Claude tool-use loop over the same tools (not scored: no credentials)
```

| Step | Deterministic or model-based | Why |
|---|---|---|
| Born-digital PDF text, headings, lists, cross-page paragraphs | deterministic (PyMuPDF font/geometry) | Exact text and coordinates are available, so a model can only lose information. |
| Tables (PDF ruled tables, DOCX/XLSX/PPTX/HTML tables) | deterministic | The structure is explicit. Multi-line cells are kept together with their header. |
| Vector diagrams (hydraulic schematic, wiring diagram) | deterministic geometry | Nodes are filled rectangles, edges are stroked lines whose endpoints touch node borders, and each line's meaning comes from the legend text whose **colour equals the stroke colour**. Crossings without a shared node are recorded as non-connections. |
| Scanned PDF, PNG screenshots, raster diagram | **model-based OCR** (RapidOCR: DBNet detector + CRNN recogniser), then deterministic layout | These sources contain no text layer. Everything after OCR (deskew estimate, rows, label/value pairing, panel detection, Hough lines) is rule-based and auditable. |
| OCR repair | deterministic | Narrow glyph rules (`Obar`→`0 bar`, `DlAG`→`DIAG`) plus dictionary re-spacing, with the vocabulary and the identifier lexicon taken from the born-digital documents of the same corpus. A run is split only if every piece is a known word. Raw OCR text is always kept. |
| Document trust / status / scope | deterministic, from **content signals** | Examples: "Status: Released", "(superseded)", "not reviewed", "uncontrolled copy", "does not describe the operation…", "Applies to software revision 3.2 and later". Each decision stores its reason. |
| Entity resolution | deterministic | See §3. Identifiers are never fuzzy-matched. |
| Claim extraction | deterministic rules (each claim records its rule) | All the values that matter are formulaic (numbers + units + revision phrases + IDs). Rules are exact, testable and reproducible. The cost is recall on unanticipated prose, which is measured in the evaluation. |
| Config key ↔ documentation term alignment | deterministic scoring | The value, unit, revision applicability, entity (directly or via relations such as *A17 is evaluated on PS-04A*) and concept terms must agree. The key's own name is **not trusted**, because it is the thing that doesn't match the documentation. |
| Question planning | deterministic; **open-source LLM** (Qwen2.5-1.5B-Instruct, Apache-2.0, via llama.cpp on CPU) as a fallback normaliser | The planner is reproducible and free, but brittle on rephrasing. When it reports it did not understand a question, the LLM rewrites the question into one of the planner's supported forms, and the planner answers from the KB. The LLM never sees documents and never produces facts. |

## 2. The intermediate representation

There are five layers. Each layer references the layer below it by ID, so any answer can be traced back to a byte
range, cell or bbox ([aegis/model.py](aegis/model.py)).

| Layer | Holds | Key fields |
|---|---|---|
| **Document** | one per file | `doc_number`, `revision`, `doc_class`, `trust_tier`/`trust`, `status` (current / superseded / uncontrolled / unreviewed / out_of_scope), `normative`, document-level `scope`, `classification_reasons`, ingest stats (OCR confidence, skew, page modes) |
| **Segment** | addressable evidence | `kind` (paragraph, list_item, table_row, kv, graph_node, graph_edge, json_leaf, ocr …), `loc` (page/section/bbox, sheet/cell, slide/shape, DOM path, JSON path, pixel region), `method`, `confidence`, `raw_text` (pre-repair OCR), structured `data` |
| **Entity** | a real-world thing | canonical ID (register ID when one exists), `aliases[]`, each with `rule` + `evidence` + `confidence`; `distinct_from[]` (stated or confusable), `part_of` |
| **Claim** | one typed fact | `subject`, `predicate` (controlled vocabulary, [aegis/config.py](aegis/config.py)), `value`, `unit`, `qualifiers`, **`scope`** (`[min_rev, max_rev)` + unit-population qualifier + "known" flag), `kind` (spec / observation / statement / config / record / topology / mapping / absence), `status` (current / historical / superseded / unverified / planned), `evidence[]`, `method`, `extraction_conf`, `trust` |
| **Conflict** | a disagreement | typed `kind`: version_scoped · superseded_source · observation_deviation · reference_mismatch · unresolved; it carries the member claims, a `resolution` (what to believe and why) and an `explanation`. **Claims are never deleted or overwritten.** |

Design choices that matter:

- **Scope is a first-class field, not text.** "180 bar" and "200 bar" are two true claims with disjoint
  applicability (`[−∞,3.2)` vs `[3.2,∞)`), not a contradiction. Scope is bound at **clause** level, so in
  *"200 bar on 3.2 and later. On revisions prior to 3.2 … 180 bar"* each value gets its own scope. "Unknown scope"
  is kept distinct from "applies to all revisions". The site notes' 175 bar has an unknown scope, and that is why
  it stays an *unresolved observation deviation* instead of being resolved against either spec.
- **Kind separates what a source *is* from what it *says*.** An HMI showing 200 bar is an observation of one unit
  at one moment. A training slide is a non-normative restatement. A field note's "not 180 like the manual says" is a
  *statement attributed to an unidentified manual revision*. None of these can override a specification. They are
  kept and surfaced.
- **Absence is representable.** "No calibration interval is specified for PS-04A on this form" is an `absence`
  claim, so the system can cite the document that *says* a value is missing.
- **Storage is one JSON file** ([build/kb.json](build/kb.json)) loaded into in-memory indexes. At 20 documents and
  about 270 claims, a database would add moving parts without any capability. The schema maps 1:1 onto tables
  (documents/segments/entities/aliases/claims/conflicts) if it needs to grow.

## 3. Entity resolution: decisions and justifications

The policy is conservative. A wrong merge silently corrupts every answer that touches either entity, while a
missed link is visible as an unresolved mention.

| Decision | Rule | Evidence / justification |
|---|---|---|
| The component register is the identifier authority | each row becomes a canonical entity; "Known Aliases" become aliases | It is the only source that defines IDs, and it lists aliases explicitly. |
| `P.S.04-A` = **PS-04A** | `id_format_variant`: uppercase and drop punctuation gives `PS04A`, which equals PS-04A's key | The screen states it shows the tag "as printed on the physical unit label". It is corroborated by the same screen's firmware 3.2.1, where PS-04A is the active sensor. |
| **PS-04 ≠ PS-04A** | separate register rows; `supersedes` relation instead of an alias | ECN-1042: "replaced by", "not a form-fit-function replacement", requires firmware ≥ 3.2. The answer explains: same position (HPU discharge line), different part. |
| **PS-04 ≠ PS-40** | never fuzzy-match IDs; one-edit near-collisions are flagged `confusable` | The register says "NOT related … Do not confuse with PS-04 / PS-04A". The config says "do not map to sensor_ps04a_*". PS-40 sits in the Coolant Loop, Skid B. |
| `PRESSURE XDCR (field device)` on AEG-DWG-W03 = **PS-04A** | `stated_cross_reference` | The drawing note says the device wired at J-14 / TB-7 is the transducer "described elsewhere as PS-04A". The register's TB-7 row says "corresponds to the PS-04A signal loop". The ID itself appears nowhere on the drawing. |
| Hydraulic Power Pack / HP unit / Hydraulic Unit = **HPU** | register alias, plus the operator manual's "may also be referred to as" | The glossary lacks "HP unit", and it explicitly says that absence is not evidence. |
| "hydraulic pack" = HPU; **"the unit"** recorded as *contextual only* | the training slide says "same thing" | Linked with the derivative source's trust. "the unit" is a generic phrase, so it is never used for corpus-wide linking. |
| `IV-21 SOLENOID`, `IV-21 VALVE DRIVER`, `PLC-03 I/O RACK`, `PLC-03 24VDC POWER SUPPLY` | `part_of`, not the same entity | The label carries a registered ID plus words that are not in that entity's name. Merging them would make "IV-21 connects to J-15" true when it is the solenoid that does. |
| `Terminal Block TB-7`, `MAIN DISCONNECT Q1`, `CONTROL XFMR T1 480:120V` | same entity | The extra words match the register's common name (XFMR → transformer). |
| Main Reservoir, Press Circuit, Auxiliary Reservoir, J-14, J-15, KA1, sensor loop supply | unregistered entities | Diagram nodes with no register entry are kept as their own entities, not guessed onto a register ID. |
| `AEG-OM-700` → current operator manual only | collision guard | Rev 1 (legacy) and Rev 4 share the number. The second link is refused and logged rather than made ambiguous. |

Every decision is logged in `kb.json → resolution_decisions`, and `python -m aegis entity <surface>` shows the trace.

## 4. Results (`python -m eval.run_eval`)

**Question answering, 23 evaluation questions.** Gold is in [eval/gold.json](eval/gold.json). It lists atomic facts
that must appear, forbidden assertions, required citations, an allowed-citation set, the expected answer-vs-abstain
behaviour, and whether a conflict, caveat or gap must be flagged.

| metric | value |
|---|---|
| strict accuracy (all facts, right status, no forbidden assertion, required citations, required flags) | **23/23** |
| fact recall · citation recall · citation precision | 1.00 · 1.00 · 1.00 |
| abstention P / R (Q19–Q23 must be "not determinable") | 1.00 / 1.00 |
| forbidden-assertion (hallucination) rate | 0.00 |
| flagging on questions that require it (Q2, Q9, Q16, Q18) | 4/4 |
| answers whose every claim has locatable evidence | 100 % |
| noise leakage (SDS used as evidence) | 0 |
| latency | ~2 ms per question (deterministic planner) |

**Read this score carefully.** I built the planner while looking at these 23 questions, so this is an
**in-sample** number. The honest generalisation estimate is the held-out paraphrase set below. I also wrote the
gold myself from the sources. Two gold regexes were wrong and were corrected after the first run. Both corrections
are logged in the report.

**Held-out paraphrases (15).** These were written after the planner and never used to tune it. Strict accuracy is
**11/15 (73 %)**, and the forbidden-assertion rate is **0 %**. All four failures are *safe abstentions*: the
predicate lexicon did not recognise "normally run at", "stays active longer than", "shown on" or "checks have to
pass before … can be started", so the system answered "not determinable" instead of inventing an answer. This is
the planner's main weakness.

**With the open-source LLM normaliser (`--oss`)**, paraphrase strict accuracy goes from **11/15 to 15/15**, with
**0 forbidden assertions**. The LLM was invoked only 4 times, on exactly the 4 questions the planner reported it did
not understand, taking 0.8–2.6 s each on CPU. The 23 original questions are unchanged at 23/23. Every rewrite is
logged in the report and returned with the answer as "Interpreted as: …", and the answer's confidence is reduced by
15 % for interpretation risk. Caveats: n=4 is a small test, and the normaliser's target question forms are worded
like the evaluation questions, because those are the shapes the planner supports.

**Pipeline stages** (stage gold is in [eval/component_gold.json](eval/component_gold.json)):

| stage | result |
|---|---|
| ingestion | 20/20 files, 8 formats, 321 segments, 49 entities, 266 claims, 5 conflict records |
| OCR, scanned calibration page | CER **11.2 % raw → 1.5 % after repair**; word-F1 0.23 → 0.93; 9/9 critical values exact |
| OCR, screenshots and raster diagram | all 25 critical tokens recovered (P.S.04-A, 200.3 bar, 3.2.1, 00:00:14 …) |
| diagram topology (vector ×2, raster ×1) | precision 1.0 / recall 1.0 on 21 hand-traced edges, including a non-junction line crossing |
| entity resolution (29 labelled same/different pairs) | P 1.0 / R 1.0, 0 false merges |
| key-fact extraction (28 hand-listed facts) | recall 1.0, version-scope accuracy 1.0 |
| claim precision audit (pressure, thresholds, supersession, reset limit) | 21/21 claims consistent with the sources |

## 5. Loss and confidence analysis

**Where information is lost, and how each loss is bounded:**

1. **OCR.** Spaces are dropped and glyphs confused (`Obar`, `DlAGNOSTICS`, `—`→`-`). The red row index "3" on the
   alarm screen was not detected at all; it is recorded as `ocr_missing_cells` instead of being invented. Losses
   are bounded by keeping `raw_text` on every OCR segment, by the measured CER above, and by repair rules that
   refuse to split unknown words (`R.Okafor` stays intact).
2. **Rule recall on prose.** A fact phrased in a way no rule anticipates becomes no claim. It stays in a searchable
   segment, but answers are only built from claims. This is measured: 28/28 key facts were found, but that list
   was written by the same person as the rules. Expect lower recall on a new corpus.
3. **Planner coverage** (73 % on paraphrases without the LLM, 100 % with it). The failure mode is abstention, not
   hallucination. The LLM normaliser can only misread a question, which would mean answering a different question;
   it cannot invent a value. That risk is made visible by returning the interpreted question alongside the answer.
4. **Semantics that geometry cannot settle.** The PLC-03–HPU line is grey, the style the legend reserves for
   *fluid* paths, while the legend says controller connections are purple. The system reports the line as a direct
   connection and flags that its meaning is ambiguous.
5. **Scope that the documents leave open.** ECN-1042 ties 200 bar to software 3.2 *and* to "units manufactured
   after 2024". Whether an older unit upgraded to 3.2 also moves to 200 bar is not stated. This is reported as a gap.

**Confidence.** Each claim's confidence is `extraction_conf × source trust`. Extraction confidence comes from the
method (native text 0.99, table 0.97, vector geometry 0.97, raster geometry 0.8, OCR = OCR confidence) and the
rule. Trust comes from the governance tier (ECN 0.95 … field notes 0.25, out-of-scope 0.05). An answer's confidence
is a noisy-OR over the best *normative* claim from each independent source document. That makes corroboration
across documents raise it. Observations and superseded or unverified claims do not count towards it. Unresolved
conflicts multiply it by 0.6, and partial answers by 0.75. For "not determinable" answers, the number is the
confidence that the information is truly absent: 0.75 when all files ingested, because absence of a claim is weaker
evidence than presence. Calibration cannot be assessed on this set, because every answer was correct, so no
high-confidence error exists to measure. That is a limitation of the test set, not evidence of good calibration.

## 6. What I chose not to do, and why

- **No LLM in extraction.** Facts must be reproducible byte-for-byte with an auditable rule per claim, and the
  domain's values are formulaic. An LLM extractor would raise recall on free prose, but it would make every claim's
  provenance probabilistic. The place for a model is the question → tool-call mapping (the optional layer), not the
  facts.
- **No vector store or embeddings.** The 321 segments are small enough for BM25. Retrieval is only a fallback, and a
  source of *near-miss evidence* for gap answers ("SDS mentions 210 °C, excluded: out-of-scope, about the fluid").
  Answers are never generated from retrieved text.
- **No picking a winner in conflicts.** The KB stores every value. Resolution is advice attached to a conflict
  record, and the agent always reports scope, source and trust.
- **No fuzzy identifier matching.** PS-04, PS-40 and PS-04A are each one edit apart.
- **No ingestion of the SDS into claims.** It is ingested, segmented and searchable. Its own text says it does not
  describe the equipment, so it is classified `out_of_scope`, contributes zero claims, and is listed as *excluded*
  whenever retrieval surfaces it.
- **No graph database.** Topology is 42 `connects_to` claims with drawing and line-style qualifiers. Neighbour
  queries over them are trivial.
- **The open-source LLM has a deliberately narrow job.** A 1.5B model on CPU is unreliable at multi-step tool
  calling but good at mapping a paraphrase onto a template. It is never run on questions the planner understood,
  including genuine gaps such as "MTBF of IV-21", so a "not determinable" can't be turned into an answer to some
  other question. It runs in-process through llama.cpp rather than PyTorch, because this machine's PyTorch install is
  inconsistent (CPU `torch` with a CUDA `torchvision`). It can also point at any OpenAI-compatible local server
  (Ollama, LM Studio, vLLM) or any OpenAI-compatible cloud API or Claude: per request from the web UI's Settings, or
  server-wide with `AEGIS_LLM_PROVIDER` / `AEGIS_LLM_MODEL` (see [docs/AI_SETUP.md](docs/AI_SETUP.md)).
- **The Claude agent is not exercised in the scored run.** There were no credentials in this environment, and a scored
  run should be reproducible and free. The code ([aegis/llm_agent.py](aegis/llm_agent.py)) uses the same tools and
  post-validates that every cited claim ID exists *and* was returned by a tool in that session. Unsupported
  citations are reported as grounding failures. It uses `claude-opus-5-5` with server-side refusal fallback
  (`fallbacks: "default"`) enabled. Remove that if it is not wanted.

## 7. Known limitations

- The question planner covers eight question shapes with a phrase lexicon. Without the LLM it abstains on wording
  it doesn't know. With the LLM, a question about something outside those eight shapes is still not answered: the
  LLM only maps onto existing shapes.
- Extraction rules were written against this corpus. A new document type needs new table-header semantics or
  sentence rules. Each rule is small, named, and recorded on the claims it produces.
- The trust weights are a policy choice. They only rank evidence and never remove it.
- The raster-diagram geometry depends on the box fill colour and the line colour of this drawing style.

## Repository map

```
aegis/model.py            IKR dataclasses (Document, Segment, Entity/Alias, Claim, RevScope, Conflict)
aegis/config.py           paths, trust tiers, predicate vocabulary (+ question phrasings, incl. "gap" predicates)
aegis/scope.py            revision-scope phrase parser, clause-level scope binding
aegis/ingest/             pdf.py (text/tables/vector diagrams/scans), image.py (screens, raster diagram),
                          office.py (docx/xlsx/pptx/html/json), common.py (OCR engine + repair), __init__ (dispatch + classification)
aegis/extract/            entities.py (resolver), claims.py (extraction rules + config alignment), conflicts.py
aegis/kb.py               build pipeline, persisted KB, query tools (resolve, get_claims, neighbors, search, …)
aegis/agent.py            deterministic planner + answer rendering (answers rendered only from claims)
aegis/oss_llm.py          LLM question normaliser (rewrites only questions the planner didn't understand)
aegis/llm_providers.py    providers (local llama.cpp, Ollama, OpenAI-compatible APIs, Claude) + setup helpers
aegis/llm_agent.py        optional Claude tool-use agent with grounding validation
aegis/server.py, cli.py   JSON API (+ serves frontend/dist), command line
aegis/render.py           source-page rendering + highlight boxes for evidence
aegis/report.py           evidence reports: DOCX (with highlighted source crops) and Markdown
frontend/                 React + TypeScript app (Ask, Documents, Components, Conflicts, Guide)
docs/                     USER_GUIDE.md, API.md
eval/                     questions, gold, paraphrases, stage gold, run_eval.py, results/
tests/test_core.py        invariant tests (scope binding, ID non-merging, OCR repair, conflict typing, provenance)
```
