"""Intermediate knowledge representation (IKR) for the Aegis ingestion system.

Five layers, each referencing the one below by ID so that every answer can be
walked back to a byte range / bbox / cell in a source file:

    Document  -> what file, what kind of authority it carries, what scope it applies to
    Segment   -> an addressable piece of evidence inside a document (with locator + method)
    Entity    -> a canonical real-world thing, with every alias and *why* we linked it
    Claim     -> a typed (subject, predicate, value) fact with version scope, status,
                 trust and evidence segment IDs
    Conflict  -> a set of claims that disagree on the same (subject, predicate), and how
                 (or whether) the disagreement is explained

Nothing is ever overwritten: competing values coexist as separate claims and the
disagreement is materialised as a Conflict record.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional


# --------------------------------------------------------------------------- scope
def rev_tuple(rev: Optional[str]):
    if rev is None:
        return None
    parts = [p for p in str(rev).strip(". ").split(".") if p.isdigit()]
    return tuple(int(p) for p in parts) if parts else None


@dataclass
class RevScope:
    """Software-revision applicability: [min_rev, max_rev) . None = unbounded.

    `units` carries non-revision applicability qualifiers that we can detect but
    cannot evaluate (e.g. "Line 4/5 configurations", "units manufactured after 2024").
    `known` = False means the source gives no applicability information at all
    (different from "applies to all revisions").
    """
    min_rev: Optional[str] = None
    max_rev: Optional[str] = None
    units: Optional[str] = None
    known: bool = True
    text: str = ""

    def overlaps(self, other: "RevScope") -> bool:
        if not self.known or not other.known:
            return True  # unknown scope can't be ruled out
        lo = max([r for r in (rev_tuple(self.min_rev), rev_tuple(other.min_rev)) if r] or [(0,)])
        his = [r for r in (rev_tuple(self.max_rev), rev_tuple(other.max_rev)) if r]
        hi = min(his) if his else (999,)
        return lo < hi

    def label(self) -> str:
        if not self.known:
            return "applicability not stated"
        if self.min_rev and self.max_rev:
            s = f"software rev {self.min_rev} to <{self.max_rev}"
        elif self.min_rev:
            s = f"software rev {self.min_rev} and later"
        elif self.max_rev:
            s = f"software rev before {self.max_rev}"
        else:
            s = "all revisions (no revision qualifier)"
        if self.units:
            s += f"; {self.units}"
        return s


# --------------------------------------------------------------------------- documents
@dataclass
class Document:
    doc_id: str                 # stable short id, e.g. "AEG-OM-700" or file stem
    path: str                   # relative path inside the dataset
    fmt: str                    # pdf | pdf-scanned | html | xlsx | docx | pptx | png | json
    title: str = ""
    doc_number: Optional[str] = None
    revision: Optional[str] = None
    doc_class: str = "unknown"  # manual | change_notice | reference | drawing | screenshot | ...
    trust_tier: str = "unknown" # see config.TRUST_TIERS
    trust: float = 0.5          # numeric weight used for ranking only
    status: str = "current"     # current | superseded | uncontrolled | unreviewed | out_of_scope
    normative: bool = True      # does it *define* behaviour/specs (vs. observe/restate it)?
    scope: RevScope = field(default_factory=lambda: RevScope(known=False))
    classification_reasons: list = field(default_factory=list)
    ingest: dict = field(default_factory=dict)  # method, pages, ocr stats, warnings


# --------------------------------------------------------------------------- evidence
@dataclass
class Segment:
    seg_id: str
    doc_id: str
    kind: str          # heading|paragraph|list_item|table_row|kv|ocr_line|graph_node|graph_edge|json_leaf|slide_text|note
    text: str
    loc: dict          # page, section, bbox, table, row, sheet, cell, slide, json_path ...
    method: str        # native_text | table_parse | vector_geometry | raster_geometry | ocr | dom | json | office_xml
    confidence: float = 1.0
    raw_text: Optional[str] = None   # pre-normalisation text (OCR before correction)
    data: Optional[dict] = None      # structured payload: table header/cells, graph edge, json value

    def locator(self) -> str:
        l = self.loc
        parts = []
        for k in ("page", "slide", "sheet", "cell", "row", "section", "json_path", "region"):
            if l.get(k) not in (None, ""):
                parts.append(f"{k}={l[k]}")
        return ", ".join(parts)


# --------------------------------------------------------------------------- entities
@dataclass
class Alias:
    surface: str
    key: str                 # normalisation key used for matching
    rule: str                # how it was linked (register_alias, id_format_variant, textual_equivalence, ...)
    evidence: list           # seg_ids
    confidence: float
    note: str = ""


@dataclass
class Entity:
    entity_id: str           # canonical id (register ID when one exists)
    etype: str               # component | alarm | procedure | document | software_revision | wiring_ref | location | system
    name: str
    aliases: list = field(default_factory=list)       # [Alias]
    registered: bool = False                          # appears in the component register
    distinct_from: list = field(default_factory=list) # [{entity, reason, evidence}]


# --------------------------------------------------------------------------- claims
@dataclass
class Claim:
    claim_id: str
    subject: str             # entity_id
    predicate: str           # controlled vocabulary, see config.PREDICATES
    value: Any
    unit: Optional[str] = None
    qualifiers: dict = field(default_factory=dict)
    scope: RevScope = field(default_factory=lambda: RevScope(known=False))
    kind: str = "spec"       # spec | procedure | observation | record | metadata | statement | mapping | topology | absence
    status: str = "current"  # current | historical | superseded | planned | unverified
    doc_id: str = ""
    evidence: list = field(default_factory=list)  # seg_ids
    method: str = ""         # e.g. "rule:value_scope", "table:alarm_reference", "geometry:vector"
    extraction_conf: float = 1.0
    trust: float = 0.5
    text: str = ""           # human-readable rendering of the claim

    @property
    def confidence(self) -> float:
        return round(self.extraction_conf * self.trust, 3)


@dataclass
class Conflict:
    conflict_id: str
    subject: str
    predicate: str
    claim_ids: list
    kind: str                # version_scoped | superseded_source | observation_deviation | reference_mismatch | unresolved
    resolution: str          # what a reader should believe, and why (never deletes a claim)
    explanation: str


def to_dict(obj) -> Any:
    if hasattr(obj, "__dataclass_fields__"):
        return asdict(obj)
    return obj
