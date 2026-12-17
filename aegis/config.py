"""Static configuration: paths, trust tiers, document-classification signals, predicate vocabulary.

Everything here is *policy*, not data: none of it encodes a fact about the Aegis system.
Facts only ever enter the KB through an extractor reading a source file.
"""
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parent.parent
DATASET = Path(os.environ.get(
    "AEGIS_DATASET", ROOT / "task-data" / "task-data" / "aegis-dataset" / "aegis-dataset"))
BUILD = ROOT / "build"
KB_PATH = BUILD / "kb.json"

# --------------------------------------------------------------------------- trust policy
# Trust is a property of a document's *governance* (is it controlled, reviewed, current,
# normative?), so it is decided from content signals about the document itself, never
# from whether we like the values it contains. The numeric weight is used only to *rank*
# evidence; it never deletes a claim.
TRUST_TIERS = {
    "change_notice":   (0.95, "Released engineering change notice: authoritative for the change it describes"),
    "controlled_doc":  (0.90, "Controlled, revision-numbered manual / reference / drawing"),
    "controlled_incomplete": (0.80, "Controlled but self-declared incomplete (absence of a term is not evidence)"),
    "machine_config":  (0.80, "Machine export of one unit's deployed configuration; authoritative for that unit only"),
    "hmi_observation": (0.65, "Screenshot of one unit at one moment; values are observations, not specifications"),
    "uncontrolled_record": (0.60, "Uncontrolled copy of a record (calibration event); good for what happened, not for specs"),
    "derivative":      (0.55, "Training/derivative material that restates controlled docs; explicitly non-normative"),
    "superseded":      (0.35, "Superseded revision: valid only inside its stated applicability"),
    "unreviewed_field_note": (0.25, "Informal field notes, unreviewed, no revision control"),
    "out_of_scope":    (0.05, "Document about a different product/topic; excluded from answers by default"),
}

# --------------------------------------------------------------------------- predicates
# Controlled vocabulary. `qwords` are the question phrasings the planner maps to the
# predicate (used for routing AND for gap detection: a predicate with zero claims for an
# entity is reported as a documented gap, not silently skipped).
PREDICATES = {
    "located_at":            {"qwords": ["location", "located", "where is"]},
    "function":              {"qwords": ["function", "what does it do", "purpose"]},
    "register_status":       {"qwords": ["status"]},
    "supersedes":            {"qwords": ["supersede", "replace", "replaced"]},
    "normal_operating_pressure": {"qwords": ["normal operating pressure", "operating pressure", "setpoint",
                                             "pressure threshold", "pressure limit", "discharge pressure"]},
    "startup_precondition":  {"qwords": ["before starting", "before start", "must be true before", "precondition",
                                         "interlock", "prior to start"]},
    "startup_prohibition":   {"qwords": []},
    "alarm_condition":       {"qwords": ["indicate", "condition", "mean", "what is alarm"]},
    "alarm_threshold":       {"qwords": ["threshold", "below", "above"]},
    "alarm_indication":      {"qwords": ["indication", "colour", "color"]},
    "alarm_possible_cause":  {"qwords": ["cause", "causes", "why"]},
    "alarm_required_action": {"qwords": ["action", "what to do", "required"]},
    "alarm_persistence_action": {"qwords": ["persist", "persists", "more than"]},
    "alarm_evaluated_on":    {"qwords": []},
    "procedure_step":        {"qwords": ["steps", "procedure"]},
    "reset_prohibition":     {"qwords": ["must not be reset", "reset", "not reset"]},
    "release_date":          {"qwords": ["when did", "take effect", "released", "release date", "effective"]},
    "revision_change":       {"qwords": ["what changed", "changed alongside", "changes"]},
    "change_introduced_by":  {"qwords": ["introduced", "which document", "what changed it", "changed it"]},
    "config_value":          {"qwords": []},
    "maps_to":               {"qwords": ["correspond", "terminology", "maps to"]},
    "connects_to":           {"qwords": ["connect", "connected", "wired"]},
    "displayed_tag":         {"qwords": ["appears on", "shown on", "displayed"]},
    "observed_value":        {"qwords": []},
    "calibration_record":    {"qwords": []},
    "supply_rating":         {"qwords": ["voltage", "supply", "3-phase", "phase", "compatible", "400v", "480v"]},
    "doc_field":             {"qwords": []},
    # predicates that exist in the schema because users ask for them, even though the
    # corpus may contain no claims for them. Asking for one yields an explicit gap.
    "max_operating_temperature": {"qwords": ["temperature", "operating temperature"]},
    "calibration_interval":  {"qwords": ["calibration interval", "recalibration", "calibration frequency"]},
    "approved_by":           {"qwords": ["approved", "approver", "who approved", "signed off"]},
    "mtbf":                  {"qwords": ["mean time between failures", "mtbf", "reliability"]},
    "supply_compatibility":  {"qwords": ["compatible", "compatibility"]},
}
