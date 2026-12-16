"""Workflow packs + the Wave 10 gate (SF-062).
Clean-room, original code. Builds on SF-058 (workflows are data in a
versioned library), SF-059 (trusted standing is earned only by named
rehearsal evidence), and docs/LEARNING-DESIGN.md section 7.

WHAT THIS SLICE SHIPS (Claim C-193, docs/ROADMAP.md Wave 10):
- PACKS ARE DATA. An office pack and a gaming pack ship in the repo
  as versioned JSON (snowfall/packs/*.json). A pack names the
  applications it targets WITH their versions, and carries ordinary
  SF-058 Workflow records - steps as fingerprint targets, parameters,
  provenance, run history, and a PRACTICE RECORD: the SF-059 rehearsal
  runs that were actually performed against the fixture rig before
  the pack was banked. A pack is never code and never executes on
  load; loading parses and validates only.
- EVERY WORKFLOW CARRIES ITS PRACTICE RECORD - ENFORCED. Validation
  refuses a pack (PackInvalid, naming the workflow) when any workflow
  has no practice record, no successful rehearsal, steps without a
  spine, an unknown standing, or a credential VALUE anywhere in its
  step arguments (a credential parameter reference or the SF-058
  redacted marker are the only lawful shapes). A pack whose format
  version is not understood is refused, never silently migrated.
- MATERIAL CHANGE RETURNS A WORKFLOW TO CANDIDATE. Packs are
  versioned with the applications they target: when an observed
  target application's MAJOR version differs from the version the
  workflow was practised against, the workflow's standing returns to
  candidate (from trusted or candidate alike), the demotion is
  recorded as a revision event naming the application and both
  versions, and its practice record is RETAINED - the evidence is
  history, but it no longer certifies the changed target, so the
  workflow must be re-practised under SF-059 before it can be trusted
  again. A minor/patch change is recorded as a note and changes no
  standing. An application absent from the observed set is UNKNOWN,
  never silently treated as unchanged.
- INSTALL IS A REPORT, NOT A SILENT MERGE. install_pack() folds a
  validated pack into a WorkflowLibrary and reports per workflow:
  installed, already-present (identical record), or refused (same id,
  different spine - a conflict is named, never overwritten).
- THE WAVE 10 GATE. grade_wave10() grades claims C-186..C-193 from
  evidence collected on disk (collect_wave10_evidence): each claim
  names the artefact that proves it - the slice module, its battery,
  and for C-193 the shipped packs themselves, loaded and validated
  with every workflow's practice record present. A claim with a
  missing artefact grades 'missing', a claim whose module exists
  without its battery grades 'designed', and only module + battery +
  claim artefact grades 'built'. The gate passes only when every
  claim grades built. Grades are claims about this tree, measured
  here - live_proven stays False: no live seat was exercised.
- HONEST LIMITS. Materiality is judged on application version
  strings (major component), the only target-change signal a pack
  carries; a target that changes without a version change is caught
  by SF-059 re-practice and SF-058 run demotion, not here. Practice
  records in the shipped packs are fixture-rig rehearsals
  (SF-059's own honest scope), not live-application runs.
"""
from __future__ import annotations
import json, os, re
from dataclasses import dataclass, field
from snowfall.brain.workflow_learning import (CANDIDATE, DEMOTED, TRUSTED,
    Workflow, sanitise_arguments, _is_credential_key, REDACTED)

PACK_VERSION = 1
KNOWN_STANDINGS = (CANDIDATE, DEMOTED, TRUSTED)
WAVE10_CLAIMS = ("C-186", "C-187", "C-188", "C-189", "C-190", "C-191", "C-192", "C-193")
# claim -> (module path, battery path, extra artefact kind)
_CLAIM_ARTEFACTS = {
    "C-186": ("snowfall/client/text_awareness.py", "tests/test_sf055.py", ""),
    "C-187": ("snowfall/client/visual_awareness.py", "tests/test_sf056.py", ""),
    "C-188": ("snowfall/client/spatial_model.py", "tests/test_sf057.py", ""),
    "C-189": ("snowfall/brain/workflow_learning.py", "tests/test_sf058.py", ""),
    "C-190": ("snowfall/brain/practice.py", "tests/test_sf059.py", ""),
    "C-191": ("snowfall/brain/motor_patterns.py", "tests/test_sf060.py", ""),
    "C-192": ("snowfall/brain/speed_accuracy.py", "tests/test_sf061.py", ""),
    "C-193": ("snowfall/brain/workflow_packs.py", "tests/test_sf062.py", "packs"),
}

class PackInvalid(Exception):
    """A pack that fails validation is refused whole, never partially loaded."""

@dataclass
class PackConfig:
    enabled: bool = True; directory: str = ""
    @classmethod
    def from_config(cls, cfg):
        if cfg is None: return cls()
        if isinstance(cfg, PackConfig): return cfg
        return cls(enabled=bool(getattr(cfg, "packs_enabled", True)),
            directory=str(getattr(cfg, "packs_directory", "") or ""))

def bundled_packs_dir():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "packs")

def _major(version):
    m = re.match(r"\s*v?(\d+)", str(version or ""))
    return int(m.group(1)) if m else None

def _credential_value_leaks(workflow):
    leaks = []
    for i, step in enumerate(workflow.steps):
        for k, v in step.arguments.items():
            if not _is_credential_key(k): continue
            if isinstance(v, dict) and ("param" in v or v == REDACTED): continue
            leaks.append(f"step {i} argument {k!r}")
    return leaks

@dataclass
class WorkflowPack:
    pack_id: str = ""; name: str = ""; version: str = ""
    target_apps: dict = field(default_factory=dict)
    workflows: list = field(default_factory=list)
    def to_dict(self):
        return {"pack_version": PACK_VERSION, "pack_id": self.pack_id,
            "name": self.name, "version": self.version,
            "target_apps": dict(self.target_apps),
            "workflows": [w.to_dict() for w in self.workflows]}
    def workflow(self, workflow_id):
        for w in self.workflows:
            if w.workflow_id == str(workflow_id): return w
        return None

def validate_pack(pack):
    """Raise PackInvalid naming the defect; return the pack when clean."""
    if not pack.pack_id: raise PackInvalid("pack has no pack_id")
    if not pack.target_apps: raise PackInvalid(f"pack {pack.pack_id}: no target applications declared")
    if not pack.workflows: raise PackInvalid(f"pack {pack.pack_id}: carries no workflows")
    seen = set()
    for w in pack.workflows:
        label = w.workflow_id or w.name or "<unnamed>"
        if w.workflow_id in seen: raise PackInvalid(f"pack {pack.pack_id}: duplicate workflow id {w.workflow_id}")
        seen.add(w.workflow_id)
        if not w.steps: raise PackInvalid(f"pack {pack.pack_id}: workflow {label} has no steps")
        if w.standing not in KNOWN_STANDINGS:
            raise PackInvalid(f"pack {pack.pack_id}: workflow {label} has unknown standing {w.standing!r}")
        if not w.practice_runs:
            raise PackInvalid(f"pack {pack.pack_id}: workflow {label} carries no practice record")
        if not any(r.get("success") for r in w.practice_runs):
            raise PackInvalid(f"pack {pack.pack_id}: workflow {label} has no successful rehearsal in its practice record")
        leaks = _credential_value_leaks(w)
        if leaks: raise PackInvalid(f"pack {pack.pack_id}: workflow {label} carries credential values at {', '.join(leaks)}")
        apps = set((w.provenance or {}).get("app_versions", {}).keys())
        if apps and not apps.issubset(set(pack.target_apps.keys())):
            raise PackInvalid(f"pack {pack.pack_id}: workflow {label} practised against undeclared target apps {sorted(apps - set(pack.target_apps.keys()))}")
    return pack

def pack_from_dict(d):
    if int(d.get("pack_version", 0)) != PACK_VERSION:
        raise PackInvalid(f"unsupported pack version: {d.get('pack_version')!r}")
    pack = WorkflowPack(pack_id=str(d.get("pack_id", "")), name=str(d.get("name", "")),
        version=str(d.get("version", "")), target_apps=dict(d.get("target_apps", {})),
        workflows=[Workflow.from_dict(w) for w in d.get("workflows", [])])
    return validate_pack(pack)

def load_pack(path):
    with open(path) as fh: return pack_from_dict(json.load(fh))

def load_bundled_packs(directory=""):
    d = str(directory or "") or bundled_packs_dir()
    packs = []
    for name in sorted(os.listdir(d)):
        if name.endswith(".json"): packs.append(load_pack(os.path.join(d, name)))
    return packs

def assess_material_change(workflow, observed_versions):
    """Compare the versions a workflow was practised against with the
    observed target versions. Returns one finding per practised app:
    material (major differs), minor (same major, string differs),
    unchanged, or unknown (app not observed / version unparsable)."""
    findings = []
    practised = dict((workflow.provenance or {}).get("app_versions", {}))
    for app in sorted(practised):
        before = practised[app]; observed = (observed_versions or {}).get(app)
        if observed is None:
            findings.append({"app": app, "from": before, "to": None, "kind": "unknown"}); continue
        if str(observed) == str(before):
            findings.append({"app": app, "from": before, "to": observed, "kind": "unchanged"}); continue
        mb, mo = _major(before), _major(observed)
        kind = "material" if (mb is None or mo is None or mb != mo) else "minor"
        findings.append({"app": app, "from": before, "to": observed, "kind": kind})
    return findings

def apply_target_versions(workflows, observed_versions, when=None, journal=None):
    """Apply observed target versions to workflows (a pack's list or a
    library's). Material findings return the workflow to candidate
    standing with a recorded revision event; the practice record is
    retained. Returns a per-workflow report."""
    import time as _time
    report = []
    for w in workflows:
        findings = assess_material_change(w, observed_versions)
        material = [f for f in findings if f["kind"] == "material"]
        entry = {"workflow_id": w.workflow_id, "findings": findings,
                 "returned_to_candidate": False}
        if material:
            was = w.standing
            w.standing = CANDIDATE; w.consecutive_failures = 0
            w.revisions.append({"kind": "target_material_change",
                "when": float(when if when is not None else _time.time()),
                "from_standing": was, "changes": material})
            if journal is not None:
                try: journal.log("workflow_returned_to_candidate",
                        {"workflow_id": w.workflow_id, "changes": material})
                except Exception: pass
            entry["returned_to_candidate"] = True
            w.refresh_summary()
        report.append(entry)
    return report

def install_pack(library, pack):
    """Fold a validated pack into a WorkflowLibrary. Per workflow:
    installed / already_present / refused_conflict (same id, different
    spine - named, never overwritten). Returns the report."""
    validate_pack(pack)
    report = {"pack_id": pack.pack_id, "installed": [], "already_present": [], "refused_conflict": []}
    for w in pack.workflows:
        existing = library.get(w.workflow_id)
        if existing is None:
            library.workflows[w.workflow_id] = w
            library._log("workflow_pack_installed", {"workflow_id": w.workflow_id, "pack_id": pack.pack_id})
            report["installed"].append(w.workflow_id)
        elif existing.spine() == w.spine() and existing.to_dict() == w.to_dict():
            report["already_present"].append(w.workflow_id)
        else:
            report["refused_conflict"].append(w.workflow_id)
            library._log("workflow_pack_conflict", {"workflow_id": w.workflow_id, "pack_id": pack.pack_id})
    return report

def collect_wave10_evidence(root):
    """Collect per-claim evidence from the tree at root: module and
    battery presence, and for C-193 the shipped packs loaded and
    validated with practice records counted."""
    evidence = {}
    for claim, (module, battery, extra) in _CLAIM_ARTEFACTS.items():
        ev = {"module": module, "module_present": os.path.isfile(os.path.join(root, module)),
              "battery": battery, "battery_present": os.path.isfile(os.path.join(root, battery)),
              "artefacts": []}
        if extra == "packs":
            pack_dir = os.path.join(root, "snowfall", "packs")
            try:
                packs = load_bundled_packs(pack_dir)
                ev["packs"] = [{"pack_id": p.pack_id, "workflows": len(p.workflows),
                    "practice_runs": sum(len(w.practice_runs) for w in p.workflows)} for p in packs]
                ev["artefacts"] = [p.pack_id for p in packs]
            except Exception as exc:
                ev["packs"] = []; ev["pack_error"] = str(exc)
        evidence[claim] = ev
    return evidence

def grade_wave10(evidence):
    """Grade C-186..C-193 from collected evidence. built = module +
    battery (+ packs validated for C-193); designed = module without
    battery; missing = no module. The gate passes only on all built."""
    grades = {}
    for claim in WAVE10_CLAIMS:
        ev = evidence.get(claim, {})
        if not ev.get("module_present"):
            grades[claim] = {"grade": "missing", "evidence": ev}; continue
        if not ev.get("battery_present"):
            grades[claim] = {"grade": "designed", "evidence": ev}; continue
        if claim == "C-193" and not ev.get("packs"):
            grades[claim] = {"grade": "designed", "evidence": ev}; continue
        grades[claim] = {"grade": "built", "evidence": ev}
    passed = all(g["grade"] == "built" for g in grades.values())
    return {"claims": grades, "passed": passed, "live_proven": False,
            "graded_claims": list(WAVE10_CLAIMS)}
