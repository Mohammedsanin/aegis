"""DOCX / XLSX / PPTX / HTML / JSON ingestion. All deterministic: these formats carry explicit
structure (paragraph styles, cells, shapes, DOM, keys), so we read the structure rather than
re-deriving it from layout."""
from __future__ import annotations

import json
import re

from .common import SegmentSink, clean_ws


# --------------------------------------------------------------------------- DOCX
def ingest_docx(path, doc_id):
    import docx
    d = docx.Document(path)
    sink = SegmentSink(doc_id)
    section = None
    for i, p in enumerate(d.paragraphs, 1):
        t = clean_ws(p.text)
        if not t:
            continue
        style = p.style.name if p.style is not None else None
        if style and (style.startswith("Heading") or style == "Title"):
            section = t
            sink.add("heading", t, {"paragraph": i, "section": section}, "office_xml", 1.0)
        else:
            kind = "note" if t.lower().startswith("note") else "paragraph"
            sink.add(kind, t, {"paragraph": i, "section": section}, "office_xml", 1.0)
    for ti, tbl in enumerate(d.tables, 1):
        rows = [[clean_ws(c.text) for c in r.cells] for r in tbl.rows]
        header = rows[0]
        for ri, cells in enumerate(rows[1:], 1):
            sink.add("table_row", " | ".join(f"{h}: {c}" for h, c in zip(header, cells)),
                     {"table": ti, "row": ri, "section": section}, "office_xml", 1.0,
                     data={"header": header, "cells": cells})
    cp = d.core_properties
    info = {"author": cp.author or None, "created": str(cp.created) if cp.created else None,
            "paragraphs": len(d.paragraphs), "tables": len(d.tables)}
    return sink.items, info


# --------------------------------------------------------------------------- XLSX
def ingest_xlsx(path, doc_id):
    import openpyxl
    wb = openpyxl.load_workbook(path)
    sink = SegmentSink(doc_id)
    info = {"sheets": []}
    for ws in wb:
        rows = list(ws.iter_rows())
        header = [clean_ws(str(c.value)) if c.value is not None else "" for c in rows[0]]
        info["sheets"].append({"name": ws.title, "dims": ws.dimensions, "merged": [str(m) for m in ws.merged_cells.ranges]})
        for r in rows[1:]:
            cells = [clean_ws(str(c.value)) if c.value is not None else "" for c in r]
            if not any(cells):
                continue
            rn = r[0].row
            sink.add("table_row", " | ".join(f"{h}: {c}" for h, c in zip(header, cells)),
                     {"sheet": ws.title, "row": rn, "cell": f"A{rn}:{r[-1].column_letter}{rn}"}, "office_xml", 1.0,
                     data={"header": header, "cells": cells})
            for c in r:
                if c.comment:
                    sink.add("note", c.comment.text, {"sheet": ws.title, "cell": c.coordinate}, "office_xml", 1.0)
    return sink.items, info


# --------------------------------------------------------------------------- PPTX
def ingest_pptx(path, doc_id):
    import pptx
    prs = pptx.Presentation(path)
    sink = SegmentSink(doc_id)
    for si, slide in enumerate(prs.slides, 1):
        title = None
        for sh in slide.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                paras = [clean_ws(p.text) for p in sh.text_frame.paragraphs if clean_ws(p.text)]
                if title is None:
                    title = paras[0]
                    sink.add("heading", paras[0], {"slide": si, "shape": sh.name, "section": title}, "office_xml", 1.0)
                    paras = paras[1:]
                for k, p in enumerate(paras, 1):
                    sink.add("note" if p.lower().startswith("note") else "slide_text", p,
                             {"slide": si, "shape": sh.name, "paragraph": k, "section": title}, "office_xml", 1.0)
            if getattr(sh, "has_table", False) and sh.has_table:
                rows = [[clean_ws(c.text) for c in r.cells] for r in sh.table.rows]
                for ri, cells in enumerate(rows[1:], 1):
                    sink.add("table_row", " | ".join(f"{h}: {c}" for h, c in zip(rows[0], cells)),
                             {"slide": si, "shape": sh.name, "row": ri, "section": title}, "office_xml", 1.0,
                             data={"header": rows[0], "cells": cells})
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            sink.add("note", slide.notes_slide.notes_text_frame.text, {"slide": si, "part": "speaker_notes"},
                     "office_xml", 1.0)
    return sink.items, {"slides": len(prs.slides)}


# --------------------------------------------------------------------------- HTML
def ingest_html(path, doc_id):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(open(path, encoding="utf-8").read(), "lxml")
    sink = SegmentSink(doc_id)
    section = None
    body = soup.body
    counters = {}

    def path_of(el):
        counters[el.name] = counters.get(el.name, 0) + 1
        cls = f".{'.'.join(el.get('class'))}" if el.get("class") else ""
        return f"{el.name}{cls}[{counters[el.name]}]"

    for el in body.find_all(["h1", "h2", "p", "li", "table", "div"], recursive=True):
        if el.name == "div" and not el.get("class"):
            continue
        if el.find_parent("table") is not None:
            continue
        dom = path_of(el)
        if el.name in ("h1", "h2"):
            section = clean_ws(el.get_text(" "))
            sink.add("heading", section, {"dom": dom, "section": section}, "dom", 1.0)
        elif el.name == "table":
            rows = [[clean_ws(c.get_text(" ")) for c in tr.find_all(["td", "th"])] for tr in el.find_all("tr")]
            for ri, cells in enumerate(rows[1:], 1):
                sink.add("table_row", " | ".join(f"{h}: {c}" for h, c in zip(rows[0], cells)),
                         {"dom": dom, "row": ri, "section": section}, "dom", 1.0,
                         data={"header": rows[0], "cells": cells})
        elif el.name == "li":
            parent = el.find_parent(["ul", "ol"])
            sink.add("list_item", el.get_text(" "), {"dom": dom, "section": section}, "dom", 1.0,
                     data={"list_type": parent.name if parent else None})
        else:
            cls = " ".join(el.get("class") or [])
            kind = {"banner": "banner", "warn": "note", "meta": "metadata"}.get(cls, "paragraph")
            sink.add(kind, el.get_text(" "), {"dom": dom, "section": section, "class": cls or None}, "dom", 1.0)
    return sink.items, {"title": clean_ws(soup.title.get_text()) if soup.title else None}


# --------------------------------------------------------------------------- JSON
def ingest_json(path, doc_id):
    data = json.load(open(path, encoding="utf-8"))
    sink = SegmentSink(doc_id)

    def walk(node, p):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{p}.{k}" if p else k)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{p}[{i}]")
        else:
            sink.add("json_leaf", f"{p} = {json.dumps(node)}", {"json_path": p}, "json", 1.0,
                     data={"path": p, "value": node, "key": re.split(r"[.\[]", p)[-1]})
    walk(data, "")
    return sink.items, {"top_level_keys": list(data.keys())}
