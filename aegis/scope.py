"""Version-scope parsing: turns applicability phrases into RevScope intervals.

Deterministic regexes, because revision phrases in controlled documents are formulaic
("3.2 and later", "prior to 3.2", "3.0 and 3.1 only") and an error here silently corrupts
every downstream conflict decision - we want it exact and testable, not probabilistic.
"""
from __future__ import annotations

import re
from typing import Optional

from .model import RevScope

REV = r"(\d+\.\d+(?:\.\d+)?)"

MIN_PATTERNS = [
    rf"revisions?\s+{REV}\s+and\s+later",
    rf"revisions?\s+{REV}\s+or\s+later",
    rf"(?:at|to)\s+revision\s+{REV}\s+or\s+later",
    rf"(?:as of|effective|from)\s+(?:software\s+)?revision\s+{REV}",
    rf"effective:?\s*software\s+revision\s+{REV}",
    rf"on\s+revision\s+{REV}\s+and\s+later",
    rf">=\s*{REV}",
    rf"applies_from_firmware\W+{REV}",
    rf"rev\s+{REV}\s+and\s+later",
    rf"effective\s+software\s+rev\s+{REV}",
]
MAX_PATTERNS = [
    rf"prior\s+to\s+(?:software\s+)?(?:revision\s+)?{REV}",
    rf"before\s+(?:software\s+)?(?:revision\s+)?{REV}",
    rf"older\s+than\s+{REV}",
    rf"applies_before_firmware\W+{REV}",
    rf"pre-{REV}",
]
RANGE_ONLY = rf"revisions?\s+{REV}\s+and\s+{REV}\s+only"
UNIT_PATTERNS = [
    r"(Line\s+\d(?:/\d)?(?:-specific)?\s+configurations?)",
    r"((?:Series-7\s+)?units\s+manufactured\s+after\s+\d{4})",
    r"(Line\s+\d(?:/\d)?-specific)",
]


def _next_minor(rev: str) -> str:
    p = [int(x) for x in rev.split(".")]
    return f"{p[0]}.{p[1] + 1}"


def find_scope_phrases(text: str):
    """All scope phrases with character positions: [(start, end, RevScope)]."""
    out = []
    for m in re.finditer(RANGE_ONLY, text, re.I):
        out.append((m.start(), m.end(), RevScope(min_rev=m.group(1), max_rev=_next_minor(m.group(2)),
                                                 text=m.group(0))))
    for pat in MIN_PATTERNS:
        for m in re.finditer(pat, text, re.I):
            if not any(a <= m.start() < b for a, b, _ in out):
                out.append((m.start(), m.end(), RevScope(min_rev=m.group(1), text=m.group(0))))
    for pat in MAX_PATTERNS:
        for m in re.finditer(pat, text, re.I):
            if not any(a <= m.start() < b for a, b, _ in out):
                out.append((m.start(), m.end(), RevScope(max_rev=m.group(1), text=m.group(0))))
    return sorted(out, key=lambda t: t[0])


def unit_qualifier(text: str) -> Optional[str]:
    for pat in UNIT_PATTERNS:
        m = re.search(pat, text, re.I)
        if m:
            return m.group(1)
    return None


def parse_scope(text: str) -> RevScope:
    ph = find_scope_phrases(text)
    if not ph:
        u = unit_qualifier(text)
        return RevScope(known=False, units=u, text="")
    lo = next((s.min_rev for _, _, s in ph if s.min_rev), None)
    hi = next((s.max_rev for _, _, s in ph if s.max_rev), None)
    return RevScope(min_rev=lo, max_rev=hi, units=unit_qualifier(text), text="; ".join(s.text for *_, s in ph))


def scope_for_position(text: str, pos: int, default: RevScope) -> RevScope:
    """Scope for a value mentioned at `pos`: nearest scope phrase in the same clause
    (clauses delimited by ';' or sentence end); else the document default."""
    clause_start = max(text.rfind(";", 0, pos), text.rfind(". ", 0, pos))
    nxt = [i for i in (text.find(";", pos), text.find(". ", pos)) if i != -1]
    clause_end = min(nxt) if nxt else len(text)
    cands = [(abs(((a + b) // 2) - pos), s) for a, b, s in find_scope_phrases(text)
             if a >= clause_start and b <= clause_end + 1]
    if cands:
        return sorted(cands, key=lambda c: c[0])[0][1]
    return default
