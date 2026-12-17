"""Optional LLM agent: Claude drives the same KB tools the deterministic planner uses.

Why it exists: the deterministic planner (agent.py) is reproducible and free, but its
question-shape and predicate lexicon is brittle on rephrasings (see eval paraphrase results).
An LLM is good at exactly that part - mapping free text onto tool calls - and bad at the part
we keep deterministic (facts, scope, provenance). So the LLM never sees raw documents: it can
only call KB tools, must cite claim IDs, and its answer is post-validated: every cited claim
ID must exist and must have been returned by a tool in this session. Unsupported citations are
reported as grounding failures instead of being silently accepted.

Uses a manual Messages API loop (not the beta tool runner) so every tool call and result is
logged into the answer's trace for audit. Requires `pip install anthropic` and credentials
(`ant auth login`, or ANTHROPIC_API_KEY). Not used by the scored evaluation.
"""
from __future__ import annotations

import json
import re

from .agent import Agent
from .kb import KB

MODEL = "claude-opus-5-5"

SYSTEM = """You answer questions about the Aegis Series-7 Hydraulic Control System using ONLY the knowledge-base tools.
Rules:
- Never state a fact that is not in a tool result. Cite every fact with its claim id in square brackets, e.g. [C0123].
- Facts are version-scoped. Always state the software-revision scope of a value when one exists.
- If claims disagree, report each value with its source, scope and trust; never silently pick one.
- Observations (HMI screenshots, field notes) do not override specifications; say so when relevant.
- If nothing in the KB answers the question, say it is not determinable from the documentation and list what was checked.
- Documents with status out_of_scope (e.g. the hydraulic-fluid SDS) must not be used as evidence about the equipment.
- Start with `structured_answer` (the deterministic planner); use the other tools to verify it or to fill gaps it reports."""

TOOLS = [
    {"name": "structured_answer", "description": "Run the deterministic planner on a question. Returns status, draft answer, "
     "claims (with ids, scope, evidence), conflicts, gaps and excluded sources.",
     "input_schema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"],
                      "additionalProperties": False}},
    {"name": "resolve_entity", "description": "Resolve a surface form (ID variant, alias, name) to canonical entities, with "
     "the alias rule/evidence used and near-miss identifiers that were deliberately NOT merged.",
     "input_schema": {"type": "object", "properties": {"surface": {"type": "string"}}, "required": ["surface"],
                      "additionalProperties": False}},
    {"name": "get_claims", "description": "Claims about an entity, optionally filtered by predicate. Each claim has scope, "
     "kind (spec/observation/statement/...), status (current/historical/superseded/unverified), trust and evidence.",
     "input_schema": {"type": "object", "properties": {"entity": {"type": "string"},
                                                       "predicate": {"type": "string"}},
                      "required": ["entity"], "additionalProperties": False}},
    {"name": "get_conflicts", "description": "Conflict records for an entity (or all when entity is empty).",
     "input_schema": {"type": "object", "properties": {"entity": {"type": "string"}}, "additionalProperties": False}},
    {"name": "neighbors", "description": "Direct connections of an entity in diagrams (optionally one drawing doc_id).",
     "input_schema": {"type": "object", "properties": {"entity": {"type": "string"}, "drawing": {"type": "string"}},
                      "required": ["entity"], "additionalProperties": False}},
    {"name": "search_segments", "description": "BM25 search over all source segments (incl. out-of-scope docs, marked). "
     "Use to look for evidence not captured as claims; quote doc/locator when citing a segment as [seg:<seg_id>].",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"],
                      "additionalProperties": False}},
]


class _Tools:
    def __init__(self, kb: KB):
        self.kb = kb
        self.agent = Agent(kb)
        self.seen_claims: set[str] = set()
        self.seen_segs: set[str] = set()

    def _cv(self, cs):
        out = [self.agent._claim_view(c) for c in cs][:25]
        self.seen_claims |= {c["claim_id"] for c in out}
        return out

    def run(self, name, args):
        kb = self.kb
        if name == "structured_answer":
            a = self.agent.ask(args["question"])
            self.seen_claims |= {c["claim_id"] for c in a["claims"]}
            a.pop("trace", None)
            return a
        if name == "resolve_entity":
            return kb.resolve(args["surface"])
        if name == "get_claims":
            return self._cv(kb.get_claims(args["entity"], args.get("predicate") or None))
        if name == "get_conflicts":
            e = args.get("entity")
            return [x.__dict__ for x in kb.conflicts if not e or x.subject == e or e in x.explanation]
        if name == "neighbors":
            return self._cv(kb.neighbors(args["entity"], args.get("drawing")))
        if name == "search_segments":
            hits = kb.search(args["query"], k=8)
            self.seen_segs |= {s.seg_id for _, s in hits}
            return [{"seg_id": s.seg_id, "doc": s.doc_id, "doc_status": kb.docs[s.doc_id].status,
                     "trust_tier": kb.docs[s.doc_id].trust_tier, "locator": s.locator(), "text": s.text[:300],
                     "score": sc} for sc, s in hits]
        raise ValueError(f"unknown tool {name}")


def ask_llm(question: str, kb: KB | None = None, max_turns: int = 12) -> dict:
    import anthropic

    kb = kb or KB()
    tools = _Tools(kb)
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": question}]
    trace = []
    response = None
    for _ in range(max_turns):
        response = client.beta.messages.create(
            model=MODEL, max_tokens=16000, system=SYSTEM, tools=TOOLS, messages=messages,
            output_config={"effort": "high"},
            # server-side refusal fallback (default routing); see README "LLM layer"
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
        if response.stop_reason == "refusal":
            return {"question": question, "status": "refused", "answer": "The model declined this request.",
                    "trace": trace}
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason != "tool_use":
            break
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            try:
                out = tools.run(block.name, block.input)
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": json.dumps(out, default=str)[:60000]})
                trace.append({"tool": block.name, "input": block.input})
            except Exception as e:  # report tool errors to the model instead of dropping them
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": repr(e), "is_error": True})
                trace.append({"tool": block.name, "input": block.input, "error": repr(e)})
        messages.append({"role": "user", "content": results})
    text = "".join(b.text for b in (response.content if response else []) if b.type == "text")
    # ---- grounding check: cited ids must exist and must have been returned by a tool this session
    cited = set(re.findall(r"\[(C\d{4})\]", text))
    cited_segs = set(re.findall(r"\[seg:([^\]]+)\]", text))
    ungrounded = sorted(c for c in cited if c not in kb.claims or c not in tools.seen_claims)
    ungrounded_segs = sorted(s for s in cited_segs if s not in tools.seen_segs)
    claims = [tools.agent._claim_view(kb.claims[c]) for c in sorted(cited) if c in kb.claims]
    return {"question": question, "answer": text, "claims": claims, "trace": trace,
            "grounding": {"cited_claims": sorted(cited), "ungrounded_claim_ids": ungrounded,
                          "cited_segments": sorted(cited_segs), "ungrounded_segments": ungrounded_segs,
                          "ok": not ungrounded and not ungrounded_segs and bool(cited or cited_segs or
                                                                               "not determinable" in text.lower())}}
