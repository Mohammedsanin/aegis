"""Evidence reports: turn one structured answer into a document someone can file, send or audit.

Formats: DOCX (python-docx) and PDF (PyMuPDF Story, rendered on the server so it works in any
browser, including embedded ones without a print preview), both with cropped source images and the
cited region highlighted; and Markdown. Both are rendered only from the answer object, i.e. from KB claims and evidence.
"""
from __future__ import annotations

import io
import time

from .render import _first_page, bbox_in_image, has_pages, highlighted_crop

STATUS_LABEL = {"answered": "Answered", "answered_with_caveats": "Answered with caveats",
                "answered_with_conflicts": "Answered — sources conflict", "not_determinable": "Not stated in the documents",
                "partially_answered": "Partially answered"}
TIER_LABEL = {"change_notice": "Change notice", "controlled_doc": "Controlled", "controlled_incomplete": "Controlled (partial)",
              "machine_config": "Machine export", "hmi_observation": "HMI observation",
              "uncontrolled_record": "Uncontrolled record", "derivative": "Training", "superseded": "Superseded",
              "unreviewed_field_note": "Field notes", "out_of_scope": "Out of scope"}


def _doc_label(kb, doc_id):
    d = kb.docs.get(doc_id)
    if not d:
        return doc_id
    n = d.doc_number or d.path.split("/")[-1]
    return n + (f" Rev {d.revision}" if d.revision and not str(n).startswith("ECN") else "")


def _notes(a):
    out = []
    for c in a.get("caveats", []):
        out.append(("Caveat", c))
    for x in a.get("conflicts", []):
        out.append(("Conflict", f"{x['resolution']} ({x['kind'].replace('_', ' ')})"))
    for g in a.get("gaps", []):
        out.append(("Not stated", g))
    return out


def _llm_note(a):
    b = (a.get("llm") or {}).get("backend") or "an AI model"
    return f"reworded by {b}; facts come only from the documents"


def _clean_answer(a):
    t = a["answer"]
    if t.startswith("(Interpreted as:"):
        t = t.split(") ", 1)[1]
    return t


# =============================================================================== markdown
def to_markdown(kb, a: dict) -> str:
    built = kb.raw["meta"]["built"]
    L = ["# Evidence report", "",
         f"*Aegis Series-7 HCS documentation · generated {time.strftime('%Y-%m-%d %H:%M')} · knowledge base built {built}*",
         "", "## Question", "", f"> {a.get('original_question') or a['question']}", ""]
    if a.get("interpreted_as"):
        L += [f"Interpreted as: *{a['interpreted_as']}* ({_llm_note(a)})", ""]
    L += [f"**Result:** {STATUS_LABEL.get(a['status'], a['status'])} · **confidence** {round(a['confidence'] * 100)}%", "",
          "## Answer", "", _clean_answer(a), ""]
    notes = _notes(a)
    if notes:
        L += ["## Caveats, conflicts and gaps", ""] + [f"- **{k}:** {v}" for k, v in notes] + [""]
    if a["claims"]:
        L += ["## Facts relied on", "", "| Fact | Statement | Applies to | Type | Source | Location |",
              "|---|---|---|---|---|---|"]
        for c in a["claims"]:
            ev = c["evidence"][0] if c["evidence"] else {}
            L.append(f"| {c['claim_id']} | {c['statement'][:140].replace('|', '/')} | {c['scope']} | "
                     f"{c['kind']}/{c['status']} | {_doc_label(kb, c['source'])} | {ev.get('locator', '')} |")
        L += ["", "## Evidence", ""]
        for c in a["claims"]:
            for e in c["evidence"][:2]:
                L += [f"**{c['claim_id']}** · `{e['path']}` › {e['locator']} · {e['method']}", "",
                      f"> {e['quote']}", ""]
                if e.get("raw_ocr"):
                    L += [f"Raw OCR: `{e['raw_ocr']}`", ""]
    ex = (a.get("excluded") or []) + (a.get("related_not_answering") or [])
    if ex:
        L += ["## Checked but not used", ""] + [f"- `{e['doc_id']}` › {e['locator']}: {e['reason']} — \"{e['quote'][:120]}\""
                                                for e in ex] + [""]
    L += ["## How this answer was produced", "",
          f"Question type: {a['shape']}. {len(a.get('trace', []))} knowledge-base lookups. The answer is assembled only from "
          f"facts extracted from the {len(kb.docs)} source files ({len(kb.claims)} facts in the knowledge base); every fact "
          "above lists the file and location it was extracted from, and the extraction method.", ""]
    return "\n".join(L)


# =============================================================================== docx
def to_docx(kb, a: dict) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    INK, GRAPHITE, AMBER, OXIDE, TEAL = (RGBColor(0x13, 0x20, 0x29), RGBColor(0x5A, 0x66, 0x70),
                                         RGBColor(0xB8, 0x72, 0x00), RGBColor(0xB3, 0x36, 0x1F),
                                         RGBColor(0x17, 0x76, 0x6A))
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin = sec.bottom_margin = Cm(1.8)
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10.5)
    st.font.color.rgb = INK
    for name, size in (("Heading 1", 15), ("Heading 2", 12)):
        h = doc.styles[name]
        h.font.name = "Calibri"
        h.font.size = Pt(size)
        h.font.bold = True
        h.font.color.rgb = INK

    def shade(cell, hexcolor):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), hexcolor)
        tcPr.append(shd)

    def para(text="", size=None, color=None, bold=False, italic=False, space_after=4, font=None):
        p = doc.add_paragraph()
        r = p.add_run(text)
        r.bold, r.italic = bold, italic
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = color
        if font:
            r.font.name = font
        p.paragraph_format.space_after = Pt(space_after)
        return p

    # ---- title block
    t = doc.add_table(rows=1, cols=2)
    t.style = "Table Grid"
    c0, c1 = t.rows[0].cells
    c0.width, c1.width = Cm(11.5), Cm(5.5)
    p = c0.paragraphs[0]
    r = p.add_run("EVIDENCE REPORT")
    r.bold = True
    r.font.size = Pt(18)
    p2 = c0.add_paragraph()
    r2 = p2.add_run("Aegis Series-7 Hydraulic Control System — documentation query")
    r2.font.size = Pt(9.5)
    r2.font.color.rgb = GRAPHITE
    meta = [("Generated", time.strftime("%Y-%m-%d %H:%M")), ("Knowledge base", kb.raw["meta"]["built"]),
            ("Sources", f"{len(kb.docs)} files · {len(kb.claims)} facts")]
    c1.paragraphs[0].text = ""
    for i, (k, v) in enumerate(meta):
        pp = c1.paragraphs[0] if i == 0 else c1.add_paragraph()
        rk = pp.add_run(k.upper() + "  ")
        rk.font.size = Pt(7.5)
        rk.font.color.rgb = GRAPHITE
        rk.bold = True
        rv = pp.add_run(v)
        rv.font.size = Pt(9)
        pp.paragraph_format.space_after = Pt(1)
    doc.add_paragraph()

    # ---- question + result
    doc.add_heading("Question", level=2)
    para(a.get("original_question") or a["question"], size=12, italic=True)
    if a.get("interpreted_as"):
        para(f"Interpreted as: {a['interpreted_as']} — {_llm_note(a)}.",
             size=9, color=GRAPHITE)
    colour = {"answered": TEAL, "not_determinable": GRAPHITE, "answered_with_conflicts": OXIDE}.get(a["status"], AMBER)
    p = doc.add_paragraph()
    r = p.add_run(STATUS_LABEL.get(a["status"], a["status"]).upper())
    r.bold = True
    r.font.color.rgb = colour
    r.font.size = Pt(10)
    r2 = p.add_run(f"     Confidence {round(a['confidence'] * 100)}%" +
                   ("  (confidence that the information is absent)" if a["status"] == "not_determinable" else ""))
    r2.font.color.rgb = GRAPHITE
    r2.font.size = Pt(9.5)

    doc.add_heading("Answer", level=2)
    para(_clean_answer(a), size=11, space_after=8)

    notes = _notes(a)
    if notes:
        doc.add_heading("Caveats, conflicts and gaps", level=2)
        nt = doc.add_table(rows=0, cols=2)
        nt.style = "Table Grid"
        for k, v in notes:
            row = nt.add_row().cells
            row[0].width, row[1].width = Cm(2.6), Cm(14.4)
            rr = row[0].paragraphs[0].add_run(k.upper())
            rr.bold = True
            rr.font.size = Pt(8.5)
            rr.font.color.rgb = OXIDE if k == "Conflict" else (AMBER if k == "Caveat" else GRAPHITE)
            row[1].paragraphs[0].add_run(v).font.size = Pt(9.5)
            shade(row[0], {"Conflict": "F8E6E2", "Caveat": "FBF1DE"}.get(k, "F1F3F5"))
        doc.add_paragraph()

    # ---- facts table
    if a["claims"]:
        doc.add_heading("Facts relied on", level=2)
        ft = doc.add_table(rows=1, cols=5)
        ft.style = "Table Grid"
        hdr = ["Fact", "Statement", "Applies to", "Type", "Source (trust)"]
        widths = [Cm(1.5), Cm(7.6), Cm(3.2), Cm(2.2), Cm(2.5)]
        for i, h in enumerate(hdr):
            cell = ft.rows[0].cells[i]
            cell.width = widths[i]
            rr = cell.paragraphs[0].add_run(h.upper())
            rr.bold = True
            rr.font.size = Pt(8)
            rr.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            shade(cell, "132029")
        for c in a["claims"]:
            row = ft.add_row().cells
            vals = [c["claim_id"], c["statement"][:220], c["scope"], f"{c['kind']} / {c['status']}",
                    f"{_doc_label(kb, c['source'])} ({TIER_LABEL.get(kb.docs[c['source']].trust_tier, '')})"]
            for i, v in enumerate(vals):
                row[i].width = widths[i]
                rr = row[i].paragraphs[0].add_run(v)
                rr.font.size = Pt(8.5)
                if i == 0:
                    rr.font.name = "Consolas"
        doc.add_paragraph()

        # ---- evidence with source images
        doc.add_heading("Evidence", level=2)
        para("Each fact traced to its source file and location. Where the source has pages (PDFs, scans, screenshots, "
             "drawings), the cited region is shown highlighted.", size=9, color=GRAPHITE)
        images_left = 10
        seen_imgs = set()
        for c in a["claims"][:20]:
            p = doc.add_paragraph()
            r = p.add_run(f"{c['claim_id']}  ")
            r.bold = True
            r.font.name = "Consolas"
            r.font.size = Pt(9)
            p.add_run(c["statement"][:240]).font.size = Pt(10)
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(2)
            for e in c["evidence"][:1]:
                q = para(f"“{e['quote']}”", size=9.5, italic=True, space_after=1)
                q.paragraph_format.left_indent = Cm(0.6)
                loc = para(f"{e['path']} › {e['locator']} · extracted by {e['method']}", size=8, color=GRAPHITE,
                           font="Consolas", space_after=3)
                loc.paragraph_format.left_indent = Cm(0.6)
                if e.get("raw_ocr"):
                    o = para(f"Raw OCR: {e['raw_ocr']}", size=8, color=GRAPHITE, font="Consolas", space_after=3)
                    o.paragraph_format.left_indent = Cm(0.6)
                seg = kb.segs.get(e["seg_id"])
                d = kb.docs.get(e["doc_id"])
                if seg and d and has_pages(d.fmt) and images_left > 0 and e["seg_id"] not in seen_imgs:
                    boxes = [bbox_in_image(d.fmt, seg.loc.get("bbox"))]
                    try:
                        png = highlighted_crop(d.path, d.fmt, _first_page(seg.loc.get("page")), boxes)
                    except Exception:
                        png = None
                    if png:
                        doc.add_picture(io.BytesIO(png), width=Cm(13.5))
                        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
                        images_left -= 1
                        seen_imgs.add(e["seg_id"])

    ex = (a.get("excluded") or []) + (a.get("related_not_answering") or [])
    if ex:
        doc.add_heading("Checked but not used", level=2)
        for e in ex:
            p = doc.add_paragraph(style="List Bullet")
            r = p.add_run(f"{_doc_label(kb, e['doc_id'])} › {e['locator']}: ")
            r.bold = True
            r.font.size = Pt(9)
            p.add_run(f"{e['reason']}. “{e['quote'][:140]}”").font.size = Pt(9)

    doc.add_heading("How this answer was produced", level=2)
    para(f"Question type: {a['shape']}; {len(a.get('trace', []))} knowledge-base lookups. The answer is assembled only "
         f"from facts extracted from the {len(kb.docs)} source files of the documentation package. Facts carry the "
         "software revisions they apply to, the trust level of their source, and the extraction method. Disagreements "
         "between sources are reported, not resolved by picking one value. Where the documents say nothing, the report "
         "says so.", size=9, color=GRAPHITE)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# =============================================================================== pdf
_PDF_CSS = """
* { font-family: sans-serif; box-sizing: border-box; }
body { font-size: 9.5pt; color: #0f172a; line-height: 1.45; }
h1 { font-size: 18pt; margin: 0 0 2pt 0; font-weight: bold; color: #0f172a; }
h2 {
  font-size: 11pt; margin: 14pt 0 6pt 0; font-weight: bold; color: #1e293b;
  border-bottom: 0.75pt solid #cbd5e1; padding-bottom: 3pt;
  page-break-after: avoid; break-after: avoid;
}
.hdr-box {
  border: 0.75pt solid #cbd5e1; border-left: 3pt solid #4338ca;
  background-color: #f8fafc; padding: 10pt 12pt; margin-bottom: 10pt;
}
.sub { color: #475569; font-size: 8.2pt; margin: 0; }
.q-box {
  border: 0.75pt solid #e2e8f0; background-color: #ffffff;
  padding: 8pt 10pt; margin: 4pt 0 8pt 0;
  page-break-inside: avoid; break-inside: avoid;
}
.q { font-size: 11.5pt; font-style: italic; margin: 0; color: #0f172a; }
.status-row { margin: 4pt 0 8pt 0; font-size: 9pt; }
.status { font-weight: bold; font-size: 9pt; padding: 2pt 6pt; }
.ok { color: #047857; background-color: #ecfdf5; }
.warn { color: #b45309; background-color: #fffbeb; }
.bad { color: #b91c1c; background-color: #fef2f2; }
.muted-bg { color: #475569; background-color: #f1f5f9; }
.muted { color: #64748b; }
.answer { font-size: 10pt; margin: 2pt 0 6pt 0; color: #0f172a; line-height: 1.5; }

.note-box {
  border: 0.75pt solid #e2e8f0; border-left: 3pt solid #64748b;
  background-color: #f8fafc; padding: 7pt 9pt; margin: 0 0 6pt 0;
  page-break-inside: avoid; break-inside: avoid;
}
.note-conflict { border-left-color: #b91c1c; background-color: #fef2f2; }
.note-caveat { border-left-color: #b45309; background-color: #fffbeb; }
.note-lbl { font-weight: bold; font-size: 7.5pt; letter-spacing: 0.3pt; margin-bottom: 2pt; }
.note-conflict .note-lbl { color: #b91c1c; }
.note-caveat .note-lbl { color: #b45309; }
.note-gap .note-lbl { color: #475569; }
.note-body { font-size: 8.8pt; margin: 0; color: #1e293b; }

.src-list-row {
  border: 0.6pt solid #e2e8f0; background-color: #ffffff;
  padding: 5pt 8pt; margin: 0 0 4pt 0; font-size: 8.5pt;
  page-break-inside: avoid; break-inside: avoid;
}
.src-num {
  font-family: monospace; font-weight: bold; font-size: 8.5pt;
  color: #4338ca; background-color: #eef2ff; padding: 1pt 4pt;
}
.fact-row {
  border: 0.6pt solid #e2e8f0; background-color: #ffffff;
  padding: 6pt 8pt; margin: 0 0 4pt 0; font-size: 8.5pt;
  page-break-inside: avoid; break-inside: avoid;
}
.fact-top { margin-bottom: 2pt; }
.fact-stmt { font-size: 9pt; color: #0f172a; margin: 0 0 3pt 0; font-weight: bold; }
.fact-meta { font-size: 7.8pt; color: #475569; margin: 0; }

.ev-tbl { width: 100%; border-collapse: collapse; margin: 0 0 10pt 0; }
.ev-tr { page-break-inside: avoid; break-inside: avoid; }
.ev-card {
  border: 0.8pt solid #cbd5e1; border-top: 2.5pt solid #4338ca;
  background-color: #ffffff; padding: 8pt 10pt;
}
.ev-head {
  border-bottom: 0.5pt solid #e2e8f0; padding-bottom: 4pt; margin-bottom: 5pt;
  font-size: 8.5pt;
}
.ev-claim { font-size: 9.5pt; font-weight: bold; color: #0f172a; margin: 0 0 4pt 0; }
.ev-loc { font-size: 8pt; color: #475569; margin: 0 0 5pt 0; }
.ev-quote {
  border-left: 2.5pt solid #d97706;
  padding: 3pt 8pt; margin: 0 0 6pt 0; font-style: italic; font-size: 8.8pt; color: #1e293b;
}
.ev-ocr {
  font-family: monospace; font-size: 7.8pt; color: #334155;
  border: 0.5pt solid #cbd5e1; padding: 4pt 6pt; margin: 0 0 6pt 0;
}
.ev-img { text-align: center; margin: 4pt 0 0 0; border: 0.6pt solid #e2e8f0; padding: 4pt; }
.mono { font-family: monospace; font-size: 8pt; }
"""


_METHOD_LABELS = {
    "native_text": "Native PDF text",
    "pdf_table": "PDF table",
    "ocr": "OCR (scanned/image)",
    "office_xml": "Office document",
    "dom": "HTML document",
    "json": "JSON export",
    "vector_diagram": "Vector diagram",
}


def _readable_locator(loc: str) -> str:
    if not loc:
        return ""
    parts = {}
    for seg in loc.split(","):
        if "=" in seg:
            k, v = seg.split("=", 1)
            parts[k.strip()] = v.strip()
    out = []
    if "page" in parts:
        out.append(f"Page {parts['page']}")
    if "section" in parts:
        out.append(f"Section {parts['section']}")
    if "sheet" in parts:
        out.append(f"{parts['sheet']} sheet")
    if "row" in parts:
        out.append(f"row {parts['row']}")
    elif "cell" in parts:
        out.append(f"cells {parts['cell']}")
    if "slide" in parts:
        out.append(f"Slide {parts['slide']}")
    if "json_path" in parts:
        out.append(parts["json_path"])
    return ", ".join(out) if out else loc


def _readable_claim_type(c: dict) -> str:
    k, s = c.get("kind", ""), c.get("status", "")
    if k == "observation":
        return "Observation"
    if k == "statement":
        return "Documented statement"
    if s == "superseded":
        return "Superseded specification"
    if s == "historical":
        return "Earlier revision"
    if s == "current":
        return "Current specification"
    return f"{k} / {s}".strip(" /")


def _esc(s) -> str:
    import html
    return html.escape(str(s if s is not None else ""))


def to_pdf(kb, a: dict) -> bytes:
    import fitz   # PyMuPDF

    archive = fitz.Archive()
    tone = {"answered": "ok", "not_determinable": "muted-bg", "answered_with_conflicts": "bad"}.get(a["status"], "warn")

    # Build ordered 1-based source numbering matching the UI Sources table
    source_nums: dict[str, int] = {}
    source_counts: dict[str, int] = {}
    for c in a.get("claims", []):
        sid = c["source"]
        if sid not in source_nums:
            source_nums[sid] = len(source_nums) + 1
            source_counts[sid] = 0
        source_counts[sid] += 1

    H = [
        "<div class='hdr-box'>"
        "<h1>Evidence report</h1>"
        f"<p class='sub'>Aegis Series-7 Hydraulic Control System · Generated {time.strftime('%Y-%m-%d %H:%M')} · "
        f"Knowledge base {_esc(kb.raw['meta']['built'])} ({len(kb.docs)} files, {len(kb.claims)} facts)</p>"
        "</div>",
        "<h2>Question</h2>",
        f"<div class='q-box'><p class='q'>{_esc(a.get('original_question') or a['question'])}</p></div>",
    ]
    if a.get("interpreted_as"):
        H.append(f"<p class='sub' style='margin-bottom:6pt;'>Interpreted as: <i>{_esc(a['interpreted_as'])}</i> — {_esc(_llm_note(a))}.</p>")
    conf = f"Confidence {round(a['confidence'] * 100)}%" + (
        " (that the information is absent)" if a["status"] == "not_determinable" else "")
    H.append(
        f"<p class='status-row'><span class='status {tone}'>{_esc(STATUS_LABEL.get(a['status'], a['status']).upper())}</span>"
        f" &#160; <span class='muted'>{conf}</span></p>"
    )
    H += ["<h2>Answer</h2>", f"<p class='answer'>{_esc(_clean_answer(a))}</p>"]

    notes = _notes(a)
    if notes:
        H.append("<h2>Caveats, conflicts and gaps</h2>")
        for k, v in notes:
            cls = {"Conflict": "note-conflict", "Caveat": "note-caveat"}.get(k, "note-gap")
            H.append(
                f"<div class='note-box {cls}'>"
                f"<div class='note-lbl'>{_esc(k.upper())}</div>"
                f"<p class='note-body'>{_esc(v)}</p>"
                "</div>"
            )

    if source_nums:
        H.append("<h2>Sources used</h2>")
        for sid, num in source_nums.items():
            d = kb.docs.get(sid)
            title = (d.title if d and getattr(d, "title", None) else None) or _doc_label(kb, sid)
            fname = d.path.split("/")[-1] if d else sid
            tier = TIER_LABEL.get(d.trust_tier, "") if d else ""
            rev = f"Rev {d.revision}" if d and d.revision else "Revision not stated"
            cnt = source_counts[sid]
            H.append(
                "<div class='src-list-row'>"
                f"<span class='src-num'>Source {num}</span> &#160; "
                f"<b>{_esc(title)}</b> &#160; <span class='muted'>({_esc(fname)} · {_esc(rev)} · {_esc(tier)} · {cnt} claim{'s' if cnt != 1 else ''})</span>"
                "</div>"
            )

    if a["claims"]:
        H.append("<h2 style='page-break-before: always;'>Facts relied on</h2>")
        for c in a["claims"]:
            snum = source_nums.get(c["source"], "?")
            d = kb.docs.get(c["source"])
            title = (d.title if d and getattr(d, "title", None) else None) or _doc_label(kb, c["source"])
            tier = TIER_LABEL.get(d.trust_tier, "") if d else ""
            scope = c["scope"] if c.get("scope") and c["scope"] != "applicability not stated" else "Revision not stated"
            H.append(
                "<table class='ev-tbl' style='margin-bottom:4pt;'><tr class='ev-tr'><td class='fact-row'>"
                f"<div class='fact-top'><span class='src-num'>Source {snum}</span> &#160; "
                f"<b>{_esc(title)}</b> <span class='muted'>({_esc(tier)})</span> &#160;·&#160; "
                f"<span class='mono muted'>{_esc(c['claim_id'])}</span></div>"
                f"<p class='fact-stmt'>{_esc(c['statement'][:240])}</p>"
                f"<p class='fact-meta'><b>Applies to:</b> {_esc(scope)} &#160;·&#160; <b>Type:</b> {_esc(_readable_claim_type(c))}</p>"
                "</td></tr></table>"
            )

        H.append(
            "<h2>Source evidence</h2>"
            "<p class='sub' style='margin-bottom:8pt;'>Each claim boxed with its numbered source document, exact location, "
            "quoted passage, and highlighted region from the original page.</p>"
        )
        images_left, seen = 10, set()
        for c in a["claims"][:20]:
            snum = source_nums.get(c["source"], "?")
            d_claim = kb.docs.get(c["source"])
            doc_title = (d_claim.title if d_claim and getattr(d_claim, "title", None) else None) or _doc_label(kb, c["source"])
            tier = TIER_LABEL.get(d_claim.trust_tier, "") if d_claim else ""

            ev_html = [
                "<table class='ev-tbl'><tr class='ev-tr'><td class='ev-card'>",
                f"<div class='ev-head'><span class='src-num'>Source {snum}</span> &#160; "
                f"<b>{_esc(doc_title)}</b> <span class='muted'>· {_esc(tier)} · Claim {_esc(c['claim_id'])}</span></div>",
                f"<p class='ev-claim'>{_esc(c['statement'][:240])}</p>",
            ]
            for e in c["evidence"][:1]:
                loc_str = _readable_locator(e.get("locator", ""))
                method_str = _METHOD_LABELS.get(e.get("method", ""), e.get("method", ""))
                ev_html.append(
                    f"<p class='ev-loc'><b>Location:</b> {_esc(loc_str)} &#160;·&#160; "
                    f"<b>File:</b> <span class='mono'>{_esc(e['path'])}</span> &#160;·&#160; {_esc(method_str)}</p>"
                )
                ev_html.append(f"<div class='ev-quote'>&#8220;{_esc(e['quote'])}&#8221;</div>")
                if e.get("raw_ocr"):
                    ev_html.append(f"<div class='ev-ocr'>Raw OCR: {_esc(e['raw_ocr'])}</div>")
                seg, d = kb.segs.get(e["seg_id"]), kb.docs.get(e["doc_id"])
                if seg and d and has_pages(d.fmt) and images_left > 0 and e["seg_id"] not in seen:
                    try:
                        png = highlighted_crop(d.path, d.fmt, _first_page(seg.loc.get("page")),
                                               [bbox_in_image(d.fmt, seg.loc.get("bbox"))])
                    except Exception:
                        png = None
                    if png:
                        name = f"img{len(seen)}.png"
                        archive.add(png, name)
                        ev_html.append(f"<div class='ev-img'><img src='{name}' width='420'/></div>")
                        images_left -= 1
                        seen.add(e["seg_id"])
            ev_html.append("</td></tr></table>")
            H.append("".join(ev_html))

    checked = [*(a.get("excluded") or []), *(a.get("related_not_answering") or [])]
    if checked:
        H.append("<h2>Checked, not used</h2>")
        for x in checked[:15]:
            d = kb.docs.get(x["doc_id"])
            title = (d.title if d and getattr(d, "title", None) else None) or _doc_label(kb, x["doc_id"])
            H.append(
                "<div class='fact-row'>"
                f"<div class='fact-top'><b>{_esc(title)}</b> <span class='muted'>· {_esc(_readable_locator(x['locator']))}</span></div>"
                f"<p class='fact-meta'>{_esc(x['quote'][:200])}</p>"
                f"<p class='fact-meta muted'><b>Reason:</b> {_esc(x['reason'])}</p>"
                "</div>"
            )

    H.append(
        "<h2>How this report was produced</h2>"
        "<p class='sub'>Built only from facts extracted from the documentation package. Each fact carries the software "
        "revisions it applies to, the trust level of its source, and its exact location. An AI model, when enabled, only "
        "rewords unrecognised questions and never supplies facts.</p>"
    )

    buf = io.BytesIO()
    story = fitz.Story(html="<body>" + "".join(H) + "</body>", user_css=_PDF_CSS, archive=archive)
    writer = fitz.DocumentWriter(buf)
    page = fitz.paper_rect("a4")
    where = page + (44, 48, -44, -52)
    more = 1
    while more:
        dev = writer.begin_page(page)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()

    pdf = fitz.open("pdf", buf.getvalue())   # running footer with page numbers
    for i, pg in enumerate(pdf):
        r = pg.rect
        pg.insert_text((44, r.height - 26), "Aegis evidence report", fontsize=7.5, color=(0.4, 0.45, 0.53))
        label = f"Page {i + 1} of {pdf.page_count}"
        pg.insert_text((r.width - 44 - fitz.get_text_length(label, fontsize=7.5), r.height - 26), label,
                       fontsize=7.5, color=(0.4, 0.45, 0.53))
    pdf.set_metadata({"title": f"Evidence report: {(a.get('original_question') or a['question'])[:120]}",
                      "author": "Aegis documentation query", "creator": "aegis.report"})
    return pdf.tobytes(garbage=3, deflate=True)
