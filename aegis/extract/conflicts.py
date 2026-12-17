"""Conflict detection. Claims are never deleted or overwritten; disagreements are materialised
as Conflict records with a typed explanation:

  version_scoped        values differ but scopes are disjoint (e.g. 180 bar <3.2 vs 200 bar >=3.2)
                        -> not a contradiction; both true for their units
  superseded_source     one side comes from a superseded document
  observation_deviation a field observation / reported value disagrees with a specification
                        whose applicability to that unit cannot be established
  reference_mismatch    a document cites another document at a revision different from the one ingested
  unresolved            same scope, same predicate, different values, comparable authority
"""
from __future__ import annotations

import re
from collections import defaultdict
from itertools import combinations

from ..model import Conflict

COMPARABLE = {"normal_operating_pressure", "observed_pressure", "located_at", "alarm_threshold", "reset_prohibition",
              "alarm_persistence_action", "release_date", "requires_firmware"}


def _norm(v):
    if isinstance(v, dict):
        for k in ("value", "max_bar", "after_seconds"):
            if k in v:
                return v[k]
        return tuple(sorted((k, str(x)) for k, x in v.items()))
    if isinstance(v, str):
        return v.strip().lower()
    return v


def detect_conflicts(claims, docs):
    docmap = {d.doc_id: d for d in docs}
    out = []
    groups = defaultdict(list)
    for c in claims:
        p = c.predicate
        if p == "observed_pressure":
            p = "normal_operating_pressure"      # observations are compared against the spec they test
        if p in COMPARABLE:
            groups[(c.subject, p)].append(c)
    for (subj, pred), cs in groups.items():
        vals = {_norm(c.value) for c in cs}
        if len(vals) < 2:
            continue
        pairs = []
        for a, b in combinations(cs, 2):
            if _norm(a.value) == _norm(b.value):
                continue
            pairs.append(_classify(a, b, docmap))
        kinds = {p["kind"] for p in pairs}
        order = ["unresolved", "observation_deviation", "superseded_source", "version_scoped"]
        kind = next(k for k in order if k in kinds)
        by_val = defaultdict(list)
        for c in cs:
            by_val[str(_norm(c.value))].append(c)
        lines = []
        for v, group in by_val.items():
            srcs = ", ".join(sorted({f"{x.doc_id}[{x.scope.label()}; {x.kind}; {x.status}]" for x in group}))
            lines.append(f"{v}: {srcs}")
        out.append(Conflict(conflict_id=f"X{len(out) + 1:03d}", subject=subj, predicate=pred,
                            claim_ids=[c.claim_id for c in cs], kind=kind,
                            resolution=_resolution(kind, cs, pairs),
                            explanation=" | ".join(lines) + " || pairwise: " +
                                        "; ".join(sorted({p['why'] for p in pairs}))))
    out.extend(_reference_mismatches(claims, docs, start=len(out)))
    return out


def _classify(a, b, docmap):
    da, db = docmap[a.doc_id], docmap[b.doc_id]
    if "observation" in (a.kind, b.kind) or "statement" in (a.kind, b.kind) and \
            (not a.scope.known or not b.scope.known):
        obs = a if a.kind in ("observation", "statement") else b
        return {"kind": "observation_deviation",
                "why": f"{obs.doc_id} ({obs.kind}, {docmap[obs.doc_id].trust_tier}) reports {obs.value} with "
                       f"unknown software revision; cannot be assigned to a spec scope"}
    if a.scope.known and b.scope.known and not a.scope.overlaps(b.scope):
        return {"kind": "version_scoped",
                "why": f"disjoint applicability ({a.scope.label()} vs {b.scope.label()})"}
    if "superseded" in (da.status, db.status):
        old = a if da.status == "superseded" else b
        return {"kind": "superseded_source", "why": f"{old.doc_id} is a superseded revision"}
    return {"kind": "unresolved", "why": f"overlapping scope, different values ({a.doc_id} vs {b.doc_id})"}


def _resolution(kind, cs, pairs):
    if kind == "version_scoped":
        return "No contradiction: each value holds within its own software-revision scope. Answer must state the scope."
    if kind == "superseded_source":
        return "Prefer the current controlled source for current units; the superseded value remains valid only for its stated scope."
    if kind == "observation_deviation":
        specs = sorted({f"{c.value} ({c.scope.label()})" for c in cs if c.kind == "spec" and c.status != "superseded"})
        return ("Unresolved for the observed unit: the observation does not override the specification "
                f"[{'; '.join(specs)}], but it is evidence of a possible field discrepancy that needs a "
                "calibrated measurement and the unit's software revision.")
    return "Unresolved: comparable sources disagree within the same scope. Report both; do not choose."


def _reference_mismatches(claims, docs, start):
    out = []
    ingested = defaultdict(list)
    for d in docs:
        if d.doc_number and d.revision:
            ingested[d.doc_number].append(d)
    for c in claims:
        if c.predicate != "related_document":
            continue
        m = re.match(r"(AEG-[A-Z]{2}-\d{3}) Rev (\d+)", str(c.value))
        if not m:
            continue
        num, rev = m.group(1), m.group(2)
        have = ingested.get(num, [])
        if have and rev not in [d.revision for d in have]:
            hv = ", ".join(f"{d.doc_id} (Rev {d.revision}, {d.status})" for d in have)
            out.append(Conflict(conflict_id=f"X{start + len(out) + 1:03d}", subject=num, predicate="document_revision",
                                claim_ids=[c.claim_id], kind="reference_mismatch",
                                resolution="The cited revision is not in the package; the package holds a different "
                                           "revision. Treat facts from the ingested revision as possibly newer/older "
                                           "than what the citing row describes.",
                                explanation=f"{c.subject} cites {num} Rev {rev}; package contains {hv}"))
    return out
