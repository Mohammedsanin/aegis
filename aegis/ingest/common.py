"""Shared helpers for ingestors: segment factory, OCR engine, OCR text repair."""
from __future__ import annotations

import re
from functools import lru_cache

from ..model import Segment


class SegmentSink:
    """Collects segments for one document and assigns stable, readable IDs."""

    def __init__(self, doc_id: str):
        self.doc_id = doc_id
        self.items: list[Segment] = []

    def add(self, kind, text, loc, method, confidence=1.0, raw_text=None, data=None) -> Segment:
        seg = Segment(seg_id=f"{self.doc_id}#{len(self.items) + 1:03d}", doc_id=self.doc_id, kind=kind,
                      text=clean_ws(text), loc=loc, method=method, confidence=round(float(confidence), 3),
                      raw_text=raw_text, data=data)
        self.items.append(seg)
        return seg


def clean_ws(s: str) -> str:
    s = (s or "").replace(" ", " ").replace("", "").replace("•", "")
    return re.sub(r"[ \t]+", " ", re.sub(r"\s*\n\s*", " ", s)).strip()


# --------------------------------------------------------------------------- OCR
@lru_cache(maxsize=1)
def ocr_engine():
    from rapidocr_onnxruntime import RapidOCR  # model-based: DBNet detector + CRNN recogniser (ONNX)
    return RapidOCR()


def run_ocr(img):
    """Returns list of dicts {text, conf, box:(x0,y0,x1,y1), poly}."""
    res, _ = ocr_engine()(img)
    out = []
    for poly, text, conf in res or []:
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        out.append({"text": text, "conf": float(conf), "box": (min(xs), min(ys), max(xs), max(ys)), "poly": poly})
    return out


# --------------------------------------------------------------------------- OCR repair
# Deterministic, auditable post-correction. Two failure modes observed on this corpus:
#   1. inter-word spaces dropped ("Nocalibrationinterval isspecified")
#   2. glyph confusions in numeric context ("Obar" for "0 bar", "DlAGNOSTICS")
# We repair (1) with a dictionary word-segmenter whose vocabulary is built from the
# born-digital documents of the same corpus (so domain words like "PS-04A", "recalibration"
# are known) plus a small English core list; and (2) with narrow, context-anchored rules.
# Raw OCR text is always kept alongside the repaired text.
_CORE_WORDS = """a an the and or of to in on at by for from with without is are was were be been being this that these
those it its as not no do does did done any all only per than then there their which who what when where how should
would could may might must can will shall field service binder copy page quality varies signature date note record
reference reading result point zero mid span prior sensor tag location line technician calibration calibrated points
used use change see target consistent software revision operating pressure setpoint historical comparison figure
evaluate interval specified form frequency confirmed against applicable maintenance schedule included supersedes
sheet data scanned uncontrolled appendix discharge alarm active for threshold shutdown procedure touch list detail
level isolation valve hydraulic fluid emergency stop panel running normal status unit controlled summary component
diagnostics home series power supply main disconnect control relay safety rack driver loop feeds transducer wiring
diagram see electrical schematic distribution interlock interlocks raw scaled value type signal firmware within
tolerance last high low invalid cleared inactive state time description startup open closed reset bar bar""".split()


@lru_cache(maxsize=1)
def _vocab_holder():
    return {"words": set(_CORE_WORDS), "ids": set()}


_GENERIC_ID = r"\b(?:AEG-[A-Z]{2,3}-[A-Z]?\d{2,3}|ECN-\d{4}|[A-Z]{1,4}-\d{1,3}[A-Z]?)\b"
_SHORT_OK = {"a", "an", "as", "at", "be", "by", "do", "in", "is", "it", "no", "of", "on", "or", "to", "we", "if"}


def extend_vocab(texts):
    """Vocabulary + identifier lexicon from born-digital documents of the same corpus."""
    v = _vocab_holder()
    for t in texts:
        for w in re.findall(r"[A-Za-z]{2,}", t or ""):
            v["words"].add(w.lower())
        for i in re.findall(_GENERIC_ID, t or ""):
            v["ids"].add(i)


def _segment_alpha(run: str) -> str:
    """Split a letters-only run into vocabulary words. Only accepted if EVERY piece is a known
    word (pieces < 3 letters must be function words), otherwise the run is left untouched -
    we prefer an unsplit token over inventing words (e.g. surnames like 'Okafor')."""
    vocab = _vocab_holder()["words"]
    low = run.lower()
    n = len(low)
    INF = 10 ** 9
    best = [0] + [INF] * n
    back = [0] * (n + 1)
    for i in range(1, n + 1):
        for j in range(max(0, i - 20), i):
            piece = low[j:i]
            if piece in vocab and (len(piece) >= 3 or piece in _SHORT_OK) and best[j] < INF:
                if best[j] + 1 < best[i]:
                    best[i], back[i] = best[j] + 1, j
    if best[n] >= INF:
        return run
    out, i = [], n
    while i > 0:
        j = back[i]
        out.append(run[j:i])
        i = j
    return " ".join(reversed(out))


def repair_ocr(text: str) -> str:
    t = text
    # (2) glyph confusions anchored to numeric context
    t = re.sub(r"(?<![A-Za-z])O(?=\s?bar\b)", "0", t)          # "Obar" -> "0bar"
    t = re.sub(r"(?<=\d)O|O(?=\d)", "0", t)                     # "1O0" -> "100"
    t = re.sub(r"(?<=[A-Z])l(?=[A-Z])", "I", t)                # "DlAGNOSTICS" -> "DIAGNOSTICS"
    t = re.sub(r"(AEG-DWG-[A-Z]\d)\s+(\d)", r"\1\2", t)          # "AEG-DWG-W0 3" -> "AEG-DWG-W03"
    # (1) protect identifiers already known from born-digital docs (longest first), then
    # re-insert spaces inside the remaining letter runs
    ids = sorted(_vocab_holder()["ids"], key=len, reverse=True)
    pat = "(" + "|".join(re.escape(i) for i in ids) + ")" if ids else None
    parts = re.split(pat, t) if pat else [t]
    rebuilt = []
    vocab = _vocab_holder()["words"]
    for p in parts:
        if p is None:
            continue
        if ids and p in ids:
            rebuilt.append(f" {p} ")
            continue
        p = re.sub(r"(\d)\s*(bar|VDC)\b", r"\1 \2", p)
        p = re.sub(r"(?<=\d)(?=[a-z]{3,})", " ", p)              # "180bar" / "3.2operating"
        p = re.sub(r"(?<=[a-z])(?=\d)", " ", p)                  # "was180"
        p = re.sub(r"(?<=[a-z])\(", " (", p)                     # "change(see"

        def fix(m):
            w = m.group(0)
            return w if (w.lower() in vocab or len(w) <= 3) else _segment_alpha(w)
        rebuilt.append(re.sub(r"[A-Za-z]+", fix, p))
    t = "".join(rebuilt)
    t = re.sub(r"\s+([,.;:)])", r"\1", t)
    t = re.sub(r"([(])\s+", r"\1", t)
    t = re.sub(r"(?<=[A-Za-z0-9])\s*-\s*(?=[A-Z][a-z])", " - ", t)
    t = re.sub(r"([,;:])(?=[A-Za-z0-9])", r"\1 ", t)
    t = re.sub(r"(?<=[a-z)])\.(?=[A-Z])", ". ", t)
    return re.sub(r"\s+", " ", t).strip()
