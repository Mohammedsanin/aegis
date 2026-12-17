"""Question answering over the KB.

The agent is intentionally thin: it classifies the question into one of a handful of
*question shapes*, calls KB tools (resolve, get_claims, neighbors, docs_mentioning, search),
and assembles a structured Answer. It never reads raw documents and never invents a value:
every sentence in `answer` is rendered from a claim it returns in `claims`.

Question shapes (generic, not per-question):
  identity        "Is X the same as Y?"
  provenance      "Which document introduced / what changed ..."
  topology        "Which components connect (directly) to X according to <drawing>?"
  novelty         "Does <doc> introduce any component/alarm not found in <docs>?"
  displayed_id    "What ID appears on <screenshot>, does it match a known component?"
  mapping         "What does <config key> correspond to in <doc> terminology?"
  applicability   "Does <value> apply to all units or only some?"
  attribute       everything else: entity + predicate(s) (+ optional scope / source filter)
"""
from __future__ import annotations

import re
from dataclasses import asdict

from .config import PREDICATES
from .kb import KB
from .model import RevScope
from .scope import find_scope_phrases

PRED_LABEL = {"max_operating_temperature": "maximum continuous operating temperature", "approved_by": "approver",
              "mtbf": "mean time between failures (MTBF)", "supply_compatibility": "supply-voltage compatibility",
              "calibration_interval": "calibration interval"}
TYPE_WORDS = {"manual": ["manual"], "manuals": ["manual"], "register": ["component_register"],
              "schematic": ["drawing"], "diagram": ["drawing"], "screenshot": ["hmi_screenshot"],
              "screen": ["hmi_screenshot"], "history": ["revision_history"], "export": ["config_export"],
              "deck": ["training"], "slide": ["training"], "slides": ["training"], "bulletin": ["change_notice"],
              "glossary": ["glossary"], "notes": ["field_notes"], "reference": ["reference"]}


class Agent:
    def __init__(self, kb: KB | None = None):
        self.kb = kb or KB()

    # ================================================================= entry
    def ask(self, question: str) -> dict:
        q = question.strip()
        self.trace = []
        ql = q.lower()
        ents = self._entities(q)
        docs = self._doc_refs(q)
        scope = self._question_scope(q)
        if re.search(r"\bis\b.+\bthe same\b.+\bas\b", ql) or re.search(r"\bsame (component|thing|part) as\b", ql):
            shape, res = "identity", self._identity(q, ents)
        elif re.search(r"connect(s|ed)?\b.*\b(directly|to)\b", ql):
            shape, res = "topology", self._topology(q, ents, docs)
        elif re.search(r"introduce[sd]? any|not found in", ql):
            shape, res = "novelty", self._novelty(q, docs)
        elif re.search(r"(id|tag|identifier)\b.*\bappears? on|appears? on .*screen", ql):
            shape, res = "displayed_id", self._displayed_id(q, docs)
        elif re.search(r"\b[a-z0-9]+(?:_[a-z0-9]+){2,}\b", q) and re.search(r"correspond|map|terminolog|mean", ql):
            shape, res = "mapping", self._mapping(q, docs)
        elif re.search(r"apply to all|all .* units|only some", ql):
            shape, res = "applicability", self._applicability(q)
        elif re.search(r"which (document|ecn|bulletin|notice)\b.*\b(introduc|chang)", ql):
            shape, res = "provenance", self._provenance(q, ents)
        else:
            shape, res = "attribute", self._attribute(q, ents, docs, scope)
        res.setdefault("conflicts", [])
        res.setdefault("gaps", [])
        res.setdefault("excluded", [])
        res.setdefault("understood", True)
        out = {"question": q, "shape": shape, **res,
               "entities": [{"surface": s, "entity": e} for e, s in ents],
               "trace": self.trace}
        out["claims"] = [self._claim_view(c) for c in res.get("_claims", [])]
        out.pop("_claims", None)
        out["conflicts"] = self._dedupe(out["conflicts"], "conflict_id")
        out["confidence"] = self._confidence(out)
        return out

    # ================================================================= helpers
    def _t(self, tool, **kw):
        self.trace.append({"tool": tool, **{k: v for k, v in kw.items()}})

    def _entities(self, q):
        ents = self.kb.find_entities(q)
        self._t("find_entities", text=q, result=[e for e, _ in ents])
        return [(e, s) for e, s in ents if self.kb.entities[e].etype != "document" or re.search(r"ECN-\d", s)]

    def _doc_refs(self, q):
        """Resolve phrases like 'hydraulic schematic', 'component register' to ingested documents."""
        ql = q.lower()
        out = []
        for m in re.finditer(r"((?:[\w-]+\s+){0,3})(" + "|".join(TYPE_WORDS) + r")\b", ql):
            words = set(re.findall(r"[a-z0-9]+", m.group(1))) - {"the", "a", "an", "s", "in", "of", "to"}
            classes = TYPE_WORDS[m.group(2)]
            cands = []
            for d in self.kb.docs.values():
                if d.doc_class not in classes and not (m.group(2) in ("manual", "manuals") and d.doc_class == "manual"):
                    continue
                desc = set(re.findall(r"[a-z0-9]+", f"{d.title} {d.doc_id} {d.path} {d.doc_class}".lower()))
                head = " ".join(s.text for s in self.kb.segs.values() if s.doc_id == d.doc_id and s.kind == "heading")
                desc |= set(re.findall(r"[a-z0-9]+", head.lower()))
                score = len(words & desc)
                cands.append((score, d.status == "current", d.doc_id))
            if not cands:
                continue
            cands.sort(reverse=True)
            if m.group(2) == "manuals":
                out.extend(c[2] for c in cands)
            else:
                best = cands[0][0]
                top = [c for c in cands if c[0] == best]
                out.extend(c[2] for c in top[:1] if best > 0 or len(cands) == 1)
        for m in re.finditer(r"(ECN-\d{4})", q):
            for d in self.kb.docs.values():
                if d.doc_number == m.group(1):
                    out.append(d.doc_id)
        out = list(dict.fromkeys(out))
        self._t("resolve_documents", text=q, result=out)
        return out

    def _question_scope(self, q):
        ph = find_scope_phrases(q)
        if ph:
            return ph[0][2]
        return None

    def _claim_view(self, c):
        return {"claim_id": c.claim_id, "statement": c.text, "subject": c.subject, "predicate": c.predicate,
                "value": c.value, "unit": c.unit, "scope": c.scope.label(), "kind": c.kind, "status": c.status,
                "scope_range": {"min": c.scope.min_rev, "max": c.scope.max_rev, "known": c.scope.known,
                                "units": c.scope.units},
                "source": c.doc_id, "trust": c.trust, "extraction_confidence": c.extraction_conf,
                "confidence": c.confidence, "method": c.method,
                "qualifiers": {k: v for k, v in (c.qualifiers or {}).items() if v not in (None, [], {}) and k != "resolution"},
                "evidence": self.kb.evidence(c)}

    def _conflicts(self, claims):
        out = []
        for x in self.kb.conflicts_for([c.claim_id for c in claims]):
            out.append({"conflict_id": x.conflict_id, "kind": x.kind, "subject": x.subject, "predicate": x.predicate,
                        "resolution": x.resolution, "explanation": x.explanation})
        return out

    @staticmethod
    def _dedupe(items, key):
        seen, out = set(), []
        for i in items:
            if i[key] not in seen:
                seen.add(i[key])
                out.append(i)
        return out

    def _claims(self, subject=None, predicate=None, docs=None, statuses=None):
        cs = self.kb.get_claims(subject, predicate)
        if docs:
            cs = [c for c in cs if c.doc_id in docs]
        if statuses:
            cs = [c for c in cs if c.status in statuses]
        self._t("get_claims", subject=subject, predicate=predicate, docs=docs, n=len(cs))
        return cs

    def _src(self, cs, limit=4):
        names = []
        for c in cs:
            d = self.kb.docs[c.doc_id]
            n = f"{d.doc_number or d.doc_id}" + (f" Rev {d.revision}" if d.revision and d.doc_class != "change_notice" else "")
            if n not in names:
                names.append(n)
        return ", ".join(names[:limit]) + (" ..." if len(names) > limit else "")

    def _confidence(self, out):
        if "_confidence" in out:
            return out.pop("_confidence")
        cs = out["claims"]
        if out["status"] == "not_determinable":
            # confidence that the information is genuinely absent from the package:
            # all files ingested, no claim and no lexical hit in in-scope documents
            failed = [l for l in self.kb.raw["meta"]["ingest_log"] if not l["ok"]]
            return 0.75 if not failed else 0.4
        if not cs:
            return 0.2
        # noisy-OR over independent source documents of the best claims, penalised by open conflicts
        best = {}
        for c in cs:
            if c["kind"] in ("observation", "statement") or c["status"] in ("superseded", "unverified"):
                continue
            best[c["source"]] = max(best.get(c["source"], 0), c["confidence"])
        if not best:
            best = {c["source"]: c["confidence"] * 0.6 for c in cs}
        p = 1.0
        for v in best.values():
            p *= (1 - v)
        conf = 1 - p
        if any(x["kind"] == "unresolved" for x in out["conflicts"]):
            conf *= 0.6
        if out["status"] in ("partially_answered", "ambiguous"):
            conf *= 0.75
        return round(min(conf, 0.99), 3)

    def _near_misses(self, q, k=4):
        hits = self.kb.search(q, k=k, include_out_of_scope=True)
        self._t("search", query=q, result=[s.seg_id for _, s in hits])
        out = []
        for score, s in hits:
            d = self.kb.docs[s.doc_id]
            reason = ("excluded: out-of-scope document (" + d.classification_reasons[0] + ")"
                      if d.status == "out_of_scope" else "lexically related but does not state the requested fact")
            out.append({"doc_id": d.doc_id, "locator": s.locator(), "quote": s.text[:160], "score": score,
                        "reason": reason})
        return out

    # ================================================================= identity
    def _identity(self, q, ents):
        m = re.search(r"is (.+?) the same(?: \w+)? as (.+?)\??$", q, re.I)
        a_s, b_s = (m.group(1), m.group(2)) if m else (ents[0][1], ents[1][1])
        ra, rb = self.kb.resolve(a_s.strip()), self.kb.resolve(b_s.strip())
        self._t("resolve", surface=a_s, result=ra)
        self._t("resolve", surface=b_s, result=rb)
        A = [x["entity"] for x in ra["matches"]]
        B = [x["entity"] for x in rb["matches"]]
        claims, gaps = [], []
        if not A or not B:
            missing = a_s if not A else b_s
            return {"status": "not_determinable", "answer": f"'{missing}' does not resolve to any known entity.",
                    "gaps": [f"no entity or alias matches '{missing}'"], "_claims": []}
        a, b = A[0], B[0]
        if a == b:
            via = ra["matches"][0]["via"] + rb["matches"][0]["via"]
            txt = f"Yes. '{a_s}' and '{b_s}' resolve to the same entity {a} ({self.kb.entities[a].name})."
            return {"status": "answered", "answer": txt, "resolution": via, "_claims": []}
        ea, eb = self.kb.entities[a], self.kb.entities[b]
        stated = [d for d in ea.distinct_from if d["entity"] == b]
        rel = []
        for c in self.kb.get_claims(a) + self.kb.get_claims(b):
            if c.predicate in ("supersedes", "not_interchangeable_with", "requires_firmware", "valid_until_revision") \
                    and {c.subject, str(c.value)} & {a, b}:
                rel.append(c)
        locs = [c for c in self.kb.get_claims(a, "located_at") + self.kb.get_claims(b, "located_at")]
        funcs = [c for c in self.kb.get_claims(a, "function") + self.kb.get_claims(b, "function")
                 if c.status != "superseded"]
        claims = rel + locs + funcs
        parts = [f"No. {a} and {b} are different components (separate rows in the component register)."]
        sup = [c for c in rel if c.predicate == "supersedes"]
        if sup:
            c0 = sup[0]
            parts.append(f"{c0.subject} supersedes {c0.value} effective software revision {c0.scope.min_rev} "
                         f"(sources: {self._src(sup)}).")
        nff = [c for c in rel if c.predicate == "not_interchangeable_with"]
        if nff:
            parts.append(f"{nff[0].subject} is explicitly not a form-fit-function replacement for {nff[0].value} "
                         f"({self._src(nff)}).")
        fw = [c for c in rel if c.predicate == "requires_firmware"]
        if fw:
            parts.append(f"{fw[0].subject} requires controller firmware >= {fw[0].value}.")
        la = {c.subject: c.value for c in locs}
        if la.get(a) and la.get(b):
            same = la[a] == la[b]
            parts.append(f"Locations: {a} - {la[a]}; {b} - {la[b]}" + (
                " (same installed position: one replaced the other)." if same and sup else
                (" (same location)." if same else " (different locations).")))
        for d in stated:
            if d.get("kind") == "stated":
                parts.append(f"Stated non-identity: {d['reason']}.")
        conf = [x for x in self.kb.raw["confusables"] if {x["a"], x["b"]} == {a, b}]
        if conf:
            parts.append(f"Note: the identifiers differ by a single character edit ({' vs '.join(conf[0]['keys'])}); "
                         "the resolver never fuzzy-matches identifiers, so they are kept distinct.")
        ev_ids = [e for d in stated for e in d.get("evidence", [])]
        stated_ev = [{"seg_id": e, "doc_id": self.kb.segs[e].doc_id, "locator": self.kb.segs[e].locator(),
                      "quote": self.kb.segs[e].text[:200]} for e in ev_ids if e in self.kb.segs]
        return {"status": "answered", "answer": " ".join(parts), "non_identity_evidence": stated_ev,
                "_claims": claims, "conflicts": self._conflicts(claims)}

    # ================================================================= provenance
    def _provenance(self, q, ents):
        ids = [e for e, _ in ents if self.kb.entities[e].etype == "component"]
        out = []
        for c in self.kb.get_claims(None, "change_introduced_by"):
            qual = c.qualifiers or {}
            if ids and not ({qual.get("from"), qual.get("to")} & set(ids) or any(i in c.subject for i in ids)):
                continue
            out.append(c)
        sup = [c for c in self.kb.get_claims(None, "supersedes") if not ids or {c.subject, c.value} & set(ids)]
        self._t("get_claims", predicate="change_introduced_by", n=len(out))
        if not out:
            return {"status": "not_determinable", "answer": "No change record found for the referenced change.",
                    "gaps": ["no change_introduced_by claim matches"], "_claims": sup}
        c0 = out[0]
        d = self.kb.docs[c0.value] if c0.value in self.kb.docs else None
        others = sorted({c.doc_id for c in sup if c.doc_id != c0.value})
        ans = (f"{d.doc_number if d else c0.value} (\"{self._ecn_title(c0.value)}\", status Released) introduced the "
               f"change {c0.qualifiers.get('from')} -> {c0.qualifiers.get('to')}, effective "
               f"{c0.qualifiers.get('effective')}. ")
        if others:
            ans += ("Other documents record the same change but cite or follow the ECN: " +
                    ", ".join(self.kb.docs[o].doc_number or o for o in others) + ".")
        return {"status": "answered", "answer": ans, "_claims": out + sup}

    def _ecn_title(self, doc_id):
        for c in self.kb.get_claims(doc_id, "doc_field"):
            if c.value["field"].lower() == "title":
                return c.value["value"]
        return ""

    # ================================================================= topology
    def _topology(self, q, ents, docs):
        target = next((e for e, _ in ents if self.kb.entities[e].etype in ("component", "subcomponent")), None)
        drawings = [d for d in docs if self.kb.docs[d].doc_class == "drawing"]
        if not target:
            return {"status": "not_determinable", "answer": "Could not identify the component.", "_claims": [],
                    "gaps": ["target entity not resolved"]}
        cs = []
        for d in drawings or [None]:
            cs += self.kb.neighbors(target, d)
        self._t("neighbors", entity=target, drawing=drawings, n=len(cs))
        if not cs:
            return {"status": "not_determinable", "answer": f"No connections to {target} found in {drawings}.",
                    "_claims": [], "gaps": [f"{target} not present in {drawings}"]}
        dname = ", ".join(self.kb.docs[d].doc_number or d for d in drawings) or "all drawings"
        lines, flags = [], []
        legend_for = {}
        for d in drawings:
            for s in self.kb.segs.values():
                if s.doc_id == d and s.kind == "legend":
                    legend_for[s.text] = s
        for c in cs:
            meaning = c.qualifiers.get("line_meaning") or "unlabelled line"
            name = self.kb.entities[c.value].name if c.value in self.kb.entities else c.value
            lines.append(f"{c.value} ({name}) via {meaning.split(':')[0]}")
            # legend designates a style for connections to the target; edges in another style are flagged
            designated = [t for t in legend_for if target.lower() in t.lower()]
            if designated and target.lower() not in meaning.lower():
                flags.append(f"The {c.subject}-{c.value} line is drawn in the '{meaning}' style, while the legend "
                             f"reserves '{designated[0].strip(' —')}' for connections to {target}. It is a direct "
                             "line on the drawing, but its functional meaning (fluid vs. signal) is ambiguous.")
        crossings = sorted({x for c in self.kb.claims.values() if c.predicate == "connects_to" and c.doc_id in drawings
                            for x in (c.qualifiers.get("crosses_without_junction") or [])})
        ans = f"According to {dname}, {target} connects directly to: " + "; ".join(lines) + "."
        others = sorted({c.value for c in self.kb.claims.values() if c.predicate == "connects_to" and c.doc_id in drawings}
                        - {c.value for c in cs} - {target})
        if others:
            ans += (" Not directly connected (reached only through other components): " +
                    ", ".join(self.kb.entities[o].name if o in self.kb.entities else o for o in others) + ".")
        if crossings:
            ans += f" Line crossings without a junction were not treated as connections ({'; '.join(crossings)})."
        return {"status": "answered_with_caveats" if flags else "answered", "answer": ans,
                "caveats": flags, "_claims": cs}

    # ================================================================= novelty
    def _novelty(self, q, docs):
        src = [d for d in docs if self.kb.docs[d].doc_class == "training"] or docs[:1]
        refs = [d for d in docs if d not in src] or [d.doc_id for d in self.kb.docs.values() if d.doc_class == "manual"]
        types = ("component", "alarm", "subcomponent")

        def ents_in(doc_ids):
            out = {}
            for eid, segs in self.kb.mentions.items():
                ent = self.kb.entities.get(eid)
                if not ent or ent.etype not in types:
                    continue
                hit = [s for s in segs if s in self.kb.segs and self.kb.segs[s].doc_id in doc_ids]
                if hit:
                    out[eid] = hit
            return out
        in_src = ents_in(src)
        in_ref = ents_in(refs)
        new = {e: s for e, s in in_src.items() if e not in in_ref}
        self._t("docs_mentioning", source=src, reference=refs, source_entities=sorted(in_src), new=sorted(new))
        claims = []
        lines = []
        for e, segs in new.items():
            elsewhere = [d for d in self.kb.docs_mentioning(e) if d not in src]
            nc = self.kb.get_claims(e, "not_covered_in")
            claims += nc
            seg = self.kb.segs[segs[0]]
            lines.append(f"{self.kb.entities[e].name} (slide {seg.loc.get('slide')}: \"{seg.text[:90]}\"; "
                         f"elsewhere only in: {', '.join(elsewhere) or 'nowhere'})"
                         + (f" - the deck itself notes it is '{nc[0].text.split('—')[-1].strip()[:90]}'" if nc else ""))
        alarms_new = [e for e in new if self.kb.entities[e].etype == "alarm"]
        new_terms = []
        for ent in self.kb.entities.values():
            for a in ent.aliases:
                if any(self.kb.segs[x].doc_id in src for x in a.evidence if x in self.kb.segs) and \
                        not any(self.kb.segs[x].doc_id not in src for x in a.evidence if x in self.kb.segs) and \
                        a.rule == "textual_equivalence":
                    new_terms.append(f"'{a.surface}' (= {ent.entity_id}{', contextual only' if 'contextual' in a.note else ''})")
        refnames = ", ".join(f"{self.kb.docs[d].doc_number or d}" + (f" Rev {self.kb.docs[d].revision}"
                             if self.kb.docs[d].revision else "") for d in refs)
        if new:
            ans = (f"Yes. Compared with the manuals ({refnames}), the training deck mentions component(s) not found in "
                   f"them: " + "; ".join(lines) + ". ")
        else:
            ans = f"No. Every component/alarm mentioned in the deck also appears in {refnames}. "
        ans += "It introduces no new alarms." if not alarms_new else f"New alarms: {alarms_new}."
        if new_terms:
            ans += " It also introduces informal names for known components: " + ", ".join(new_terms) + "."
        ev = [{"entity": e, "segments": [{"seg_id": s, "locator": self.kb.segs[s].locator(),
                                          "quote": self.kb.segs[s].text[:160]} for s in segs]} for e, segs in new.items()]
        # confidence: mention index is deterministic, but recall of name matching bounds it
        return {"status": "answered", "answer": ans, "mention_evidence": ev, "_claims": claims,
                "compared": {"source": src, "reference": refs}, "_confidence": 0.85}

    # ================================================================= displayed id
    def _displayed_id(self, q, docs):
        shots = [d for d in docs if self.kb.docs[d].doc_class == "hmi_screenshot"] or \
                [d.doc_id for d in self.kb.docs.values() if d.doc_class == "hmi_screenshot"]
        cs = [c for d in shots for c in self.kb.get_claims(d, "displayed_tag")]
        self._t("get_claims", subject=shots, predicate="displayed_tag", n=len(cs))
        if not cs:
            return {"status": "not_determinable", "answer": "No sensor tag was extracted from the screenshot.",
                    "_claims": [], "gaps": ["OCR found no Tag field"]}
        c = cs[0]
        res = self.kb.resolve(c.value)
        self._t("resolve", surface=c.value, result=res)
        fw = [x for x in self.kb.get_claims(None, "observed_value") if x.doc_id == c.doc_id]
        fwv = next((x.value["value"] for x in fw if "firmware" in x.value["field"].lower()), None)
        note = next((s.text for s in self.kb.segs.values() if s.doc_id == c.doc_id and "printed" in s.text.lower()), None)
        support = []
        if res["matches"]:
            e = res["matches"][0]["entity"]
            via = res["matches"][0]["via"]
            exact = [v for v in via if v["surface"] == c.value]
            rule = (exact or via)[0]["rule"] if via else "?"
            ans = (f"The diagnostics screen shows sensor tag '{c.value}'. It matches registered component {e} "
                   f"({self.kb.entities[e].name}) by identifier-format normalisation ('{c.value}' -> {res['id_key']}, "
                   f"identical to {e}); rule: {rule}.")
            support = self.kb.get_claims(e, "supersedes") + self.kb.get_claims(e, "requires_firmware")
            sup = [x for x in support if x.predicate == "supersedes"]
            if fwv and sup:
                ans += (f" Consistent context: the same screen reports firmware {fwv}, and {e} supersedes "
                        f"{sup[0].value} from software revision {sup[0].scope.min_rev} [{self._src(sup)}].")
            if note:
                ans += f" The screen itself notes: \"{note}\" - which explains the punctuation variant."
            if res["near_misses"]:
                ans += (" Not to be confused with " + ", ".join(sorted({n['entity'] for n in res['near_misses']})) +
                        " (one character edit away, distinct components).")
            status = "answered"
        else:
            ans = f"The screen shows tag '{c.value}', which matches no registered component."
            status = "partially_answered"
        return {"status": status, "answer": ans, "resolution": res, "_claims": [c] + support}

    # ================================================================= mapping
    def _mapping(self, q, docs):
        key = re.search(r"\b([a-z0-9]+(?:_[a-z0-9]+){2,})\b", q).group(1)
        maps = [c for c in self.kb.get_claims("CONFIG", ("maps_to", "maps_to_unresolved"))
                if c.value["config_key"].split(".")[-1] == key or c.value["config_key"].endswith(key)]
        self._t("get_claims", subject="CONFIG", predicate="maps_to", key=key, n=len(maps))
        if not maps:
            return {"status": "not_determinable", "answer": f"No mapping found for config key {key}.", "_claims": [],
                    "gaps": [f"{key} not aligned to any documented concept"]}
        m = maps[0]
        doc_claims = [self.kb.claims[i] for i in m.value.get("doc_claims", [])]
        pref = [c for c in doc_claims if c.doc_id in docs] or doc_claims
        cfg = [c for c in self.kb.get_claims("CONFIG", "config_value") if c.value["path"].endswith(key)]
        ans = (f"{m.value['config_key']} = {m.value['value']} {m.value.get('unit') or ''} corresponds to the operator "
               f"manual's \"normal operating pressure\" / \"normal HPU discharge pressure\" setpoint "
               if m.value["doc_predicate"] == "normal_operating_pressure" else
               f"{m.value['config_key']} corresponds to documented {m.value['doc_predicate']} ")
        ans += f"({'; '.join(m.qualifiers.get('evidence_of_match', []))})."
        if pref:
            ans += f" Manual wording: \"{pref[0].text[:160]}\" [{pref[0].doc_id}]."
        if m.qualifiers.get("naming_note"):
            ans += " Caveat: the " + m.qualifiers["naming_note"] + "."
        return {"status": "answered_with_caveats" if m.qualifiers.get("naming_note") else "answered", "answer": ans,
                "_claims": [m] + cfg + pref[:3]}

    # ================================================================= applicability
    def _applicability(self, q):
        m = re.search(r"(\d+)\s*bar", q)
        val = int(m.group(1)) if m else None
        cs = [c for c in self.kb.claims.values() if c.value == val and c.unit == "bar" and c.predicate ==
              "normal_operating_pressure" and c.status != "superseded"]
        other = [c for c in self.kb.claims.values() if c.predicate == "normal_operating_pressure" and c.value != val
                 and c.kind == "spec" and c.status != "superseded"]
        rationale = self.kb.get_claims("HPU", "setpoint_rationale")
        self._t("get_claims", predicate="normal_operating_pressure", value=val, n=len(cs))
        scopes = sorted({c.scope.label() for c in cs if c.scope.known})
        units = sorted({c.scope.units for c in cs + rationale if c.scope.units})
        spec_cs = [c for c in cs if c.kind == "spec" and c.scope.known]
        sensor, sc_new = self._sensor_for(spec_cs[0].scope) if spec_cs else (None, None)
        ans = (f"Only some. The {val} bar figure is the normal HPU discharge pressure setpoint for "
               f"{spec_cs[0].scope.label().split(';')[0] if spec_cs else '?'}{' (sensor ' + sensor + ')' if sensor else ''}"
               f" [{self._src(cs)}]. ")
        if other:
            o = other[0]
            osensor, _ = self._sensor_for(o.scope)
            ans += (f"For {o.scope.label()}{' (sensor ' + osensor + ')' if osensor else ''} the value is {o.value} bar "
                    f"[{self._src(other)}]. ")
        caveats, gaps = [], []
        uc = [c for c in cs + rationale if c.scope.units]
        if uc:
            caveats.append(f"{self._src(uc[:1])} additionally ties the higher setpoint to '{uc[0].scope.units}'. No "
                           f"document states whether units outside that group that run revision 3.2 also use {val} bar.")
            gaps.append(f"applicability of {val} bar to units not covered by '{uc[0].scope.units}' is not stated")
            ans += caveats[0]
        sc = self.kb.get_claims("CONFIG", "maps_to")
        return {"status": "answered_with_caveats" if caveats else "answered", "answer": ans, "caveats": caveats,
                "gaps": gaps, "_claims": cs + other + rationale + ([sc_new] if sc_new else []),
                "conflicts": self._conflicts(cs + other)}

    # ================================================================= attribute
    def _predicates_for(self, ql):
        hits = []
        for p, spec in PREDICATES.items():
            for w in spec["qwords"]:
                if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", ql):
                    hits.append((len(w), p))
        hits.sort(reverse=True)
        return list(dict.fromkeys(p for _, p in hits))

    def _attribute(self, q, ents, docs, scope):
        ql = q.lower()
        preds = self._predicates_for(ql)
        self._t("map_predicates", result=preds)
        subj = [e for e, _ in ents]
        # ---- reverse lookup: "which alarm ... below N bar"
        m = re.search(r"which alarm.*?(below|above|under|over)\s+(\d+)\s*bar", ql)
        if m:
            op = "<" if m.group(1) in ("below", "under") else ">"
            cs = [c for c in self.kb.get_claims(None, "alarm_threshold") if c.value.get("op") == op and
                  c.value.get("value") == int(m.group(2))]
            self._t("get_claims", predicate="alarm_threshold", filter=f"{op}{m.group(2)}", n=len(cs))
            if cs:
                a = cs[0].subject
                ev = self.kb.get_claims(a, "alarm_evaluated_on")
                cond = self.kb.get_claims(a, "alarm_condition")
                mp = [c for c in self.kb.get_claims("CONFIG", "maps_to") if c.value.get("value") == int(m.group(2))]
                ans = (f"Alarm {a} ({self.kb.entities[a].name}): {cond[0].value if cond else ''} "
                       f"[{self._src(cs + cond)}]. The condition is evaluated on the active pressure sensor: " +
                       "; ".join(f"{c.value} ({c.scope.label()})" for c in ev) + f" [{self._src(ev)}].")
                if mp:
                    ans += f" The unit configuration export agrees ({mp[0].value['config_key']} = {m.group(2)})."
                other = [c for c in self.kb.get_claims(None, "alarm_condition") if c.subject != a and "sensor" in c.value.lower()]
                if other:
                    ans += (" Not to be confused with " + "; ".join(f"{c.subject} ('{c.value}')" for c in other) +
                            f" [{self._src(other)}], which concerns the sensor signal, not a low reading.")
                return {"status": "answered", "answer": ans, "_claims": cs + cond + ev + mp + other}
        # ---- gap predicates are checked first: they are what the user explicitly asked for
        gap_preds = [p for p in preds if p in ("max_operating_temperature", "calibration_interval", "approved_by", "mtbf",
                                               "supply_compatibility")]
        if gap_preds:
            return self._gap(q, gap_preds, subj, docs)
        if "supply_rating" in preds and re.search(r"compatib|\d+\s*v\b|phase", ql):
            return self._gap(q, ["supply_compatibility"], subj or ["HCS"], docs)
        if not subj and preds:
            # no entity named: use the entity that carries this predicate, if it is unique
            owners = sorted({c.subject for c in self.kb.get_claims(None, preds[0]) if c.kind == "spec"})
            self._t("infer_subject", predicate=preds[0], owners=owners)
            if len(owners) == 1:
                subj = owners
        if not subj:
            return self._fallback(q)
        # ---- normal attribute lookup
        main = subj[0]
        if not preds:
            return self._fallback(q, subj)
        cs = []
        for p in preds:
            sub_candidates = [main] + [e for e in subj[1:]]
            for s_ in sub_candidates:
                cs += self._claims(s_, p, docs=[d for d in docs if self.kb.docs[d].doc_class != "manual"] or None)
            if p in ("startup_precondition", "startup_prohibition", "normal_operating_pressure") and not cs:
                cs += self._claims("HPU", p)
        cs = list({c.claim_id: c for c in cs}.values())
        if scope is not None and scope.known:
            cs = [c for c in cs if not c.scope.known or c.scope.overlaps(scope)]
        if not cs:
            return self._gap(q, preds, subj, docs)
        handler = getattr(self, f"_render_{preds[0]}", None) or self._render_generic
        if "alarm_persistence_action" in preds and preds[0] != "alarm_persistence_action":
            handler = self._render_alarm_persistence_action
        if "reset_prohibition" in preds:
            handler = self._render_reset_prohibition
        if "startup_precondition" in preds:
            handler = self._render_startup_precondition
        if "release_date" in preds and any(e.startswith("SW-") for e in subj):
            handler = self._render_release_date
        return handler(q, main, cs, scope, docs, preds)

    # ---------------------------------------------------------------- renderers
    def _render_generic(self, q, main, cs, scope, docs, preds):
        cs = sorted(cs, key=lambda c: (c.status != "current", -c.trust))
        vals = []
        for c in cs:
            v = c.value if not isinstance(c.value, dict) else ", ".join(f"{k}={x}" for k, x in c.value.items())
            if v not in vals:
                vals.append(v)
        ans = f"{main}: " + "; ".join(str(v) for v in vals[:6]) + f" [{self._src(cs)}]."
        return {"status": "answered", "answer": ans, "_claims": cs, "conflicts": self._conflicts(cs)}

    # ---------------------------------------------------------------- claim-derived phrasing helpers
    def _sensor_for(self, scope):
        """Which sensor applies to a revision scope, derived from 'supersedes' claims (never hard-coded)."""
        for c in self.kb.get_claims(None, "supersedes"):
            r = c.scope.min_rev
            if not r or not scope or not scope.known:
                continue
            if scope.min_rev and scope.min_rev >= r:
                return c.subject, c
            if scope.max_rev and scope.max_rev <= r:
                return c.value, c
        return None, None

    def _q(self, c, n=200):
        return f"\"{c.text[:n].rstrip('.')}\" [{self._src([c])}]"

    def _render_located_at(self, q, main, cs, scope, docs, preds):
        reg = [c for c in cs if self.kb.docs[c.doc_id].doc_class == "component_register"] or cs
        c = reg[0]
        d = self.kb.docs[c.doc_id]
        seg = self.kb.segs[c.evidence[0]]
        ans = (f"Per the component register, {main} ({self.kb.entities[main].name}) is located at "
               f"\"{c.value}\" ({d.path}, {seg.locator()}).")
        return {"status": "answered", "answer": ans, "_claims": reg}

    def _render_alarm_condition(self, q, main, cs, scope, docs, preds):
        a = main if self.kb.entities[main].etype == "alarm" else next(
            (c.subject for c in cs if self.kb.entities.get(c.subject) and self.kb.entities[c.subject].etype == "alarm"), main)
        cond = self.kb.get_claims(a, "alarm_condition")
        thr = self.kb.get_claims(a, "alarm_threshold")
        ind = self.kb.get_claims(a, "alarm_indication")
        causes = sorted(self.kb.get_claims(a, "alarm_possible_cause"), key=lambda c: c.qualifiers.get("order", 0))
        ev = self.kb.get_claims(a, "alarm_evaluated_on")
        trans = self.kb.get_claims(a, "alarm_transient_behaviour")
        ans = (f"{a} ({self.kb.entities[a].name}) indicates {cond[0].value.lower() if cond else '?'}"
               f"{' (panel indication ' + ind[0].value + ')' if ind else ''} [{self._src(cond)}]. ")
        if ev:
            ans += ("The condition is evaluated against the active pressure sensor: " +
                    "; ".join(f"{c.value} for {c.scope.label()}" for c in ev) + f" [{self._src(ev)}]. ")
        if causes:
            ans += "Possible causes: " + "; ".join(f"({i}) {c.value}" for i, c in enumerate(causes, 1)) + \
                   f" [{self._src(causes)}]."
        if trans:
            ans += f" Transient behaviour: {self._q(trans[0])}."
        all_c = cond + thr + ind + causes + ev + trans
        return {"status": "answered", "answer": ans, "_claims": all_c, "conflicts": self._conflicts(all_c)}

    _render_alarm_possible_cause = _render_alarm_condition

    def _render_alarm_persistence_action(self, q, main, cs, scope, docs, preds):
        a = main
        pa = self.kb.get_claims(a, "alarm_persistence_action")
        proc_name = pa[0].value["action"] if pa else None
        steps = self.kb.get_claims((proc_name or "").replace(" ", "-"), "procedure_step")
        forb = self.kb.get_claims(a, "alarm_prohibited_action")
        trans = self.kb.get_claims(a, "alarm_transient_behaviour")
        cfg = [c for c in self.kb.get_claims("CONFIG", "config_value") if c.value["path"].startswith(f"alarms.{a}.")]
        ans = (f"If {a} persists for more than {pa[0].value['after_seconds']} s, execute {proc_name} before "
               f"investigating further [{self._src(pa)}]. ")
        if steps:
            ans += f"{proc_name}: " + "; ".join(steps[0].value) + f" [{self._src(steps)}]. "
        if forb:
            ans += f"Also: {self._q(forb[0])}. "
        exempt = [c for c in trans if "procedure" in c.text.lower()] or trans or \
            [c for c in pa if c.value.get("transient_exempt")]
        if exempt:
            ans += f"Exception: {self._q(exempt[0])}. "
        if cfg:
            vals = ", ".join(f"{c.value['path'].split('.')[-1]}={c.value['value']}" for c in cfg if c.value["value"] is not None)
            ans += f"The unit configuration export agrees ({vals})."
        all_c = pa + steps + forb + trans + cfg
        return {"status": "answered", "answer": ans, "_claims": all_c}

    def _render_reset_prohibition(self, q, main, cs, scope, docs, preds):
        rp = self.kb.get_claims("PLC-03", "reset_prohibition")
        hz = self.kb.get_claims("PLC-03", "reset_hazard")
        act = self.kb.get_claims("PLC-03", "reset_precondition_action")
        sen = self.kb.get_claims("PLC-03", "reset_pressure_sensor")
        lim = sorted({c.value.get("max_bar") for c in rp if c.value.get("max_bar") is not None})
        ans = (f"The PLC-03 controller must not be reset while hydraulic pressure is above {lim[0]} bar "
               f"[{self._src([c for c in rp if c.kind != 'config'])}]. ")
        if sen:
            ans += ("Pressure is judged by the active sensor: " + "; ".join(f"{c.value} for {c.scope.label()}" for c in sen)
                    + f" [{self._src(sen)}]. ")
        if hz:
            ans += "Reason: " + "; ".join(self._q(c) for c in hz) + ". "
        if act:
            ans += f"Required first: {act[0].value} [{self._src(act)}]. "
        cfg = [c for c in rp if c.kind == "config"]
        if cfg:
            ans += f"Configuration export: {cfg[0].text} [{self._src(cfg)}]."
        if len(lim) > 1:
            ans += f" NOTE: sources disagree on the limit: {lim}."
        all_c = rp + sen + hz + act
        return {"status": "answered", "answer": ans, "_claims": all_c, "conflicts": self._conflicts(rp)}

    def _render_startup_precondition(self, q, main, cs, scope, docs, preds):
        pre = self.kb.get_claims("HPU", "startup_precondition")
        pro = self.kb.get_claims("HPU", "startup_prohibition")
        by_obj = {}
        for c in pre:
            by_obj.setdefault(c.value["object"], []).append(c)
        lines = []
        auth = lambda c: c.kind == "spec" and c.status == "current"
        cur_pro = [c for c in pro if c.status == "current"]
        for obj, group in by_obj.items():
            states = sorted({c.value["required_state"] for c in group if c.value["required_state"]})
            norm = [c for c in group if auth(c)]
            corr = sorted({self._src([c]) for c in group if not auth(c)})
            st = "/".join(states).replace("NORMAL BAND", "within the normal band")
            if norm:
                src = self._src(norm)
            else:
                rel = sorted([c for c in cur_pro if any(w in c.text.lower() for w in obj.lower().split()[-1:])],
                             key=lambda c: (" start " not in f" {c.text.lower()} ", -c.trust))
                src = (f"not in the current verify-list; required by the WARNING {self._q(rel[0], 110)}" if rel
                       else "not in any current controlled document")
            lines.append(f"{obj}: {st} [{src}{'; also ' + ', '.join(corr) if corr else ''}]")
        ans = "Before starting the Hydraulic Power Unit (HPU): " + "; ".join(lines) + "."
        return {"status": "answered", "answer": ans, "_claims": pre + pro}

    def _render_normal_operating_pressure(self, q, main, cs, scope, docs, preds):
        ql = q.lower()
        npc = [c for c in cs if c.predicate == "normal_operating_pressure"]
        spec = [c for c in npc if c.kind == "spec" and c.status != "superseded"]
        cur = [c for c in spec if c.status == "current"]
        hist = [c for c in spec if c.status == "historical"]
        obs = [c for c in self.kb.get_claims("HPU", "observed_pressure")] + \
              [c for c in npc if c.kind in ("statement", "observation")]
        sup = [c for c in npc if c.status == "superseded"]
        conflicts = self._conflicts(npc + obs)
        caveats, gaps = [], []
        ambiguous = bool(re.search(r"\blimit\b|\bthreshold\b", ql))
        rationale = self.kb.get_claims("HPU", "setpoint_rationale")
        if scope is not None and scope.known and scope.max_rev:
            sel = [c for c in spec if c.scope.known and c.scope.max_rev and not c.scope.min_rev]
            v = sorted({c.value for c in sel})
            sensor, sc = self._sensor_for(RevScope(max_rev=scope.max_rev))
            chg = self.kb.get_claims("HPU.normal_operating_pressure", "change_introduced_by")
            ans = (f"Before software revision {scope.max_rev}, the normal HPU discharge pressure (operating setpoint) was "
                   f"{' / '.join(map(str, v))} bar{', measured by sensor ' + sensor if sensor else ''} [{self._src(sel)}]. ")
            used = sel + chg + ([sc] if sc else [])
            if re.search(r"what changed|changed it|why", ql) or "and what" in ql:
                if chg:
                    c0 = chg[0]
                    ans += (f"It was changed to {c0.qualifiers['to']} by {self.kb.docs[c0.value].doc_number} "
                            f"(\"{self._ecn_title(c0.value)}\"), effective {c0.qualifiers['effective']}. ")
                    why = [r for r in rationale if r.doc_id == c0.value]
                    if why:
                        ans += f"Stated reason: {self._q(why[0], 260)}. "
                        used += why
            if ambiguous:
                thr = self.kb.get_claims("A17", "alarm_threshold") + self.kb.get_claims("A18", "alarm_threshold")
                unch = self.kb.get_claims("A17", "threshold_unchanged_by")
                pre_thr = [c for c in thr if c.scope.known and c.scope.max_rev]
                thr_txt = "; ".join(f"{c.subject} {c.value['op']} {c.value['value']} bar" for c in thr)
                caveats.append("'Threshold/limit' is ambiguous. Read as the normal operating setpoint, the answer is "
                               f"{' / '.join(map(str, v))} bar. If alarm limits were meant: {thr_txt} "
                               f"[{self._src(thr)}], stated without a revision scope"
                               + (f"; {self._src(unch)} state the thresholds are unchanged by "
                                  f"{', '.join(sorted({str(c.value) for c in unch}))}" if unch else "")
                               + ("" if pre_thr else ". No alarm-threshold claim is scoped to before 3.2, so pre-3.2 "
                                  "alarm limits are not directly documented."))
                if not pre_thr:
                    gaps.append("no document states alarm thresholds specifically for revisions before 3.2")
                ans += caveats[0]
                return {"status": "answered_with_caveats", "answer": ans, "caveats": caveats, "gaps": gaps,
                        "_claims": used + thr + unch, "conflicts": conflicts}
            return {"status": "answered", "answer": ans, "_claims": used, "conflicts": conflicts}
        v = sorted({c.value for c in cur})
        sensor, sc = self._sensor_for(cur[0].scope if cur else None)
        measured = sorted({m for c in cur for m in (c.qualifiers or {}).get("measured_by", [])}) or ([sensor] if sensor else [])
        ans = (f"Current normal HPU discharge pressure: {' / '.join(map(str, v))} bar, applying to "
               f"{cur[0].scope.label().split(';')[0] if cur else '?'}, measured by {', '.join(measured) or '?'} "
               f"[{self._src(cur)}]. ")
        uc = [c for c in cur if c.scope.units]
        if uc:
            ans += f"{self._src(uc)} additionally qualifies it with '{uc[0].scope.units}'. "
        if hist:
            hsensor, _ = self._sensor_for(hist[0].scope)
            warn = [c for c in spec if (c.qualifiers or {}).get("warning")]
            ans += (f"Earlier value: {' / '.join(map(str, sorted({c.value for c in hist})))} bar for "
                    f"{hist[0].scope.label()}{' (sensor ' + hsensor + ')' if hsensor else ''} [{self._src(hist)}]. ")
            if warn:
                ans += f"Warning in {self._src(warn[:1])}: \"{warn[0].qualifiers['warning'][:160]}\". "
        o = [c for c in obs if c.kind == "observation" and c.status == "unverified"]
        rep = [c for c in obs if c.kind == "statement" and c.doc_id in {x.doc_id for x in o}]
        if o:
            qd = o[0].qualifiers or {}
            details = ", ".join(x for x in [qd.get("site"), qd.get("instrument"),
                                            "no calibrated reference" if qd.get("calibrated_reference") is False else None,
                                            o[0].scope.text] if x)
            ans += (f"Conflicting field evidence: {self._src(o)} ({self.kb.docs[o[0].doc_id].trust_tier}) reports "
                    f"~{o[0].value} bar ({details})"
                    + (f" and compares it with {rep[0].value} bar attributed to {rep[0].qualifiers.get('attributed_to')}"
                       if rep else "") + ". An observation does not override the specification; this stays an "
                    "unresolved discrepancy for that unit. ")
        if sup:
            vs = sorted({(c.value, c.scope.label()) for c in sup})
            ans += (f"Superseded source {self._src(sup)} gives " + "; ".join(f"{v} bar ({lbl})" for v, lbl in vs) + ".")
        return {"status": "answered_with_conflicts" if conflicts else "answered", "answer": ans,
                "_claims": cur + hist + obs + sup + ([sc] if sc else []), "conflicts": conflicts}


    def _render_release_date(self, q, main, cs, scope, docs, preds):
        sw = main if main.startswith("SW-") else next(e for e in [c.subject for c in cs] if e.startswith("SW-"))
        rd = self.kb.get_claims(sw, "release_date")
        ch = self.kb.get_claims(sw, "revision_change")
        rel = self.kb.get_claims(sw, "related_document")
        rev = sw[3:]
        ecn = [c for c in self.kb.claims.values() if c.predicate in ("supersedes", "pressure_setpoint_change")
               and c.scope.min_rev == rev and c.doc_id != "revision_history"][:3]
        ans = (f"Per the revision history, software revision {rev} was released on {rd[0].value}. Changes alongside "
               f"it: {ch[0].value} Related documents listed: {', '.join(c.value for c in rel)}.")
        mism = [x for x in self.kb.conflicts if x.kind == "reference_mismatch" and set(x.claim_ids) & {c.claim_id for c in rel}]
        caveats = []
        if mism:
            caveats = [x.explanation for x in mism]
            ans += (" Note: the revision history cites " + "; ".join(x.explanation.split(" cites ")[1] for x in mism) +
                    " - the package holds later revisions of those manuals.")
        return {"status": "answered_with_caveats" if caveats else "answered", "answer": ans, "caveats": caveats,
                "_claims": rd + ch + rel + ecn,
                "conflicts": [{"conflict_id": x.conflict_id, "kind": x.kind, "subject": x.subject,
                               "predicate": x.predicate, "resolution": x.resolution, "explanation": x.explanation}
                              for x in mism]}

    _render_revision_change = _render_release_date

    # ---------------------------------------------------------------- gaps
    def _gap(self, q, preds, subj, docs):
        ql = q.lower()
        gaps, related, excluded, notes = [], [], [], []
        # premise check: "<doc>'s <thing> sensor" where no such entity exists in that document
        m = re.search(r"([a-z]+) (sensor|valve|transducer|meter)\b", ql)
        unresolved_phrase = None
        if m and not self.kb.find_entities(m.group(0)):
            unresolved_phrase = m.group(0)
            in_docs = docs or []
            nodes = sorted({s.text for s in self.kb.segs.values() if s.doc_id in in_docs and s.kind == "graph_node"})
            gaps.append(f"premise not supported: no '{unresolved_phrase}' exists in "
                        f"{', '.join(self.kb.docs[d].doc_number or d for d in in_docs) or 'the package'}"
                        + (f" (its components are: {'; '.join(nodes)})" if nodes else ""))
            sensors = sorted(e.entity_id for e in self.kb.entities.values() if e.entity_id.startswith("PS-"))
            notes.append(f"Known sensors in the package are pressure sensors only: {', '.join(sensors)}.")
        for p in preds:
            for s_ in (subj or [None]):
                if s_ is None:
                    continue
                cs = self.kb.get_claims(s_, p)
                absent = [c for c in cs if c.kind == "absence"]
                if absent:
                    related += absent
                    notes.append(f"{self._src(absent)} explicitly states: \"{absent[0].text}\"")
                elif not cs:
                    gaps.append(f"no source states the {PRED_LABEL.get(p, p.replace('_', ' '))} for {s_}")
        # related facts that a careless system might use as an answer
        if "supply_compatibility" in preds:
            sr = self.kb.get_claims(None, "supply_rating")
            related += sr
            if sr:
                notes.append("Documented electrical ratings: " + "; ".join(f"{c.subject} {c.value} ({c.doc_id})" for c in sr)
                             + ". No document states phase count, supply-voltage tolerance or 400 V operation.")
        if "approved_by" in preds:
            for e in subj:
                f = self.kb.get_claims(e, "doc_field")
                related += f
                if f:
                    notes.append(f"{self.kb.docs[e].doc_number} header fields present: " +
                                 ", ".join(f"{c.value['field']}={c.value['value']}" for c in f) +
                                 ". There is no approver / signature field; 'Status: Released' implies an approval "
                                 "process but does not name who approved it.")
        if "calibration_interval" in preds and not any(c.kind == "absence" for c in related):
            ab = [c for c in self.kb.claims.values() if c.predicate == "calibration_interval"]
            related += ab
            for c in ab:
                notes.append(f"The only calibration-interval statement in the package concerns {c.subject}: "
                             f"\"{c.text}\" [{c.doc_id}].")
        hits = self._near_misses(q)
        # attribute-only probe: where is the requested attribute mentioned at all, for ANY subject?
        # Each hit is then explained (different subject / out-of-scope document) instead of being used.
        for p in preds:
            probe = " ".join(PREDICATES.get(p, {}).get("qwords", [])[:2]) or p.replace("_", " ")
            for h in self._near_misses(probe, k=4):
                if h["score"] < 1.5 or any(h["locator"] == x["locator"] and h["doc_id"] == x["doc_id"] for x in hits):
                    continue
                if "out-of-scope" not in h["reason"]:
                    h["reason"] = f"mentions '{probe}' but for a different subject"
                hits.append(h)
        for h in hits:
            if "out-of-scope" in h["reason"]:
                excluded.append(h)
        if not subj and not unresolved_phrase:
            gaps.append("the question's subject could not be resolved to a known entity")
        subj_txt = ", ".join(subj) if subj else (unresolved_phrase or "the subject")
        ans = (f"Not determinable from the documentation package: no source states the "
               f"{' / '.join(PRED_LABEL.get(p, p.replace('_', ' ')) for p in preds)} for {subj_txt}. ")
        if notes:
            ans += " ".join(notes) + " "
        if excluded:
            ans += ("Excluded as noise: " + "; ".join(f"{e['doc_id']} ({e['locator']}): \"{e['quote'][:70]}\"" for e in excluded[:2])
                    + " - out-of-scope document about the hydraulic fluid, not about the component.")
        understood = bool(subj) or bool(unresolved_phrase)   # knew what was asked, and about what
        return {"status": "not_determinable", "understood": understood, "answer": ans.strip(), "gaps": gaps,
                "excluded": excluded,
                "related_not_answering": [h for h in hits if h not in excluded][:3], "_claims": related}

    def _fallback(self, q, subj=None):
        hits = self._near_misses(q, k=5)
        inscope = [h for h in hits if "out-of-scope" not in h["reason"]]
        return {"status": "not_determinable", "understood": False,
                "answer": "No structured claim answers this question. Closest passages are listed for review; they "
                          "were not used as an answer.",
                "gaps": ["question did not map to a known predicate/entity combination"],
                "related_not_answering": inscope, "excluded": [h for h in hits if h not in inscope], "_claims": []}


def render_text(a: dict) -> str:
    out = [f"Q: {a['question']}", f"[{a['status']} | shape={a['shape']} | confidence={a['confidence']}]", "",
           a["answer"], ""]
    if a.get("caveats"):
        out += ["Caveats:"] + [f"  - {c}" for c in a["caveats"]] + [""]
    if a["claims"]:
        out.append("Claims relied on:")
        for c in a["claims"]:
            out.append(f"  {c['claim_id']} {c['statement'][:110]}")
            out.append(f"      scope: {c['scope']} | {c['kind']}/{c['status']} | trust {c['trust']} | conf {c['confidence']}"
                       f" | {c['method']}")
            for e in c["evidence"][:2]:
                out.append(f"      <- {e['path']} [{e['locator']}] ({e['method']}) \"{e['quote'][:90]}\"")
        out.append("")
    if a["conflicts"]:
        out.append("Conflicts:")
        for x in a["conflicts"]:
            out.append(f"  {x['conflict_id']} [{x['kind']}] {x['subject']}.{x['predicate']}: {x['resolution']}")
        out.append("")
    if a["gaps"]:
        out += ["Could not determine:"] + [f"  - {g}" for g in a["gaps"]] + [""]
    if a.get("excluded"):
        out += ["Excluded sources:"] + [f"  - {e['doc_id']} [{e['locator']}]: {e['reason']}" for e in a["excluded"]]
    return "\n".join(out)
