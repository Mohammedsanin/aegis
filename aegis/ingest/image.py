"""Raster image ingestion (PNG screenshots and raster diagrams).

Model-based step: OCR (RapidOCR). Everything after OCR is deterministic geometry:
  * image type: dark UI background -> HMI screenshot; light background -> diagram
  * screenshots: panel rectangles via contours; inside a panel, OCR boxes are grouped into
    rows by y-centre and label/value pairs by nearest y (values sit ~10px above labels in
    this HMI); a row of >=3 ALLCAPS short tokens is a table header.
  * diagrams: node boxes = contours of the box fill colour; connector lines = Hough segments
    on the line-grey mask with node and text regions erased; an edge = a segment whose two
    endpoints land within a tolerance of two different node boxes.
"""
from __future__ import annotations

import math
import re

import cv2
import numpy as np

from .common import SegmentSink, clean_ws, repair_ocr, run_ocr


def ingest_image(path, doc_id):
    img = cv2.imread(str(path))
    boxes = run_ocr(img)
    for b in boxes:
        b["cx"] = (b["box"][0] + b["box"][2]) / 2
        b["cy"] = (b["box"][1] + b["box"][3]) / 2
        b["fixed"] = repair_ocr(b["text"])
    confs = [b["conf"] for b in boxes]
    info = {"size": [img.shape[1], img.shape[0]], "ocr": {
        "engine": "RapidOCR (ONNX, DBNet+CRNN)", "boxes": len(boxes),
        "mean_conf": round(float(np.mean(confs)), 3) if confs else None,
        "min_conf": round(float(np.min(confs)), 3) if confs else None}}
    sink = SegmentSink(doc_id)
    dark = float(img.mean()) < 90
    info["image_type"] = "hmi_screenshot" if dark else "diagram"
    if dark:
        _screenshot(img, boxes, sink, info)
    else:
        _raster_diagram(img, boxes, sink, info)
    return sink.items, info


def _loc(bbox, extra=None):
    bbox = [int(v) for v in bbox]
    d = {"region": f"px{bbox}", "bbox": bbox}
    if extra:
        d.update(extra)
    return d


def _union(bs):
    return [min(b["box"][0] for b in bs), min(b["box"][1] for b in bs),
            max(b["box"][2] for b in bs), max(b["box"][3] for b in bs)]


# --------------------------------------------------------------------------- screenshots
def _panels(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(g, 20, 60)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8))
    cnts, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    rects = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if w > 250 and h > 80 and w < img.shape[1] - 5:
            rects.append((x, y, x + w, y + h))
    return sorted(set(rects), key=lambda r: (r[1], r[0]))


def _screenshot(img, boxes, sink, info):
    panels = _panels(img)
    info["panels"] = len(panels)
    top = [b for b in boxes if b["cy"] < 60]
    title = " ".join(b["fixed"] for b in sorted(top, key=lambda b: b["cx"]) if b["cx"] < img.shape[1] * 0.6)
    screen = re.split(r"\s*[-—]\s*", title)[-1].strip() if title else None
    for b in top:
        m = re.search(r"SW\s*REV\s*([\d.]+)", b["text"].replace(" ", ""))
        if m:
            sink.add("kv", f"SW REV: {m.group(1)}", _loc(b["box"], {"section": "title bar"}), "ocr", b["conf"],
                     raw_text=b["text"], data={"key": "SW REV", "value": m.group(1)})
    sink.add("heading", title, _loc(_union(top) if top else [0, 0, 0, 0], {"section": "title bar"}), "ocr",
             min([b["conf"] for b in top] or [0]), raw_text=" ".join(b["text"] for b in top),
             data={"screen": screen})
    rest = [b for b in boxes if b["cy"] >= 60]
    assigned = {}
    for b in rest:
        best = None
        for k, (x0, y0, x1, y1) in enumerate(panels):
            if x0 - 2 <= b["cx"] <= x1 + 2 and y0 - 12 <= b["cy"] <= y1 + 12:
                area = (x1 - x0) * (y1 - y0)
                if best is None or area < best[1]:
                    best = (k, area)
        assigned.setdefault(best[0] if best else None, []).append(b)
    for k in sorted(assigned, key=lambda v: (v is None, v)):
        bs = sorted(assigned[k], key=lambda b: b["cy"])
        _panel_contents(bs, sink, panels[k] if k is not None else None)


def _panel_contents(bs, sink, rect):
    if not bs:
        return
    # panel title = first ALLCAPS line at the top of the panel
    head = bs[0] if bs[0]["text"].replace(" ", "").isupper() and len(bs[0]["text"]) > 6 else None
    section = head["fixed"] if head else None
    if head:
        sink.add("heading", head["fixed"], _loc(head["box"], {"section": section}), "ocr", head["conf"],
                 raw_text=head["text"])
        bs = bs[1:]
    # table header row?
    rows = []
    for b in bs:
        if rows and abs(rows[-1][0]["cy"] - b["cy"]) <= 8:
            rows[-1].append(b)
        else:
            rows.append([b])
    rows = [sorted(r, key=lambda b: b["cx"]) for r in rows]
    hdr = next((r for r in rows if len(r) >= 4 and all(re.fullmatch(r"[A-Z#]{1,12}", b["text"]) for b in r)), None)
    if hdr:
        cols = [b["text"] for b in hdr]
        xs = [b["box"][0] for b in hdr]
        for r in rows:
            if r is hdr:
                sink.add("table_header", " | ".join(cols), _loc(_union(r), {"section": section}), "ocr",
                         min(b["conf"] for b in r), raw_text=" ".join(cols))
                continue
            if r[0]["cy"] < hdr[0]["cy"]:
                continue
            if len(r) == 1 and len(r[0]["text"]) > 30:
                sink.add("note", r[0]["fixed"], _loc(r[0]["box"], {"section": section}), "ocr", r[0]["conf"],
                         raw_text=r[0]["text"])
                continue
            cells = [""] * len(cols)
            for b in r:
                j = int(np.argmin([abs(b["box"][0] - x) for x in xs]))
                cells[j] = (cells[j] + " " + b["text"]).strip()
            missing = [cols[j] for j, c in enumerate(cells) if not c]
            sink.add("table_row", " | ".join(f"{h}: {c}" for h, c in zip(cols, cells)),
                     _loc(_union(r), {"section": section}), "ocr", min(b["conf"] for b in r),
                     raw_text=" ".join(b["text"] for b in r), data={"header": cols, "cells": cells, "ocr_missing_cells": missing})
        return
    # label / value pairing: left-column labels, right-aligned values, nearest y
    if rect is not None:
        mid = rect[0] + (rect[2] - rect[0]) * 0.7
    else:
        mid = 900
    labels = [b for b in bs if b["box"][2] < mid]
    values = [b for b in bs if b["box"][0] >= mid]
    used = set()
    # multi-column label rows (e.g. "HP unit | PLC-03 controlled | RUNNING")
    lrows = []
    for b in labels:
        if lrows and abs(lrows[-1][0]["cy"] - b["cy"]) <= 10:
            lrows[-1].append(b)
        else:
            lrows.append([b])
    for lr in lrows:
        lr.sort(key=lambda b: b["cx"])
        cands = [(abs(v["cy"] - lr[0]["cy"]), i) for i, v in enumerate(values) if i not in used]
        cands = [c for c in cands if c[0] <= 18]
        val = None
        if cands:
            val = values[min(cands)[1]]
            used.add(min(cands)[1])
        label = " ".join(b["fixed"] for b in lr)
        if val is None and len(lr) == 1 and len(lr[0]["text"]) > 30:
            sink.add("note", lr[0]["fixed"], _loc(lr[0]["box"], {"section": section}), "ocr", lr[0]["conf"],
                     raw_text=lr[0]["text"])
            continue
        parts = [b["fixed"] for b in lr]
        if val is not None:
            sink.add("kv", f"{label}: {val['fixed']}", _loc(_union(lr + [val]), {"section": section}), "ocr",
                     min([b["conf"] for b in lr] + [val["conf"]]),
                     raw_text=" ".join(b["text"] for b in lr) + " : " + val["text"],
                     data={"key": parts[0], "key_detail": parts[1:] or None, "value": val["fixed"]})
        else:
            sink.add("ocr_line", label, _loc(_union(lr), {"section": section}), "ocr", min(b["conf"] for b in lr),
                     raw_text=" ".join(b["text"] for b in lr))
    for i, v in enumerate(values):
        if i not in used:
            sink.add("ocr_line", v["text"], _loc(v["box"], {"section": section}), "ocr", v["conf"], raw_text=v["text"])


# --------------------------------------------------------------------------- raster diagram
def _raster_diagram(img, boxes, sink, info):
    H, W = img.shape[:2]
    b, g, r = [img[:, :, i].astype(int) for i in range(3)]
    # node fill: light blue-grey (#e8edf5-ish); generic: light, slightly blue, not white
    fill = ((r > 215) & (r < 240) & (b > r + 5) & (b < 252)).astype(np.uint8) * 255
    fill = cv2.morphologyEx(fill, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    cnts, _ = cv2.findContours(fill, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    nodes = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if w > 80 and h > 40:
            nodes.append([x - 2, y - 2, x + w + 2, y + h + 2])
    used = set()
    node_segs = []
    for n in sorted(nodes, key=lambda n: (n[1], n[0])):
        inside = [bx for bx in boxes if n[0] <= bx["cx"] <= n[2] and n[1] <= bx["cy"] <= n[3]]
        for bx in inside:
            used.add(id(bx))
        label = clean_ws(" ".join(bx["fixed"] for bx in sorted(inside, key=lambda bx: (bx["cy"], bx["cx"]))))
        conf = min([bx["conf"] for bx in inside] or [0.0])
        node_segs.append((n, sink.add("graph_node", label, _loc(n), "raster_geometry+ocr", conf,
                                      raw_text=" ".join(bx["text"] for bx in inside), data={"label": label})))
    # connector mask: mid-grey neutral pixels, minus node interiors and text boxes
    neutral = (np.abs(r - g) < 12) & (np.abs(g - b) < 12) & (r > 50) & (r < 130)
    mask = neutral.astype(np.uint8) * 255
    for n in nodes:
        cv2.rectangle(mask, (n[0] + 4, n[1] + 4), (n[2] - 4, n[3] - 4), 0, -1)
    for bx in boxes:
        x0, y0, x1, y1 = [int(v) for v in bx["box"]]
        cv2.rectangle(mask, (x0 - 2, y0 - 2), (x1 + 2, y1 + 2), 0, -1)
    lines = cv2.HoughLinesP(mask, 1, np.pi / 360, threshold=25, minLineLength=18, maxLineGap=6)
    edges = {}

    def nearest(pt):
        best = None
        for k, (n, _) in enumerate(node_segs):
            dx = max(n[0] - pt[0], 0, pt[0] - n[2])
            dy = max(n[1] - pt[1], 0, pt[1] - n[3])
            d = math.hypot(dx, dy)
            if best is None or d < best[0]:
                best = (d, k)
        return best[1] if best and best[0] <= 12 else None

    for l in (lines if lines is not None else []):
        x0, y0, x1, y1 = l[0]
        a, bb = nearest((x0, y0)), nearest((x1, y1))
        if a is None or bb is None or a == bb:
            continue
        key = tuple(sorted((a, bb)))
        edges.setdefault(key, []).append([int(x0), int(y0), int(x1), int(y1)])
    for (a, bb), segs in sorted(edges.items()):
        A, B = node_segs[a][1], node_segs[bb][1]
        xs = [s[0] for s in segs] + [s[2] for s in segs]
        ys = [s[1] for s in segs] + [s[3] for s in segs]
        sink.add("graph_edge", f"{A.text} -- {B.text} [line]", _loc([min(xs), min(ys), max(xs), max(ys)]),
                 "raster_geometry", 0.8,
                 data={"a": A.text, "b": B.text, "a_seg": A.seg_id, "b_seg": B.seg_id, "hough_segments": len(segs),
                       "meaning": None})
    # free text: title, annotations (incl. rotated/low-contrast labels)
    free = [bx for bx in boxes if id(bx) not in used]
    free.sort(key=lambda bx: (bx["cy"], bx["cx"]))
    buf = []
    for bx in free + [None]:
        if bx is not None and buf and bx["box"][1] - buf[-1]["box"][3] < 8 and abs(bx["box"][0] - buf[-1]["box"][0]) < 30:
            buf.append(bx)
            continue
        if buf:
            txt = " ".join(x["fixed"] for x in buf)
            rot = any(abs(x["poly"][1][1] - x["poly"][0][1]) > 6 for x in buf)
            kind = "heading" if buf[0]["cy"] < 50 else "note"
            sink.add(kind, txt, _loc(_union(buf), {"rotated": rot or None}), "ocr", min(x["conf"] for x in buf),
                     raw_text=" ".join(x["text"] for x in buf))
        buf = [bx] if bx is not None else []
    info["graph"] = {"nodes": len(node_segs), "edges": len(edges)}
