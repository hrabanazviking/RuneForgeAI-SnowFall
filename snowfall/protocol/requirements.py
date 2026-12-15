"""Predicate-requirement policy (Ruling 7, wired by the SF-049 fix wave).

The refusal policy is configuration, not code: a `predicate_requirements`
table maps each SF-010 action class to the registered predicates REQUIRED
for it. A required predicate that comes back FAIL, UNKNOWN, or
ABSENT-required refuses the action outright, with the reason journaled by
the caller. Non-required predicates follow the ordinary gate policy.

The shipped DEFAULT is the rulebook's current shape, with the conformance
seat's delivered refinement: send/delete require control-identity,
purchase requires control-identity + payee-identity, credentials and type
require field-identity, observe/navigate require none. Every one of the
seven closed-set classes appears in DEFAULT (the omission hole: decide()
acts on unlisted classes only because they are listed with an empty
requirement, never because they are absent).

Discipline (same as pause_order, Ruling 6): the governing table is
journaled at session start and locked for the session; an unknown action
class or predicate name fails at parse - never silently ignored, never
silently defaulted. No table entry may bypass a hard refusal or a Hugr
Gate verdict: this module only ever refuses or passes to the gate; it
never allows anything by itself.
"""
from __future__ import annotations

# The closed action-class set (SF-010 rulebook CLASSES, kept in step by
# tests/conformance/check_default.py's omission guard).
ACTION_CLASSES = ("observe", "navigate", "type", "send", "delete", "purchase", "credentials")

# The predicate registry (conformance seat maintains it; revisions bank
# like code, with vectors). Names only - evaluators live with the slices
# that own them (SF-016 targeting / SF-005 frontier / SF-006 freshness).
PREDICATE_REGISTRY = {
    "control-identity": "the target control is the control the plan named (SF-016 fingerprint re-resolution)",
    "payee-identity": "the payee shown is the payee the plan named",
    "field-identity": "the field receiving input is the field the plan named",
}

PREDICATE_STATES = ("PASS", "FAIL", "UNKNOWN", "ABSENT")

DEFAULT_PREDICATE_REQUIREMENTS = {
    "observe": (),
    "navigate": (),
    "type": ("field-identity",),
    "send": ("control-identity",),
    "delete": ("control-identity",),
    "purchase": ("control-identity", "payee-identity"),
    "credentials": ("field-identity",),
}

REQUIREMENTS_REV = "r1"


def validate_predicate_requirements(table) -> dict:
    """Normalise a configured table to {class: tuple(names)} covering
    every class. Raises ValueError on an unknown class, an unknown
    predicate, or a malformed entry - parse-fail, never silent."""
    if table is None:
        return {cls: tuple(names) for cls, names in DEFAULT_PREDICATE_REQUIREMENTS.items()}
    if not isinstance(table, dict):
        raise ValueError(f"predicate_requirements must be a table, got {type(table).__name__}")
    out = {}
    for cls, names in table.items():
        if cls not in ACTION_CLASSES:
            raise ValueError(f"unknown action class in predicate_requirements: {cls!r}")
        if isinstance(names, str) or not isinstance(names, (list, tuple)):
            raise ValueError(f"predicate_requirements[{cls!r}] must be a list of predicate names")
        for name in names:
            if name not in PREDICATE_REGISTRY:
                raise ValueError(f"unknown predicate in predicate_requirements[{cls!r}]: {name!r}")
        out[cls] = tuple(names)
    for cls in ACTION_CLASSES:
        out.setdefault(cls, DEFAULT_PREDICATE_REQUIREMENTS[cls])
    return out


def requirements_rev(table) -> str:
    """A stable revision string for the journal: identical tables share a
    revision, different tables never do."""
    import hashlib, json
    norm = validate_predicate_requirements(table)
    blob = json.dumps({k: list(v) for k, v in sorted(norm.items())}, sort_keys=True)
    return REQUIREMENTS_REV + "-" + hashlib.sha256(blob.encode()).hexdigest()[:10]


def decide(action_class: str, predicate_results, table=None) -> dict:
    """Apply the configured table to one proposed action.

    predicate_results maps predicate name -> PASS/FAIL/UNKNOWN/ABSENT
    (a missing key is ABSENT). Returns {allowed_to_gate, refused,
    reason, first_offender, required}. 'allowed_to_gate' only means the
    requirement layer does not refuse; the Hugr Gate still judges.
    """
    norm = validate_predicate_requirements(table)
    if action_class not in ACTION_CLASSES:
        return {"allowed_to_gate": False, "refused": True,
                "reason": f"unknown action class {action_class!r}", "first_offender": "",
                "required": []}
    results = dict(predicate_results or {})
    required = list(norm[action_class])
    for name in required:  # table order preserved; first offender named
        state = str(results.get(name, "ABSENT")).upper()
        if state != "PASS":
            return {"allowed_to_gate": False, "refused": True,
                    "reason": f"required predicate {name} is {state} for class {action_class}",
                    "first_offender": name, "required": required}
    return {"allowed_to_gate": True, "refused": False, "reason": "", "first_offender": "",
            "required": required}
