# Architecture design report — Aegis Knowledge Ingestion

## 1. Problem framing

The package is small (20 files), but every hard problem in industrial documentation is present in it at least once:

| Difficulty | Where it shows up | What a naive system does wrong |
|---|---|---|
| Version-scoped truth | 180 bar (PS-04, rev < 3.2) vs 200 bar (PS-04A, rev ≥ 3.2), stated in 5 documents | It picks one value, or reports a contradiction. |
| Superseded sources | `legacy_manual_v1.html` (AEG-OM-700 **Rev 1**, same doc number as the current Rev 4) | It cites 180 bar as current. |
| Low-trust contradiction | site notes: ~175 bar, uncalibrated gauge, unknown revision, compared against "180 like the manual says" | It averages the values, or ignores the note silently. |
| Near-identical identifiers | PS-04 / PS-04A / PS-40 / P.S.04-A / P04 / P40 | Fuzzy matching merges different parts. |
| An ID that never appears verbatim | `PRESSURE XDCR` at J-14/TB-7 on AEG-DWG-W03 | The device is left unlinked, or linked by guessing. |
| Semantics carried by geometry and colour | hydraulic schematic: line colour = connection type, and one line crossing has no junction | It reads topology from text proximity. |
| Noisy modalities | skewed scan, low-contrast rotated label, values baked into HMI screenshots | It drops the data, or trusts OCR blindly. |
| Mismatched vocabularies | `sensor_ps04a_threshold_bar` vs "normal operating pressure" | It maps by key name ("threshold" → alarm threshold). |
| Irrelevant but tempting text | the SDS: 210 °C flash point, "Aegis" branding | It answers "max temperature" from the fluid sheet. |
| Questions with no answer | MTBF, approver, 400 V, a voltage sensor that doesn't exist | It hallucinates, or answers a different question. |

The design follows from one principle: **facts are deterministic, explicit and scoped; only the mapping from free
text to queries may be probabilistic.**

## 2. Pipeline

### 2.1 Ingestion → Segments

Each ingestor returns `Segment`s: an addressable unit of evidence with a locator, the extraction `method`, a
confidence, and optionally `raw_text` (for OCR) and structured `data`.

**Born-digital PDF** ([aegis/ingest/pdf.py](aegis/ingest/pdf.py)). The PyMuPDF text dictionary gives lines with font
size, bold ratio and bbox.
- Running headers and footers (in the top and bottom bands, ≤ 8.5 pt) are removed from the text but kept as document
  metadata. That metadata supplies the document's identity (`AEG-OM-700 Rev 4`).
- Headings are bold lines of 12 pt or more. They set the `section` for the segments that follow.
- Bullets and numbered markers are separate glyph lines; each is merged with its item text into a `list_item`.
- `Key:` / value line pairs (ECN header blocks) become `kv` segments.
- Ruled tables are extracted with `find_tables()` and emitted in reading order (by y-position), so they inherit the
  right section. Their lines are removed from prose. Multi-line cells keep their raw newlines so numbered cause lists
  can be split later.
- A paragraph that ends a page without terminal punctuation and resumes in lowercase is joined across the page
  break, with locator `page=1-2`. This is how the operator manual's §5 warning ("Do not compare live readings
  against | the 180 bar figure …") survives.

**Vector diagrams.** A page is treated as a diagram when it has at least 4 filled rectangles and little text.
- A node is a filled rect; its label is the text inside it.
- An edge is a stroked line whose two endpoints both lie within 4 pt of two different node borders.
- Each line's meaning is the legend line whose **text colour equals the stroke colour** (`#8a4b9c` = "purple lines:
  control/signal connections to PLC-03").
- Segment-segment intersections that are not shared endpoints are recorded as `crosses_without_junction`. The
  IV-21→Press Circuit line crosses the tan reservoir interconnect, and that crossing is *not* a connection.
- Remaining free text (title, notes, legend) becomes prose segments, so the wiring drawing's cross-reference note
  stays available to the resolver.

**Scanned PDF.** A page is treated as scanned when it has an image and no text layer.
- Render at 200 dpi and run RapidOCR.
- Estimate skew as the median angle of long OCR boxes' top edges (recorded in `ingest.ocr.estimated_skew_deg`) and
  de-skew the box centres.
- Cluster rows by y; a row of 3 or more Title-case tokens becomes a table header, and later rows map their cells to
  the nearest header column.
- `Label: value` lines become `kv`, and consecutive prose lines merge into paragraphs.

**PNG** ([aegis/ingest/image.py](aegis/ingest/image.py)). Mean luminance below 90 means an HMI screenshot; otherwise
the image is treated as a diagram.
- *Screenshots*: panel rectangles come from Canny + contours, and each OCR box is assigned to the innermost panel.
  The panel title is its first ALLCAPS line. A row of 4 or more short ALLCAPS tokens is a table header (alarm list);
  cells that fail to OCR are recorded in `ocr_missing_cells`. Otherwise labels on the left are paired with
  right-aligned values by nearest y, because values sit about 10 px above their labels in this HMI. The title bar
  yields `SW REV`.
- *Raster diagram*: node boxes are contours of the light-blue fill colour. Connector pixels are a neutral-grey mask
  with node interiors and OCR text boxes erased. `HoughLinesP` finds segments, and each segment endpoint must land
  within 12 px of two different nodes. Text outside nodes, including the rotated, low-contrast `TB-7 REF: PRESSURE
  XDCR LOOP`, becomes `note` segments flagged `rotated`.

**Office, HTML, JSON** ([aegis/ingest/office.py](aegis/ingest/office.py)). Paragraph styles (DOCX), cells (XLSX,
with cell ranges as locators), shapes, tables and notes (PPTX), DOM elements by class (HTML: `banner`, `warn`, `meta`
become their own kinds), and leaf paths (JSON). These formats state their structure explicitly, so nothing is
inferred.

**OCR repair** ([aegis/ingest/common.py](aegis/ingest/common.py)). Born-digital files are ingested first. Their words
and identifiers form the repair lexicon.
- Known identifiers are protected, longest first. This is why `PLC-0324VDC` becomes `PLC-03 24 VDC`, where a generic
  ID regex had produced `PLC-032 4VDC`.
- Letter runs are re-segmented into words only if *every* piece is a known word. Pieces shorter than 3 letters must
  be function words. So `Nocalibrationinterval` becomes `No calibration interval`, `recalibration` stays intact, and
  `Okafor` is not split.
- Measured effect: scan CER 11.2 % → 1.5 %.

### 2.2 Document classification (trust, status, scope)

Classification is decided from what the document says about itself, never from its values. Each tier has a reason
string ([aegis/ingest/__init__.py](aegis/ingest/__init__.py)).

| Tier (weight) | Signal | Documents |
|---|---|---|
| change_notice (0.95) | "Engineering Change Notice" + "Status: Released" | ECN-1042, ECN-1058 |
| controlled_doc (0.90) | revision-numbered title block / drawing number / structured register | operator manual Rev 4, maintenance manual Rev 3, alarm reference Rev 5, register, revision history, 3 drawings |
| controlled_incomplete (0.80) | glossary that says it is not kept in sync and is missing terms | glossary |
| machine_config (0.80) | `export_metadata` | configuration export (firmware 3.2.1) |
| hmi_observation (0.65) | dark-UI screen capture | 3 screenshots (firmware observed: 3.2 / 3.2.1) |
| uncontrolled_record (0.60) | "uncontrolled copy" | calibration scan |
| derivative (0.55) | training + "memory aid only, not a replacement" | slide excerpt |
| superseded (0.35) | "(superseded)" / legacy banner | legacy HTML (scope 3.0–3.1 parsed from "3.0 and 3.1 only") |
| unreviewed_field_note (0.25) | "not reviewed", "notebook" | site notes |
| out_of_scope (0.05) | SDS that "does not describe the operation … of any equipment" | SDS |

Trust only **ranks** evidence. It never removes a claim.

### 2.3 Version scope

[aegis/scope.py](aegis/scope.py) parses revision phrases into `[min_rev, max_rev)` intervals: "3.2 and later",
"prior to 3.2", "3.0 and 3.1 only" (→ `[3.0, 3.2)`), "Effective: Software Revision 3.2", ">= 3.2",
`applies_from_firmware`, and so on. It also captures population qualifiers ("Line 4/5 configurations", "units
manufactured after 2024") that it can record but cannot evaluate.

- **Binding is per value.** A value takes the nearest scope phrase inside its own clause (delimited by `;` and
  sentence ends), and falls back to the document's scope. A sensor ID followed immediately by "prior to revision 3.2"
  binds that phrase first. This is how *"PS-04 prior to revision 3.2, PS-04A on revision 3.2 and later"* yields two
  correctly scoped `alarm_evaluated_on` claims.
- **Unknown scope is explicit** (`known=False`). It is not the same as "all revisions", and in conflict detection it
  overlaps everything. That is why the 175 bar observation stays unresolved.

### 2.4 Entity resolution

This is summarised in README §3 with every decision and its evidence. The algorithm
([aegis/extract/entities.py](aegis/extract/entities.py)):

1. Seed one canonical entity per component-register row, plus documents (indexed by doc number, **not** by title,
   because "Engineering Change Notice" is a type and not a name), software revisions, and the system.
2. Add aliases only from *stated* equivalences:
   - register aliases;
   - glossary "short form of", and "Name (ID)" terms;
   - "may also be referred to as";
   - quoted nicknames + "same thing";
   - `Name (ID)` apposition where the ID is registered.

   Each alias carries `rule`, `evidence` and confidence (= the stating document's trust). A collision guard refuses
   any alias whose key already belongs to another entity, and logs it.
3. Link diagram nodes. If the label contains a registered ID and the remaining words match the entity's name, it is
   the same entity. If the remaining words name a sub-part (solenoid, driver, rack, supply), it becomes a
   `part_of` entity. Otherwise it becomes a new unregistered entity.
4. Second pass: apply drawing cross-references ("device wired at J-14 … described elsewhere as PS-04A") using the
   now-known graph. The provisional node entity is folded into PS-04A, and the evidence covers the note, the node
   and the edge.
5. Record explicit non-identity ("NOT related", "Do not confuse", "do not map to"), and flag every pair of IDs one
   Damerau edit apart as `confusable`, so they are never merged.
6. Index mentions in every segment: IDs by normalised key, names by longest phrase. The novelty question and
   "where else is X mentioned" use this index.

### 2.5 Claim extraction

[aegis/extract/claims.py](aegis/extract/claims.py) has four families. Every claim records `method` = rule name.

- **Table semantics by header**: register (location, status, notes → supersession / firmware requirement / voltage /
  signal-loop), key-components table (function), alarm table (condition → `{op, value}` threshold, indication,
  numbered causes, required action, persistence → procedure with footnote marker), revision history (release date
  with a planned flag, change summary, related documents, and prose rules on the summary cell), glossary
  (definitions), training checklist, HMI alarm list (observed state), and OCR'd calibration table.
- **Key/value**: ECN header fields (doc metadata; the title's `(PS-04 → PS-04A)` becomes a `change_introduced_by`
  record), HMI fields (observations tied to the unit's observed firmware), and calibration record fields.
- **JSON**: every leaf becomes a `config_value`, `startup_interlocks` become preconditions, and the reset limit
  becomes a prohibition.
- **Prose sentence rules**:
  - prohibitions (reset with its limit, start with panel removed);
  - persistence → action;
  - procedure definitions split into steps;
  - supersession ("is replaced by");
  - "not a form-fit-function replacement";
  - firmware requirements;
  - "from X bar to Y bar" (both values scoped around the effective revision, plus an ECN `change_introduced_by`);
  - pressure values classified by context into normal setpoint / calibration span / field observation / reported
    spec;
  - "evaluated against the active sensor";
  - "thresholds unchanged by ECN-x";
  - explicit absence ("No calibration interval is specified for PS-04A");
  - voltage ratings;
  - "not covered in the standard Operator Manual".

**Config ↔ documentation alignment.** For each numeric config leaf, candidate documentation claims with the same
value are scored:
- +1 entity agreement, either directly or via relations, e.g. `sensor_ps04a_alarm_low_bar` reaches A17 because A17
  `alarm_evaluated_on` PS-04A;
- +1 unit;
- +2 identical revision applicability, or −3 if applicability is disjoint;
- +1 a concept term in the path matches the predicate;
- +1 direction (low ↔ `<`).

The best predicate at score ≥ 3 becomes a `maps_to` claim with its evidence-of-match list. Lower scores become
`maps_to_unresolved` (nothing is forced). `sensor_ps04a_threshold_bar = 200` maps to the **normal operating
pressure setpoint**, with a naming caveat ("threshold" is not an alarm threshold; those are separate keys). All six
numeric keys align.

### 2.6 Conflict detection

[aegis/extract/conflicts.py](aegis/extract/conflicts.py) groups comparable claims by (subject, predicate).
Observations are compared against the spec they test. For each group it classifies every pair of differing values:
disjoint scopes → `version_scoped`; an observation or statement with unknown scope → `observation_deviation`; one
side from a superseded document → `superseded_source`; otherwise `unresolved`. The group takes the most severe pair
type, and stores the members, a resolution (advice, never deletion) and the explanation.

Separately, a citation such as revision history row "3.2 → AEG-OM-700 **Rev 3**" is compared with the revisions
actually in the package (Rev 4). That gives 4 `reference_mismatch` records, which the agent surfaces when answering
Q14.

Real record (abridged):

```json
{"conflict_id": "X001", "subject": "HPU", "predicate": "normal_operating_pressure", "kind": "observation_deviation",
 "resolution": "Unresolved for the observed unit: the observation does not override the specification [180 (software rev before 3.2); 200 (software rev 3.2 and later) ...], but it is evidence of a possible field discrepancy that needs a calibrated measurement and the unit's software revision.",
 "explanation": "180: ECN-1042[before 3.2; spec; historical], operator_manual[...], revision_history[...], legacy_manual_v1[3.0 to <3.2; spec; superseded], site_survey_notes[not stated; statement; unverified] | 200: ... | 175: site_survey_notes[not stated; observation; unverified] || pairwise: disjoint applicability (...); site_survey_notes (observation, unreviewed_field_note) reports 175 with unknown software revision ..."}
```

### 2.7 A claim, end to end

```json
{"claim_id": "C0126", "subject": "HPU", "predicate": "normal_operating_pressure", "value": 180, "unit": "bar",
 "qualifiers": {"measured_by": ["PS-04"]},
 "scope": {"min_rev": null, "max_rev": "3.2", "known": true, "text": "prior to 3.2"},
 "kind": "spec", "status": "historical", "doc_id": "operator_manual", "evidence": ["operator_manual#025"],
 "method": "rule:value_scope", "extraction_conf": 0.95, "trust": 0.9,
 "text": "On revisions prior to 3.2, normal discharge pressure was 180 bar, measured by the original PS-04 sensor"}
```
```json
{"seg_id": "operator_manual#025", "kind": "paragraph", "method": "native_text",
 "loc": {"page": "1-2", "section": "5. Normal Operating Ranges", "bbox": [60.0, 700.0, 549.6, 713.9], "continued": true}}
```

## 3. Query interface and agent

**KB tools** ([aegis/kb.py](aegis/kb.py)): `resolve(surface)` returns matches with the alias rule and evidence, plus
near-miss IDs that were deliberately not merged. The others are `find_entities(text)`,
`get_claims(subject, predicate)`, `neighbors(entity, drawing)`, `docs_mentioning(entity)`,
`conflicts_for(claims)`, `evidence(claim)` and `search(query)` (BM25 with quantity → unit expansion, e.g.
temperature ↔ °C).

**Answer contract** (identical in the CLI, the API and the UI):

```
{question, shape, status ∈ {answered, answered_with_caveats, answered_with_conflicts, not_determinable},
 answer, claims[{claim_id, statement, scope, kind, status, trust, confidence, method, evidence[{path, locator, bbox, method, quote, raw_ocr}]}],
 conflicts[], caveats[], gaps[], excluded[], entities[], confidence, trace[tool calls]}
```

**Deterministic planner** ([aegis/agent.py](aegis/agent.py)) recognises 8 question shapes: identity, provenance,
topology, novelty, displayed_id, mapping, applicability, and attribute (with scope filters parsed from the question,
reverse lookup by threshold, and default-subject inference when no entity is named).

Gap handling has three parts:
- predicates users ask about but the corpus never states (temperature, calibration interval, approver, MTBF, supply
  compatibility) are part of the vocabulary, so asking for one yields an explicit gap;
- a premise check catches things that don't exist ("the electrical diagram's voltage sensor": the diagram's nodes
  are listed, and only pressure sensors exist);
- an attribute-only probe finds where the attribute is mentioned for *any* subject and explains why that doesn't
  answer. The SDS flash point and pour point are shown as *excluded*.

Answers are rendered **only from claims**: values, scopes, sensors per revision (derived from `supersedes`) and
quoted rationale or warnings all come from claim fields. Every claim used is returned with its evidence.

**Open-source LLM normaliser** ([aegis/oss_llm.py](aegis/oss_llm.py)). It uses Qwen2.5-1.5B-Instruct
(Apache-2.0, Q4_K_M GGUF, ~1 GB) in-process through llama.cpp on CPU, or any OpenAI-compatible local server. It is
triggered only when the planner returns `understood=False`. That flag is false when the question mapped to no
known predicate/entity combination. It is true for genuine gaps (the planner knew what was asked, and about what,
and the corpus doesn't say). The model gets the planner's supported question forms and the entity list, and must
return `{"rewrite": ...}`. The rewritten question goes back through the planner. The rewrite is accepted only if the
planner now understands it. The answer carries "Interpreted as: …", the trace logs the rewrite, and confidence is
multiplied by 0.85. Measured effect: held-out paraphrases 11/15 → 15/15, 0 forbidden assertions, 4 invocations at
0.8–2.6 s each.

**Optional Claude layer** ([aegis/llm_agent.py](aegis/llm_agent.py)). Claude (`claude-opus-5-5`, adaptive thinking,
effort `high`) runs a manual tool loop over the same tools, starting with the deterministic planner as a tool. It
never sees raw documents. A post-hoc grounding check requires every cited `[Cxxxx]` to exist and to have been
returned by a tool in this session. This layer targets the planner's measured weakness (paraphrase coverage)
without moving facts out of the deterministic layer.

## 4. How the evaluation questions exercise the design

| Q | Trap | How it is handled |
|---|---|---|
| 1 | Four sources, three lists; the panel is only in a WARNING | Preconditions are grouped by object: the current manual is cited as authority, config/HMI/training as corroboration, and the panel requirement is attributed to the warning. |
| 2 | 180/200/175 across 7 sources | 200 bar (≥ 3.2, PS-04A) is current, 180 is historical, the ECN's "units manufactured after 2024" qualifier is shown, and 175 is an unresolved observation deviation (Line 4, uncalibrated gauge, revision unknown). |
| 3 | Multi-row, merged-cell table; sensor reference changed by ECN-1058 | Table parse keeps numbered causes; the condition is evaluated on PS-04 (< 3.2) and PS-04A (≥ 3.2). |
| 4 | Same location, different part | Distinct entities joined by a `supersedes` relation, plus the form-fit-function and firmware facts. |
| 5 | Several documents mention the change | The ECN with "Status: Released" and the change in its title is the introducer; others are listed as followers. |
| 6 | Topology only in geometry; a non-junction crossing; a grey line touching PLC-03 | Geometry graph with legend-colour semantics; the crossing is excluded; the ambiguous line style is flagged. |
| 7 | Persistent vs transient A17 | Procedure 4.7 with its steps; the "don't just silence" rule and the transient exception are quoted; the config agrees. |
| 8 | Reset limit in 3 sources + firmware | 50 bar, the active-sensor scope, the hazard quoted from both manuals, the bleed requirement, and the firmware block. |
| 9 / 18 | "threshold" / "limit" is ambiguous | Read as the setpoint: 180 bar, changed by ECN-1042 (rationale quoted). Alarm-limit reading: 150/220 with no pre-3.2 scope → gap. |
| 10 | A17 vs A19 (sensor vs signal) | Reverse threshold lookup; A19 is shown as a different alarm from its own condition text. |
| 11 | Source-restricted lookup | The register's cell locator is returned. |
| 12 | "Not in manuals" needs a mention index | Main Reservoir and Auxiliary Reservoir appear only in the schematic and the deck; the deck's own "not covered" note is cited; there are no new alarms; new nicknames are listed. |
| 13 | `P.S.04-A` vs PS-04 / PS-40 | Format-variant rule, firmware corroboration, screen note quoted, near-miss PS-04 shown as distinct. |
| 14 | Revision history cites OM Rev 3 / MM Rev 2 | Date and changes answered, plus a reference-mismatch caveat (the package holds Rev 4 / Rev 3). |
| 15 | Key vocabulary ≠ documentation vocabulary | Value/unit/scope/entity alignment, with a naming caveat. |
| 16 | "All units?" | Scope 3.2+ (PS-04A), 180 bar before; the "manufactured after 2024" population qualifier is surfaced as a gap. |
| 17 | One transposition | Stated non-identity from the register (and config), plus the confusable-ID note. |
| 19 | SDS temperatures | Not determinable; SDS flash and pour points listed as excluded noise. |
| 20 | False premise | No voltage sensor in AEG-DWG-E02 (its nodes are listed); the only calibration-interval statement (PS-04A: "none specified") is quoted. |
| 21 | Released ≠ named approver | Not determinable; the header fields present are listed. |
| 22 | Missing attribute | Not determinable. |
| 23 | 480 V is documented, 400 V / 3-phase is not | Not determinable; Q1 480 V and T1 480:120 V are cited without inferring compatibility. |

## 5. Evaluation methodology

- **End-to-end** ([eval/gold.json](eval/gold.json)): atomic-fact regexes, forbidden-assertion regexes, required
  citation groups, allowed-citation sets, answer-vs-abstain, and flag requirements. Metrics: strict accuracy, fact
  recall, citation recall/precision, abstention P/R/F1, forbidden-assertion rate, flag rate, provenance completeness,
  noise leakage, latency, and confidence buckets.
- **Robustness**: 15 held-out paraphrases scored against the original gold.
- **Stages** ([eval/component_gold.json](eval/component_gold.json)): OCR CER and word-F1 against hand transcription
  (raw vs repaired) plus critical-token accuracy; topology P/R on hand-traced edges for all three drawings; entity
  resolution on 29 labelled same/different pairs; key-fact recall with scope accuracy; and a precision audit of
  every extracted claim for four high-stakes predicates.
- Gold corrections after the first run are logged in the report. Results are in
  [eval/results/report.md](eval/results/report.md).

## 6. Modifying the system live

| Change | Where |
|---|---|
| New fact pattern in prose | add a rule in `_sentence()` in [claims.py](aegis/extract/claims.py); the claim records `rule:<name>` |
| New table type | add a header-signature branch in `_table_row()` |
| New question phrasing for an existing predicate | add to `qwords` in [config.py](aegis/config.py) (this is what fixes the paraphrase failures) |
| New predicate that may be absent (gap) | add it to `PREDICATES` and to the gap list in `_attribute()` |
| New trust tier / document type | `TRUST_TIERS` + a signal branch in `classify()` |
| New alias policy | `_stated_aliases()` / `_link_graph_node()`; decisions are logged automatically |
| Re-run | `python -m eval.run_eval --rebuild` (about 25 s) shows any regression at every stage |
