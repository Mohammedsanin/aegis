"""PDF ingestion.

Three paths, chosen per page from what the page *is*, not from the filename:
  * born-digital prose  -> PyMuPDF text dict: font-size headings, bullets, paragraphs (deterministic)
  * ruled tables        -> PyMuPDF find_tables (deterministic, geometry-based)
  * vector diagrams     -> node = filled rounded rect, edge = stroked line whose endpoints
                           touch two node borders; edge meaning from legend text whose colour
                           equals the stroke colour (deterministic)
  * image-only pages    -> OCR (model-based) + deskew estimate + deterministic repair
"""
from __future__ import annotations

import math
import re

import numpy as np
import pymupdf

from .common import SegmentSink, clean_ws, repair_ocr, run_ocr

HEADER_BAND = 35
FOOTER_BAND = 735


def _rgb_hex(c):
    if c is None:
        return None
    if isinstance(c, int):
        return f"#{c:06x}"
    return "#%02x%02x%02x" % tuple(int(round(v * 255)) for v in c[:3])


def ingest_pdf(path, doc_id):
    pdf = pymupdf.open(path)
    sink = SegmentSink(doc_id)
    info = {"pages": len(pdf), "page_modes": [], "running_headers": set(), "warnings": []}
    for pno, page in enumerate(pdf, start=1):
        text = page.get_text().strip()
        drawings = page.get_drawings()
        fills = [d for d in drawings if d.get("fill") is not None and d["rect"].width > 40 and d["rect"].height > 25]
        if not text and page.get_images():
            info["page_modes"].append("ocr")
            _ocr_page(page, pno, sink, info)
        elif len(fills) >= 4 and len(text) < 900:
            info["page_modes"].append("vector_diagram")
            _diagram_page(page, pno, sink, fills, drawings, info)
        else:
            info["page_modes"].append("native_text")
            _text_page(page, pno, sink, info)
    _merge_cross_page(sink)
    info["running_headers"] = sorted(info["running_headers"])
    return sink.items, info


# --------------------------------------------------------------------------- prose
def _lines(page):
    out = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            spans = [s for s in l["spans"] if s["text"].strip()]
            if not spans:
                continue
            nb = sum(len(s["text"]) for s in spans if (s["flags"] & 16) or "Bold" in s["font"])
            out.append({
                "text": "".join(s["text"] for s in l["spans"]).strip(),
                "size": round(spans[0]["size"], 1),
                "bold": nb * 2 > sum(len(s["text"]) for s in spans),
                "bbox": tuple(round(v, 1) for v in l["bbox"]),
                "color": spans[0]["color"],
            })
    out.sort(key=lambda r: (round(r["bbox"][1]), r["bbox"][0]))
    return out


def _in_any(bbox, rects, pad=2):
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return any(r[0] - pad <= cx <= r[2] + pad and r[1] - pad <= cy <= r[3] + pad for r in rects)


def _text_page(page, pno, sink, info):
    tables = page.find_tables().tables
    t_rects = [tuple(t.bbox) for t in tables]
    section = getattr(sink, "_section", None)
    pending_tables = list(enumerate(tables))

    def emit_tables(before_y):
        nonlocal pending_tables
        while pending_tables and pending_tables[0][1].bbox[1] < before_y:
            ti, t = pending_tables.pop(0)
            emit_table(ti, t)

    def emit_table(ti, t):
        rows = t.extract()
        header = [clean_ws(h) for h in rows[0]]
        for ri, row in enumerate(rows[1:], start=1):
            cells = [clean_ws(c or "") for c in row]
            raw_cells = [c or "" for c in row]
            txt = " | ".join(f"{h}: {c}" for h, c in zip(header, cells))
            sink.add("table_row", txt, {"page": pno, "section": sink.__dict__.get("_section"), "table": ti + 1, "row": ri,
                                         "bbox": [round(v, 1) for v in t.rows[ri].bbox]},
                     "table_parse", 0.97, data={"header": header, "cells": cells, "raw_cells": raw_cells})
    lines = [l for l in _lines(page) if not _in_any(l["bbox"], t_rects)]
    para, para_meta = [], None

    def flush():
        nonlocal para, para_meta
        if para:
            txt = " ".join(para)
            kind = "note" if re.match(r"^(WARNING|CAUTION|Note|NOTE)\b", txt) else para_meta["kind"]
            if txt.startswith("*"):
                kind = "footnote"
            sink.add(kind, txt, {"page": pno, "section": section, "bbox": para_meta["bbox"]}, "native_text", 0.99,
                     data={"list_marker": para_meta.get("marker")} if para_meta.get("marker") else None)
        para, para_meta = [], None

    i = 0
    pending_marker = None
    while i < len(lines):
        l = lines[i]
        y = l["bbox"][1]
        if pending_tables and pending_tables[0][1].bbox[1] < y:
            flush()
            emit_tables(y)
        if (y < HEADER_BAND or y > FOOTER_BAND) and l["size"] <= 8.5:
            info["running_headers"].add(l["text"])
            i += 1
            continue
        t = l["text"]
        if l["bold"] and l["size"] >= 12:
            flush()
            section = t
            sink._section = section
            sink.add("heading", t, {"page": pno, "section": section, "bbox": list(l["bbox"])}, "native_text", 0.99,
                     data={"level": 1 if l["size"] >= 16 else 2})
            i += 1
            continue
        # bullet / numbered marker on its own line, followed by the item text
        if re.fullmatch(r"[•\-●]|\d{1,2}", t) and l["size"] >= 10:
            flush()
            pending_marker = t
            i += 1
            continue
        # key: value header blocks (ECN headers): "Title:" on one line, value on the next
        if t.endswith(":") and len(t) < 28 and i + 1 < len(lines) and not lines[i + 1]["text"].endswith(":") \
                and lines[i + 1]["bbox"][0] > l["bbox"][0] + 20:
            flush()
            val = lines[i + 1]["text"]
            sink.add("kv", f"{t} {val}", {"page": pno, "section": section, "bbox": list(l["bbox"])}, "native_text",
                     0.98, data={"key": t[:-1].strip(), "value": val})
            i += 2
            continue
        if pending_marker is not None:
            flush()
            para_meta = {"kind": "list_item", "bbox": list(l["bbox"]), "marker": pending_marker}
            para = [t]
            pending_marker = None
            # continuation lines of the same item (same indent)
            while i + 1 < len(lines) and abs(lines[i + 1]["bbox"][0] - l["bbox"][0]) < 2 and \
                    lines[i + 1]["bbox"][1] - lines[i]["bbox"][3] < 4 and not lines[i + 1]["bold"]:
                i += 1
                para.append(lines[i]["text"])
            flush()
            i += 1
            continue
        if para and (y - para_meta["last_y"] > l["size"] * 0.5 or l["size"] != para_meta["size"]
                     or (l["bold"] != para_meta["bold"] and re.search(r"[.:]$", para[-1]))):
            flush()
        if not para:
            para_meta = {"kind": "paragraph", "bbox": list(l["bbox"]), "bold": l["bold"], "size": l["size"]}
        para.append(t)
        para_meta["last_y"] = l["bbox"][3]
        i += 1
    flush()
    emit_tables(10 ** 6)


def _merge_cross_page(sink):
    """A paragraph that ends a page without terminal punctuation continues on the next page."""
    items = sink.items
    for a, b in zip(items, items[1:]):
        if a.kind == "paragraph" and b.kind == "paragraph" and b.loc.get("page") == a.loc.get("page", 0) + 1 \
                and not re.search(r"[.:!?]\s*$", a.text) and b.text[:1].islower():
            a.text = f"{a.text} {b.text}"
            a.loc["page"] = f"{a.loc['page']}-{b.loc['page']}"
            a.loc["continued"] = True
            b.kind = "merged_continuation"


# --------------------------------------------------------------------------- vector diagrams
def _seg_point_dist_rect(pt, r):
    x, y = pt
    dx = max(r[0] - x, 0, x - r[2])
    dy = max(r[1] - y, 0, y - r[3])
    return math.hypot(dx, dy)


def _intersect(p1, p2, p3, p4):
    d = (p2[0] - p1[0]) * (p4[1] - p3[1]) - (p2[1] - p1[1]) * (p4[0] - p3[0])
    if abs(d) < 1e-9:
        return None
    t = ((p3[0] - p1[0]) * (p4[1] - p3[1]) - (p3[1] - p1[1]) * (p4[0] - p3[0])) / d
    u = ((p3[0] - p1[0]) * (p2[1] - p1[1]) - (p3[1] - p1[1]) * (p2[0] - p1[0])) / d
    if 0.02 < t < 0.98 and 0.02 < u < 0.98:
        return (p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]))
    return None


def _diagram_page(page, pno, sink, fills, drawings, info):
    lines = _lines(page)
    nodes = []
    for d in fills:
        r = d["rect"]
        rect = (r.x0, r.y0, r.x1, r.y1)
        label_lines = [l for l in lines if _in_any(l["bbox"], [rect], pad=0)]
        label = clean_ws(" ".join(l["text"] for l in label_lines))
        nodes.append({"label": label, "rect": rect, "fill": _rgb_hex(d["fill"])})
    used = {id(l) for n in nodes for l in lines if _in_any(l["bbox"], [n["rect"]], pad=0)}
    free_text = [l for l in lines if id(l) not in used]
    # legend: free text whose colour matches a stroke colour
    stroke_colours = {_rgb_hex(d["color"]) for d in drawings if d.get("fill") is None and d.get("color")}
    legend = {}
    for l in free_text:
        c = _rgb_hex(l["color"])
        if c in stroke_colours:
            legend[c] = re.sub(r"^[—\-\s]+", "", l["text"])
    # nodes
    node_segs = []
    for n in nodes:
        s = sink.add("graph_node", n["label"], {"page": pno, "bbox": [round(v, 1) for v in n["rect"]]},
                     "vector_geometry", 0.97, data={"label": n["label"], "fill": n["fill"]})
        node_segs.append(s)
    # edges
    edges = []
    for d in drawings:
        if d.get("fill") is not None:
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            p, q = (it[1].x, it[1].y), (it[2].x, it[2].y)
            ends = []
            for pt in (p, q):
                dists = sorted((_seg_point_dist_rect(pt, n["rect"]), k) for k, n in enumerate(nodes))
                ends.append(dists[0] if dists and dists[0][0] <= 4.0 else (None, None))
            colour = _rgb_hex(d["color"])
            edges.append({"p": p, "q": q, "a": ends[0][1], "b": ends[1][1], "colour": colour,
                          "meaning": legend.get(colour)})
    # crossings that are NOT junctions (no shared node) - recorded so they are never read as connections
    crossings = []
    for i in range(len(edges)):
        for j in range(i + 1, len(edges)):
            x = _intersect(edges[i]["p"], edges[i]["q"], edges[j]["p"], edges[j]["q"])
            if x:
                crossings.append((i, j, x))
    for k, e in enumerate(edges):
        if e["a"] is None or e["b"] is None:
            info["warnings"].append(f"p{pno}: dangling line {e['p']}->{e['q']} not attached to two nodes")
            continue
        A, B = nodes[e["a"]]["label"], nodes[e["b"]]["label"]
        crosses = [edges[j if i == k else i] for i, j, _ in crossings if k in (i, j)]
        cross_txt = [f"{nodes[c['a']]['label']}--{nodes[c['b']]['label']}" for c in crosses
                     if c["a"] is not None and c["b"] is not None]
        txt = f"{A} -- {B} [{e['meaning'] or 'line style ' + str(e['colour'])}]"
        sink.add("graph_edge", txt, {"page": pno, "bbox": [round(min(e['p'][0], e['q'][0]), 1),
                                                            round(min(e['p'][1], e['q'][1]), 1),
                                                            round(max(e['p'][0], e['q'][0]), 1),
                                                            round(max(e['p'][1], e['q'][1]), 1)]},
                 "vector_geometry", 0.95,
                 data={"a": A, "b": B, "a_seg": node_segs[e["a"]].seg_id, "b_seg": node_segs[e["b"]].seg_id,
                       "colour": e["colour"], "meaning": e["meaning"], "crosses_without_junction": cross_txt})
    # remaining free text (title, notes, legend lines) as prose
    para = []
    for l in free_text:
        if l["bbox"][1] < 60 and l["size"] >= 12:
            sink.add("heading", l["text"], {"page": pno, "bbox": list(l["bbox"])}, "native_text", 0.99)
            continue
        para.append(l)
    _flush_free(para, pno, sink, legend)
    info["graph"] = {"nodes": len(nodes), "edges": len(edges), "legend": legend, "crossings": len(crossings)}


def _flush_free(lines, pno, sink, legend):
    buf = []
    for l in lines + [None]:
        if l is not None and buf and l["bbox"][1] - buf[-1]["bbox"][3] < 3 and not l["text"].startswith("—"):
            buf.append(l)
            continue
        if buf:
            txt = clean_ws(" ".join(b["text"] for b in buf))
            kind = "legend" if any(_rgb_hex(b["color"]) in legend for b in buf) else "note"
            sink.add(kind, txt, {"page": pno, "bbox": list(buf[0]["bbox"])}, "native_text", 0.99)
        buf = [l] if l is not None else []


# --------------------------------------------------------------------------- scanned pages
def _ocr_page(page, pno, sink, info):
    pix = page.get_pixmap(dpi=200)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, :3].copy()
    boxes = run_ocr(img)
    # skew estimate from the top edge of long text boxes (deterministic, from OCR polygons)
    angles = []
    for b in boxes:
        (x0, y0), (x1, y1) = b["poly"][0], b["poly"][1]
        if x1 - x0 > 150:
            angles.append(math.degrees(math.atan2(y1 - y0, x1 - x0)))
    skew = float(np.median(angles)) if angles else 0.0
    confs = [b["conf"] for b in boxes]
    info["ocr"] = {"engine": "RapidOCR (ONNX, DBNet+CRNN)", "dpi": 200, "boxes": len(boxes),
                   "mean_conf": round(float(np.mean(confs)), 3) if confs else None,
                   "min_conf": round(float(np.min(confs)), 3) if confs else None,
                   "estimated_skew_deg": round(skew, 2)}
    # de-skew the coordinates (rotate box centres) so rows/columns align
    th = math.radians(skew)
    for b in boxes:
        cx = (b["box"][0] + b["box"][2]) / 2
        cy = (b["box"][1] + b["box"][3]) / 2
        b["cx"] = cx * math.cos(th) + cy * math.sin(th)
        b["cy"] = -cx * math.sin(th) + cy * math.cos(th)
        b["x0"] = b["box"][0] * math.cos(th) + cy * math.sin(th)
    rows = _cluster_rows(boxes, tol=14)
    header = None
    for row in rows:
        texts = [repair_ocr(b["text"]) for b in row]
        raw = " ".join(b["text"] for b in row)
        conf = min(b["conf"] for b in row)
        bbox = [round(min(b["box"][0] for b in row)), round(min(b["box"][1] for b in row)),
                round(max(b["box"][2] for b in row)), round(max(b["box"][3] for b in row))]
        loc = {"page": pno, "region": f"px{bbox}", "bbox": bbox}
        if len(row) >= 3 and all(re.fullmatch(r"[A-Z][a-z]+", t) for t in texts):
            header = {"cols": texts, "x": [b["x0"] for b in row]}
            sink.add("table_header", " | ".join(texts), loc, "ocr", conf, raw_text=raw)
            continue
        if header and len(row) >= 3:
            cells = [""] * len(header["cols"])
            for b, t in zip(row, texts):
                k = int(np.argmin([abs(b["x0"] - hx) for hx in header["x"]]))
                cells[k] = (cells[k] + " " + t).strip()
            txt = " | ".join(f"{h}: {c}" for h, c in zip(header["cols"], cells))
            sink.add("table_row", txt, loc, "ocr", conf, raw_text=raw,
                     data={"header": header["cols"], "cells": cells})
            continue
        header = None if len(row) == 1 and len(texts[0]) > 40 else header
        txt = " ".join(texts)
        m = re.match(r"^([A-Z][A-Za-z ]{2,24}):\s*(.+)$", txt)
        if m and len(row) <= 2 and m.group(1).strip().lower() not in ("note", "warning"):
            sink.add("kv", txt, loc, "ocr", conf, raw_text=raw, data={"key": m.group(1).strip(),
                                                                       "value": m.group(2).strip()})
        else:
            sink.add("ocr_line", txt, loc, "ocr", conf, raw_text=raw)
    _merge_ocr_paragraphs(sink)


def _cluster_rows(boxes, tol):
    rows = []
    for b in sorted(boxes, key=lambda b: b["cy"]):
        if rows and abs(rows[-1][-1]["cy"] - b["cy"]) <= tol:
            rows[-1].append(b)
        else:
            rows.append([b])
    return [sorted(r, key=lambda b: b["cx"]) for r in rows]


def _merge_ocr_paragraphs(sink):
    """Consecutive OCR prose lines (left-aligned, no blank gap) form one paragraph."""
    merged = []
    for s in sink.items:
        if s.kind == "ocr_line" and merged and merged[-1].kind == "ocr_line" and \
                not re.search(r"[.]$", merged[-1].text) and \
                s.loc["bbox"][1] - merged[-1].loc["bbox"][3] < 25:
            prev = merged[-1]
            prev.text += " " + s.text
            prev.raw_text = (prev.raw_text or "") + " " + (s.raw_text or "")
            prev.confidence = min(prev.confidence, s.confidence)
            prev.loc["bbox"][2] = max(prev.loc["bbox"][2], s.loc["bbox"][2])
            prev.loc["bbox"][3] = s.loc["bbox"][3]
            prev.loc["region"] = f"px{prev.loc['bbox']}"
            continue
        merged.append(s)
    for s in merged:
        if s.kind == "ocr_line":
            s.kind = "paragraph"
    sink.items[:] = merged
    for k, s in enumerate(sink.items, 1):
        s.seg_id = f"{sink.doc_id}#{k:03d}"
