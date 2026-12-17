"""Source rendering: show evidence where it lives.

For PDF pages (born-digital or scanned) and PNG images we render the page to a PNG and return
the segment's bounding box in that image's pixel coordinates, so a viewer can highlight exactly
the region a fact was extracted from. Office/HTML/JSON sources have no page geometry; for them
the viewer shows the segment in its surrounding text context instead.
"""
from __future__ import annotations

import io
from functools import lru_cache

from .config import DATASET

PAGE_DPI = 110          # render resolution for PDF pages
SCAN_OCR_DPI = 200      # resolution the scanned page was OCR'd at (bbox units for scanned PDFs)


def _first_page(page):
    if page in (None, ""):
        return 1
    return int(str(page).split("-")[0])


@lru_cache(maxsize=64)
def page_png(doc_path: str, fmt: str, page: int) -> tuple[bytes, int, int]:
    """PNG bytes + size for one page of a document (PDF page or the PNG itself)."""
    full = DATASET / doc_path
    if fmt in ("pdf", "pdf-scanned"):
        import pymupdf
        pdf = pymupdf.open(full)
        pix = pdf[page - 1].get_pixmap(dpi=PAGE_DPI)
        return pix.tobytes("png"), pix.width, pix.height
    if fmt == "png":
        data = full.read_bytes()
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        return data, im.width, im.height
    raise ValueError(f"no page rendering for format {fmt}")


def has_pages(fmt: str) -> bool:
    return fmt in ("pdf", "pdf-scanned", "png")


def page_count(doc_path: str, fmt: str) -> int:
    if fmt in ("pdf", "pdf-scanned"):
        import pymupdf
        return len(pymupdf.open(DATASET / doc_path))
    return 1 if fmt == "png" else 0


def bbox_in_image(fmt: str, bbox) -> list[float] | None:
    """Convert a stored segment bbox to pixel coordinates of the rendered page image."""
    if not bbox or len(bbox) != 4:
        return None
    if fmt == "pdf":                      # PDF points -> PAGE_DPI pixels
        k = PAGE_DPI / 72.0
    elif fmt == "pdf-scanned":            # OCR pixels at SCAN_OCR_DPI -> PAGE_DPI pixels
        k = PAGE_DPI / SCAN_OCR_DPI
    else:                                 # PNG: already pixels
        k = 1.0
    return [round(v * k, 1) for v in bbox]


def highlighted_crop(doc_path: str, fmt: str, page: int, boxes, pad: int = 70, max_w: int = 1100) -> bytes | None:
    """A cropped PNG around the evidence boxes with the boxes drawn in - used in exported reports."""
    from PIL import Image, ImageDraw
    data, w, h = page_png(doc_path, fmt, page)
    im = Image.open(io.BytesIO(data)).convert("RGB")
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    x0 = max(0, min(b[0] for b in boxes) - pad)
    y0 = max(0, min(b[1] for b in boxes) - pad)
    x1 = min(w, max(b[2] for b in boxes) + pad)
    y1 = min(h, max(b[3] for b in boxes) + pad)
    # keep a readable horizontal context: widen narrow crops to at least 60 % of the page
    if x1 - x0 < 0.6 * w:
        cx = (x0 + x1) / 2
        x0, x1 = max(0, cx - 0.3 * w), min(w, cx + 0.3 * w)
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    for b in boxes:
        d.rectangle([b[0] - 3, b[1] - 3, b[2] + 3, b[3] + 3], fill=(217, 140, 15, 46), outline=(217, 140, 15, 255),
                    width=3)
    im = Image.alpha_composite(im.convert("RGBA"), over).convert("RGB").crop((int(x0), int(y0), int(x1), int(y1)))
    if im.width > max_w:
        im = im.resize((max_w, int(im.height * max_w / im.width)))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def segment_view(kb, seg_id: str, context: int = 4) -> dict:
    """Everything a source viewer needs for one segment: doc metadata, page image + highlight
    boxes (when the format has pages), and neighbouring segments for text context."""
    s = kb.segs[seg_id]
    d = kb.docs[s.doc_id]
    segs = [x for x in kb.segs.values() if x.doc_id == d.doc_id]
    i = next(k for k, x in enumerate(segs) if x.seg_id == seg_id)
    ctx = [{"seg_id": x.seg_id, "kind": x.kind, "text": x.text, "locator": x.locator(), "focus": x.seg_id == seg_id}
           for x in segs[max(0, i - context): i + context + 1]]
    out = {"segment": {"seg_id": s.seg_id, "kind": s.kind, "text": s.text, "raw_text": s.raw_text,
                       "locator": s.locator(), "method": s.method, "confidence": s.confidence},
           "doc": {"doc_id": d.doc_id, "title": d.title, "doc_number": d.doc_number, "revision": d.revision,
                   "path": d.path, "fmt": d.fmt, "trust_tier": d.trust_tier, "status": d.status},
           "context": ctx, "image": None}
    if has_pages(d.fmt):
        page = _first_page(s.loc.get("page"))
        _, w, h = page_png(d.path, d.fmt, page)
        boxes = [bbox_in_image(d.fmt, s.loc.get("bbox"))]
        # graph edges: also highlight the two nodes they connect
        if s.kind == "graph_edge" and s.data:
            for k in ("a_seg", "b_seg"):
                n = kb.segs.get(s.data.get(k))
                if n:
                    boxes.append(bbox_in_image(d.fmt, n.loc.get("bbox")))
        out["image"] = {"url": f"/api/page.png?doc={d.doc_id}&page={page}", "width": w, "height": h, "page": page,
                        "pages": page_count(d.path, d.fmt), "boxes": [b for b in boxes if b]}
    return out
