# API reference

The Python server (`python -m aegis serve`, default `http://127.0.0.1:8000`) exposes a read-only JSON API over the
knowledge base. An interactive OpenAPI reference is generated at **`/docs`**, and the schema is at `/openapi.json`.

All endpoints are `GET`. Errors return `{"detail": "..."}` with status 400 or 404.

## Questions

### `POST /api/ask` (used by the web app)

Body: `{ "q": "<question>", "llm": { "provider": "off" | "local" | "ollama" | "openai" | "anthropic" | "server",
"base_url"?, "model"?, "api_key"? } }`. The `llm` settings apply to this request only. The key is never stored or
logged, and it is sent in the body so it never appears in a URL. If the provider fails, the response is still the
document-only answer, with `llm.error` explaining why.

### `GET /api/ask` (shareable form)

| Param | Type | Default | Meaning |
|---|---|---|---|
| `q` | string | required | the question |
| `oss` | bool | `false` | let the server's configured AI provider (or the local model) reword wording the planner does not recognise |

Returns an **Answer**:

```jsonc
{
  "question": "…", "original_question": "…", "interpreted_as": "…",   // last two only when the LLM rewrote it
  "shape": "attribute",            // identity | provenance | topology | novelty | displayed_id | mapping | applicability | attribute
  "status": "answered_with_conflicts", // answered | answered_with_caveats | answered_with_conflicts | not_determinable | partially_answered
  "answer": "Current normal HPU discharge pressure: 200 bar …",
  "confidence": 0.99,              // for not_determinable: confidence that the information is absent
  "claims": [ Fact ],              // every fact the answer relies on
  "conflicts": [ { "conflict_id", "kind", "subject", "predicate", "resolution", "explanation" } ],
  "caveats": [ "…" ], "gaps": [ "…" ],
  "excluded": [ Passage ],         // retrieved but rejected (e.g. out-of-scope SDS)
  "related_not_answering": [ Passage ],
  "trace": [ { "tool": "get_claims", … } ],
  "llm": { "used": true, "accepted": true, "rewrite": "…", "backend": "llama.cpp:…", "seconds": 0.8 }
}
```

A **Fact**:

```jsonc
{
  "claim_id": "C0126", "statement": "On revisions prior to 3.2, normal discharge pressure was 180 bar …",
  "subject": "HPU", "predicate": "normal_operating_pressure", "value": 180, "unit": "bar",
  "scope": "software rev before 3.2",
  "scope_range": { "min": null, "max": "3.2", "known": true, "units": null },
  "kind": "spec",                  // spec | observation | statement | config | record | topology | mapping | absence | metadata | procedure
  "status": "historical",          // current | historical | superseded | unverified | planned
  "source": "operator_manual", "trust": 0.9, "extraction_confidence": 0.95, "confidence": 0.855,
  "method": "rule:value_scope", "qualifiers": { "measured_by": ["PS-04"] },
  "evidence": [ { "seg_id": "operator_manual#025", "doc_id": "operator_manual", "path": "manuals/operator_manual.pdf",
                  "locator": "page=1-2, section=5. Normal Operating Ranges", "bbox": [60, 700, 549.6, 713.9],
                  "method": "native_text", "quote": "…", "raw_ocr": null, "trust_tier": "controlled_doc" } ]
}
```

A **Passage**: `{ "doc_id", "locator", "quote", "reason", "score" }`.

### `POST /api/export` · `GET /api/export`

| Param | Type | Default | Meaning |
|---|---|---|---|
| `q` | string | required | the question |
| `format` | `pdf` \| `docx` \| `md` | `pdf` | report format. The PDF is rendered on the server (PyMuPDF), with page numbers |
| `oss` / `llm` | | | as for `/api/ask` (GET takes `oss`; POST takes `llm` in the body) |

Returns a downloadable **evidence report** (`Content-Disposition: attachment`). It contains:
- the question and the result;
- the answer;
- caveats, conflicts and gaps;
- a facts table (fact, statement, revision scope, type, source and trust);
- evidence quotes with file and location. In DOCX, cropped images of the source page are included, with the cited
  region highlighted (PDFs, scans, screenshots and drawings), in both PDF and DOCX;
- passages that were checked but rejected;
- a short method note.

## AI setup

| Endpoint | What it does |
|---|---|
| `GET /api/llm/status` | what is available on this server: llama.cpp installed, local model downloaded (and download progress), Ollama running and its models, the server's default provider (never its key), and whether AI settings are locked (`AEGIS_LLM_LOCK`) |
| `POST /api/llm/test` `{llm}` | sends one sample paraphrase through the provider and the planner → `{ok, backend, question, rewrite, seconds}` or `{ok: false, error}` |
| `POST /api/llm/models` `{llm}` | models the provider offers → `{ok, models}` |
| `POST /api/llm/download` | starts the local model download (about 1 GB); poll `/api/llm/status` for `local.download` progress |

See [AI_SETUP.md](AI_SETUP.md).

## Sources

### `GET /api/segment?id=<segment id>`

One evidence segment in context:

```jsonc
{
  "segment": { "seg_id", "kind", "text", "raw_text", "locator", "method", "confidence" },
  "doc": { "doc_id", "title", "doc_number", "revision", "path", "fmt", "trust_tier", "status" },
  "context": [ { "seg_id", "kind", "text", "locator", "focus": true } ],   // ±4 neighbouring segments
  "image": { "url": "/api/page.png?doc=…&page=1", "width": 935, "height": 1210, "page": 1, "pages": 2,
             "boxes": [[x0, y0, x1, y1]] }   // null for formats without pages (xlsx, docx, pptx, html, json)
}
```

`boxes` are in the pixel space of the image at `url`. The first box is the segment itself. For diagram edges, the two
connected nodes are added as further boxes.

### `GET /api/page.png?doc=<doc_id>&page=<n>`

The rendered source page: a PDF page (110 dpi), a scanned page, or the PNG itself.

## Browsing

| Endpoint | Returns |
|---|---|
| `GET /api/meta` | counts (documents, segments, entities, facts, conflicts), KB build time, software revisions (with `planned`), the document register |
| `GET /api/documents` | the document register: `doc_id`, `title`, `doc_number`, `revision`, `fmt`, `path`, `doc_class`, `trust_tier`, `trust`, `status`, `normative`, `scope`, `segments`, `facts`, `reason` |
| `GET /api/document?id=` | one document plus `classification_reasons`, `ingest` stats (OCR confidence, skew, page modes), `pages`, `segments_list`, `claims` |
| `GET /api/entities` | entity list: `entity_id`, `etype`, `name`, `registered`, `aliases`, `facts`, `part_of`, `distinct` |
| `GET /api/entity?s=` | `resolution` (matches with the alias rule used, normalised key, near-miss IDs that were *not* merged) and `entities` (aliases with rule, evidence and confidence; `distinct_from`; `mentioned_in`; all facts) |
| `GET /api/conflicts` | conflict records with their member facts |

## Examples

```bash
curl "http://127.0.0.1:8000/api/ask?q=Is%20PS-04%20the%20same%20as%20PS-40%3F"
curl "http://127.0.0.1:8000/api/entity?s=P.S.04-A"
curl -OJ "http://127.0.0.1:8000/api/export?q=What%20must%20be%20true%20before%20starting%20the%20HPU%3F&format=docx"
```
