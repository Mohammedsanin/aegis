"""Build pipeline + persisted knowledge base + query API (the 'tools' the agent calls)."""
from __future__ import annotations

import json
import math
import re
import time
import warnings
from collections import Counter, defaultdict
from dataclasses import asdict

from .config import BUILD, DATASET, KB_PATH
from .model import Alias, Claim, Conflict, Document, Entity, RevScope, Segment

warnings.filterwarnings("ignore")


# =============================================================================== build
def build(dataset=DATASET, out=KB_PATH, verbose=True):
    from .extract.claims import extract_claims
    from .extract.conflicts import detect_conflicts
    from .extract.entities import build_entities, link_wiring_aliases
    from .ingest import ingest_file

    t0 = time.time()
    files = sorted(p for p in dataset.rglob("*") if p.is_file())
    # born-digital first: their vocabulary/identifier lexicon drives OCR repair of the rest
    files.sort(key=lambda p: (p.suffix.lower() == ".png" or "scan" in p.name.lower(), str(p)))
    docs, segs_by_doc, log = [], {}, []
    for p in files:
        rel = str(p.relative_to(dataset)).replace("\\", "/")
        t = time.time()
        try:
            d, segs = ingest_file(p, rel)
        except Exception as e:  # a bad file must not take the KB down; it is reported as a gap
            log.append({"file": rel, "ok": False, "error": repr(e)})
            continue
        docs.append(d)
        segs_by_doc[d.doc_id] = segs
        log.append({"file": rel, "ok": True, "doc_id": d.doc_id, "fmt": d.fmt, "segments": len(segs),
                    "seconds": round(time.time() - t, 2)})
        if verbose:
            print(f"  ingested {rel:<55} {d.fmt:<12} {len(segs):>3} segs  tier={d.trust_tier}")
    R = build_entities(docs, segs_by_doc)
    link_wiring_aliases(R, segs_by_doc)
    released = [d for d in docs if d.doc_class == "revision_history"]
    latest = None
    for d in released:
        for s in segs_by_doc[d.doc_id]:
            if s.kind == "table_row" and "planned" not in s.text.lower():
                latest = s.data["cells"][0]
    claims = extract_claims(docs, segs_by_doc, R, latest)
    # mentions index
    mentions = defaultdict(list)
    for d in docs:
        for s in segs_by_doc[d.doc_id]:
            for eid, surf, a, b in R.find_mentions(s.text + " " + (s.loc.get("section") or "")):
                if s.seg_id not in mentions[eid]:
                    mentions[eid].append(s.seg_id)
            if s.kind == "graph_node" and s.data.get("entity") and s.seg_id not in mentions[s.data["entity"]]:
                mentions[s.data["entity"]].append(s.seg_id)
    unknown_ids = sorted({(i, s.seg_id) for d in docs for s in segs_by_doc[d.doc_id] for i in R.unknown_ids(s.text)})
    conflicts = detect_conflicts(claims, docs)
    kb = {
        "meta": {"built": time.strftime("%Y-%m-%d %H:%M:%S"), "dataset": str(dataset), "seconds": round(time.time() - t0, 1),
                 "latest_released_revision": latest, "ingest_log": log},
        "documents": [asdict(d) for d in docs],
        "segments": [asdict(s) for d in docs for s in segs_by_doc[d.doc_id]],
        "entities": [asdict(e) | {"part_of": e.__dict__.get("part_of")} for e in R.entities.values()],
        "resolution_decisions": R.decisions,
        "confusables": R.confusables,
        "unknown_identifiers": [{"id": i, "seg": s} for i, s in unknown_ids],
        "mentions": mentions,
        "claims": [asdict(c) for c in claims],
        "conflicts": [asdict(c) for c in conflicts],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(kb, indent=1, default=str), encoding="utf-8")
    if verbose:
        print(f"KB: {len(docs)} docs, {len(kb['segments'])} segments, {len(R.entities)} entities, "
              f"{len(claims)} claims, {len(conflicts)} conflicts -> {out} ({kb['meta']['seconds']}s)")
    return kb


# =============================================================================== query API
class KB:
    def __init__(self, path=KB_PATH):
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.raw = raw
        self.docs = {d["doc_id"]: _doc(d) for d in raw["documents"]}
        self.segs = {s["seg_id"]: Segment(**s) for s in raw["segments"]}
        self.entities = {}
        for e in raw["entities"]:
            part_of = e.pop("part_of", None)
            e["aliases"] = [Alias(**a) for a in e["aliases"]]
            ent = Entity(**e)
            ent.__dict__["part_of"] = part_of
            self.entities[ent.entity_id] = ent
        self.claims = {c["claim_id"]: _claim(c) for c in raw["claims"]}
        self.conflicts = [Conflict(**c) for c in raw["conflicts"]]
        self.mentions = raw["mentions"]
        self.decisions = raw["resolution_decisions"]
        self.by_subject = defaultdict(list)
        for c in self.claims.values():
            self.by_subject[c.subject].append(c)
        from .extract.entities import Resolver
        self.R = Resolver()
        self.R.entities = self.entities
        for e in self.entities.values():
            for a in e.aliases:
                if "[contextual" in a.note:
                    continue
                if a.rule in ("canonical_id", "id_format_variant") or re.fullmatch(r"[A-Z0-9]+", a.key) and \
                        re.search(r"\d", a.surface) and len(a.surface) < 12:
                    self.R.id_index[a.key].add(e.entity_id)
                    if not re.search(r"\d", a.surface):
                        self.R.name_index[a.key.lower()].add(e.entity_id)
                else:
                    self.R.name_index[a.key].add(e.entity_id)
        self._idf = None

    # ---------------------------------------------------------------- tools
    def resolve(self, surface):
        return self.R.resolve(surface)

    def find_entities(self, text):
        out = []
        for eid, surf, a, b in self.R.find_mentions(text):
            if eid not in [x[0] for x in out]:
                out.append((eid, surf))
        return out

    def get_claims(self, subject=None, predicate=None, include_out_of_scope=False):
        cs = self.by_subject.get(subject, []) if subject else list(self.claims.values())
        if predicate:
            preds = predicate if isinstance(predicate, (list, tuple, set)) else [predicate]
            cs = [c for c in cs if c.predicate in preds]
        if not include_out_of_scope:
            cs = [c for c in cs if c.status != "out_of_scope"]
        return cs

    def conflicts_for(self, claim_ids):
        ids = set(claim_ids)
        return [x for x in self.conflicts if ids & set(x.claim_ids)]

    def evidence(self, claim):
        out = []
        for sid in claim.evidence:
            s = self.segs.get(sid)
            if not s:
                continue
            d = self.docs[s.doc_id]
            out.append({"seg_id": sid, "doc_id": d.doc_id, "path": d.path, "doc_number": d.doc_number,
                        "revision": d.revision, "trust_tier": d.trust_tier, "locator": s.locator(),
                        "bbox": s.loc.get("bbox"), "method": s.method, "quote": s.text[:300],
                        "raw_ocr": s.raw_text if s.method.startswith("ocr") or "ocr" in s.method else None})
        return out

    def neighbors(self, entity, drawing=None):
        cs = [c for c in self.get_claims(entity, "connects_to")
              if drawing is None or drawing in (c.doc_id, c.qualifiers.get("drawing"))]
        return cs

    def docs_mentioning(self, entity):
        return sorted({self.segs[s].doc_id for s in self.mentions.get(entity, []) if s in self.segs})

    def search(self, query, k=6, include_out_of_scope=True):
        """BM25 over segments - fallback retrieval and 'near-miss' evidence for gaps."""
        if self._idf is None:
            self._toks = {sid: _tok(s.text + " " + (s.loc.get("section") or "")) for sid, s in self.segs.items()}
            df = Counter(t for ts in self._toks.values() for t in set(ts))
            N = len(self._toks)
            self._idf = {t: math.log(1 + (N - n + 0.5) / (n + 0.5)) for t, n in df.items()}
            self._avg = sum(len(v) for v in self._toks.values()) / N
        q = _tok(query)
        scored = []
        for sid, ts in self._toks.items():
            if not include_out_of_scope and self.docs[self.segs[sid].doc_id].status == "out_of_scope":
                continue
            tf = Counter(ts)
            sc = sum(self._idf.get(t, 0) * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * len(ts) / self._avg))
                     for t in q if t in tf)
            if sc > 0:
                scored.append((sc, sid))
        scored.sort(reverse=True)
        return [(round(sc, 2), self.segs[sid]) for sc, sid in scored[:k]]


STOP = set("the a an of to in on at is are was what which who when how does do did for and or with by from be it its "
           "this that any all not only some per according".split())


# quantity <-> unit expansion so that "temperature" retrieves "210°C" (and is then judged, not used)
QUANTITY_UNITS = {"temperature": ["degc", "degf"], "voltage": ["volt"], "pressure": ["bar"], "interval": ["months",
                  "days", "hours"], "mtbf": ["hours"], "failures": ["mtbf"]}


def _tok(s):
    s = re.sub(r"°\s*c\b", " degc ", s.lower())
    s = re.sub(r"°\s*f\b", " degf ", s)
    s = re.sub(r"(\d)\s*v\b", r"\1 volt", s)
    toks = [t for t in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", s) if t not in STOP]
    return toks + [u for t in toks for u in QUANTITY_UNITS.get(t, [])]


def _scope(d):
    return RevScope(**d) if isinstance(d, dict) else d


def _doc(d):
    d = dict(d)
    d["scope"] = _scope(d["scope"])
    return Document(**d)


def _claim(c):
    c = dict(c)
    c["scope"] = _scope(c["scope"])
    return Claim(**c)
