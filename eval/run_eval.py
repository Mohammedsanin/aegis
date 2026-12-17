"""Evaluation harness.

Produces quantitative results at two levels:
  A. End-to-end QA on the 23 evaluation questions (+ held-out paraphrases):
     status accuracy, fact recall, strict correctness, citation recall/precision,
     abstention P/R/F1, forbidden-assertion (hallucination) rate, flagging rate,
     provenance completeness, noise leakage, latency.
  B. Pipeline stages: ingestion coverage, OCR CER (raw vs repaired) + critical-token
     accuracy, diagram topology P/R per drawing, entity-resolution pairwise P/R,
     key-fact extraction recall (incl. scope correctness), claim precision audit.

Usage:  python -m eval.run_eval [--rebuild]
Writes: eval/results/metrics.json, eval/results/report.md, eval/results/transcripts.jsonl
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aegis.agent import Agent, render_text  # noqa: E402
from aegis.kb import KB, build  # noqa: E402

E = ROOT / "eval"
OUT = E / "results"


# =============================================================================== QA scoring
def cited_docs(a):
    docs = set()
    for c in a["claims"]:
        docs.add(c["source"])
        for e in c["evidence"]:
            docs.add(e["doc_id"])
    for e in a.get("mention_evidence", []):
        for s in e["segments"]:
            docs.add(s["seg_id"].split("#")[0])
    for e in a.get("non_identity_evidence", []):
        docs.add(e["doc_id"])
    return docs


def score(a, g):
    ans = a["answer"]
    abstained = a["status"] == "not_determinable"
    status_ok = abstained == (g["expect"] == "abstain")
    inc = [bool(re.search(p, ans, re.I | re.M)) for p in g["must_include"]]
    viol = [p for p in g["must_not"] if re.search(p, ans, re.I | re.M)]
    cited = cited_docs(a)
    req = g.get("must_cite", [])
    cite_hits = [bool(set(group) & cited) for group in req]
    rel = set(g.get("relevant", []))
    prec = (len(cited & rel) / len(cited)) if cited else (1.0 if not rel or g["expect"] == "abstain" else 0.0)
    flagged = bool(a["conflicts"] or a.get("caveats") or a["gaps"])
    flag_ok = (not g.get("needs_flag")) or flagged
    ev_complete = all(c["evidence"] and all(e.get("locator") and e.get("path") for e in c["evidence"])
                      for c in a["claims"]) if a["claims"] else None
    noise = [c["claim_id"] for c in a["claims"] if c["source"] == "safety_data_sheet_hydraulic_fluid"]
    strict = status_ok and all(inc) and not viol and all(cite_hits) and flag_ok
    return {"status_ok": status_ok, "fact_recall": sum(inc) / len(inc) if inc else 1.0, "facts_missed":
            [p for p, ok in zip(g["must_include"], inc) if not ok], "violations": viol,
            "citation_recall": (sum(cite_hits) / len(cite_hits)) if cite_hits else None,
            "citation_precision": round(prec, 3), "cited": sorted(cited), "flag_ok": flag_ok,
            "needs_flag": bool(g.get("needs_flag")), "evidence_complete": ev_complete, "noise_claims": noise,
            "strict_correct": strict, "abstained": abstained, "expect": g["expect"]}


def aggregate(rows):
    n = len(rows)
    m = lambda k: round(sum(r[k] for r in rows) / n, 3)
    cr = [r["citation_recall"] for r in rows if r["citation_recall"] is not None]
    tp = sum(1 for r in rows if r["abstained"] and r["expect"] == "abstain")
    fp = sum(1 for r in rows if r["abstained"] and r["expect"] != "abstain")
    fn = sum(1 for r in rows if not r["abstained"] and r["expect"] == "abstain")
    p = tp / (tp + fp) if tp + fp else 1.0
    rc = tp / (tp + fn) if tp + fn else 1.0
    nf = [r for r in rows if r["needs_flag"]]
    ec = [r["evidence_complete"] for r in rows if r["evidence_complete"] is not None]
    return {"n": n, "strict_accuracy": m("strict_correct"), "status_accuracy": m("status_ok"),
            "fact_recall_macro": m("fact_recall"),
            "citation_recall": round(sum(cr) / len(cr), 3) if cr else None,
            "citation_precision": m("citation_precision"),
            "abstention_precision": round(p, 3), "abstention_recall": round(rc, 3),
            "abstention_f1": round(2 * p * rc / (p + rc), 3) if p + rc else 0.0,
            "forbidden_assertion_rate": round(sum(1 for r in rows if r["violations"]) / n, 3),
            "flagging_rate_on_required": round(sum(r["flag_ok"] for r in nf) / len(nf), 3) if nf else None,
            "provenance_completeness": round(sum(ec) / len(ec), 3) if ec else None,
            "noise_leakage_answers": sum(1 for r in rows if r["noise_claims"])}


# =============================================================================== stage metrics
def lev(a, b):
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def norm_txt(s, spaces=True):
    s = s.lower().replace("—", "-").replace("–", "-")
    s = re.sub(r"\s+", " " if spaces else "", s)
    return s.strip()


def stage_metrics(kb: KB, cg):
    out = {}
    # ingestion
    log = kb.raw["meta"]["ingest_log"]
    fmts = sorted({d.fmt for d in kb.docs.values()})
    out["ingestion"] = {"files": len(log), "ingested_ok": sum(1 for l in log if l["ok"]), "formats": fmts,
                        "segments": len(kb.segs), "entities": len(kb.entities), "claims": len(kb.claims),
                        "conflicts": len(kb.conflicts), "build_seconds": kb.raw["meta"]["seconds"],
                        "per_file": [{k: l.get(k) for k in ("file", "fmt", "segments", "seconds", "ok")} for l in log]}
    # OCR: measured on raw OCR text vs. the same text after deterministic repair (re-run here with the
    # build-time vocabulary, which is rebuilt from the born-digital segments exactly as during ingestion)
    from aegis.ingest.common import extend_vocab, repair_ocr
    extend_vocab(s.text for s in kb.segs.values() if kb.docs[s.doc_id].fmt in ("pdf", "html", "docx", "pptx", "xlsx"))
    ocr = {}
    for doc_id, ref in cg["ocr_reference"].items():
        segs = [s for s in kb.segs.values() if s.doc_id == doc_id and s.kind != "graph_edge"]
        raw = " ".join((s.raw_text or s.text) for s in segs)
        rep = " ".join(repair_ocr(s.raw_text or s.text) for s in segs)
        r = {}
        for name, hyp in (("raw", raw), ("repaired", rep)):
            rw = re.findall(r"[a-z0-9][a-z0-9.:%/-]*[a-z0-9%]|[a-z0-9]", norm_txt(ref))
            hw = re.findall(r"[a-z0-9][a-z0-9.:%/-]*[a-z0-9%]|[a-z0-9]", norm_txt(hyp))
            from collections import Counter
            inter = sum((Counter(rw) & Counter(hw)).values())
            pr, rc = inter / max(1, len(hw)), inter / max(1, len(rw))
            r[f"word_f1_{name}"] = round(2 * pr * rc / (pr + rc), 3) if pr + rc else 0.0
        for name, hyp in (("raw", raw), ("repaired", rep)):
            for sp in (True, False):
                a, b = norm_txt(ref, sp), norm_txt(hyp, sp)
                # order-insensitive CER would hide layout errors; we use reading-order CER
                r[f"cer_{name}_{'with' if sp else 'no'}_spaces"] = round(lev(a, b) / max(1, len(a)), 4)
        toks = cg["ocr_critical_tokens"].get(doc_id, [])
        hay = norm_txt(rep, False)
        found = [t for t in toks if norm_txt(t, False) in hay]
        r["critical_tokens"] = f"{len(found)}/{len(toks)}"
        r["critical_missing"] = [t for t in toks if t not in found]
        d = kb.docs[doc_id]
        r["mean_ocr_conf"] = (d.ingest.get("ocr") or {}).get("mean_conf")
        ocr[doc_id] = r
    for doc_id, toks in cg["ocr_critical_tokens"].items():
        if doc_id not in ocr:
            hay = norm_txt(" ".join(s.text for s in kb.segs.values() if s.doc_id == doc_id), False)
            found = [t for t in toks if norm_txt(t, False) in hay]
            ocr[doc_id] = {"critical_tokens": f"{len(found)}/{len(toks)}", "critical_missing": [t for t in toks if t not in found]}
    out["ocr"] = ocr
    # topology
    topo = {}
    for doc_id, gold in cg["edges"].items():
        g = {frozenset(e) for e in gold}
        p = {frozenset((c.subject, c.value)) for c in kb.claims.values()
             if c.predicate == "connects_to" and c.doc_id == doc_id}
        tp = len(g & p)
        topo[doc_id] = {"precision": round(tp / len(p), 3) if p else 0.0, "recall": round(tp / len(g), 3),
                        "gold": len(g), "predicted": len(p),
                        "missing": [sorted(e) for e in g - p], "spurious": [sorted(e) for e in p - g],
                        "method": "vector" if kb.docs[doc_id].fmt == "pdf" else "raster+ocr"}
    out["topology"] = topo
    # entity resolution
    def same(a, b):
        ra = {m["entity"] for m in kb.resolve(a)["matches"]}
        rb = {m["entity"] for m in kb.resolve(b)["matches"]}
        return bool(ra & rb), sorted(ra), sorted(rb)
    tp = fp = fn = tn = 0
    errs = []
    for a, b in cg["entity_pairs"]["same"]:
        s, ra, rb = same(a, b)
        tp += s
        fn += not s
        if not s:
            errs.append({"pair": [a, b], "expected": "same", "resolved": [ra, rb]})
    for a, b in cg["entity_pairs"]["different"]:
        s, ra, rb = same(a, b)
        fp += s
        tn += not s
        if s:
            errs.append({"pair": [a, b], "expected": "different", "resolved": [ra, rb]})
    P = tp / (tp + fp) if tp + fp else 1.0
    Rr = tp / (tp + fn) if tp + fn else 1.0
    out["entity_resolution"] = {"pairs": tp + fp + fn + tn, "precision": round(P, 3), "recall": round(Rr, 3),
                                "f1": round(2 * P * Rr / (P + Rr), 3) if P + Rr else 0, "false_merges": fp,
                                "missed_links": fn, "errors": errs}
    # key-fact extraction recall (with scope check)
    facts = []
    for f in cg["key_facts"]:
        cands = [c for c in kb.claims.values() if c.subject == f["subject"] and c.predicate == f["predicate"]]
        if "doc" in f:
            cands = [c for c in cands if c.doc_id == f["doc"]]
        if "kind" in f:
            cands = [c for c in cands if c.kind == f["kind"]]
        if "value" in f:
            cands = [c for c in cands if c.value == f["value"]]
        if "value_contains" in f:
            cands = [c for c in cands if f["value_contains"] in str(c.value)]
        found = bool(cands)
        scope_ok = None
        if found and ("min_rev" in f or "max_rev" in f):
            scope_ok = any(c.scope.known and c.scope.min_rev == f.get("min_rev") and
                           (c.scope.max_rev == f.get("max_rev") or f.get("max_rev") is None and c.scope.max_rev is None)
                           for c in cands)
        facts.append({"id": f["id"], "found": found, "scope_ok": scope_ok, "n_supporting_claims": len(cands)})
    sc = [x["scope_ok"] for x in facts if x["scope_ok"] is not None]
    out["key_fact_extraction"] = {"recall": round(sum(x["found"] for x in facts) / len(facts), 3),
                                  "scope_accuracy": round(sum(sc) / len(sc), 3) if sc else None,
                                  "n": len(facts), "missing": [x["id"] for x in facts if not x["found"]],
                                  "scope_errors": [x["id"] for x in facts if x["scope_ok"] is False]}
    # claim precision audit
    pa = cg["precision_audit"]
    audit = {}
    nop = [c for c in kb.claims.values() if c.predicate == "normal_operating_pressure"]
    bad = []
    for c in nop:
        if c.kind in pa["normal_operating_pressure"]["allow_unscoped_kinds"]:
            continue
        ok = any(c.value == v and c.scope.min_rev == lo and c.scope.max_rev == hi
                 for v, lo, hi in pa["normal_operating_pressure"]["allowed"])
        if not ok:
            bad.append({"claim": c.claim_id, "value": c.value, "scope": c.scope.label(), "doc": c.doc_id,
                        "text": c.text[:120]})
    audit["normal_operating_pressure"] = {"checked": len([c for c in nop if c.kind not in ("statement", "observation")]),
                                         "errors": bad}
    at = [c for c in kb.claims.values() if c.predicate == "alarm_threshold"]
    audit["alarm_threshold"] = {"checked": len(at), "errors": [c.claim_id for c in at if [c.subject, c.value["op"],
                                c.value["value"]] not in pa["alarm_threshold"]["allowed"]]}
    sp = [c for c in kb.claims.values() if c.predicate == "supersedes"]
    audit["supersedes"] = {"checked": len(sp), "errors": [c.claim_id for c in sp if [c.subject, c.value]
                                                          not in pa["supersedes"]["allowed"]]}
    rp = [c for c in kb.claims.values() if c.predicate == "reset_prohibition"]
    audit["reset_prohibition"] = {"checked": len(rp), "errors": [c.claim_id for c in rp if c.value.get("max_bar") not in
                                                                 pa["reset_prohibition"]["allowed_max_bar"]]}
    tot = sum(v["checked"] for v in audit.values())
    err = sum(len(v["errors"]) for v in audit.values())
    audit["overall_precision"] = round(1 - err / tot, 3) if tot else None
    out["claim_precision_audit"] = audit
    # provenance completeness over the whole KB
    allc = list(kb.claims.values())
    has_loc = sum(1 for c in allc if c.evidence and all(kb.segs[e].locator() or kb.segs[e].loc.get("dom")
                                                        for e in c.evidence if e in kb.segs))
    out["kb_provenance"] = {"claims": len(allc), "with_locatable_evidence": has_loc,
                            "ratio": round(has_loc / len(allc), 3),
                            "claims_by_method": _count(c.method.split(":")[0] for c in allc),
                            "claims_by_kind": _count(c.kind for c in allc),
                            "claims_by_status": _count(c.status for c in allc),
                            "conflicts_by_kind": _count(x.kind for x in kb.conflicts)}
    return out


def _count(it):
    d = {}
    for x in it:
        d[x] = d.get(x, 0) + 1
    return dict(sorted(d.items(), key=lambda t: -t[1]))


# =============================================================================== main
def main():
    if "--rebuild" in sys.argv or not (ROOT / "build" / "kb.json").exists():
        build(verbose=False)
    kb = KB()
    agent = Agent(kb)
    qs = json.loads((E / "questions.json").read_text())
    gold = json.loads((E / "gold.json").read_text(encoding="utf-8"))["questions"]
    para = json.loads((E / "paraphrases.json").read_text())["items"]
    cg = json.loads((E / "component_gold.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    rows, trans, lat = [], [], []
    for item in qs:
        t = time.perf_counter()
        a = agent.ask(item["q"])
        lat.append(time.perf_counter() - t)
        s = score(a, gold[str(item["id"])])
        rows.append({"id": item["id"], "question": item["q"], "status": a["status"], "shape": a["shape"],
                     "confidence": a["confidence"], **s})
        trans.append({"id": item["id"], **a})
    prow = []
    for item in para:
        a = agent.ask(item["q"])
        s = score(a, gold[str(item["gold_id"])])
        prow.append({"gold_id": item["gold_id"], "question": item["q"], "status": a["status"], "shape": a["shape"], **s})
    oss = None
    if "--oss" in sys.argv:
        # same questions, deterministic planner + open-source LLM question normaliser (local, CPU)
        from aegis.oss_llm import QuestionNormalizer, ask_with_oss_llm
        norm = QuestionNormalizer(kb)
        orow, prow2, rewrites = [], [], []
        for label, items, sink in (("original", [(i["id"], i["q"]) for i in qs], orow),
                                   ("paraphrase", [(i["gold_id"], i["q"]) for i in para], prow2)):
            for gid, qq in items:
                t = time.perf_counter()
                a = ask_with_oss_llm(agent, qq, norm)
                llm = a.get("llm", {})
                sc = score(a, gold[str(gid)])
                sink.append({"gold_id": gid, "question": qq, "status": a["status"], "shape": a["shape"],
                             "llm_used": llm.get("used", False), "llm_accepted": llm.get("accepted"),
                             "seconds": round(time.perf_counter() - t, 2), **sc})
                if llm.get("used"):
                    rewrites.append({"set": label, "gold_id": gid, "question": qq, "rewrite": llm.get("rewrite"),
                                     "accepted": llm.get("accepted"), "strict_correct": sc["strict_correct"],
                                     "seconds": llm.get("seconds")})
        oss = {"backend": norm.backend.name, "qa": aggregate(orow), "qa_paraphrases": aggregate(prow2),
               "llm_invocations": len(rewrites), "rewrites": rewrites, "per_question": orow, "per_paraphrase": prow2}
    metrics = {"qa": aggregate(rows), "qa_paraphrases": aggregate(prow), "oss_llm": oss,
               "latency_ms": {"mean": round(1000 * sum(lat) / len(lat), 1), "max": round(1000 * max(lat), 1)},
               "per_question": rows, "per_paraphrase": prow, "stages": stage_metrics(kb, cg)}
    # calibration of the reported confidence: strict-correct rate by confidence bucket
    buckets = {}
    for r in rows:
        b = "high (>=0.9)" if r["confidence"] >= 0.9 else ("mid (0.7-0.9)" if r["confidence"] >= 0.7 else "low (<0.7)")
        buckets.setdefault(b, []).append(r["strict_correct"])
    metrics["confidence_calibration"] = {k: {"n": len(v), "strict_accuracy": round(sum(v) / len(v), 3)}
                                         for k, v in buckets.items()}
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=1, default=str), encoding="utf-8")
    with open(OUT / "transcripts.jsonl", "w", encoding="utf-8") as f:
        for t in trans:
            f.write(json.dumps(t, default=str) + "\n")
    with open(OUT / "transcripts.txt", "w", encoding="utf-8") as f:
        for t in trans:
            f.write(f"=== Q{t['id']} ===\n{render_text(t)}\n\n")
    (OUT / "report.md").write_text(report(metrics), encoding="utf-8")
    q = metrics["qa"]
    print(f"QA (n={q['n']}): strict={q['strict_accuracy']} status={q['status_accuracy']} fact_recall="
          f"{q['fact_recall_macro']} cite_R={q['citation_recall']} cite_P={q['citation_precision']} "
          f"abstain_F1={q['abstention_f1']} forbidden={q['forbidden_assertion_rate']} flags="
          f"{q['flagging_rate_on_required']} provenance={q['provenance_completeness']}")
    pq = metrics["qa_paraphrases"]
    print(f"Paraphrases (n={pq['n']}): strict={pq['strict_accuracy']} status={pq['status_accuracy']} "
          f"fact_recall={pq['fact_recall_macro']} forbidden={pq['forbidden_assertion_rate']}")
    st = metrics["stages"]
    print("Entity resolution:", {k: st["entity_resolution"][k] for k in ("precision", "recall", "f1", "false_merges")})
    print("Topology:", {k: (v["precision"], v["recall"]) for k, v in st["topology"].items()})
    print("Key facts:", {k: st["key_fact_extraction"][k] for k in ("recall", "scope_accuracy", "missing")})
    print("Claim precision audit:", st["claim_precision_audit"]["overall_precision"])
    print("OCR:", {k: (v.get("cer_raw_with_spaces"), v.get("cer_repaired_with_spaces"), v.get("word_f1_raw"),
                       v.get("word_f1_repaired"), v["critical_tokens"])
                   for k, v in st["ocr"].items()})
    if oss:
        print(f"With open-source LLM ({oss['backend']}): original strict={oss['qa']['strict_accuracy']} "
              f"forbidden={oss['qa']['forbidden_assertion_rate']} | paraphrases strict="
              f"{oss['qa_paraphrases']['strict_accuracy']} forbidden={oss['qa_paraphrases']['forbidden_assertion_rate']} "
              f"| LLM invoked {oss['llm_invocations']}x")
        for rw in oss["rewrites"]:
            print(f"   [{rw['set']} Q{rw['gold_id']}] {rw['question']!r} -> {rw['rewrite']!r} accepted={rw['accepted']} "
                  f"correct={rw['strict_correct']} ({rw['seconds']} s)")
    for r in rows:
        if not r["strict_correct"]:
            print("  FAIL Q", r["id"], {k: r[k] for k in ("status_ok", "facts_missed", "violations", "citation_recall",
                                                          "flag_ok")})
    for r in prow:
        if not r["strict_correct"]:
            print("  PARA FAIL", r["gold_id"], r["question"], {k: r[k] for k in ("status", "facts_missed", "violations")})


def report(m):
    q, pq, st = m["qa"], m["qa_paraphrases"], m["stages"]
    L = ["# Evaluation results", "", "Generated by `python -m eval.run_eval`. Gold criteria: `eval/gold.json` "
         "(per-question atomic facts, forbidden assertions, required/allowed citations), `eval/component_gold.json` "
         "(stage-level gold).", "", "## A. Question answering (23 evaluation questions)", "",
         "| metric | value |", "|---|---|"]
    for k in ("strict_accuracy", "status_accuracy", "fact_recall_macro", "citation_recall", "citation_precision",
              "abstention_precision", "abstention_recall", "abstention_f1", "forbidden_assertion_rate",
              "flagging_rate_on_required", "provenance_completeness", "noise_leakage_answers"):
        L.append(f"| {k} | {q[k]} | ")
    L.append(f"| latency (mean / max ms) | {m['latency_ms']['mean']} / {m['latency_ms']['max']} |")
    L += ["", "### Held-out paraphrases (planner robustness)", "", "| metric | original | paraphrases |", "|---|---|---|"]
    for k in ("strict_accuracy", "status_accuracy", "fact_recall_macro", "abstention_f1", "forbidden_assertion_rate"):
        L.append(f"| {k} | {q[k]} | {pq[k]} |")
    L += ["", "### Per question", "", "| # | status | shape | conf | strict | fact recall | cite R | cite P | flags | missed |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for r in m["per_question"]:
        L.append(f"| {r['id']} | {r['status']} | {r['shape']} | {r['confidence']} | {'Y' if r['strict_correct'] else 'N'} | "
                 f"{round(r['fact_recall'], 2)} | {r['citation_recall']} | {r['citation_precision']} | "
                 f"{'Y' if r['flag_ok'] else 'N'} | {'; '.join(r['facts_missed'] + r['violations'])} |")
    L += ["", "### Gold corrections (made after the first run, logged for transparency)", ""]
    L += [f"- {c}" for c in json.loads((E / "gold.json").read_text(encoding="utf-8")).get("_corrections", [])] or ["- none"]
    L += ["", "### Paraphrase failures", ""]
    pf = [r for r in m["per_paraphrase"] if not r["strict_correct"]]
    L += [f"- (gold Q{r['gold_id']}) \"{r['question']}\" -> {r['status']}/{r['shape']}; missed: "
          f"{r['facts_missed'] + r['violations']}" for r in pf] or ["- none"]
    o = m.get("oss_llm")
    if o:
        L += ["", f"### With the open-source LLM question normaliser (`--oss`, {o['backend']})", "",
              "The LLM runs only when the planner reports it did not understand a question; it rewrites the question "
              "into a supported form, and the planner answers from the KB. Genuine gap questions are never rewritten.",
              "", "| metric | planner only | planner + OSS LLM |", "|---|---|---|"]
        for k in ("strict_accuracy", "status_accuracy", "fact_recall_macro", "abstention_f1", "forbidden_assertion_rate"):
            L.append(f"| original: {k} | {q[k]} | {o['qa'][k]} |")
        for k in ("strict_accuracy", "status_accuracy", "fact_recall_macro", "abstention_f1", "forbidden_assertion_rate"):
            L.append(f"| paraphrases: {k} | {pq[k]} | {o['qa_paraphrases'][k]} |")
        L += ["", f"LLM invoked {o['llm_invocations']} times:", ""]
        L += [f"- [{r['set']} Q{r['gold_id']}] \"{r['question']}\" -> \"{r['rewrite']}\" (accepted={r['accepted']}, "
              f"correct={r['strict_correct']}, {r['seconds']} s)" for r in o["rewrites"]] or ["- none"]
    L += ["", "### Confidence calibration (strict accuracy by reported-confidence bucket)", ""]
    for k, v in m["confidence_calibration"].items():
        L.append(f"- {k}: n={v['n']}, strict accuracy {v['strict_accuracy']}")
    L += ["", "## B. Pipeline stages", "", "### Ingestion", "",
          f"{st['ingestion']['ingested_ok']}/{st['ingestion']['files']} files ingested; formats: "
          f"{', '.join(st['ingestion']['formats'])}; {st['ingestion']['segments']} segments, "
          f"{st['ingestion']['entities']} entities, {st['ingestion']['claims']} claims, "
          f"{st['ingestion']['conflicts']} conflict records; build {st['ingestion']['build_seconds']} s.", "",
          "### OCR vs. hand transcription", "",
          "CER = reading-order character error rate (meaningful for the scanned page, which has one reading order; "
          "screens and diagrams are laid out in panels, so their CER mostly measures ordering). Word F1 is "
          "order-insensitive. 'repaired' = after deterministic OCR repair. Critical tokens = values the Q&A depends on, "
          "searched in the final segment text.", "",
          "| document | CER raw | CER repaired | word F1 raw | word F1 repaired | critical tokens | missing | mean OCR conf |",
          "|---|---|---|---|---|---|---|---|"]
    for k, v in st["ocr"].items():
        L.append(f"| {k} | {v.get('cer_raw_with_spaces', '-')} | {v.get('cer_repaired_with_spaces', '-')} | "
                 f"{v.get('word_f1_raw', '-')} | {v.get('word_f1_repaired', '-')} | {v['critical_tokens']} | "
                 f"{', '.join(v['critical_missing'])} | {v.get('mean_ocr_conf', '-')} |")
    L += ["", "### Diagram topology", "", "| drawing | method | precision | recall | missing | spurious |",
          "|---|---|---|---|---|---|"]
    for k, v in st["topology"].items():
        L.append(f"| {k} | {v['method']} | {v['precision']} | {v['recall']} | {v['missing']} | {v['spurious']} |")
    er = st["entity_resolution"]
    L += ["", "### Entity resolution (pairwise same/different)", "",
          f"{er['pairs']} labelled pairs: precision {er['precision']}, recall {er['recall']}, F1 {er['f1']}, "
          f"false merges {er['false_merges']}, missed links {er['missed_links']}."]
    L += [f"- error: {e}" for e in er["errors"]]
    kf = st["key_fact_extraction"]
    L += ["", "### Key-fact extraction", "", f"Recall {kf['recall']} over {kf['n']} hand-listed facts; version-scope "
          f"accuracy {kf['scope_accuracy']}; missing {kf['missing']}; scope errors {kf['scope_errors']}."]
    pa = st["claim_precision_audit"]
    L += ["", "### Claim precision audit", "", f"Overall precision {pa['overall_precision']} on audited predicates."]
    for k, v in pa.items():
        if isinstance(v, dict):
            L.append(f"- {k}: {v['checked']} checked, errors: {v['errors']}")
    kp = st["kb_provenance"]
    L += ["", "### Provenance", "", f"{kp['with_locatable_evidence']}/{kp['claims']} claims carry locatable evidence "
          f"({kp['ratio']}).", f"- claims by extraction method: {kp['claims_by_method']}",
          f"- claims by kind: {kp['claims_by_kind']}", f"- claims by status: {kp['claims_by_status']}",
          f"- conflict records by kind: {kp['conflicts_by_kind']}"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
