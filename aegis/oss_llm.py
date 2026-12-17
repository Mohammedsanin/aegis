"""Open-source LLM layer (free, local, no API key).

Role: a *question normaliser*, nothing else. When the deterministic planner does not
understand a question (it falls back with "question did not map ..."), the LLM rewrites the
question into one of the question forms the planner supports, using the KB's canonical entity
IDs. The planner then answers the rewritten question from the KB as usual.

Why such a narrow role for the open model:
  * small local models (1-3B, CPU) are unreliable at multi-step tool calling, but good at
    paraphrase -> template mapping, which is exactly the planner's measured weakness;
  * the LLM never sees documents and never produces facts, so it cannot hallucinate a value;
    the worst case is answering a different question, which is made visible by returning
    both the original and the rewritten question and lowering confidence;
  * questions the planner DID understand (including genuine gaps such as "MTBF of IV-21")
    are never rewritten, so "not determinable" cannot be laundered into an answer.

Backends: see llm_providers.py - local llama.cpp (Qwen2.5-1.5B GGUF, default for the CLI),
Ollama, any OpenAI-compatible API (key), or Claude (key). Chosen per request in the web UI's
Settings, or server-wide with AEGIS_LLM_PROVIDER / AEGIS_LLM_MODEL / AEGIS_LLM_BASE_URL / AEGIS_LLM_API_KEY.
"""
from __future__ import annotations

import json
import os
import re
import time
from functools import lru_cache

from .config import ROOT

DEFAULT_GGUF_REPO = "Qwen/Qwen2.5-1.5B-Instruct-GGUF"   # Apache-2.0
DEFAULT_GGUF_FILE = "qwen2.5-1.5b-instruct-q4_k_m.gguf"

# The question forms the deterministic planner supports. Placeholders are filled with KB IDs.
FORMS = [
    "What must be true before starting the Hydraulic Power Unit?",
    "What is the current normal operating pressure for the HPU, and under what conditions does that apply?",
    "What was the operating pressure threshold before software revision <REV>?",
    "What does alarm <ALARM> indicate, and what are its possible causes?",
    "What action is required if alarm <ALARM> persists for more than <N> seconds?",
    "Under what circumstances must the controller not be reset?",
    "Which alarm is associated with a pressure sensor reading below <N> bar?",
    "Is <ID> the same component as <ID>?",
    "Which document introduced the change from <ID> to <ID>?",
    "Which components connect directly to <ID>, according to the hydraulic schematic?",
    "What sensor ID appears on the diagnostics screenshot, and does it match a known component?",
    "According to the component register, what is the location of <ID>?",
    "Per the revision history, when did software revision <REV> take effect, and what changed alongside it?",
    "What does <config_key> in the configuration export correspond to in the operator manual's terminology?",
    "Does the <N> bar threshold apply to all Aegis HCS units, or only some?",
    "What is the <attribute> of <ID>?",
]

SYSTEM = """You rewrite questions about the Aegis Series-7 Hydraulic Control System into a canonical form.
You do NOT answer questions. You only rewrite them.
Pick the single canonical form below that asks for the SAME information, and fill its placeholders with the exact
IDs from the entity list. Keep any numbers, revisions or attributes from the original question.
If no form asks for the same information, return the original question unchanged.
Reply with JSON only: {"rewrite": "<question>"}

Canonical forms:
%s

Entities (ID: names):
%s"""


def _entity_lines(kb):
    lines = []
    for e in kb.entities.values():
        if e.etype in ("component", "alarm", "wiring_ref") and e.registered:
            names = [a.surface for a in e.aliases if a.rule in ("canonical_name", "register_alias", "textual_equivalence")
                     and "[contextual" not in a.note][:4]
            lines.append(f"{e.entity_id}: {'; '.join(names)}")
    return "\n".join(lines)


# =============================================================================== backends
# Provider classes live in llm_providers.py (local llama.cpp, Ollama, any OpenAI-compatible API, Claude).
from .llm_providers import LLMConfig, LLMError, LlamaCppBackend, make_backend, server_config  # noqa: E402,F401


def get_backend():
    """Server default: AEGIS_LLM_PROVIDER if set, otherwise the local llama.cpp model (CLI --oss / eval)."""
    cfg = server_config()
    return make_backend(cfg if cfg.provider != "off" else LLMConfig("local"))


# =============================================================================== normaliser
@lru_cache(maxsize=4)
def _system_prompt(kb_id: int, kb) -> str:
    return SYSTEM % ("\n".join(f"- {f}" for f in FORMS), _entity_lines(kb))


class QuestionNormalizer:
    def __init__(self, kb, backend=None):
        self.kb = kb
        self.backend = backend or get_backend()
        self.system = _system_prompt(id(kb), kb)

    def rewrite(self, question: str) -> dict:
        t = time.perf_counter()
        raw = self.backend.chat(self.system, question)
        m = re.search(r"\{.*\}", raw, re.S)
        rewrite = None
        if m:
            try:
                rewrite = json.loads(m.group(0)).get("rewrite")
            except json.JSONDecodeError:
                rewrite = None
        if not rewrite:   # tolerate models that ignore the JSON instruction
            rewrite = raw.strip().strip('"').splitlines()[0] if raw.strip() else question
        return {"rewrite": rewrite.strip(), "raw_output": raw, "backend": self.backend.name,
                "seconds": round(time.perf_counter() - t, 2)}


def ask_with_oss_llm(agent, question: str, normalizer: QuestionNormalizer | None = None, backend=None) -> dict:
    """Deterministic first; LLM rewrite only if the planner did not understand the question."""
    out = agent.ask(question)
    if out.get("understood", True):
        out["llm"] = {"used": False, "reason": "planner understood the question"}
        return out
    try:
        normalizer = normalizer or QuestionNormalizer(agent.kb, backend)
        rw = normalizer.rewrite(question)
    except LLMError as e:   # a provider problem must never cost the user the document-only answer
        out["llm"] = {"used": True, "accepted": False, "error": str(e), "reason": str(e)}
        return out
    except Exception as e:
        out["llm"] = {"used": True, "accepted": False, "error": repr(e)[:300], "reason": "the AI provider failed"}
        return out
    if rw["rewrite"].strip().lower() == question.strip().lower():
        out["llm"] = {"used": True, "accepted": False, "reason": "LLM found no matching question form", **rw}
        return out
    second = agent.ask(rw["rewrite"])
    if not second.get("understood", True) or second["status"] == "not_determinable" and \
            "question did not map" in " ".join(second["gaps"]):
        out["llm"] = {"used": True, "accepted": False, "reason": "rewritten question still not understood", **rw}
        return out
    second["original_question"] = question
    second["interpreted_as"] = rw["rewrite"]
    second["answer"] = f"(Interpreted as: \"{rw['rewrite']}\") " + second["answer"]
    second["confidence"] = round(second["confidence"] * 0.85, 3)   # interpretation risk
    second["llm"] = {"used": True, "accepted": True, **rw}
    second["trace"] = [{"tool": "llm_rewrite", "input": question, "output": rw["rewrite"],
                        "backend": rw["backend"]}] + second["trace"]
    return second
