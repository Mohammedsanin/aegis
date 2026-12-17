# Aegis Full Explainer — Scene List & Exact On-Screen Text

Total duration: **14:13.27** (853.27s) | 1920x1080 | 30 fps

## Chapter Guide

### `ch0_toc` (00:00.00 – 00:17.33, 17.33s) — `chapter_toc`
**Exact on-screen text:**
- Aegis: Full Explainer
- Chapter Guide (1–15)
- 1. Why this exists  |  2. The data set  |  3. Knowledge base
- 4. Reading hard files  |  5. Names & identities  |  6. Facts & revisions
- 7. Conflicts  |  8. Asking a question  |  9. Verifying a source
- 10. Not found  |  11. Other pages  |  12. Optional AI & export
- 13. Results  |  14. Limits & checklist  |  15. Recap
- Fictional example data — Aegis Series-7 hydraulic control system

## Chapter 1: Why this exists

### `ch1_title` (00:17.33 – 00:21.10, 3.77s) — `title_card`
**Exact on-screen text:**
- Chapter 1
- Why this exists
- Fictional example data

### `ch1_problem` (00:21.10 – 00:44.63, 23.53s) — `messy_docs_problem`
**Exact on-screen text:**
- Technical documentation is messy
- Manuals, change notices, scans, spreadsheets, field notes
- Partly contradictory · Different revisions · Different file types
- Fictional example data: Aegis Series-7 hydraulic control system

### `ch1_promises` (00:44.63 – 01:09.20, 24.57s) — `three_promises`
**Exact on-screen text:**
- Aegis makes three promises
- 1. Every answer has a source — clickable back to the exact page or cell
- 2. Disagreements are shown — conflicts are never hidden or deleted
- 3. "Not found in documents" is allowed — no guessing

## Chapter 2: The data set

### `ch2_title` (01:09.20 – 01:12.73, 3.53s) — `title_card`
**Exact on-screen text:**
- Chapter 2
- The data set

### `ch2_files` (01:12.73 – 01:35.50, 22.77s) — `dataset_types`
**Exact on-screen text:**
- Aegis Series-7 hydraulic control system
- 20 documents · 8 file types
- Born-digital PDF · Scanned PDF · HTML · Excel
- Word · PNG images (diagrams & screenshots) · JSON · PowerPoint

### `ch2_trust` (01:35.50 – 02:02.30, 26.80s) — `trust_tiers`
**Exact on-screen text:**
- Trust tier: how reliable a document is as a source
- Official manual (highest) · Engineering change notice
- Field notes · Irrelevant reference document (out of scope)
- Safety data sheet: out of scope — contributes 0 facts

## Chapter 3: How the knowledge base is built

### `ch3_title` (02:02.30 – 02:06.50, 4.20s) — `title_card`
**Exact on-screen text:**
- Chapter 3
- How the knowledge base is built

### `ch3_pipeline` (02:06.50 – 03:00.50, 54.00s) — `five_layers_pipeline`
**Exact on-screen text:**
- Built by deterministic rules, not by AI
- Same input always gives the same facts
- 20 Documents -> 321 Evidence segments -> 49 Components -> 266 Facts -> 5 Conflicts
- Evidence: one addressable passage, row, or diagram element with its location
- Claim: one typed fact with a revision scope and the rule that produced it

### `ch3_rules_vs_ocr` (03:00.50 – 03:22.40, 21.90s) — `rules_vs_ocr`
**Exact on-screen text:**
- How files are read
- Exact text & structure (Rules): Born-digital PDF, Word, Excel, HTML, JSON, PowerPoint
- Recorded with exact page, cell, slide, or JSON path
- Scans & screenshots: OCR (text-recognition model) + narrow repair rules

## Chapter 4: Reading hard files

### `ch4_title` (03:22.40 – 03:26.47, 4.07s) — `title_card`
**Exact on-screen text:**
- Chapter 4
- Reading hard files

### `ch4_ocr` (03:26.47 – 03:49.73, 23.27s) — `ocr_repair`
**Exact on-screen text:**
- Scanned PDF: OCR + narrow repair rules
- Raw OCR character error rate: 11.2%
- After narrow repair rules: 1.5%
- Raw OCR text is always kept alongside repaired text

### `ch4_diagram` (03:49.73 – 04:08.03, 18.30s) — `diagram_geometry`
**Exact on-screen text:**
- Diagrams are read as geometry
- Boxes = components  |  Lines = connections
- Line meaning comes from the legend colour
- A line crossing without touching a box = "not connected"

## Chapter 5: Names and identities

### `ch5_title` (04:08.03 – 04:12.20, 4.17s) — `title_card`
**Exact on-screen text:**
- Chapter 5
- Names and identities

### `ch5_names` (04:12.20 – 05:04.63, 52.43s) — `entity_resolution`
**Exact on-screen text:**
- Identifiers are NEVER fuzzy-matched
- Only case, spacing, and punctuation differences are matched
- "P.S.04-A" = PS-04A  (same ID, different punctuation)
- "Pressure XDCR" on wiring drawing = PS-04A  (drawing states it)
- PS-04 != PS-04A  (old sensor replaced by ECN-1042 — kept separate)
- PS-40 != PS-04  (different sensor in coolant loop — never merged)

## Chapter 6: Facts, revisions and trust

### `ch6_title` (05:04.63 – 05:09.43, 4.80s) — `title_card`
**Exact on-screen text:**
- Chapter 6
- Facts, revisions and trust

### `ch6_trust_clues` (05:09.43 – 05:26.10, 16.67s) — `trust_clues`
**Exact on-screen text:**
- Trust & status come from clues inside each document
- "Status: Released" · "superseded" · "not reviewed" · "uncontrolled copy"
- Trust ranks evidence — it never deletes it

### `ch6_revision_scope` (05:26.10 – 06:13.17, 47.07s) — `revision_scope_chart`
**Exact on-screen text:**
- Revision scope: which software or hardware version a fact applies to
- Before software revision 3.2: 180 bar
- From software revision 3.2: 200 bar (ECN-1042, operator manual, revision history)
- Update, NOT a conflict — both are true for their own revision
- Gap: ECN-1042 ties 200 bar to "Series-7 units manufactured after 2024"
- Older units upgraded to 3.2: not stated -> reported as a gap

## Chapter 7: Conflicts

### `ch7_title` (06:13.17 – 06:16.63, 3.47s) — `title_card`
**Exact on-screen text:**
- Chapter 7
- Conflicts

### `ch7_types` (06:16.63 – 06:44.13, 27.50s) — `conflict_types`
**Exact on-screen text:**
- Conflict: a recorded disagreement between claims (never deleted)
- Five conflict types in Aegis:
- 1. version-scoped  |  2. superseded source  |  3. observation deviation
- 4. reference mismatch  |  5. unresolved
- 4 of the 5 conflict records are reference mismatches
- (revision-history row cites a document revision not in the package)

### `ch7_field_reading` (06:44.13 – 07:12.97, 28.83s) — `field_reading_175`
**Exact on-screen text:**
- Field reading: about 175 bar (site notes)
- Read from a local gauge · No calibrated reference · No software revision
- Observation deviation — does NOT override a specification
- Legacy v1 manual: 180 bar (marked superseded)
- What would settle it: a calibrated measurement with software revision recorded

## Chapter 8: Asking a question: a full walkthrough

### `ch8_title` (07:12.97 – 07:17.93, 4.97s) — `title_card`
**Exact on-screen text:**
- Chapter 8
- Asking a question: a full walkthrough

### `ch8_ask_top` (07:17.93 – 07:57.40, 39.47s) — `ui_ask_top`
**Exact on-screen text:**
- Ask page — top to bottom
- Home: 20 Documents · 266 Extracted Claims · 49 Components · 5 Conflicts
- Question: What is the hydraulic system operating pressure?
- Result: 180 bar (before rev 3.2) -> 200 bar (from rev 3.2)
- Revision line · Notice box · Other recorded values · If you meant alarm limits · Related facts

### `ch8_ask_bottom` (07:57.40 – 08:41.07, 43.67s) — `ui_ask_bottom`
**Exact on-screen text:**
- Confidence: 99% (Confirmed specification)
- Fact confidence = extraction confidence x source trust
- Unresolved conflicts lower confidence · Differing field reading does NOT
- Revision chart · Tabs: Claims & Evidence (grouped) | Excluded / Not Used | Lookup Trace
- Right panel: Sources used + Original page preview

## Chapter 9: Verifying a source

### `ch9_title` (08:41.07 – 08:45.07, 4.00s) — `title_card`
**Exact on-screen text:**
- Chapter 9
- Verifying a source

### `ch9_pdf_scan` (08:45.07 – 09:03.60, 18.53s) — `ui_source_pdf_scan`
**Exact on-screen text:**
- Click any source to open the side panel
- Born-digital PDF: original page with cited area highlighted
- Scanned PDF: original scan image with cited area highlighted + OCR text
- Limitation: for long passages, the highlight marks where the passage starts

### `ch9_excel_diagram` (09:03.60 – 09:23.00, 19.40s) — `ui_source_excel_diagram`
**Exact on-screen text:**
- Structured & visual sources
- Excel rows, slides, JSON paths, Word paragraphs:
- Shown in their own layout, marked "Reconstructed from the file's content"
- Diagrams: original PNG with component boxes and legend-coloured lines

## Chapter 10: When the answer is "not found"

### `ch10_title` (09:23.00 – 09:27.20, 4.20s) — `title_card`
**Exact on-screen text:**
- Chapter 10
- When the answer is "not found"

### `ch10_not_found` (09:27.20 – 10:20.37, 53.17s) — `ui_not_found`
**Exact on-screen text:**
- Question: Can the system run on 3-phase 400V?
- Result: Not found in documents (not determinable)
- Confidence: 75% (how sure Aegis is that the information is truly absent)
- Related information found (does not answer the question):
- 480V disconnect · 480:120V control power (no 400V, phase count, or tolerance)
- Other not-determinable questions: max temp of PS-04A · calibration interval of voltage sensor · who approved ECN-1058 · MTBF of valve IV-21

## Chapter 11: The other pages

### `ch11_title` (10:20.37 – 10:24.03, 3.67s) — `title_card`
**Exact on-screen text:**
- Chapter 11
- The other pages

### `ch11_pages` (10:24.03 – 11:07.83, 43.80s) — `ui_other_pages`
**Exact on-screen text:**
- Documents (20): filter by file type, trust tier, or status
- Components (49): interactive ID resolver, link reasons, and "not the same as"
- Conflicts (5): What this means · All values recorded · Why some can't be compared
- Guide: plain-language reference for reading answers
- Ctrl+K: search everything across documents, components, and conflicts

## Chapter 12: Optional AI, privacy and export

### `ch12_title` (11:07.83 – 11:13.30, 5.47s) — `title_card`
**Exact on-screen text:**
- Chapter 12
- Optional AI, privacy and export

### `ch12_ai_export` (11:13.30 – 11:59.23, 45.93s) — `ui_ai_and_export`
**Exact on-screen text:**
- Optional AI rewording: OFF by default
- Never sees documents · Never writes facts · Shows "Interpreted as: ..."
- Providers: Free local model · Ollama · OpenAI-compatible API · Claude (keys stay in browser)
- Export: PDF (server-rendered A4 Evidence Report) · Word (.docx) · Markdown (.md) + Share link
- PDF & Word include numbered Sources used, Facts relied on, and highlighted source crops

## Chapter 13: How well does it work?

### `ch13_title` (11:59.23 – 12:03.33, 4.10s) — `title_card`
**Exact on-screen text:**
- Chapter 13
- How well does it work?

### `ch13_results` (12:03.33 – 12:57.20, 53.87s) — `results_scorecard`
**Exact on-screen text:**
- Evaluation Results (with honest caveats)
- 23 evaluation questions: 23/23 correct · 0 false statements · 100% locatable evidence
- All not-determinable questions correctly abstained
- CAVEAT: In-sample score — planner was built while looking at these 23 questions
- 15 reworded questions (never used for tuning): 11/15 without AI · 15/15 with AI reworder · 0 false statements
- CAVEAT: Small test — AI reworder ran only 4 times
- Entity resolution: 29 labelled pairs, 0 false merges | Diagrams: 21 hand-traced edges, precision 1.0, recall 1.0 | 28 key facts all found

## Chapter 14: Limits and what to check yourself

### `ch14_title` (12:57.20 – 13:01.87, 4.67s) — `title_card`
**Exact on-screen text:**
- Chapter 14
- Limits and what to check yourself

### `ch14_limits` (13:01.87 – 13:41.27, 39.40s) — `limits_and_checklist`
**Exact on-screen text:**
- Known limitations
- 1. Rules were written for this document set; a new document type needs new rules
- 2. Facts the rules miss will not be answered
- 3. Question wording outside 8 known shapes needs the AI reworder
- 4. Highlight marks where a long passage starts
- 5. Trust weights are a policy choice
- 6. Raster-diagram reading depends on this drawing style
- Reviewer checklist: Value · Revision scope · Conflicts & gaps · Confidence · Click source

## Chapter 15: Recap

### `ch15_title` (13:41.27 – 13:44.77, 3.50s) — `title_card`
**Exact on-screen text:**
- Chapter 15
- Recap

### `ch15_recap` (13:44.77 – 14:13.27, 28.50s) — `recap_endcard`
**Exact on-screen text:**
- Aegis: Three Promises
- 1. Every answer has a clickable source
- 2. Disagreements stay visible as conflicts
- 3. "Not found in documents" is allowed
- Where to click first: Start on Ask · Use Ctrl+K to search · Click any source to verify
- Fictional example data — Aegis Series-7 hydraulic control system
