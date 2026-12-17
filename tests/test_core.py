"""Regression tests for the invariants the system's correctness rests on.
Run: python -m pytest -q   (the KB-level tests build build/kb.json if it is missing)."""
import pytest

from aegis.extract.entities import damerau1, id_key
from aegis.ingest.common import extend_vocab, repair_ocr
from aegis.model import RevScope
from aegis.scope import parse_scope, scope_for_position


# ------------------------------------------------------------------ version scope
def test_scope_phrases():
    s = parse_scope("Applies to software revisions 3.0 and 3.1 only.")
    assert (s.min_rev, s.max_rev) == ("3.0", "3.2")
    assert parse_scope("Applies to software revision 3.2 and later").min_rev == "3.2"
    assert parse_scope("On revisions prior to 3.2, it was 180 bar").max_rev == "3.2"
    assert not parse_scope("no revision mentioned").known


def test_clause_level_scope_binding():
    t = ("Normal HPU discharge pressure is 200 bar on software revision 3.2 and later. "
         "On revisions prior to 3.2, normal discharge pressure was 180 bar.")
    d = RevScope(known=False)
    assert scope_for_position(t, t.index("200"), d).min_rev == "3.2"
    assert scope_for_position(t, t.index("180"), d).max_rev == "3.2"


def test_overlap():
    assert not RevScope(max_rev="3.2").overlaps(RevScope(min_rev="3.2"))
    assert RevScope(min_rev="3.0", max_rev="3.2").overlaps(RevScope(max_rev="3.2"))
    assert RevScope(known=False).overlaps(RevScope(min_rev="3.2"))


# ------------------------------------------------------------------ identifiers
def test_id_normalisation_and_confusables():
    assert id_key("P.S.04-A") == id_key("PS-04A") == "PS04A"
    assert id_key("PS-04") != id_key("PS-40")
    assert damerau1("PS04", "PS40")      # transposition -> flagged as confusable, never merged
    assert damerau1("PS04", "PS04A")     # insertion
    assert not damerau1("PS04", "IV21")


def test_ocr_repair():
    extend_vocab(["calibration interval is specified for the form"])
    assert repair_ocr("Obar") == "0 bar"
    assert "calibration interval is specified" in repair_ocr("Nocalibrationinterval isspecified")
    assert repair_ocr("R.Okafor") == "R.Okafor"          # unknown words are not split into fake words


# ------------------------------------------------------------------ KB-level invariants
@pytest.fixture(scope="module")
def kb():
    from aegis.config import KB_PATH
    from aegis.kb import KB, build
    if not KB_PATH.exists():
        build(verbose=False)
    return KB()


def test_resolution(kb):
    assert [m["entity"] for m in kb.resolve("P.S.04-A")["matches"]] == ["PS-04A"]
    assert [m["entity"] for m in kb.resolve("PS-40")["matches"]] == ["PS-40"]
    assert "PS-04" in {n["entity"] for n in kb.resolve("PS-40")["near_misses"]}
    assert kb.resolve("the unit")["matches"] == []           # contextual alias, not globally linked
    assert [m["entity"] for m in kb.resolve("PRESSURE XDCR (field device)")["matches"]] == ["PS-04A"]


def test_pressure_is_version_scoped_not_overwritten(kb):
    cs = [c for c in kb.get_claims("HPU", "normal_operating_pressure") if c.kind == "spec" and c.status != "superseded"]
    assert {(c.value, c.scope.min_rev, c.scope.max_rev) for c in cs} == {(200, "3.2", None), (180, None, "3.2")}
    x = [x for x in kb.conflicts if x.subject == "HPU" and x.predicate == "normal_operating_pressure"]
    assert x and x[0].kind == "observation_deviation"         # the 175 bar field note keeps it open


def test_noise_document_contributes_no_claims(kb):
    assert not [c for c in kb.claims.values() if c.doc_id == "safety_data_sheet_hydraulic_fluid"]


def test_every_claim_has_locatable_evidence(kb):
    for c in kb.claims.values():
        assert c.evidence and all(e in kb.segs for e in c.evidence), c.claim_id


# ------------------------------------------------------------------ outputs: reports and source rendering
def test_evidence_report_exports(kb):
    import io
    from docx import Document
    from aegis.agent import Agent
    from aegis.report import to_docx, to_markdown
    import json
    a = json.loads(json.dumps(Agent(kb).ask("Is PS-04 the same as PS-40?"), default=str))
    md = to_markdown(kb, a)
    assert "# Evidence report" in md and "Coolant Loop" in md and "component_register.xlsx" in md
    doc = Document(io.BytesIO(to_docx(kb, a)))
    heads = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
    assert "Answer" in heads and "Facts relied on" in heads and "Evidence" in heads


def test_segment_view_highlight_inside_page(kb):
    from aegis.render import segment_view
    v = segment_view(kb, "scanned_appendix_calibration#013")
    img, (x0, y0, x1, y1) = v["image"], v["image"]["boxes"][0]
    assert 0 <= x0 < x1 <= img["width"] and 0 <= y0 < y1 <= img["height"]
    assert any(c["focus"] for c in v["context"])


def test_pdf_report_renders(kb):
    import json
    import fitz
    from aegis.agent import Agent
    from aegis.report import to_pdf
    a = json.loads(json.dumps(Agent(kb).ask("What is the current normal operating pressure for the HPU?"), default=str))
    pdf = fitz.open("pdf", to_pdf(kb, a))
    text = "".join(p.get_text() for p in pdf)
    assert pdf.page_count >= 2 and "Evidence report" in text and "Facts relied on" in text and "Page 1 of" in text
    assert sum(len(p.get_images()) for p in pdf) >= 1   # highlighted source crops embedded


# ------------------------------------------------------------------ optional AI providers
def test_llm_config_from_browser_and_lock(monkeypatch):
    from aegis.llm_providers import LLMError, resolve_config
    c = resolve_config({"provider": "openai", "base_url": "https://x/v1/", "model": "m", "api_key": "k"})
    assert (c.provider, c.base_url, c.model) == ("openai", "https://x/v1", "m") and "api_key" not in c.public()
    with pytest.raises(LLMError):
        resolve_config({"provider": "nope"})
    monkeypatch.setenv("AEGIS_LLM_LOCK", "1")
    monkeypatch.setenv("AEGIS_LLM_PROVIDER", "off")
    assert resolve_config({"provider": "openai", "base_url": "http://internal"}).provider == "off"


def test_provider_failure_keeps_document_answer(kb):
    from aegis.agent import Agent
    from aegis.oss_llm import ask_with_oss_llm

    class Broken:
        name = "broken"

        def chat(self, *a, **k):
            from aegis.llm_providers import LLMError
            raise LLMError("The provider rejected the API key.")
    out = ask_with_oss_llm(Agent(kb), "how many bar does the pump run at these days", backend=Broken())
    assert out["llm"]["accepted"] is False and "rejected" in out["llm"]["error"]
    understood = ask_with_oss_llm(Agent(kb), "Is PS-04 the same as PS-40?", backend=Broken())
    assert understood["llm"]["used"] is False and understood["claims"]   # AI never consulted when not needed
