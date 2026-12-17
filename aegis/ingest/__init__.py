"""Format dispatch + document classification."""
from __future__ import annotations

import re
from pathlib import Path

from ..config import TRUST_TIERS
from ..model import Document, RevScope
from ..scope import parse_scope
from .common import extend_vocab

FORMAT_BY_EXT = {".pdf": "pdf", ".html": "html", ".htm": "html", ".xlsx": "xlsx", ".docx": "docx",
                 ".pptx": "pptx", ".png": "png", ".json": "json"}


def ingest_file(path: Path, rel: str):
    ext = path.suffix.lower()
    doc_id = path.stem
    fmt = FORMAT_BY_EXT.get(ext)
    if fmt == "pdf":
        from .pdf import ingest_pdf
        segs, info = ingest_pdf(path, doc_id)
        if "ocr" in info.get("page_modes", []):
            fmt = "pdf-scanned"
    elif fmt == "html":
        from .office import ingest_html
        segs, info = ingest_html(path, doc_id)
    elif fmt == "xlsx":
        from .office import ingest_xlsx
        segs, info = ingest_xlsx(path, doc_id)
    elif fmt == "docx":
        from .office import ingest_docx
        segs, info = ingest_docx(path, doc_id)
    elif fmt == "pptx":
        from .office import ingest_pptx
        segs, info = ingest_pptx(path, doc_id)
    elif fmt == "json":
        from .office import ingest_json
        segs, info = ingest_json(path, doc_id)
    elif fmt == "png":
        from .image import ingest_image
        segs, info = ingest_image(path, doc_id)
    else:
        raise ValueError(f"unsupported format: {path}")
    segs = [s for s in segs if s.kind != "merged_continuation"]
    doc = Document(doc_id=doc_id, path=rel, fmt=fmt)
    doc.ingest = {k: v for k, v in info.items()}
    doc.ingest["segments"] = len(segs)
    doc.ingest["methods"] = sorted({s.method for s in segs})
    classify(doc, segs)
    if fmt in ("pdf", "html", "docx", "pptx", "xlsx"):
        extend_vocab(s.text for s in segs)
    return doc, segs


# --------------------------------------------------------------------------- classification
def _first(pattern, text, flags=0, group=1):
    m = re.search(pattern, text, flags)
    return m.group(group) if m else None


def classify(doc: Document, segs):
    """Decide doc_class / trust tier / status / doc-level scope from *content signals*.
    Each decision appends a human-readable reason (shown in provenance and the README)."""
    full = " \n".join([s.text for s in segs] + [str(doc.ingest.get("running_headers", ""))]
                      + [str(doc.ingest.get("title") or "")])
    R = doc.classification_reasons
    # identity comes from the document's own title block / running header, never from body text
    ident = " \n".join([s.text for s in segs if s.kind in ("heading", "kv", "metadata", "banner")]
                        + [s.text for s in segs[:8] if s.kind == "paragraph"]
                        + [str(doc.ingest.get("running_headers", "")), str(doc.ingest.get("title") or "")])
    doc.doc_number = _first(r"\b(AEG-[A-Z]{2,3}-[A-Z]?\d{2,3}|ECN-\d{4}|HF32-SDS-\d+)\b", ident)
    doc.revision = _first(r"\bRev(?:ision)?\.?\s+(\d+)\b(?!\.\d)", ident)
    heads = [s.text for s in segs if s.kind == "heading"]
    running = [h for h in doc.ingest.get("running_headers", []) if "\u2014" in h]
    doc.title = doc.ingest.get("title") or (running[0] if running else (
        " \u2014 ".join(heads[:2]) if len(heads) > 1 and len(heads[0]) < 50 else (heads[0] if heads else doc.doc_id)))
    low = full.lower()

    def tier(name, reason, **kw):
        doc.trust_tier = name
        doc.trust = TRUST_TIERS[name][0]
        R.append(reason)
        for k, v in kw.items():
            setattr(doc, k, v)

    if "safety data sheet" in low and "does not describe the operation" in low:
        tier("out_of_scope", "Self-describes as an SDS for a fluid product that 'does not describe the operation, "
             "maintenance, alarms, or electronic control behavior' of equipment", doc_class="sds",
             status="out_of_scope", normative=False)
    elif re.search(r"engineering change notice", low) and re.search(r"status:?\s*released", low):
        tier("change_notice", "Engineering Change Notice with 'Status: Released'", doc_class="change_notice")
        doc.doc_number = _first(r"(ECN-\d{4})", full)
    elif "not reviewed" in low or "notebook" in low:
        tier("unreviewed_field_note", "Self-declared 'typed up from notebook, not reviewed'; no date or revision",
             doc_class="field_notes", status="unreviewed", normative=False)
    elif "uncontrolled copy" in low:
        tier("uncontrolled_record", "Marked 'uncontrolled copy' (scanned from field service binder)",
             doc_class="calibration_record", status="uncontrolled", normative=False)
    elif re.search(r"\(superseded\)|supersedes most of this content|legacy", low) and doc.fmt == "html":
        tier("superseded", "Banner/meta: 'Revision 1 (superseded)', legacy CMS export", doc_class="manual",
             status="superseded")
    elif "training" in low and ("memory aid" in low or "not a replacement" in low):
        tier("derivative", "Training excerpt; states it is 'a quick memory aid only, not a replacement procedure'",
             doc_class="training", normative=False)
    elif doc.fmt == "json" and "export_metadata" in low:
        tier("machine_config", "Machine configuration export (export_metadata present)", doc_class="config_export",
             normative=False)
    elif doc.fmt == "png" and doc.ingest.get("image_type") == "hmi_screenshot":
        tier("hmi_observation", "Dark-background HMI screen capture; values are live readings",
             doc_class="hmi_screenshot", normative=False)
    elif "glossary" in low and ("not guaranteed to be updated" in low or "does not yet include" in low):
        tier("controlled_incomplete", "Controlled glossary that states it is not kept in sync with ECNs and is "
             "missing known terms", doc_class="glossary")
    elif doc.fmt == "xlsx":
        kind = "revision_history" if "software revision" in low else "component_register"
        tier("controlled_doc", f"Structured reference workbook ({kind})", doc_class=kind)
    elif re.search(r"schematic|wiring diagram", (doc.title or "").lower() + " " + low[:400]):
        tier("controlled_doc", "Controlled drawing (AEG-DWG number)", doc_class="drawing")
        doc.doc_number = _first(r"(AEG-DWG-[A-Z]\d{2})", full) or doc.doc_number
    else:
        tier("controlled_doc", "Revision-numbered controlled document", doc_class="manual"
             if "manual" in (doc.title or "").lower() else "reference")

    # document-level applicability (scope)
    sc = None
    for s in segs[:12]:
        if re.search(r"applies to software", s.text, re.I) or re.search(r"^Effective:", s.text):
            sc = parse_scope(s.text)
            if sc and sc.known:
                R.append(f"Document scope from '{s.text[:90]}'")
                break
    if doc.doc_class in ("hmi_screenshot", "config_export"):
        fw = _first(r"(?:firmware[_ ]version\s*=?\s*\"?|Firmware Rev\.?:\s*|SW REV:\s*)(\d+\.\d+(?:\.\d+)?)", full)
        if fw:
            doc.ingest["observed_firmware"] = fw
            R.append(f"Captured from a unit running firmware {fw}")
    doc.scope = sc if (sc and sc.known) else RevScope(known=False, text="no document-level applicability statement")
