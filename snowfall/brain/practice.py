"""Practice mode (SF-059).
Clean-room, original code. Builds on SF-058 (the workflow library),
SF-006/SF-013 (Dry-run's guarantee: a rehearsal records, it never
injects), SF-016 (targets are fingerprints), and
docs/LEARNING-DESIGN.md section 4.

WHAT THIS SLICE SHIPS (Claim C-190, docs/ROADMAP.md Wave 10):
- REHEARSAL IN CONTAINMENT. A learned workflow is rehearsed only
  against a contained rig: the fixture rig (an in-memory world built
  from the workflow's own fingerprint spine) or a contained real-app
  rig wrapping an executor that declares the Dry-run guarantee
  (dry_run=True). A rig that does not declare containment AND the
  dry-run guarantee is refused outright (PracticeRefused) - no
  irreversible effect ever leaves a rehearsal, by construction.
- SCORING. Every practice run is scored and the score attaches to
  the workflow's own record (Workflow.practice_runs, persisted in
  the SF-058 store): completion (steps executed / steps), step
  accuracy (steps whose observed outcome matches the expected
  outcome / steps), targeting accuracy (fingerprint target hits /
  steps that carry a target), and time (total duration against the
  configured per-step budget). A run succeeds only when every score
  meets its configured threshold. The run also lands in the
  workflow's ordinary run history via SF-058 record_run(), so a
  failing rehearsal demotes exactly like a failing live run - a
  workflow that fails rehearsal has failed safely, and the failure
  is data.
- THE PROMOTION GATE. Standing 'trusted' is granted ONLY here and
  ONLY by named rehearsal evidence: at least
  practice_required_rehearsals successful rehearsals (default 3),
  at least one of them under changed conditions (moved window,
  renamed file, different data - the run record carries the flag),
  and the latest rehearsal a success. The gate names every missing
  piece of evidence in its decision; it never grants by
  configuration, by demonstration count, or by a single run. A
  demoted workflow cannot promote - it is revised back to candidate
  (SF-058) and re-practised. Trusted workflows may run under the
  ordinary Gate policy (gate_proposal_mode -> 'ordinary'); every
  other standing proposes step by step. Trust changes the proposal
  granularity, never the judge: the Gate still judges every step.
- CHANGED CONDITIONS, HONESTLY. A fingerprint identity carries no
  bounds, so a moved window is the same target; renamed files and
  different data arrive as parameter values. A changed-conditions
  run is an ordinary rehearsal whose record is flagged - the gate
  consumes the flag SF-058's record_run() already carried.
- HONEST LIMITS. The fixture rig is a model world built from the
  workflow's spine, not a live desktop; the contained-app rig is
  only as contained as the executor it wraps, which is why the
  dry-run declaration is required and checked, never assumed.
"""
from __future__ import annotations
import hashlib, json, time
from dataclasses import dataclass, field
from snowfall.brain.workflow_learning import DEMOTED, TRUSTED

class PracticeRefused(Exception):
    """A rehearsal that cannot be contained is refused, never run."""

@dataclass
class PracticeConfig:
    enabled: bool = True; required_rehearsals: int = 3
    min_completion: float = 1.0; min_step_accuracy: float = 0.9
    min_targeting_accuracy: float = 0.9; max_step_ms: float = 30000.0
    history_per_workflow: int = 32
    @classmethod
    def from_config(cls, cfg):
        if cfg is None: return cls()
        if isinstance(cfg, PracticeConfig): return cfg
        return cls(enabled=bool(getattr(cfg, "practice_enabled", True)),
            required_rehearsals=int(getattr(cfg, "practice_required_rehearsals", 3)),
            min_completion=float(getattr(cfg, "practice_min_completion", 1.0)),
            min_step_accuracy=float(getattr(cfg, "practice_min_step_accuracy", 0.9)),
            min_targeting_accuracy=float(getattr(cfg, "practice_min_targeting_accuracy", 0.9)),
            max_step_ms=float(getattr(cfg, "practice_max_step_ms", 30000.0)),
            history_per_workflow=int(getattr(cfg, "practice_history_per_workflow", 32)))

@dataclass
class PracticeRun:
    run_id: str = ""; workflow_id: str = ""; when: float = 0.0
    changed_conditions: bool = False; containment: str = ""; rig_name: str = ""
    steps: list = field(default_factory=list)
    completion: float = 0.0; step_accuracy: float = 0.0
    targeting_accuracy: float = 0.0; duration_ms: float = 0.0
    success: bool = False; reasons: list = field(default_factory=list)
    note: str = ""
    def to_dict(self):
        return {"run_id": self.run_id, "workflow_id": self.workflow_id,
            "when": float(self.when), "changed_conditions": bool(self.changed_conditions),
            "containment": self.containment, "rig_name": self.rig_name,
            "steps": [dict(s) for s in self.steps],
            "completion": float(self.completion), "step_accuracy": float(self.step_accuracy),
            "targeting_accuracy": float(self.targeting_accuracy),
            "duration_ms": float(self.duration_ms), "success": bool(self.success),
            "reasons": list(self.reasons), "note": self.note}
    @classmethod
    def from_dict(cls, d):
        return cls(run_id=str(d.get("run_id", "")), workflow_id=str(d.get("workflow_id", "")),
            when=float(d.get("when", 0.0)), changed_conditions=bool(d.get("changed_conditions", False)),
            containment=str(d.get("containment", "")), rig_name=str(d.get("rig_name", "")),
            steps=[dict(s) for s in d.get("steps", [])],
            completion=float(d.get("completion", 0.0)), step_accuracy=float(d.get("step_accuracy", 0.0)),
            targeting_accuracy=float(d.get("targeting_accuracy", 0.0)),
            duration_ms=float(d.get("duration_ms", 0.0)), success=bool(d.get("success", False)),
            reasons=[str(r) for r in d.get("reasons", [])], note=str(d.get("note", "")))

def _identity_key(target):
    return json.dumps(list(target or []), sort_keys=True, default=str)

class FixtureRig:
    """An in-memory contained world: the workflow's fingerprint spine
    is the world. perform() records the step inside the rig and
    returns the modelled outcome; nothing reaches any real input."""
    contained = True; dry_run = True; name = "fixture"
    def __init__(self, elements=None, outcomes=None, fail_at=None, step_ms=10.0):
        self.elements = {_identity_key(e) for e in (elements or [])}
        self.outcomes = dict(outcomes or {}); self.fail_at = fail_at
        self.step_ms = float(step_ms); self.performed = []
    @classmethod
    def from_workflow(cls, workflow, **kw):
        return cls(elements=[s.target for s in workflow.steps if s.target], **kw)
    def resolve_target(self, target, changed_conditions=False):
        # A moved window keeps its fingerprint identity (identities
        # carry no bounds), so a changed-conditions lookup is the
        # same lookup - that is the SF-016 discipline doing its work.
        return _identity_key(target) in self.elements
    def perform(self, step_index, action, target, arguments, changed_conditions=False):
        self.performed.append({"step": int(step_index), "action": str(action),
            "target": list(target or []), "arguments": dict(arguments or {})})
        if self.fail_at is not None and int(step_index) == int(self.fail_at):
            return "failure"
        return str(self.outcomes.get(str(action), "success"))

class ContainedAppRig:
    """A contained real application under Dry-run: wraps an executor
    callable that must itself declare dry_run=True (it records
    instead of injecting). Without that declaration the rig cannot
    be constructed - containment is checked, never assumed."""
    contained = True; dry_run = True; name = "contained-app"
    def __init__(self, executor, elements=None):
        if not callable(executor) or not getattr(executor, "dry_run", False):
            raise PracticeRefused("contained-app executor must declare dry_run=True")
        self.executor = executor
        self.elements = {_identity_key(e) for e in (elements or [])} if elements is not None else None
        self.performed = []
    def resolve_target(self, target, changed_conditions=False):
        if self.elements is None: return True
        return _identity_key(target) in self.elements
    def perform(self, step_index, action, target, arguments, changed_conditions=False):
        self.performed.append(int(step_index))
        return str(self.executor(int(step_index), str(action), list(target or []), dict(arguments or {})))

@dataclass
class PromotionDecision:
    eligible: bool = False; workflow_id: str = ""
    reasons: list = field(default_factory=list)
    qualifying_runs: int = 0; changed_runs: int = 0
    evidence_run_ids: list = field(default_factory=list)
    def to_dict(self):
        return {"eligible": bool(self.eligible), "workflow_id": self.workflow_id,
            "reasons": list(self.reasons), "qualifying_runs": int(self.qualifying_runs),
            "changed_runs": int(self.changed_runs), "evidence_run_ids": list(self.evidence_run_ids)}

def evaluate_promotion(workflow, config=None):
    """The promotion gate, as a pure decision over recorded evidence.
    Every missing piece of evidence is named in reasons."""
    cfg = PracticeConfig.from_config(config)
    d = PromotionDecision(workflow_id=getattr(workflow, "workflow_id", ""))
    if workflow is None:
        d.reasons.append("no such workflow"); return d
    if workflow.standing == TRUSTED:
        d.reasons.append("already trusted"); return d
    if workflow.standing == DEMOTED:
        d.reasons.append("standing is demoted - revise back to candidate and re-practise")
    runs = [PracticeRun.from_dict(r) if isinstance(r, dict) else r for r in workflow.practice_runs]
    qualifying = [r for r in runs if r.success]
    changed = [r for r in qualifying if r.changed_conditions]
    d.qualifying_runs = len(qualifying); d.changed_runs = len(changed)
    d.evidence_run_ids = [r.run_id for r in qualifying]
    if len(qualifying) < cfg.required_rehearsals:
        d.reasons.append(f"needs {cfg.required_rehearsals} successful rehearsals, has {len(qualifying)}")
    if not changed:
        d.reasons.append("needs at least one successful changed-conditions rehearsal")
    if runs and not runs[-1].success:
        d.reasons.append("latest rehearsal failed - promotion requires the latest rehearsal to succeed")
    d.eligible = not d.reasons
    return d

def gate_proposal_mode(workflow):
    """Trusted workflows run under the ordinary Gate policy; every
    other standing always proposes step by step (LEARNING-DESIGN 4)."""
    if workflow is not None and getattr(workflow, "standing", "") == TRUSTED:
        return "ordinary"
    return "step-by-step"

class PracticeRunner:
    """Rehearses workflows from a WorkflowLibrary against contained
    rigs, scores each run, and applies the promotion gate."""
    def __init__(self, library, config=None, clock=None):
        self.library = library
        self.cfg = PracticeConfig.from_config(config)
        self._clock = clock or (lambda: time.monotonic() * 1000.0)
    def _resolve_arguments(self, workflow, step, supplied):
        params = {p.name: p for p in workflow.parameters}
        out, missing = {}, []
        for k, v in step.arguments.items():
            if isinstance(v, dict) and "param" in v:
                name = v["param"]
                if name in supplied: out[k] = supplied[name]
                elif name in params and params[name].example is not None: out[k] = params[name].example
                else: missing.append(name)
            else: out[k] = v
        return out, missing
    def rehearse(self, workflow_id, rig, parameters=None, changed_conditions=False, note="", when=None):
        if not self.cfg.enabled:
            raise PracticeRefused("practice is disabled by configuration")
        w = self.library.get(workflow_id) if self.library is not None else None
        if w is None: return None
        if not (getattr(rig, "contained", False) and getattr(rig, "dry_run", False)):
            raise PracticeRefused("rig does not declare containment and the dry-run guarantee")
        supplied = dict(parameters or {})
        start = float(self._clock()); records = []
        executed = correct = targeted = target_hits = 0
        for i, step in enumerate(w.steps):
            args, missing = self._resolve_arguments(w, step, supplied)
            has_target = bool(step.target)
            hit = bool(rig.resolve_target(step.target, changed_conditions)) if has_target else True
            if has_target:
                targeted += 1; target_hits += 1 if hit else 0
            if missing:
                observed = "failure"; detail = "missing parameter: " + ", ".join(missing)
            elif has_target and not hit:
                observed = "failure"; detail = "target not resolved"
            else:
                observed = str(rig.perform(i, step.action, step.target, args, changed_conditions))
                detail = ""; executed += 1
            ok = observed == step.expected_outcome
            correct += 1 if ok else 0
            records.append({"step": i, "action": step.action, "target_hit": hit if has_target else None,
                "expected": step.expected_outcome, "observed": observed, "ok": bool(ok), "detail": detail})
        duration = float(self._clock()) - start
        total = len(w.steps)
        completion = executed / total if total else 0.0
        step_accuracy = correct / total if total else 0.0
        targeting_accuracy = target_hits / targeted if targeted else 1.0
        reasons = []
        if completion < self.cfg.min_completion: reasons.append(f"completion {completion:.3f} below {self.cfg.min_completion:.3f}")
        if step_accuracy < self.cfg.min_step_accuracy: reasons.append(f"step accuracy {step_accuracy:.3f} below {self.cfg.min_step_accuracy:.3f}")
        if targeting_accuracy < self.cfg.min_targeting_accuracy: reasons.append(f"targeting accuracy {targeting_accuracy:.3f} below {self.cfg.min_targeting_accuracy:.3f}")
        budget = self.cfg.max_step_ms * max(total, 1)
        if duration > budget: reasons.append(f"duration {duration:.1f} ms over budget {budget:.1f} ms")
        run = PracticeRun(workflow_id=w.workflow_id,
            when=float(when if when is not None else time.time()),
            changed_conditions=bool(changed_conditions),
            containment="dry-run", rig_name=str(getattr(rig, "name", "rig")),
            steps=records, completion=round(completion, 6), step_accuracy=round(step_accuracy, 6),
            targeting_accuracy=round(targeting_accuracy, 6), duration_ms=round(duration, 3),
            success=not reasons, reasons=reasons, note=str(note))
        raw = json.dumps([w.workflow_id, run.when, records], sort_keys=True, default=str)
        run.run_id = "pr_" + hashlib.sha256(raw.encode()).hexdigest()[:16]
        w.practice_runs.append(run.to_dict())
        w.practice_runs = w.practice_runs[-self.cfg.history_per_workflow:]
        # The rehearsal is also an ordinary recorded run: SF-058's
        # history, counts and demotion consume it unchanged.
        self.library.record_run(w.workflow_id, run.success, when=run.when,
            note=f"practice {run.run_id}", changed_conditions=run.changed_conditions)
        return run
    def evaluate(self, workflow_id):
        w = self.library.get(workflow_id) if self.library is not None else None
        return evaluate_promotion(w, self.cfg)
    def promote(self, workflow_id):
        """Apply the gate. On success the workflow's standing becomes
        trusted and the granting evidence is journaled by run id."""
        w = self.library.get(workflow_id) if self.library is not None else None
        d = evaluate_promotion(w, self.cfg)
        if d.eligible and w is not None:
            w.standing = TRUSTED
            self.library._log("workflow_promoted", {"workflow_id": w.workflow_id,
                "evidence_run_ids": list(d.evidence_run_ids),
                "qualifying_runs": d.qualifying_runs, "changed_runs": d.changed_runs})
            w.refresh_summary()
        return d
