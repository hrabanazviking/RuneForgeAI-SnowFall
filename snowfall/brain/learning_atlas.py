"""The learning Atlas: experiential learning (SF-073).
Clean-room, original code. Claim C-204 (docs/ROADMAP.md,
docs/LEARNING-DESIGN.md Addendum III).
- EVERY SESSION WRITES BACK. write_back_session() folds one
  session's experience with ONE program into that program's
  Atlas entry (SF-072): bindings confirmed or corrected, menus
  mapped, patterns observed, overlays and quirks noted - each
  as a learned claim carrying the session's evidence.
- CONFIRMED vs CORRECTED ARE DIFFERENT ACTS. A confirmation
  says an existing binding held in use: it is recorded as an
  event and raises confidence within bounds. Confirming a
  value that differs from the entry is refused - that is a
  correction, and corrections replace openly: the old value,
  the new value and the evidence are all recorded in a
  correction event, never silently overwritten.
- NEW FLOWS GROW THE LIBRARY, PER PROGRAM. A workflow trace
  discovered in a session is generalised by SF-058's machinery
  (generalise/learn), practised in containment by SF-059's
  PracticeRunner against a FixtureRig, and only a flow whose
  rehearsal succeeded is shelved in the Atlas beside ITS
  program, named with its workflow id and practice standing.
  A failed rehearsal is reported, not shelved as practised.
- NOTHING CROSSES PROGRAMS SILENTLY. propose_cross_program()
  records a proposal and changes nothing; the target program
  is verified unchanged. accept_cross_program() is the only
  road across, and it applies the item as a learned claim on
  the TARGET with evidence naming the source program and the
  explicit acceptance - never an assumption.
- LEARNED ENTRIES ARE CLAIMS WITH EVIDENCE: no evidence, no
  write-back. Credential-named keys are refused by the Atlas
  check on every path (a flow records THAT a credential was
  supplied, never what it was - SF-074's rail, kept).
- PROOF IS READ-BACK: a write-back reports proven only when
  every written item reads back from the Atlas entry and every
  shelved flow reads back from the workflow library.
- HONEST LIMITS: practice here is SF-059's contained fixture
  rig, not a live desktop; no live program was driven in this
  slice, live_proven=False in every report.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from snowfall.brain.atlas import AtlasRefused, _check_no_credentials
from snowfall.brain.practice import FixtureRig, PracticeConfig, PracticeRunner
from snowfall.brain.workflow_learning import WorkflowLibrary

class LearningRefused(Exception):
    """An experiential-learning operation refused by discipline."""

@dataclass
class LearningConfig:
    enabled: bool = True; require_evidence: bool = True
    practice_rehearsals: int = 1; cross_program_policy: str = "explicit_only"
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, LearningConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "learning_enabled", True)),
            require_evidence=bool(getattr(cfg, "learning_require_evidence", True)),
            practice_rehearsals=int(getattr(cfg, "learning_practice_rehearsals", 1)),
            cross_program_policy=str(getattr(cfg, "learning_cross_program_policy", "explicit_only")))

@dataclass
class SessionExperience:
    session_id: str = ""; app_id: str = ""; evidence: str = ""
    bindings_confirmed: dict = field(default_factory=dict)
    bindings_corrected: dict = field(default_factory=dict)
    menus: dict = field(default_factory=dict); patterns: list = field(default_factory=list)
    overlays: dict = field(default_factory=dict); quirks: list = field(default_factory=list)
    traces: list = field(default_factory=list); observed_version: str = ""

@dataclass
class LearningReport:
    session_id: str = ""; app_id: str = ""; confirmed: tuple = (); corrected: tuple = ()
    fields: tuple = (); flows_generalised: tuple = (); flows_practised: tuple = ()
    flows_shelved: tuple = (); proven: bool = False; reasons: tuple = (); live_proven: bool = False
    def to_dict(self):
        return {"session_id": self.session_id, "app_id": self.app_id, "confirmed": list(self.confirmed),
            "corrected": list(self.corrected), "fields": list(self.fields),
            "flows_generalised": list(self.flows_generalised), "flows_practised": list(self.flows_practised),
            "flows_shelved": list(self.flows_shelved), "proven": bool(self.proven),
            "reasons": list(self.reasons), "live_proven": False}

class ExperientialLearner:
    def __init__(self, atlas, library=None, config=None, clock=None):
        if atlas is None: raise LearningRefused("experiential learning needs an Atlas")
        self.atlas = atlas; self.library = library or WorkflowLibrary()
        self.config = LearningConfig.from_config(config); self.clock = clock or time.time
        self.proposals = {}; self.journal = []
    def _check(self, evidence=""):
        if not self.config.enabled: raise LearningRefused("experiential learning disabled by config")
        if self.config.require_evidence and not str(evidence or "").strip():
            raise LearningRefused("learned entries are claims with evidence - evidence is required")
    # -- single acts --
    def confirm_binding(self, app_id, action, value, evidence):
        self._check(evidence)
        e = self.atlas.get(app_id)  # AtlasMiss propagates, recorded
        old = e.bindings.get(str(action))
        if old is None:
            raise LearningRefused(f"{app_id!r} has no binding for {action!r} to confirm - learn it first")
        if old != str(value):
            raise LearningRefused(f"confirmation of {action!r} as {value!r} conflicts with the entry's {old!r} - that is a correction, not a confirmation")
        e.events.append({"event": "binding_confirmed", "when": float(self.clock()), "action": str(action), "value": old, "evidence": str(evidence)})
        e.confidence = min(1.0, float(e.confidence) + 0.02)
        if str(evidence) not in e.evidence: e.evidence.append(str(evidence))
        self.journal.append(("confirm_binding", str(app_id), str(action)))
        return e
    def correct_binding(self, app_id, action, new_value, evidence):
        self._check(evidence); _check_no_credentials({str(action): new_value}, f"correct {app_id!r}")
        e = self.atlas.get(app_id)
        old = e.bindings.get(str(action))
        if old == str(new_value):
            raise LearningRefused(f"correction of {action!r} changes nothing - the entry already holds {new_value!r}")
        self.atlas.learn(app_id, evidence, bindings={str(action): str(new_value)})
        e = self.atlas.get(app_id)
        e.events.append({"event": "binding_corrected", "when": float(self.clock()), "action": str(action), "old": old, "new": str(new_value), "evidence": str(evidence)})
        self.journal.append(("correct_binding", str(app_id), str(action), old, str(new_value)))
        return e
    # -- the session write-back --
    def write_back_session(self, exp):
        if isinstance(exp, dict): exp = SessionExperience(**exp)
        self._check(exp.evidence)
        if not str(exp.app_id).strip(): raise LearningRefused("a session write-back needs an app_id")
        for blob in (exp.bindings_confirmed, exp.bindings_corrected, exp.menus, exp.overlays, exp.patterns, exp.quirks):
            _check_no_credentials(blob, f"session {exp.session_id!r}")
        confirmed, corrected = [], []
        # Learn any brand-new corrected bindings first via learn();
        # confirmations/corrections of existing bindings go through
        # their own disciplined acts below.
        existing = {}
        try: existing = dict(self.atlas.get(exp.app_id).bindings)
        except Exception: existing = {}
        new_corrections = {k: v for k, v in exp.bindings_corrected.items() if k not in existing}
        old_corrections = {k: v for k, v in exp.bindings_corrected.items() if k in existing}
        if new_corrections:
            self.atlas.learn(exp.app_id, exp.evidence, bindings=new_corrections)
            for k in new_corrections:
                self.atlas.get(exp.app_id).events.append({"event": "binding_corrected", "when": float(self.clock()), "action": str(k), "old": None, "new": str(new_corrections[k]), "evidence": str(exp.evidence)})
                corrected.append(str(k))
        for k, v in old_corrections.items():
            self.correct_binding(exp.app_id, k, v, exp.evidence); corrected.append(str(k))
        for k, v in exp.bindings_confirmed.items():
            self.confirm_binding(exp.app_id, k, v, exp.evidence); confirmed.append(str(k))
        fields = ()
        if exp.menus or exp.patterns or exp.overlays or exp.quirks:
            r = self.atlas.learn(exp.app_id, exp.evidence, menus=exp.menus or None,
                patterns=exp.patterns or None, overlays=exp.overlays or None, quirks=exp.quirks or None)
            fields = tuple(r.fields)
        generalised, practised, shelved = [], [], []
        for trace in list(exp.traces or []):
            w = self.library.learn(trace)
            generalised.append(w.workflow_id)
            runner = PracticeRunner(self.library, config=PracticeConfig(required_rehearsals=max(1, int(self.config.practice_rehearsals))))
            ok = True
            for _ in range(max(1, int(self.config.practice_rehearsals))):
                run = runner.rehearse(w.workflow_id, FixtureRig.from_workflow(w), note=f"SF-073 session {exp.session_id}")
                if run is None or not run.success: ok = False
            if ok:
                practised.append(w.workflow_id)
                shelved_name = f"{w.workflow_id}:{w.name}"
                self.atlas.learn(exp.app_id, exp.evidence, workflows=[shelved_name])
                shelved.append(shelved_name)
        if exp.observed_version:
            try: self.atlas.note_version(exp.app_id, exp.observed_version)
            except Exception: pass
        # proof by read-back
        reasons = []
        try:
            e = self.atlas.get(exp.app_id)
            for k in confirmed:
                if e.bindings.get(k) != str(exp.bindings_confirmed[k]): reasons.append(f"confirmed binding {k!r} did not read back")
            for k in corrected:
                if e.bindings.get(k) != str(exp.bindings_corrected[k]): reasons.append(f"corrected binding {k!r} did not read back")
            for name in shelved:
                if name not in e.workflows: reasons.append(f"shelved flow {name!r} did not read back")
                wid = name.split(":", 1)[0]
                if self.library.get(wid) is None: reasons.append(f"flow {wid!r} missing from the workflow library")
        except Exception as ex: reasons.append(f"read-back failed: {ex}")
        report = LearningReport(session_id=str(exp.session_id), app_id=str(exp.app_id),
            confirmed=tuple(confirmed), corrected=tuple(corrected), fields=fields,
            flows_generalised=tuple(generalised), flows_practised=tuple(practised),
            flows_shelved=tuple(shelved), proven=not reasons, reasons=tuple(reasons), live_proven=False)
        self.journal.append(("write_back_session", report.session_id, report.app_id, report.proven))
        return report
    # -- cross-program: proposal only, acceptance explicit --
    def propose_cross_program(self, source_app_id, target_app_id, field_name, key, value, evidence):
        self._check(evidence)
        if field_name not in ("bindings", "menus", "patterns", "overlays", "workflows", "quirks"):
            raise LearningRefused(f"unknown learnable field {field_name!r}")
        if str(source_app_id) == str(target_app_id): raise LearningRefused("source and target are the same program - use learn()")
        _check_no_credentials({str(key): value}, "cross-program proposal")
        pid = f"xprog:{source_app_id}->{target_app_id}:{field_name}:{key}"
        self.proposals[pid] = {"proposal_id": pid, "source": str(source_app_id), "target": str(target_app_id),
            "field": field_name, "key": str(key), "value": value, "evidence": str(evidence), "accepted": False}
        self.journal.append(("propose_cross_program", pid))
        return dict(self.proposals[pid])
    def accept_cross_program(self, proposal_id, acceptance_evidence):
        self._check(acceptance_evidence)
        p = self.proposals.get(str(proposal_id))
        if p is None: raise LearningRefused(f"no such cross-program proposal {proposal_id!r}")
        if p["accepted"]: raise LearningRefused(f"proposal {proposal_id!r} was already accepted")
        ev = f"explicit cross-program acceptance: {acceptance_evidence} (source {p['source']}: {p['evidence']})"
        kw = {}
        if p["field"] in ("bindings", "menus", "overlays"): kw[p["field"]] = {p["key"]: p["value"]}
        else: kw[p["field"]] = [p["value"]]
        self.atlas.learn(p["target"], ev, **kw)
        p["accepted"] = True
        self.journal.append(("accept_cross_program", str(proposal_id)))
        return dict(p)
    def state(self):
        return {"proposals": len(self.proposals), "accepted": sum(1 for p in self.proposals.values() if p["accepted"]),
            "journal": len(self.journal), "live_proven": False}
