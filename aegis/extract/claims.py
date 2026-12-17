"""Claim extraction. All rules are deterministic and each claim records the rule that produced it.

Why rules and not an LLM here: (1) every value in this corpus that matters is formulaic
(numbers + units + revision phrases + IDs), where regexes are exact and testable; (2) the
evaluation is about provenance and scope - a rule either fires on a span or it does not, so
every claim is reproducible and auditable byte-for-byte; (3) no API dependency at build time.
The cost is recall on free prose phrased in ways no rule anticipates; that loss is measured
(see eval/) and the segment-level lexical search remains as a fallback for the agent.
"""
from __future__ import annotations

import re
from collections import defaultdict

from ..model import Claim, RevScope
from ..scope import find_scope_phrases, parse_scope, scope_for_position, unit_qualifier
from .entities import ID_CANDIDATE, Resolver, id_key, name_key

ABBREV_OK = r"(?<!Proc)(?<!e\.g)(?<!i\.e)(?<!No)(?<!approx)"


def sentences(text):
    parts = re.split(rf"{ABBREV_OK}(?<=[a-z0-9\)%])\.\s+(?=[A-Z\"“])", text)
    return [p.strip() for p in parts if p.strip()]


class ClaimSink:
    def __init__(self, docs, R: Resolver, latest_release):
        self.docs = {d.doc_id: d for d in docs}
        self.R = R
        self.items: list[Claim] = []
        self.latest = latest_release

    def add(self, seg, subject, predicate, value, method, unit=None, qualifiers=None, scope=None, kind=None,
            status=None, conf=None, text=""):
        d = self.docs[seg.doc_id]
        if scope is None:
            scope = d.scope
        if kind is None:
            kind = "spec" if d.normative else "statement"
        if status is None:
            status = _status(d, scope, self.latest)
        c = Claim(claim_id=f"C{len(self.items) + 1:04d}", subject=subject, predicate=predicate, value=value,
                  unit=unit, qualifiers=qualifiers or {}, scope=scope, kind=kind, status=status, doc_id=d.doc_id,
                  evidence=[seg.seg_id] if isinstance(seg.seg_id, str) else list(seg.seg_id), method=method,
                  extraction_conf=round((conf if conf is not None else 0.95) * min(1.0, seg.confidence + 0.02), 3),
                  trust=d.trust, text=text or f"{subject} {predicate} {value}{' ' + unit if unit else ''}")
        self.items.append(c)
        return c


def _status(d, scope, latest):
    if d.status == "superseded":
        return "superseded"
    if d.status in ("unreviewed",):
        return "unverified"
    if d.status == "out_of_scope":
        return "out_of_scope"
    from ..model import rev_tuple
    if scope and scope.known and scope.max_rev and latest and \
            rev_tuple(scope.max_rev) <= rev_tuple(latest)[:len(rev_tuple(scope.max_rev))]:
        return "historical"
    return "current"


def _ents(R, text, etype=None):
    out = []
    for eid, surf, a, b in R.find_mentions(text):
        if etype is None or R.entities[eid].etype in (etype if isinstance(etype, tuple) else (etype,)):
            if eid not in out:
                out.append(eid)
    return out


# =============================================================================== main
def extract_claims(docs, segs_by_doc, R: Resolver, latest_release):
    S = ClaimSink(docs, R, latest_release)
    for d in docs:
        if d.status == "out_of_scope":
            continue  # noise documents are ingested + searchable, but contribute no claims
        segs = segs_by_doc[d.doc_id]
        for i, s in enumerate(segs):
            if s.kind == "table_row":
                _table_row(S, d, s)
            elif s.kind == "kv":
                _kv(S, d, s, segs)
            elif s.kind == "json_leaf":
                _json_leaf(S, d, s)
            elif s.kind == "graph_edge":
                _graph_edge(S, d, s, segs)
            elif s.kind in ("paragraph", "list_item", "note", "footnote", "slide_text", "metadata", "banner",
                            "ocr_line"):
                _prose(S, d, s, segs, i)
    _config_mappings(S, segs_by_doc)
    return S.items


# =============================================================================== tables
def _table_row(S: ClaimSink, d, s):
    R = S.R
    h = [x.lower() for x in s.data["header"]]
    row = dict(zip(h, s.data["cells"]))
    if "component id (as printed)" in h:
        cid = row["component id (as printed)"]
        if row.get("location"):
            S.add(s, cid, "located_at", row["location"], "table:register", text=f"{cid} is located at "
                                                                                f"{row['location']}")
        if row.get("status"):
            S.add(s, cid, "register_status", row["status"], "table:register",
                  text=f"{cid} register status: {row['status']}")
        notes = row.get("notes", "")
        m = re.search(r"Superseded by ([A-Z]{1,4}-\d+[A-Z]?)\s*(?:effective|as of)?\s*(?:software )?rev(?:ision)?\s*"
                      r"(\d+(?:\.\d+)*)?", notes)
        if m:
            sc = RevScope(min_rev=m.group(2), text=m.group(0)) if m.group(2) else RevScope(known=False)
            S.add(s, m.group(1), "supersedes", cid, "table:register_notes", scope=sc,
                  text=f"{m.group(1)} supersedes {cid}" + (f" effective software rev {m.group(2)}" if m.group(2) else ""))
            if m.group(2):
                S.add(s, cid, "valid_until_revision", m.group(2), "table:register_notes",
                      scope=RevScope(max_rev=m.group(2), text=m.group(0)), status="historical",
                      text=f"{cid} applies to software revisions before {m.group(2)}")
        m = re.search(r"firmware\s*(?:>=|at revision|of at least)\s*(\d+(?:\.\d+)*)", notes, re.I)
        if m:
            S.add(s, cid, "requires_firmware", m.group(1), "table:register_notes",
                  scope=RevScope(min_rev=m.group(1), text=m.group(0)),
                  text=f"{cid} requires controller firmware >= {m.group(1)}")
        for v in re.findall(r"(\d{3})(?::(\d{2,3}))?\s*V\b", notes):
            S.add(s, cid, "supply_rating", f"{v[0]}:{v[1]}V" if v[1] else f"{v[0]}V", "table:register_notes",
                  qualifiers={"context": notes}, text=f"{cid}: {notes}")
        if "corresponds to" in notes:
            tgt = _ents(R, notes.split("corresponds to", 1)[1])
            for t in tgt:
                S.add(s, cid, "signal_loop_of", t, "table:register_notes", text=f"{cid}: {notes}")
    elif {"reference", "component", "function"} <= set(h):
        ref = row["reference"]
        eids = R.lookup(ref) or R.lookup(row["component"])
        for eid in eids:
            S.add(s, eid, "function", row["function"], "table:key_components",
                  text=f"{eid} ({row['component']}): {row['function']}")
    elif h[:2] == ["alarm", "condition"]:
        _alarm_row(S, d, s, row)
    elif h[:2] == ["software revision", "release date"]:
        rev = row["software revision"]
        date = row["release date"]
        planned = "planned" in date.lower()
        sc = RevScope(min_rev=rev, text=f"software revision {rev}")
        S.add(s, f"SW-{rev}", "release_date", re.sub(r"\s*\(planned\)", "", date), "table:revision_history",
              qualifiers={"planned": planned}, scope=sc, status="planned" if planned else "current",
              text=f"Software revision {rev} release date {date}")
        S.add(s, f"SW-{rev}", "revision_change", row.get("summary of changes", ""), "table:revision_history",
              scope=sc, status="planned" if planned else "current",
              text=f"Rev {rev}: {row.get('summary of changes', '')}")
        for ref in re.findall(r"(ECN-\d{4}|AEG-[A-Z]{2}-\d{3} Rev \d+)", row.get("related documents", "")):
            S.add(s, f"SW-{rev}", "related_document", ref, "table:revision_history", scope=sc,
                  status="planned" if planned else "current", text=f"Rev {rev} related document: {ref}")
        # prose inside the summary cell ("PS-04 replaced by PS-04A", "from 180 bar to 200 bar")
        summ = row.get("summary of changes", "")
        for m in re.finditer(r"([A-Z]{1,4}-\d+[A-Z]?) replaced by ([A-Z]{1,4}-\d+[A-Z]?)", summ):
            S.add(s, m.group(2), "supersedes", m.group(1), "rule:replaced_by", scope=sc,
                  text=f"{m.group(2)} replaces {m.group(1)} from software rev {rev}")
        for m in re.finditer(r"from (\d+) bar to (\d+) bar", summ):
            _from_to(S, s, "HPU", m, rev, f"revision history row {rev}")
    elif h[:2] == ["term", "definition"]:
        for eid in R.lookup(re.sub(r"\(.*?\)", "", row["term"])) or R.lookup(row["term"]):
            S.add(s, eid, "definition", row["definition"], "table:glossary", text=f"{row['term']}: {row['definition']}")
    elif h[:2] == ["check", "what good looks like"]:
        _precondition(S, d, s, f"{row['check']}: {row['what good looks like']}", "table:training_checklist")
    elif "tag" in h and "state" in h:
        tag = row.get("tag", "")
        for eid in R.lookup(tag):
            S.add(s, eid, "observed_state", row.get("state"), "ocr:hmi_alarm_list", kind="observation",
                  qualifiers={"time": row.get("time") or None, "row_index": row.get("#") or None,
                              "ocr_missing_cells": s.data.get("ocr_missing_cells")},
                  text=f"HMI alarm list: {tag} {row.get('description')} {row.get('state')} at {row.get('time')}")
    elif h[:4] == ["point", "reference", "reading", "result"]:
        S.add(s, _record_subject(S, s.doc_id) or "_CAL_", "calibration_point", row, "ocr:calibration_table", kind="record",
              text=f"calibration point {row['point']}: ref {row['reference']} read {row['reading']} {row['result']}")


def _alarm_row(S, d, s, row):
    aid = row["alarm"]
    cond = row["condition"]
    S.add(s, aid, "alarm_condition", cond, "table:alarm_reference", text=f"{aid}: {cond}")
    m = re.search(r"(below|above|under|over)\s+(\d+)\s*(bar)", cond, re.I)
    if m:
        op = "<" if m.group(1).lower() in ("below", "under") else ">"
        S.add(s, aid, "alarm_threshold", {"op": op, "value": int(m.group(2))}, "table:alarm_reference",
              unit="bar", qualifiers={"quantity": "hydraulic pressure"},
              text=f"{aid} raised when hydraulic pressure {op} {m.group(2)} bar")
    S.add(s, aid, "alarm_indication", row.get("panel indication"), "table:alarm_reference",
          text=f"{aid} panel indication {row.get('panel indication')}")
    raw = next((c for hh, c in zip(s.data["header"], s.data.get("raw_cells", s.data["cells"]))
                if hh.lower().startswith("possible")), row.get("possible cause(s)", ""))
    for k, cause in enumerate(re.split(r"\s*(?:^|\s)\d\.\s+", " " + raw.replace("\n", " ")), 0):
        cause = cause.strip()
        if cause:
            S.add(s, aid, "alarm_possible_cause", cause, "table:alarm_reference", qualifiers={"order": k},
                  text=f"{aid} possible cause {k}: {cause}")
    act = row.get("required action", "")
    S.add(s, aid, "alarm_required_action", act, "table:alarm_reference", text=f"{aid} required action: {act}")
    m = re.search(r"persistent\s*>\s*(\d+)\s*s,?\s*run (Shutdown Proc(?:edure|\.)?\s*([\d.]+))(\*)?", act)
    if m:
        S.add(s, aid, "alarm_persistence_action", {"after_seconds": int(m.group(1)),
                                                   "action": f"Shutdown Procedure {m.group(3)}"},
              "table:alarm_reference", qualifiers={"footnote": "*" if m.group(4) else None},
              text=f"If {aid} persists > {m.group(1)} s: run Shutdown Procedure {m.group(3)}")


def _from_to(S, s, subject, m, eff_rev, where):
    old, new = int(m.group(1)), int(m.group(2))
    S.add(s, subject, "normal_operating_pressure", old, "rule:from_to", unit="bar",
          scope=RevScope(max_rev=eff_rev, text=f"before {eff_rev} ({where})"),
          text=f"Normal HPU discharge pressure {old} bar before software rev {eff_rev}")
    S.add(s, subject, "normal_operating_pressure", new, "rule:from_to", unit="bar",
          scope=RevScope(min_rev=eff_rev, units=unit_qualifier(s.text), text=f"from {eff_rev} ({where})"),
          text=f"Normal HPU discharge pressure {new} bar from software rev {eff_rev}")
    S.add(s, subject, "pressure_setpoint_change", {"from": old, "to": new, "effective_rev": eff_rev},
          "rule:from_to", unit="bar", scope=RevScope(min_rev=eff_rev, text=where),
          text=f"Setpoint changed {old} -> {new} bar effective rev {eff_rev} ({where})")


# =============================================================================== key/value
def _kv(S, d, s, segs):
    R = S.R
    k, v = s.data["key"], s.data["value"]
    if d.doc_class == "change_notice":
        S.add(s, d.doc_id, "doc_field", {"field": k, "value": v}, "kv:ecn_header", kind="metadata",
              text=f"{d.doc_number} {k}: {v}")
        if k.lower() == "title":
            m = re.search(r"\(([A-Z]{1,4}-\d+[A-Z]?)\s*(?:→|->|to)\s*([A-Z]{1,4}-\d+[A-Z]?)\)", v)
            if m:
                eff = next((x.data["value"] for x in segs if x.kind == "kv" and x.data["key"] == "Effective"), "")
                rev = re.search(r"([\d.]+)", eff)
                S.add(s, f"{m.group(1)}->{m.group(2)}", "change_introduced_by", d.doc_id, "kv:ecn_title",
                      kind="metadata", qualifiers={"from": m.group(1), "to": m.group(2),
                                                   "effective": eff, "status": "Released"},
                      scope=RevScope(min_rev=rev.group(1), text=eff) if rev else RevScope(known=False),
                      text=f"{d.doc_number} introduced the change {m.group(1)} -> {m.group(2)} (effective {eff})")
        if k.lower() == "references":
            for ref in re.findall(r"ECN-\d{4}", v):
                S.add(s, d.doc_id, "references_doc", ref, "kv:ecn_header", kind="metadata",
                      text=f"{d.doc_number} references {ref}")
        return
    if d.doc_class == "hmi_screenshot":
        if k == "SW REV":
            S.add(s, d.doc_id, "observed_software_revision", v, "ocr:hmi_title_bar", kind="observation",
                  text=f"{d.doc_id} shows SW REV {v}")
            return
        if k.lower() == "tag":
            ents = R.lookup(v)
            S.add(s, d.doc_id, "displayed_tag", v, "ocr:hmi_kv", kind="observation",
                  qualifiers={"resolves_to": sorted(ents), "resolution": R.resolve(v)},
                  text=f"{d.doc_id} displays sensor tag '{v}'")
            return
        subj = (_ents(R, k) or _ents(R, " ".join([k] + (s.data.get("key_detail") or [])))
                or [x for x in _ents(R, next((p.text for p in segs if p.kind == "kv" and p.data["key"].lower() == "tag"
                                               and p.doc_id == s.doc_id), ""))])
        target = subj[0] if subj else d.doc_id
        S.add(s, target, "observed_value", {"field": k, "value": v}, "ocr:hmi_kv", kind="observation",
              qualifiers={"panel": s.loc.get("section"), "observed_firmware": d.ingest.get("observed_firmware")},
              text=f"HMI {s.loc.get('section') or ''}: {k} = {v}")
        if (s.loc.get("section") or "").upper().startswith("STARTUP INTERLOCK"):
            _precondition(S, d, s, f"{k}: {v}", "ocr:hmi_interlock_panel", kind="observation")
        return
    if d.doc_class == "calibration_record":
        S.add(s, _record_subject(S, s.doc_id) or "_CAL_", "calibration_field", {"field": k, "value": v}, "ocr:kv",
              kind="record",
              text=f"Calibration record {k}: {v}")


# =============================================================================== json
def _json_leaf(S, d, s):
    p, v = s.data["path"], s.data["value"]
    S.add(s, "CONFIG", "config_value", {"path": p, "value": v}, "json:leaf", kind="config",
          qualifiers={"firmware": d.ingest.get("observed_firmware")}, text=f"config {p} = {v}")
    if p.startswith("startup_interlocks.") and v is not None:
        key = p.split(".", 1)[1]
        _precondition(S, d, s, f"{key.replace('_', ' ')}: {v}", "json:startup_interlocks", kind="config")
    if p == "controller_reset.max_pressure_bar_allowed_for_reset" and v is not None:
        S.add(s, "PLC-03", "reset_prohibition", {"when": f"pressure > {v} bar", "max_bar": v}, "json:controller_reset",
              kind="config", unit="bar", text=f"Firmware blocks PLC-03 reset above {v} bar")


# =============================================================================== graph
def _graph_edge(S, d, s, segs):
    nodes = {x.seg_id: x for x in segs if x.kind == "graph_node"}
    a = nodes[s.data["a_seg"]].data.get("entity")
    b = nodes[s.data["b_seg"]].data.get("entity")
    if not a or not b:
        return
    s.data["a_entity"], s.data["b_entity"] = a, b
    q = {"drawing": d.doc_number or d.doc_id, "line_meaning": s.data.get("meaning"), "colour": s.data.get("colour"),
         "crosses_without_junction": s.data.get("crosses_without_junction") or None, "method": s.method}
    for x, y in ((a, b), (b, a)):
        S.add(s, x, "connects_to", y,
              "geometry:" + ("vector" if s.method == "vector_geometry" else "raster_hough"), kind="topology",
              qualifiers=q, conf=0.97 if s.method == "vector_geometry" else 0.8,
              text=f"{x} -- {y} ({s.data.get('meaning') or 'line'}) per {d.doc_number or d.doc_id}")
        S.items[-1].evidence = [s.seg_id, s.data["a_seg"], s.data["b_seg"]]


# =============================================================================== prose
PRESSURE_RE = re.compile(r"(\d{2,3})\s*bar\b")


def _prose(S: ClaimSink, d, s, segs, idx):
    R = S.R
    text = s.text
    # ---- startup preconditions: list items following "Before starting, verify:"
    if s.kind == "list_item":
        prev = next((segs[j] for j in range(idx - 1, -1, -1) if segs[j].kind not in ("list_item",)), None)
        if prev is not None and re.search(r"before start\w*,?\s*verify", prev.text, re.I):
            _precondition(S, d, s, text, "rule:before_starting_list")
    # ---- HMI big-number readout inside a panel titled with a quantity ("HPU DISCHARGE PRESSURE")
    if d.doc_class == "hmi_screenshot" and re.fullmatch(r"\d+(?:\.\d+)?", text) and \
            "PRESSURE" in (s.loc.get("section") or "").upper():
        S.add(s, "HPU", "observed_pressure", float(text) if "." in text else int(text), "ocr:hmi_readout",
              unit="bar (unit glyph not recovered by OCR; inferred from panel)", kind="observation",
              qualifiers={"panel": s.loc.get("section"), "observed_firmware": d.ingest.get("observed_firmware")},
              scope=RevScope(min_rev="3.2", max_rev="3.3", text="screen title bar SW REV 3.2") if
              d.ingest.get("observed_firmware") else RevScope(known=False), text=f"HMI readout {text} in panel "
                                                                                f"{s.loc.get('section')}")
        return
    for sent in sentences(text):
        _sentence(S, d, s, sent, text)


def _sentence(S, d, s, sent, full):
    R = S.R
    low = sent.lower()
    ents = _ents(R, sent)
    # ---- prohibitions
    if re.search(r"\b(do not|do not|must not|never)\b", low, re.I):
        if "reset" in low and "controller" in low or ("reset" in low and "PLC" in sent):
            m = re.search(r"above (\d+) bar", sent)
            S.add(s, "PLC-03", "reset_prohibition",
                  {"when": f"hydraulic pressure above {m.group(1)} bar" if m else sent, "max_bar": int(m.group(1)) if m else None},
                  "rule:prohibition_reset", unit="bar", text=sent)
        elif re.search(r"\bstart\b", low) and ("panel" in low or "unit" in low):
            subj = "HPU" if "HPU" in ents or "unit" in low else (ents[0] if ents else "HPU")
            S.add(s, subj, "startup_prohibition", sent, "rule:prohibition_start", text=sent)
        elif re.search(r"\b(operate|run)\b.*panel removed", low):
            S.add(s, "HPU", "startup_prohibition", sent, "rule:prohibition_operate", text=sent)
    # ---- reset permitted condition (positive form)
    m = re.search(r"reset is only permitted when pressure.*?below (\d+) bar", sent, re.I)
    if m:
        S.add(s, "PLC-03", "reset_prohibition", {"when": f"pressure not below {m.group(1)} bar (as read by the "
                                                         "active sensor)", "max_bar": int(m.group(1))},
              "rule:reset_permitted_when", unit="bar", text=sent)
        _evaluated_on(S, s, sent, "PLC-03", "reset_pressure_sensor")
    m = re.search(r"Bleed pressure below (\d+) bar first", sent)
    if m:
        S.add(s, "PLC-03", "reset_precondition_action", f"bleed pressure below {m.group(1)} bar (manual bleed, "
                                                        "Section 8) before reset", "rule:reset_action", text=sent)
    # ---- reason for a prohibition (consequence)
    if re.search(r"uncommanded", low):
        S.add(s, "PLC-03", "reset_hazard", sent, "rule:reset_hazard", text=sent)
    # ---- alarm persistence -> action
    m = re.search(r"(?:alarm )?(A\d{2}) persists (?:for )?(?:more than|beyond|longer than|>)\s*(\d+)\s*(?:s\b|sec|seconds)"
                  r".*?(?:execute|run|perform) (Shutdown Proc(?:edure|\.)?\s*([\d.]+\d))", sent, re.I)
    if m:
        S.add(s, m.group(1), "alarm_persistence_action", {"after_seconds": int(m.group(2)),
                                                          "action": f"Shutdown Procedure {m.group(4)}"},
              "rule:persistence_action", text=sent)
    m = re.search(r"(Shutdown Procedure [\d.]*\d) applies only when (A\d{2}) persists beyond (\d+) seconds", sent)
    if m:
        S.add(s, m.group(2), "alarm_persistence_action", {"after_seconds": int(m.group(3)), "action": m.group(1),
                                                          "transient_exempt": True},
              "rule:persistence_footnote", text=sent)
    if re.search(r"do not attempt to clear .*by silencing", low):
        a = re.search(r"(A\d{2})", sent)
        S.add(s, a.group(1) if a else "A17", "alarm_prohibited_action", sent, "rule:prohibition_alarm", text=sent)
    if re.search(r"may clear on its own|transient", low) and re.search(r"A\d{2}", sent):
        S.add(s, re.search(r"(A\d{2})", sent).group(1), "alarm_transient_behaviour", sent, "rule:alarm_transient",
              text=sent)
    # ---- procedure definitions
    m = re.search(r"(Shutdown Procedure [\d.]*\d):\s*(.+)$", sent)
    if m:
        steps = [x.strip(" .") for x in re.split(r",\s*(?:then\s+)?|\s+then\s+", m.group(2)) if x.strip(" .")]
        S.add(s, m.group(1).replace(" ", "-"), "procedure_step", steps, "rule:procedure_definition", kind="procedure",
              text=f"{m.group(1)}: " + "; ".join(steps))
    # ---- supersession / replacement
    for m in re.finditer(r"([A-Z]{1,4}-\d+[A-Z]?) is (?:superseded|replaced) by (?:pressure sensor )?([A-Z]{1,4}-\d+[A-Z]?)",
                         sent):
        sc = parse_scope(sent)
        if not sc.known and S.docs[s.doc_id].doc_class == "change_notice":
            sc = S.docs[s.doc_id].scope
        S.add(s, m.group(2), "supersedes", m.group(1), "rule:superseded_by", scope=sc,
              text=f"{m.group(2)} supersedes {m.group(1)} ({sc.label()})")
    m = re.search(r"([A-Z]{1,4}-\d+[A-Z]?)\b.{0,80}?not a form-fit-function replacement for ([A-Z]{1,4}-\d+[A-Z]?)", sent)
    if m:
        S.add(s, m.group(1), "not_interchangeable_with", m.group(2), "rule:ffr", text=sent)
    m = re.search(r"[\"\u201c]([^\"\u201d]+)[\"\u201d] is .{0,80}?not covered in (?:the )?([^.;]+)", sent)
    if m:
        for eid in R.lookup(m.group(1)):
            S.add(s, eid, "not_covered_in", m.group(2).strip(), "rule:not_covered", kind="statement",
                  qualifiers={"applies_to": unit_qualifier(sent)}, text=sent)
    m = re.search(r"(\d{2,3})\s*(?:bar)?\s+like the (manual|spec\w*|docs?) says", sent)
    if m:
        S.add(s, "HPU", "normal_operating_pressure", int(m.group(1)), "rule:reported_spec", unit="bar",
              kind="statement", qualifiers={"attributed_to": f"'the {m.group(2)}' (revision not identified)"},
              scope=RevScope(known=False, text="author did not record software revision"), text=sent)
    m = re.search(r"firmware must be at revision ([\d.]+) or later to read ([A-Z]{1,4}-\d+[A-Z]?)", sent)
    if m:
        S.add(s, m.group(2), "requires_firmware", m.group(1), "rule:requires_firmware",
              scope=RevScope(min_rev=m.group(1), text=m.group(0)), text=sent)
    # ---- set-point change "revised from X bar to Y bar"
    m = re.search(r"(?:revised|changed|update[d]?) from (\d+) bar to (\d+) bar", sent)
    if m:
        eff = S.docs[s.doc_id].scope.min_rev or (parse_scope(full).min_rev)
        _from_to(S, s, "HPU", m, eff, f"{S.docs[s.doc_id].doc_number or s.doc_id}")
        if S.docs[s.doc_id].doc_class == "change_notice":
            S.add(s, "HPU.normal_operating_pressure", "change_introduced_by", s.doc_id, "rule:ecn_change",
                  kind="metadata", qualifiers={"from": m.group(1) + " bar", "to": m.group(2) + " bar",
                                               "effective": f"software revision {eff}"},
                  scope=RevScope(min_rev=eff, text=f"software revision {eff}"),
                  text=f"{S.docs[s.doc_id].doc_number} changed normal HPU discharge pressure "
                       f"{m.group(1)} -> {m.group(2)} bar effective rev {eff}")
        if re.search(r"manufactured after \d{4}", sent):
            S.add(s, "HPU", "setpoint_rationale", sent, "rule:rationale", scope=parse_scope(sent), text=sent)
    elif re.search(r"higher setpoint|deliberate process change", low):
        S.add(s, "HPU", "setpoint_rationale", sent, "rule:rationale",
              scope=RevScope(known=False, units=unit_qualifier(sent)), text=sent)
    # ---- remaining pressure values (normal pressure, calibration spans, observations)
    elif PRESSURE_RE.search(sent) and not re.search(r"reset|alarm|threshold|A1\d", sent, re.I):
        _pressure_values(S, s, sent, full)
    # ---- alarm evaluated against active sensor (version-scoped)
    if re.search(r"evaluated against|as reported by the active", low):
        a = re.search(r"(A\d{2})", sent)
        if a:
            _evaluated_on(S, s, sent, a.group(1), "alarm_evaluated_on")
    if re.search(r"thresholds? .*(?:unchanged|not chang)", low) or re.search(r"threshold logic itself is unchanged", low):
        by = re.search(r"unchanged by (?:this notice|(ECN-\d{4}))", sent)
        val = (by.group(1) if by and by.group(1) else S.docs[s.doc_id].doc_number) or s.doc_id
        S.add(s, "A17", "threshold_unchanged_by", val, "rule:unchanged", kind="statement", text=sent)
    if re.search(r"does not change the operating pressure setpoint", low):
        S.add(s, "HPU", "setpoint_not_changed_by", S.docs[s.doc_id].doc_number, "rule:unchanged", kind="statement",
              text=sent)
    # ---- explicit absence ("No calibration interval is specified for PS-04A")
    m = re.search(r"No ([a-z ]{4,40}?) is (?:specified|given|defined|stated) for ([A-Z]{1,4}-\d+[A-Z]?)", sent)
    if m:
        pred = re.sub(r"\s+", "_", m.group(1).strip())
        S.add(s, m.group(2), pred, None, "rule:explicit_absence", kind="absence", text=sent)
    # ---- electrical ratings
    for v in re.finditer(r"(\d{3})\s*(?::\s*(\d{2,3}))?\s*V(?:AC)?\b", sent):
        subj = ents[0] if ents else None
        if subj:
            S.add(s, subj, "supply_rating", f"{v.group(1)}:{v.group(2)}V" if v.group(2) else f"{v.group(1)}V",
                  "rule:voltage", text=sent)
    # ---- reason for change / drift
    if re.search(r"drift exceeded tolerance", low):
        S.add(s, "PS-04", "known_issue", sent, "rule:known_issue", text=sent)


def _evaluated_on(S, s, sent, subject, pred):
    for m in ID_CANDIDATE.finditer(sent):
        eids = S.R.lookup(m.group(1))
        if len(eids) == 1 and S.R.entities[next(iter(eids))].etype == "component":
            sc = scope_for_position(sent, m.start(), RevScope(known=False))
            # the phrase right after the ID ("PS-04 prior to revision 3.2") binds tighter than clause search
            after = sent[m.end():m.end() + 45]
            ph = find_scope_phrases(after)
            if ph and ph[0][0] < 8:
                sc = ph[0][2]
            S.add(s, subject, pred, next(iter(eids)), "rule:active_sensor", scope=sc,
                  text=f"{subject} evaluated on {next(iter(eids))} ({sc.label()})")


def _record_subject(S, doc_id):
    """Subject of a record document = the entity named in its 'Sensor Tag'/'Tag' field."""
    for c in S.items:
        if c.doc_id == doc_id and c.predicate == "calibration_field" and c.value["field"].lower() in ("sensor tag", "tag"):
            hit = S.R.lookup(c.value["value"])
            if len(hit) == 1:
                return next(iter(hit))
    return None


def _pressure_values(S, s, sent, full):
    d = S.docs[s.doc_id]
    low = sent.lower()
    sensors = [e for e in _ents(S.R, sent) if e.startswith("PS-")]
    for m in PRESSURE_RE.finditer(sent):
        val = int(m.group(1))
        ctx = low[max(0, m.start() - 90): m.end() + 40]
        sc = scope_for_position(sent, m.start(), d.scope)
        if "span" in ctx or "calibrat" in ctx or "reference target" in ctx:
            S.add(s, sensors[0] if sensors else (_record_subject(S, s.doc_id) or "_CAL_"), "calibration_span_reference",
                  val, "rule:calibration_span",
                  unit="bar", kind="record", scope=sc if sc.known else RevScope(known=False),
                  qualifiers={"sensor_in_sentence": sensors},
                  text=sent)
        elif re.search(r"\bread\b|gauge|reading|measured at|showed", ctx) and not d.normative:
            S.add(s, "HPU", "observed_pressure", val, "rule:observed_value", unit="bar", kind="observation",
                  qualifiers={"instrument": "local panel gauge" if "gauge" in ctx else None,
                              "calibrated_reference": False if re.search(r"(?:didn't|did not|without|no)\b[^.]*"
                                                                         r"calibrated reference", full.lower()) else None,
                              "site": (lambda t: re.search(r"Line \d(?:/\d)?", t).group(0)
                                       if re.search(r"Line \d", t) else None)(full + " " + (s.loc.get("section") or ""))},
                  scope=RevScope(known=False, text="software revision not recorded"), text=sent)
        elif re.search(r"normal|setpoint|operating pressure|reaches|discharge pressure", ctx):
            q = {"measured_by": sensors} if sensors else {}
            if "compare" in low and "do not" in low:
                q["warning"] = sent
            S.add(s, "HPU", "normal_operating_pressure", val, "rule:value_scope", unit="bar", scope=sc,
                  qualifiers=q, text=sent)


def _precondition(S, d, s, text, method, kind=None):
    R = S.R
    low = text.lower().replace("_", " ")
    norm = None
    for obj, pat, state in [
        ("IV-21", r"iv-?21|isolation valve|valve iv21", r"(open|closed)"),
        ("emergency stop", r"emergency stop|e-?stop|estop", r"(reset|latched)"),
        ("maintenance access panel", r"panel", r"(closed|installed|removed|off)"),
        ("hydraulic fluid level", r"fluid level", r"(normal|within|low)"),
    ]:
        if re.search(pat, low):
            st = re.search(state, low)
            v = st.group(1) if st else None
            v = {"installed": "CLOSED/INSTALLED", "closed": "CLOSED/INSTALLED", "within": "NORMAL BAND",
                 "normal": "NORMAL BAND"}.get(v, v.upper() if v else None)
            norm = {"object": obj, "required_state": v}
            break
    S.add(s, "HPU", "startup_precondition", norm or {"object": text, "required_state": None}, method, kind=kind,
          qualifiers={"source_text": text}, text=f"Before starting the HPU: {text}")


# =============================================================================== config alignment
def _config_mappings(S: ClaimSink, segs_by_doc):
    """Map config keys onto documented concepts by (entity, unit, value, scope) agreement.

    Keys are tokenised (sensor_ps04a_threshold_bar -> ['sensor','ps04a','threshold','bar']);
    a token that normalises to a registered ID binds the entity, a unit token binds the unit,
    and the value + revision applicability is compared against document claims. The key's
    own vocabulary ('threshold') is NOT trusted - it is exactly what doesn't match the docs.
    """
    R = S.R
    cfg = [c for c in S.items if c.predicate == "config_value"]
    applic = {}
    for c in cfg:
        p = c.value["path"]
        m = re.match(r"revision_applicability\.(\w+)\.(applies_from_firmware|applies_before_firmware|value)", p)
        if m:
            applic.setdefault(m.group(1), {})[m.group(2)] = c.value["value"]
    doc_claims = [c for c in S.items if c.kind in ("spec",) and c.status != "superseded"]
    evaluated_on = defaultdict(set)   # alarm -> sensors it is evaluated on (relation-based entity agreement)
    for c in S.items:
        if c.predicate == "alarm_evaluated_on":
            evaluated_on[c.subject].add(c.value)
    for c in cfg:
        p, v = c.value["path"], c.value["value"]
        key = p.split(".")[-1]
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            continue
        toks = key.split("_")
        path_toks = re.split(r"[._\[\]]", p)
        ents = set()
        for t in path_toks:
            if len(t) >= 3:
                ents |= {e for e in R.lookup(t) if R.entities[e].etype in ("component", "alarm")}
        alarm = re.match(r"alarms\.(A\d{2})\.", p)
        if alarm:
            ents.add(alarm.group(1))
        unit = "bar" if "bar" in toks else ("s" if "seconds" in toks else None)
        sc = RevScope(known=False)
        ap = applic.get(key) or (applic.get(p.split(".")[1]) if p.startswith("revision_applicability") else None)
        if ap:
            sc = RevScope(min_rev=ap.get("applies_from_firmware"), max_rev=ap.get("applies_before_firmware"),
                          text="revision_applicability block")
        cands = []
        for dc in doc_claims:
            vals = []
            if isinstance(dc.value, (int, float)) and not isinstance(dc.value, bool):
                vals = [dc.value]
            elif isinstance(dc.value, dict):
                vals = [x for x in (dc.value.get("value"), dc.value.get("max_bar"), dc.value.get("after_seconds"))
                        if isinstance(x, (int, float))]
            if v not in vals:
                continue
            score, why = 1, [f"value {v} matches"]
            measured = set((dc.qualifiers or {}).get("measured_by") or [])
            if dc.subject in ents or measured & ents or (dc.subject == "HPU" and ents & {"PS-04A", "PS-04"}):
                score += 1
                why.append("entity agrees")
            elif evaluated_on.get(dc.subject, set()) & ents:
                score += 1
                why.append(f"entity agrees via relation ({dc.subject} is evaluated on {sorted(evaluated_on[dc.subject] & ents)})")
            concept = [t for t in path_toks if len(t) >= 4 and t not in ("sensor", "sensors", "bar", "seconds")
                       and (t in dc.predicate or t in dc.text.lower())]
            if concept:
                score += 1
                why.append(f"concept term(s) {concept} agree")
            if isinstance(dc.value, dict) and dc.value.get("op"):
                if ("low" in toks and dc.value["op"] == "<") or ("high" in toks and dc.value["op"] == ">"):
                    score += 1
                    why.append("direction (low/high) agrees")
            if dc.unit and unit and dc.unit == unit:
                score += 1
                why.append("unit agrees")
            if sc.known and dc.scope.known and (sc.min_rev == dc.scope.min_rev and sc.max_rev == dc.scope.max_rev):
                score += 2
                why.append("revision applicability agrees")
            elif sc.known and dc.scope.known and not sc.overlaps(dc.scope):
                score -= 3
                why.append("revision applicability DISAGREES")
            cands.append((score, dc, why))
        if not cands:
            continue
        cands.sort(key=lambda t: -t[0])
        best = cands[0][0]
        top = [t for t in cands if t[0] == best]
        preds = sorted({t[1].predicate for t in top})
        if best < 3:
            S.add(segs_by_doc[c.doc_id][0] if False else [x for x in segs_by_doc[c.doc_id] if x.seg_id in c.evidence][0],
                  "CONFIG", "maps_to_unresolved", {"config_key": p, "value": v, "best_score": best,
                                                  "candidates": [t[1].claim_id for t in top][:4]},
                  "align:value_unit_scope", kind="mapping", conf=0.3,
                  text=f"config {p} = {v}: no documented concept matched with enough agreement (score {best})")
            continue
        seg_ev = [x for x in segs_by_doc[c.doc_id] if x.seg_id in c.evidence][0]
        note = None
        if "threshold" in toks and "normal_operating_pressure" in preds:
            note = ("key says 'threshold' but the value/scope match the documented normal operating pressure "
                    "SETPOINT, not an alarm threshold (alarm limits are separate keys *_alarm_low_bar / "
                    "*_alarm_high_bar)")
        S.add(seg_ev, "CONFIG", "maps_to", {"config_key": p, "doc_predicate": preds[0], "doc_claims":
                                            sorted({t[1].claim_id for t in top})[:6], "value": v, "unit": unit},
              "align:value_unit_scope", kind="mapping", scope=sc, conf=min(0.95, 0.5 + 0.1 * best),
              qualifiers={"evidence_of_match": top[0][2], "naming_note": note,
                          "matched_doc_terms": sorted({t[1].text[:120] for t in top})[:3]},
              text=f"config {p} = {v} corresponds to documented {preds[0]} ({'; '.join(top[0][2])})")
