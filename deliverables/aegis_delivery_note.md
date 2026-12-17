# Aegis Full Explainer — Delivery Note

## 1. Every Number Used & Its Source in FACTS YOU MAY USE

| Number used | Context in video | Source fact in prompt |
|---|---|---|
| **Series-7** | "Aegis Series-7 hydraulic control system" | **The data**: "Aegis Series-7 hydraulic control system" |
| **20** | 20 documents in the package | **The data**: "20 documents" |
| **8** | 8 file types; 8 known question shapes | **The data**: "8 file types"; **Limitations**: "eight known shapes" |
| **321** | 321 pieces of evidence | **The knowledge base**: "321 pieces of evidence" |
| **49** | 49 components | **The knowledge base**: "49 components" |
| **266** | 266 facts | **The knowledge base**: "266 facts" |
| **5** | 5 conflict records; 5 conflict types | **The knowledge base**: "5 conflict records"; **Conflict types**: five types listed |
| **11.2%** | Raw OCR character error rate on scanned page | **How files are read**: "fell from 11.2% to 1.5% after repair" |
| **1.5%** | Repaired OCR character error rate on scanned page | **How files are read**: "fell from 11.2% to 1.5% after repair" |
| **ECN-1042** | Engineering change notice identifier | **Names** / **Revision scope**: "ECN-1042" |
| **PS-04A / PS-04 / PS-40** | Sensor identifiers | **Names**: "PS-04A", "PS-04", "PS-40" |
| **3.2** | Software revision 3.2 | **Revision scope**: "before software revision 3.2 and 200 bar from 3.2" |
| **180 bar** | Operating pressure before rev 3.2 / legacy v1 manual | **Revision scope** / **The field reading**: "180 bar" |
| **200 bar** | Operating pressure from rev 3.2 | **Revision scope**: "200 bar from 3.2" |
| **2024** | "Series-7 units manufactured after 2024" | **Revision scope**: "manufactured after 2024" |
| **175 bar** | Site notes local gauge reading | **The field reading**: "about 175 bar" |
| **v1** | Legacy v1 manual | **The field reading**: "The legacy v1 manual" |
| **4** | 4 of the 5 conflict records are reference mismatches; AI ran 4 times | **Conflict types**: "Four of the five records"; **Results**: "AI ran only 4 times" |
| **3-phase / 400V** | Unanswerable power supply question | **Not found**: "The 3-phase 400V question" |
| **480V / 480:120V** | Related electrical facts found | **Not found**: "480V disconnect and 480:120V control power" |
| **ECN-1058** | Unanswerable approval question | **Not found**: "who approved ECN-1058" |
| **IV-21** | Valve identifier in MTBF question | **Not found**: "MTBF of valve IV-21" |
| **75%** | Absence confidence for "not found" | **Confidence**: "truly absent (75%)" |
| **99%** | Confidence score next to field-reading notice | **CHAPTERS AND SCENES (Ch. 8)**: "why 99% sits next to a field-reading notice" |
| **23 / 23** | 23 evaluation questions: 23/23 correct | **Results**: "23 evaluation questions: 23/23 correct" |
| **0** | 0 false statements; 0 false merges; 0 facts from out-of-scope SDS | **Results** / **Trust and status**: "0 false statements", "0 false merges", "no facts" |
| **100%** | 100% of claims have locatable evidence | **Results**: "100% of claims have locatable evidence" |
| **15 / 11/15 / 15/15** | 15 reworded questions: 11/15 without AI, 15/15 with AI | **Results**: "15 reworded questions... 11/15 without AI, 15/15 with the AI reworder" |
| **29** | 29 labelled entity pairs | **Results**: "29 labelled pairs, 0 false merges" |
| **21 / 1.0** | 21 hand-traced edges, precision and recall 1.0 | **Results**: "21 hand-traced edges, precision and recall 1.0" |
| **28** | 28 key facts all found | **Results**: "28 key facts all found" |
| **1920x1080 / 30 fps / 15 chapters** | Video format and chapter structure | **FORMAT** / **CHAPTERS AND SCENES** |

---

## 2. Project Updates Reflected in This Rework

- **`AskView.tsx`**: Added the Ask home corpus strip (`20 Documents`, `266 Extracted Claims`, `49 Components`, `5 Conflicts`), `Revision not stated` label, separate `If you meant alarm limits` and `Related facts` tables, grouped `Claims & Evidence`, and `RevisionRuler`.
- **`EntitiesView.tsx`**: Added the interactive component ID resolver (`P.S.04-A`, `PS40`, `hydraulic pack`, `IV21` chips) and plain-English link reasons.
- **`ConflictRecord.tsx` & `ConflictsView.tsx`**: Reflected the 5-part conflict breakdown (`What this means`, `All values recorded`, `How the values relate`, `Why some can't be compared`, `Technical detail`).
- **`aegis/report.py`**: Reflected the server-rendered A4 PyMuPDF PDF Evidence Report (`Evidence report`, numbered `Sources used`, `Facts relied on`, `Source evidence` with highlighted cropped page images, and `Page X of N` footers).

---

## 3. Details Left Out (per Accuracy Rule)

- **Exact document counts per file type or trust tier**: Only totals (`20 documents`, `8 file types`) are stated.
- **Exact numeric trust weights**: Only the formula (`extraction confidence x source trust`) and tier ranking are shown.
- **Exact text of the 8 supported question shapes**: Stated as "8 known shapes" without inventing template names.
