"""Entity resolution: canonical entities, aliases (each with a rule + evidence), explicit
non-identity, and mention indexing.

Policy (deliberately conservative - a wrong merge silently corrupts every answer that
touches either entity, while a missed merge is visible as an unresolved mention):

  * The component register is the identifier authority. Every register row is a canonical
    entity; its 'Known Aliases' and 'Common Name' are aliases with rule `register_alias`.
  * Identifiers are matched ONLY by format normalisation (uppercase, drop punctuation):
    'P.S.04-A' -> PS04A == 'PS-04A'. Never by edit distance: PS-04 vs PS-40 is a single
    transposition and PS-04 vs PS-04A a single insertion, yet all three are distinct parts.
    Near-collisions are instead *flagged* (confusable_with) so the agent can warn.
  * Descriptive names (Hydraulic Power Pack, HP unit) are linked only when a source states
    the equivalence (register alias, glossary definition, "also referred to as", "Name (ID)"
    apposition, "described elsewhere as ID"). Confidence = trust of the stating document.
  * Generic phrases ("the unit") are recorded but marked contextual and never used for
    corpus-wide mention linking.
  * Diagram labels that carry an ID plus extra words are the same entity if the extra words
    match its common name ('Terminal Block TB-7'), otherwise a sub-component part_of it
    ('IV-21 SOLENOID', 'IV-21 VALVE DRIVER').
"""
from __future__ import annotations

import re
from collections import defaultdict

from ..model import Alias, Entity

GENERIC_WORDS = {"unit", "the unit", "system", "controller", "valve", "sensor", "device", "panel"}
ABBREV = {"xfmr": "transformer", "xdcr": "transducer", "e-stop": "emergency stop", "estop": "emergency stop"}
ID_CANDIDATE = re.compile(r"(?<![A-Za-z0-9-])([A-Z](?:[A-Z]|\.(?=[A-Z0-9])){0,4}\.?[- ]?\d{1,4}(?:-?[A-Z](?![a-z]))?)(?![0-9])")
SUBPART_WORDS = {"solenoid", "driver", "rack", "power supply", "i/o", "coil", "valve driver"}


def id_key(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def name_key(s: str) -> str:
    s = (s or "").lower().replace("\u201c", "").replace("\u201d", "").replace('"', "")
    s = re.sub(r"^(the|a|an)\s+", "", s.strip())
    for k, v in ABBREV.items():
        s = re.sub(rf"\b{re.escape(k)}\b", v, s)
    return re.sub(r"[^a-z0-9/ ]+", " ", s).strip().replace("  ", " ")


def looks_like_doc_number(s: str) -> bool:
    return bool(re.fullmatch(r"(?:AEG-[A-Z]{2,3}-[A-Z]?\d{2,3}|ECN-\d{4}|HF32-SDS-\d+)", (s or "").strip()))


def looks_like_id(s: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{1,4}-?\d{1,3}[A-Z]?|[A-Z]\d{1,3}", (s or "").strip()))


def damerau1(a: str, b: str) -> bool:
    """True if a and b differ by exactly one insertion/deletion/substitution/transposition."""
    if a == b:
        return False
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diff = [i for i in range(la) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]
    if la > lb:
        a, b = b, a
    return any(a == b[:i] + b[i + 1:] for i in range(len(b)))


class Resolver:
    def __init__(self):
        self.entities: dict[str, Entity] = {}
        self.id_index: dict[str, set] = defaultdict(set)     # id_key -> entity ids
        self.name_index: dict[str, set] = defaultdict(set)   # name_key -> entity ids
        self.decisions: list[dict] = []                      # non-obvious resolution decisions (audit log)
        self.confusables: list[dict] = []

    # ------------------------------------------------------------------ registry
    def add_entity(self, eid, etype, name, registered=False, index_name=True) -> Entity:
        if eid not in self.entities:
            self.entities[eid] = Entity(entity_id=eid, etype=etype, name=name, registered=registered)
            self._index(eid, eid, "canonical_id", [], 1.0)
            if name and name != eid and index_name:
                self._index(eid, name, "canonical_name", [], 1.0)
        return self.entities[eid]

    def _index(self, eid, surface, rule, evidence, conf, note="", contextual=False):
        surface = surface.strip().strip('"\u201c\u201d')
        if not surface or surface in ("\u2014", "-"):
            return
        ent = self.entities[eid]
        key = id_key(surface) if looks_like_id(surface) or looks_like_doc_number(surface) or re.search(r"\d", surface) and len(surface) < 12 \
            else name_key(surface)
        if any(a.surface.lower() == surface.lower() for a in ent.aliases):
            for a in ent.aliases:  # merge evidence
                if a.surface.lower() == surface.lower():
                    a.evidence = sorted(set(a.evidence) | set(evidence))
                    a.confidence = max(a.confidence, conf)
            return
        ent.aliases.append(Alias(surface=surface, key=key, rule=rule, evidence=list(evidence),
                                 confidence=round(conf, 3), note=note + (" [contextual: not used for corpus-wide "
                                                                         "linking]" if contextual else "")))
        if contextual:
            return
        if looks_like_id(surface) or looks_like_doc_number(surface) or rule in ("canonical_id", "id_format_variant",
                                                                                 "doc_number"):
            self.id_index[id_key(surface)].add(eid)
            if not re.search(r"\d", surface):      # digit-less IDs (HPU, HCS) are matched as words
                self.name_index[name_key(surface)].add(eid)
        else:
            self.name_index[name_key(surface)].add(eid)

    def add_alias(self, eid, surface, rule, evidence, conf, note=""):
        contextual = name_key(surface) in GENERIC_WORDS and rule != "register_alias"
        # collision guard: a key already owned by another entity is ambiguous -> do not link, log it
        key_owner = self.lookup(surface, exact_only=True)
        if key_owner and eid not in key_owner:
            self.decisions.append({"decision": "alias_rejected", "surface": surface, "proposed": eid,
                                   "already_owned_by": sorted(key_owner), "rule": rule, "evidence": evidence,
                                   "why": "surface form already resolves to a different entity; linking would "
                                          "make it ambiguous"})
            return
        self._index(eid, surface, rule, evidence, conf, note, contextual)
        if contextual:
            self.decisions.append({"decision": "alias_contextual_only", "surface": surface, "entity": eid,
                                   "rule": rule, "evidence": evidence,
                                   "why": "generic phrase; valid only inside the stating document's context"})

    # ------------------------------------------------------------------ lookup
    def lookup(self, surface: str, exact_only=False) -> set:
        s = (surface or "").strip()
        out = set(self.id_index.get(id_key(s), set())) if re.search(r"\d", s) else set()
        out |= self.name_index.get(name_key(s), set())
        return out

    def resolve(self, surface: str) -> dict:
        """Public resolution with explanation (used by the query layer)."""
        s = surface.strip()
        hits = self.lookup(s)
        result = {"surface": s, "id_key": id_key(s), "matches": [], "near_misses": []}
        for eid in sorted(hits):
            ent = self.entities[eid]
            how = [a for a in ent.aliases if (a.key == id_key(s) or a.key == name_key(s))]
            result["matches"].append({"entity": eid, "name": ent.name, "via": [vars(a) for a in how]})
        if re.search(r"\d", s):
            k = id_key(s)
            for key, eids in self.id_index.items():
                if damerau1(k, key):
                    for eid in eids:
                        if eid not in hits:
                            result["near_misses"].append({"entity": eid, "key": key,
                                                          "why": "one edit away - NOT merged (identifiers are "
                                                                 "never fuzzy-matched)"})
        return result

    # ------------------------------------------------------------------ mentions
    def find_mentions(self, text: str):
        """Return [(entity_id, surface, start, end)]; IDs by key, names by phrase match (longest first)."""
        found, taken = [], []
        for m in ID_CANDIDATE.finditer(text):
            surf = m.group(1).strip()
            for cand in (surf, re.sub(r"-?[A-Z]$", "", surf)):
                eids = self.id_index.get(id_key(cand))
                if eids:
                    for eid in eids:
                        found.append((eid, cand, m.start(), m.start() + len(cand)))
                    taken.append((m.start(), m.start() + len(cand)))
                    break
        low = text.lower()
        names = sorted(((k, e) for k, es in self.name_index.items() for e in es), key=lambda t: -len(t[0]))
        for k, eid in names:
            if len(k) < 3:
                continue
            for m in re.finditer(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", re.sub(r"[^a-z0-9/ ]", " ", low)):
                if any(a < m.end() and m.start() < b for a, b in taken):
                    continue
                taken.append((m.start(), m.end()))
                found.append((eid, text[m.start():m.end()], m.start(), m.end()))
        return sorted(found, key=lambda t: t[2])

    def unknown_ids(self, text: str):
        out = []
        for m in ID_CANDIDATE.finditer(text):
            s = m.group(1)
            if not self.lookup(s) and re.fullmatch(r"[A-Z]{1,4}-\d{1,3}[A-Z]?", s):
                out.append(s)
        return out

    def flag_confusables(self):
        keys = [(k, e) for k, es in self.id_index.items() for e in es]
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                (k1, e1), (k2, e2) = keys[i], keys[j]
                if e1 != e2 and damerau1(k1, k2):
                    pair = sorted([e1, e2])
                    if not any(sorted([c["a"], c["b"]]) == pair for c in self.confusables):
                        self.confusables.append({"a": pair[0], "b": pair[1], "keys": [k1, k2],
                                                 "why": "identifier keys differ by one edit; kept distinct"})
                        for x, y in ((e1, e2), (e2, e1)):
                            ent = self.entities[x]
                            if not any(d["entity"] == y for d in ent.distinct_from):
                                ent.distinct_from.append({"entity": y, "reason": "confusable identifier "
                                                          "(one edit apart); different register rows",
                                                          "evidence": [], "kind": "confusable"})

    def mark_distinct(self, a, b, reason, evidence):
        for x, y in ((a, b), (b, a)):
            if x in self.entities:
                ent = self.entities[x]
                existing = next((d for d in ent.distinct_from if d["entity"] == y), None)
                if existing:
                    existing["evidence"] = sorted(set(existing["evidence"]) | set(evidence))
                    if existing.get("kind") == "confusable":
                        existing["reason"] = reason + " (also: confusable identifier)"
                        existing["kind"] = "stated"
                else:
                    ent.distinct_from.append({"entity": y, "reason": reason, "evidence": list(evidence),
                                              "kind": "stated"})


# =============================================================================== build
def build_entities(docs, segs_by_doc):
    R = Resolver()
    trust = {d.doc_id: d.trust for d in docs}
    by_class = defaultdict(list)
    for d in docs:
        by_class[d.doc_class].append(d)

    # 1. register = identifier authority
    for d in by_class["component_register"]:
        for s in segs_by_doc[d.doc_id]:
            if s.kind != "table_row":
                continue
            row = dict(zip(s.data["header"], s.data["cells"]))
            cid = row.get("Component ID (as printed)") or s.data["cells"][0]
            name = row.get("Common Name", "")
            etype = "alarm" if re.fullmatch(r"A\d{2}", cid) else ("wiring_ref" if cid.startswith("TB") else "component")
            ent = R.add_entity(cid, etype, re.sub(r"^Alarm:\s*", "", name), registered=True)
            ent.aliases[0].evidence.append(s.seg_id)
            R.add_alias(cid, name, "register_common_name", [s.seg_id], d.trust)
            if name.startswith("Alarm:"):
                R.add_alias(cid, name.split(":", 1)[1], "register_common_name", [s.seg_id], d.trust)
            for a in re.split(r";\s*", row.get("Known Aliases", "")):
                if a and a != "\u2014":
                    R.add_alias(cid, a, "register_alias", [s.seg_id], d.trust)
    # documents and software revisions are entities too (so claims can be about them)
    # document titles are NOT indexed as names (a title like "Engineering Change Notice" is a
    # document type, not an entity name); doc numbers are, preferring the current revision
    for d in sorted(docs, key=lambda d: d.status != "current"):
        R.add_entity(d.doc_id, "document", d.title or d.doc_id, index_name=False)
        if d.doc_number:
            R.add_alias(d.doc_id, d.doc_number, "doc_number", [], 1.0)
    for d in by_class["revision_history"]:
        for s in segs_by_doc[d.doc_id]:
            if s.kind == "table_row":
                rev = s.data["cells"][0]
                R.add_entity(f"SW-{rev}", "software_revision", f"Software revision {rev}")
    R.add_entity("HCS", "system", "Aegis Series-7 Hydraulic Control System")
    R.add_alias("HCS", "Aegis Series-7 HCS", "canonical_name", [], 1.0)
    R.add_alias("HCS", "Hydraulic Control System", "canonical_name", [], 1.0)

    # 2. stated equivalences in prose / tables
    for d in docs:
        if d.status == "out_of_scope":
            continue
        for s in segs_by_doc[d.doc_id]:
            _stated_aliases(R, d, s)

    # 3. diagram nodes -> entities
    for d in docs:
        for s in segs_by_doc[d.doc_id]:
            if s.kind == "graph_node":
                _link_graph_node(R, d, s)

    # 4. explicit non-identity statements
    for d in docs:
        for s in segs_by_doc[d.doc_id]:
            t = s.text
            if re.search(r"not related to|do not confuse|unrelated to|do not map to", t, re.I):
                ments = {e for e, *_ in R.find_mentions(t)}
                subj = None
                if s.kind == "table_row" and d.doc_class == "component_register":
                    subj = s.data["cells"][0]
                elif s.kind == "json_leaf":
                    m = re.match(r"sensors\.sensor_(\w+?)_", s.data["path"])
                    subj = next(iter(R.lookup(m.group(1)))) if m and R.lookup(m.group(1)) else None
                    for k in re.findall(r"sensor_(\w+?)_\*", t):
                        ments |= R.lookup(k)
                frag = re.search(r"[^.;|]*(?:not related to|do not confuse|unrelated to|do not map to)[^|]*", t, re.I)
                frag = frag.group(0).strip() if frag else t[:120]
                for other in ments:
                    if subj and other != subj and R.entities[other].etype == "component":
                        R.mark_distinct(subj, other, f"{d.doc_id} states \"{frag}\"", [s.seg_id])
                        R.decisions.append({"decision": "distinct", "a": subj, "b": other, "evidence": [s.seg_id],
                                            "why": "source explicitly states they are unrelated / not to be "
                                                   "confused"})
    R.flag_confusables()

    # 5. ID format variants seen anywhere (screenshots, OCR) -> recorded as aliases with evidence
    for d in docs:
        for s in segs_by_doc[d.doc_id]:
            for m in ID_CANDIDATE.finditer(s.text):
                surf = m.group(1).strip()
                eids = R.id_index.get(id_key(surf))
                if eids and len(eids) == 1:
                    eid = next(iter(eids))
                    if surf != eid and not any(a.surface == surf for a in R.entities[eid].aliases):
                        R._index(eid, surf, "id_format_variant", [s.seg_id], 0.9,
                                 note=f"same normalised key {id_key(surf)} (punctuation/format only)")
                        R.decisions.append({"decision": "id_format_variant", "surface": surf, "entity": eid,
                                            "evidence": [s.seg_id], "doc": d.doc_id,
                                            "why": f"'{surf}' normalises to {id_key(surf)}, identical to {eid}; "
                                                   "differs only in punctuation, which is not significant in "
                                                   "this corpus's ID scheme"})
                    elif surf != eid:
                        for a in R.entities[eid].aliases:
                            if a.surface == surf and s.seg_id not in a.evidence and len(a.evidence) < 12:
                                a.evidence.append(s.seg_id)
    return R


def _stated_aliases(R: Resolver, d, s):
    t = s.text
    conf = d.trust
    # "X may also be referred to as the Y or the Z ... All three terms refer to the same"
    m = re.search(r"(?:the\s+)?([A-Z][\w ]+?)\s+may also be referred to as (?:the )?([\w -]+?)(?: or (?:the )?"
                  r"([\w -]+?))?,", t)
    if m:
        subj = R.lookup(m.group(1))
        if len(subj) == 1:
            for alias in filter(None, m.groups()[1:]):
                R.add_alias(next(iter(subj)), alias, "textual_equivalence", [s.seg_id], conf,
                            note=f"'{m.group(0)[:80]}...'")
    # glossary: "Informal short form of X" / Term "Name (ID)"
    if s.kind == "table_row" and s.data and s.data["header"][:2] == ["Term", "Definition"]:
        term, defn = s.data["cells"][:2]
        mm = re.search(r"(?:short form|abbreviation|another name) of ([A-Z][\w ]+?)(?:,|\.|$)", defn)
        if mm and R.lookup(mm.group(1)):
            R.add_alias(next(iter(R.lookup(mm.group(1)))), term, "glossary_definition", [s.seg_id], conf)
        mm = re.match(r"(.+?)\s*\(([^)]+)\)$", term)
        if mm:
            a, b = mm.group(1), mm.group(2)
            owner = R.lookup(b) or R.lookup(a)
            if len(owner) == 1:
                eid = next(iter(owner))
                for x in (a, b):
                    R.add_alias(eid, x, "glossary_definition", [s.seg_id], conf)
    # quoted nicknames + "same thing" (training material)
    if re.search(r"same thing|same physical|refer to the same", t, re.I):
        quoted = re.findall(r"[\"\u201c]([^\"\u201d]+)[\"\u201d]", t)
        subj = _section_subject(R, s)
        for q in quoted:
            if subj:
                R.add_alias(subj, q, "textual_equivalence", [s.seg_id], conf,
                            note=f"stated in {d.doc_id} ({d.trust_tier}): '{t[:90]}'")
    # apposition "Name (ID)" / "ID (Name)" where ID is registered
    for mm in re.finditer(r"((?:[A-Z][\w-]*\s){1,4}[A-Z][\w-]*)\s*\(([A-Z]{2,4}(?:-\d{1,3}[A-Z]?)?)\)", t):
        name, ident = mm.group(1).strip(), mm.group(2)
        owner = R.id_index.get(id_key(ident))
        if owner and len(owner) == 1 and len(name.split()) >= 2:
            name = re.sub(r"^(?:The|the|Alarm|Note:?|See)\s+", "", name)
            eid = next(iter(owner))
            if not R.lookup(name) and not looks_like_id(name):
                R.add_alias(eid, name, "apposition", [s.seg_id], conf, note=f"'{mm.group(0)}' in {d.doc_id}")
            elif R.lookup(name) == {eid}:
                for a in R.entities[eid].aliases:
                    if name_key(a.surface) == name_key(name) and s.seg_id not in a.evidence and len(a.evidence) < 12:
                        a.evidence.append(s.seg_id)
    # "the field device wired at Connector J-14 ... described elsewhere as PS-04A"
    mm = re.search(r"wired at Connector ([A-Z]-\d+).*?(?:described|referred to|known) elsewhere as ([A-Z]{1,4}-\d+[A-Z]?)",
                   t)
    if mm:
        s._pending_wiring = (mm.group(1), mm.group(2))
        R.__dict__.setdefault("_pending_wiring", []).append((d.doc_id, s.seg_id, mm.group(1), mm.group(2)))


def _section_subject(R, s):
    sec = s.loc.get("section") or ""
    ids = [e for e, *_ in R.find_mentions(sec)]
    if len(set(ids)) == 1:
        return ids[0]
    return None


def _link_graph_node(R: Resolver, d, s):
    label = s.data["label"]
    clean = re.sub(r"\(.*?\)", " ", label)
    ids = [m.group(1) for m in ID_CANDIDATE.finditer(label)]
    known = [(i, R.id_index.get(id_key(i))) for i in ids]
    known = [(i, next(iter(e))) for i, e in known if e and len(e) == 1]
    paren = re.findall(r"\(([^)]+)\)", label)
    if known:
        ident, eid = known[0]
        rest = name_key(re.sub(re.escape(ident), " ", clean)).strip()
        ent = R.entities[eid]
        name_words = set(name_key(ent.name).split()) | {w for a in ent.aliases for w in name_key(a.surface).split()}
        rest_words = set(rest.split()) - {"field", "device"}
        rest_words = {w for w in rest_words if not re.fullmatch(r"[\d:/v]+|\d+v|vdc|\d+", w)}
        is_subpart = bool(rest_words & SUBPART_WORDS) or "i/o" in rest
        if not is_subpart and (not rest_words or len(rest_words & name_words) / max(1, len(rest_words)) >= 0.5):
            R._index(eid, label, "diagram_label", [s.seg_id], d.trust * s.confidence,
                     note=f"node label in {d.doc_id}")
            s.data["entity"] = eid
            for p in paren:
                R.add_alias(eid, p, "diagram_label", [s.seg_id], d.trust * s.confidence)
        else:
            sub = f"{eid}/{'_'.join(sorted(rest_words)).upper()}"
            R.add_entity(sub, "subcomponent", label)
            R._index(sub, label, "diagram_label", [s.seg_id], d.trust * s.confidence)
            R.entities[sub].__dict__["part_of"] = eid
            s.data["entity"] = sub
            R.decisions.append({"decision": "subcomponent", "surface": label, "entity": sub, "part_of": eid,
                                "evidence": [s.seg_id],
                                "why": f"label carries registered ID {ident} plus '{' '.join(sorted(rest_words))}', "
                                       f"which is not part of {eid}'s name -> modelled as part of {eid}, not {eid}"})
        return
    # no registered ID: name match, else new (unregistered) entity
    hits = R.lookup(clean) or R.lookup(label)
    if len(hits) == 1:
        eid = next(iter(hits))
        R._index(eid, label, "diagram_label", [s.seg_id], d.trust * s.confidence)
        s.data["entity"] = eid
        return
    mm = re.search(r"\b([A-Z]{1,3}-?\d{1,3})\b", label)
    eid = mm.group(1) if mm else re.sub(r"\s+", "_", name_key(clean)).upper()
    pend = [p for p in R.__dict__.get("_pending_wiring", []) if p[0] == d.doc_id]
    etype = "wiring_ref" if re.match(r"J-|TB-", eid) else "component"
    ent = R.add_entity(eid, etype, label if not mm else clean.strip())
    R._index(eid, label, "diagram_label", [s.seg_id], d.trust * s.confidence)
    s.data["entity"] = eid
    R.decisions.append({"decision": "unregistered_entity", "surface": label, "entity": eid, "evidence": [s.seg_id],
                        "why": f"diagram node in {d.doc_id} with no register entry or stated alias; kept as its own "
                               "entity (not guessed onto a register ID)"})


def link_wiring_aliases(R: Resolver, segs_by_doc):
    """Second pass: once graph nodes exist, apply 'device wired at J-14 is PS-04A' statements."""
    for doc_id, seg_id, connector, target in R.__dict__.get("_pending_wiring", []):
        tgt = R.id_index.get(id_key(target))
        if not tgt:
            continue
        tgt = next(iter(tgt))
        edges = [s for s in segs_by_doc[doc_id] if s.kind == "graph_edge"]
        conn_node = next((s for s in segs_by_doc[doc_id] if s.kind == "graph_node" and connector in s.text), None)
        if not conn_node:
            continue
        for e in edges:
            if conn_node.seg_id in (e.data["a_seg"], e.data["b_seg"]):
                other_seg = e.data["b_seg"] if e.data["a_seg"] == conn_node.seg_id else e.data["a_seg"]
                other = next(s for s in segs_by_doc[doc_id] if s.seg_id == other_seg)
                if "field device" in other.text.lower() or "xdcr" in other.text.lower():
                    old = other.data.get("entity")
                    if old and old != tgt and old in R.entities and not R.entities[old].registered:
                        # fold the provisional node entity into the stated target
                        for a in R.entities[old].aliases:
                            if a.surface == old:
                                continue
                            R._index(tgt, a.surface, "stated_cross_reference", [seg_id, other.seg_id], 0.9,
                                     note=f"{doc_id}: device at {connector} 'described elsewhere as {target}'")
                        R.id_index.get(id_key(old), set()).discard(old)
                        for k in list(R.name_index):
                            R.name_index[k].discard(old)
                        del R.entities[old]
                    other.data["entity"] = tgt
                    R.decisions.append({"decision": "stated_cross_reference", "surface": other.text, "entity": tgt,
                                        "evidence": [seg_id, other.seg_id, e.seg_id],
                                        "why": f"drawing note says the device wired at {connector} is the one "
                                               f"'described elsewhere as {target}'; the component ID itself is not "
                                               "printed on the drawing"})
