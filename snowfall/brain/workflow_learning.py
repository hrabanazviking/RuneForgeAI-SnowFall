"""Workflow learning (SF-058).
Clean-room, original code. Builds on SF-005 (element tables), SF-015
(four-state discipline), SF-016 (targets are fingerprints - app/window,
role, name, parents, ordinal - never raw coordinates alone, never a
per-table element id), and docs/LEARNING-DESIGN.md section 3.

WHAT THIS SLICE SHIPS (Claim C-189, docs/ROADMAP.md Wave 10):
- TRACE CAPTURE. A demonstration is recorded as a Trace: ordered steps,
  each with its action, its preconditions (named predicate expectations
  recorded as data), its target as an SF-016 fingerprint identity, its
  arguments, and its outcome. A step that supplies a credential records
  THAT a credential was supplied (kind marker only) - the value is
  never stored in the trace, the workflow, or the library store.
- GENERALISATION. generalise() turns one trace into a candidate
  Workflow: argument values under variable keys (text typed, files
  chosen, values entered) become named Parameters carrying the observed
  example; everything else stays literal in the invariant spine of
  (action, target identity) pairs. One demonstration yields standing
  'candidate' and hypothesis=True - a single example is a hypothesis
  and the record says so. A second demonstration of the same spine
  merges: values that differ become (or stay) parameters, values that
  agree stay literal, and hypothesis clears only when the configured
  demonstration count is met.
- THE WORKFLOW LIBRARY. Workflows are stored as data in a versioned
  JSON store at a location that comes ONLY from configuration, with
  provenance (demonstrator, when, trace ids, application versions), a
  living summary regenerated from the record on every change, and a
  success/failure history. Retrieval is by task similarity: token
  overlap over the task text plus spine-action overlap, scored and
  ranked, honestly empty below the configured threshold.
- REVISION AND DEMOTION BY EVIDENCE. record_run() annotates a
  workflow with each run's outcome; consecutive failures at the
  configured threshold demote standing to 'demoted' (journaled, never
  silent). revise() folds a corrected demonstration in as a recorded
  revision event: history and provenance are preserved, the revision
  count increments, and a demoted workflow returns to 'candidate' -
  nothing in the library is above correction by evidence, and no
  revision is silent. Standing 'trusted' is NOT granted here: that is
  SF-059's practice gate, earned by rehearsal evidence only.
- HONEST LIMITS. This module learns from traces it is handed; it does
  not perceive or act. Similarity is lexical, not semantic. A workflow
  is data with provenance - never code, never self-modifying.
"""
from __future__ import annotations
import hashlib, json, os, re, tempfile, time
from dataclasses import dataclass, field
from snowfall.brain.targeting import fingerprint_of

STORE_VERSION = 1
CANDIDATE, DEMOTED, TRUSTED = "candidate", "demoted", "trusted"
VARIABLE_KEYS = ("text", "value", "path", "file", "filename", "query", "input", "data", "destination", "name_value")
CREDENTIAL_KEYS = ("password", "credential", "secret", "token", "passphrase")
REDACTED = {"supplied": True, "kind": "credential"}

def _tokens(text):
    return set(re.findall(r"[a-z0-9]+", str(text or "").lower()))

def _is_credential_key(key):
    k = str(key).lower()
    return any(c in k for c in CREDENTIAL_KEYS)

def sanitise_arguments(arguments):
    """Copy arguments with credential values replaced by the marker."""
    out = {}
    for k, v in dict(arguments or {}).items():
        out[str(k)] = dict(REDACTED) if _is_credential_key(k) else v
    return out

def identity_of(element, app="", window="", ordinal=0):
    # JSON-stable form of the SF-016 fingerprint identity: parents as a
    # list, so a stored workflow's spine compares equal after a store
    # round-trip.
    fp = fingerprint_of(element or {}, app=app, window=window, ordinal=ordinal)
    return [fp.app, fp.window, fp.role, fp.name, list(fp.parents), int(fp.ordinal)]

@dataclass
class TraceStep:
    action: str = ""; target: list = field(default_factory=list)
    preconditions: list = field(default_factory=list)
    arguments: dict = field(default_factory=dict)
    outcome: str = "unknown"; detail: str = ""
    variable_keys: list = field(default_factory=list)
    def to_dict(self):
        return {"action": self.action, "target": list(self.target),
            "preconditions": [dict(p) for p in self.preconditions],
            "arguments": sanitise_arguments(self.arguments),
            "outcome": self.outcome, "detail": self.detail,
            "variable_keys": list(self.variable_keys)}
    @classmethod
    def from_dict(cls, d):
        return cls(action=str(d.get("action", "")), target=list(d.get("target", [])),
            preconditions=[dict(p) for p in d.get("preconditions", [])],
            arguments=sanitise_arguments(d.get("arguments", {})),
            outcome=str(d.get("outcome", "unknown")), detail=str(d.get("detail", "")),
            variable_keys=[str(k) for k in d.get("variable_keys", [])])

@dataclass
class Trace:
    trace_id: str = ""; task: str = ""; demonstrator: str = ""
    app_versions: dict = field(default_factory=dict)
    steps: list = field(default_factory=list)
    outcome: str = "unknown"; when: float = 0.0
    def to_dict(self):
        return {"trace_id": self.trace_id, "task": self.task, "demonstrator": self.demonstrator,
            "app_versions": dict(self.app_versions), "steps": [s.to_dict() for s in self.steps],
            "outcome": self.outcome, "when": float(self.when)}
    @classmethod
    def from_dict(cls, d):
        return cls(trace_id=str(d.get("trace_id", "")), task=str(d.get("task", "")),
            demonstrator=str(d.get("demonstrator", "")), app_versions=dict(d.get("app_versions", {})),
            steps=[TraceStep.from_dict(s) for s in d.get("steps", [])],
            outcome=str(d.get("outcome", "unknown")), when=float(d.get("when", 0.0)))

class TraceRecorder:
    """Collects one demonstration trace, step by step."""
    def __init__(self, task="", demonstrator="", app_versions=None):
        self.task = str(task); self.demonstrator = str(demonstrator)
        self.app_versions = dict(app_versions or {}); self.steps = []
    def record(self, action, element=None, app="", window="", ordinal=0,
               preconditions=None, arguments=None, outcome="unknown", detail="", variable_keys=None):
        step = TraceStep(action=str(action),
            target=identity_of(element, app=app, window=window, ordinal=ordinal) if element is not None else [],
            preconditions=[dict(p) for p in (preconditions or [])],
            arguments=sanitise_arguments(arguments), outcome=str(outcome),
            detail=str(detail), variable_keys=[str(k) for k in (variable_keys or [])])
        self.steps.append(step); return step
    def finish(self, outcome="success", when=None):
        raw = json.dumps([s.to_dict() for s in self.steps], sort_keys=True, default=str)
        return Trace(trace_id="tr_" + hashlib.sha256(raw.encode()).hexdigest()[:16],
            task=self.task, demonstrator=self.demonstrator, app_versions=dict(self.app_versions),
            steps=list(self.steps), outcome=str(outcome),
            when=float(when if when is not None else time.time()))

@dataclass
class WorkflowConfig:
    enabled: bool = True; store_location: str = ""; max_workflows: int = 256
    demote_after_failures: int = 3; hypothesis_demos: int = 2
    history_per_workflow: int = 32; min_similarity: float = 0.05
    @classmethod
    def from_config(cls, cfg):
        if cfg is None: return cls()
        return cls(enabled=bool(getattr(cfg, "workflow_enabled", True)),
            store_location=str(getattr(cfg, "workflow_store_location", "") or ""),
            max_workflows=int(getattr(cfg, "workflow_max_workflows", 256)),
            demote_after_failures=int(getattr(cfg, "workflow_demote_after_failures", 3)),
            hypothesis_demos=int(getattr(cfg, "workflow_hypothesis_demos", 2)),
            history_per_workflow=int(getattr(cfg, "workflow_history_per_workflow", 32)),
            min_similarity=float(getattr(cfg, "workflow_min_similarity", 0.05)))

@dataclass
class Parameter:
    name: str = ""; kind: str = "value"; example: object = None; required: bool = True
    def to_dict(self):
        return {"name": self.name, "kind": self.kind, "example": self.example, "required": bool(self.required)}
    @classmethod
    def from_dict(cls, d):
        return cls(name=str(d.get("name", "")), kind=str(d.get("kind", "value")),
            example=d.get("example"), required=bool(d.get("required", True)))

@dataclass
class WorkflowStep:
    action: str = ""; target: list = field(default_factory=list)
    preconditions: list = field(default_factory=list)
    arguments: dict = field(default_factory=dict)  # values: literal or {"param": name}
    expected_outcome: str = "success"
    def to_dict(self):
        return {"action": self.action, "target": list(self.target),
            "preconditions": [dict(p) for p in self.preconditions],
            "arguments": dict(self.arguments), "expected_outcome": self.expected_outcome}
    @classmethod
    def from_dict(cls, d):
        return cls(action=str(d.get("action", "")), target=list(d.get("target", [])),
            preconditions=[dict(p) for p in d.get("preconditions", [])],
            arguments=dict(d.get("arguments", {})), expected_outcome=str(d.get("expected_outcome", "success")))

def spine_of_steps(steps):
    return tuple((s.action, tuple(s.target)) for s in steps)

def workflow_id_for(task, spine):
    raw = json.dumps([str(task).strip().lower(), [[a, list(t)] for a, t in spine]], sort_keys=True, default=str)
    return "wf_" + hashlib.sha256(raw.encode()).hexdigest()[:16]

@dataclass
class Workflow:
    workflow_id: str = ""; name: str = ""; task: str = ""
    steps: list = field(default_factory=list); parameters: list = field(default_factory=list)
    standing: str = CANDIDATE; hypothesis: bool = True
    provenance: dict = field(default_factory=dict); summary: str = ""
    history: list = field(default_factory=list); revisions: list = field(default_factory=list)
    practice_runs: list = field(default_factory=list)
    success_count: int = 0; failure_count: int = 0; consecutive_failures: int = 0
    demonstrations: int = 0
    def spine(self): return spine_of_steps(self.steps)
    def refresh_summary(self):
        acts = ", ".join(s.action for s in self.steps) or "no steps"
        self.summary = (f"{self.name or self.task}: {len(self.steps)} steps ({acts}); "
            f"standing {self.standing}; {self.demonstrations} demonstration(s)"
            f"{' - HYPOTHESIS (single-example class)' if self.hypothesis else ''}; "
            f"{self.success_count} run success(es), {self.failure_count} failure(s); "
            f"{len(self.practice_runs)} practice run(s); "
            f"{len(self.revisions)} revision(s).")
        return self.summary
    def to_dict(self):
        return {"workflow_id": self.workflow_id, "name": self.name, "task": self.task,
            "steps": [s.to_dict() for s in self.steps],
            "parameters": [p.to_dict() for p in self.parameters],
            "standing": self.standing, "hypothesis": bool(self.hypothesis),
            "provenance": dict(self.provenance), "summary": self.summary,
            "history": [dict(h) for h in self.history], "revisions": [dict(r) for r in self.revisions],
            "practice_runs": [dict(r) for r in self.practice_runs],
            "success_count": int(self.success_count), "failure_count": int(self.failure_count),
            "consecutive_failures": int(self.consecutive_failures), "demonstrations": int(self.demonstrations)}
    @classmethod
    def from_dict(cls, d):
        w = cls(workflow_id=str(d.get("workflow_id", "")), name=str(d.get("name", "")), task=str(d.get("task", "")),
            steps=[WorkflowStep.from_dict(s) for s in d.get("steps", [])],
            parameters=[Parameter.from_dict(p) for p in d.get("parameters", [])],
            standing=str(d.get("standing", CANDIDATE)), hypothesis=bool(d.get("hypothesis", True)),
            provenance=dict(d.get("provenance", {})), summary=str(d.get("summary", "")),
            history=[dict(h) for h in d.get("history", [])], revisions=[dict(r) for r in d.get("revisions", [])],
            practice_runs=[dict(r) for r in d.get("practice_runs", [])],
            success_count=int(d.get("success_count", 0)), failure_count=int(d.get("failure_count", 0)),
            consecutive_failures=int(d.get("consecutive_failures", 0)), demonstrations=int(d.get("demonstrations", 0)))
        return w

def _param_kind(key):
    k = str(key).lower()
    if k in ("path", "file", "filename", "destination"): return "path"
    if k == "text": return "text"
    return "value"

def generalise(trace, config=None, name=""):
    """One trace -> one candidate Workflow (a hypothesis)."""
    cfg = config if isinstance(config, WorkflowConfig) else WorkflowConfig.from_config(config)
    steps, params, seen_params = [], [], {}
    for i, ts in enumerate(trace.steps):
        args = {}
        for k, v in sanitise_arguments(ts.arguments).items():
            if _is_credential_key(k):
                pname = f"step{i}_{k}"
                if pname not in seen_params:
                    p = Parameter(name=pname, kind="credential", example=None); params.append(p); seen_params[pname] = p
                args[k] = {"param": pname}; continue
            if k in VARIABLE_KEYS or k in ts.variable_keys:
                pname = f"step{i}_{k}"
                if pname not in seen_params:
                    p = Parameter(name=pname, kind=_param_kind(k), example=v); params.append(p); seen_params[pname] = p
                args[k] = {"param": pname}
            else:
                args[k] = v
        steps.append(WorkflowStep(action=ts.action, target=list(ts.target),
            preconditions=[dict(p) for p in ts.preconditions], arguments=args,
            expected_outcome=ts.outcome if ts.outcome in ("success", "failure") else "success"))
    spine = spine_of_steps(steps)
    w = Workflow(workflow_id=workflow_id_for(trace.task, spine),
        name=str(name or trace.task), task=str(trace.task), steps=steps, parameters=params,
        standing=CANDIDATE, hypothesis=True,
        provenance={"demonstrator": trace.demonstrator, "app_versions": dict(trace.app_versions),
            "trace_ids": [trace.trace_id], "first_when": float(trace.when), "last_when": float(trace.when)},
        demonstrations=1)
    w.refresh_summary(); return w

def similarity(query_task, workflow):
    """Lexical task similarity in [0,1]: Jaccard over task tokens,
    blended with spine-action overlap against the query tokens."""
    q = _tokens(query_task); t = _tokens(workflow.task) | _tokens(workflow.name)
    if not q or not t: return 0.0
    jaccard = len(q & t) / len(q | t)
    acts = set(s.action.lower() for s in workflow.steps)
    action_hit = len(q & acts) / len(acts) if acts else 0.0
    return round(0.8 * jaccard + 0.2 * action_hit, 6)

class WorkflowLibrary:
    """The workflow library: learned workflows as data with provenance."""
    def __init__(self, config=None, journal=None):
        self.cfg = config if isinstance(config, WorkflowConfig) else WorkflowConfig.from_config(config)
        self.journal = journal; self.workflows = {}
    def _log(self, kind, detail):
        if self.journal is not None:
            try: self.journal.log(kind, detail)
            except Exception: pass
    @classmethod
    def from_config(cls, config=None, journal=None):
        lib = cls(config=config, journal=journal)
        if lib.cfg.store_location: lib.load()
        return lib
    def __len__(self): return len(self.workflows)
    def get(self, workflow_id): return self.workflows.get(str(workflow_id))
    def all(self): return [self.workflows[k] for k in sorted(self.workflows)]
    def learn(self, trace, name=""):
        """Fold a demonstration in. Same spine -> merge into the existing
        workflow (differing literals become parameters); new spine -> a
        new candidate. Returns the workflow."""
        fresh = generalise(trace, config=self.cfg, name=name)
        for w in self.workflows.values():
            if w.spine() == fresh.spine() and _tokens(w.task) == _tokens(fresh.task):
                return self._merge_demonstration(w, trace, fresh)
        if len(self.workflows) >= self.cfg.max_workflows:
            victim = min(self.workflows.values(), key=lambda x: x.provenance.get("last_when", 0.0))
            del self.workflows[victim.workflow_id]
            self._log("workflow_evicted", {"workflow_id": victim.workflow_id})
        self.workflows[fresh.workflow_id] = fresh
        self._log("workflow_learned", {"workflow_id": fresh.workflow_id, "task": fresh.task})
        fresh.refresh_summary(); return fresh
    def _merge_demonstration(self, w, trace, fresh):
        have = {p.name: p for p in w.parameters}
        for i, (ws, fs) in enumerate(zip(w.steps, fresh.steps)):
            for k, fv in fs.arguments.items():
                wv = ws.arguments.get(k)
                if isinstance(fv, dict) and "param" in fv:
                    ws.arguments[k] = fv
                    if fv["param"] not in have:
                        w.parameters.extend(p for p in fresh.parameters if p.name == fv["param"]); have[fv["param"]] = fv
                elif wv != fv and not (isinstance(wv, dict) and "param" in wv):
                    pname = f"step{i}_{k}"
                    if pname not in have:
                        p = Parameter(name=pname, kind=_param_kind(k), example=wv); w.parameters.append(p); have[pname] = p
                    ws.arguments[k] = {"param": pname}
        w.demonstrations += 1
        w.provenance["trace_ids"] = list(w.provenance.get("trace_ids", [])) + [trace.trace_id]
        w.provenance["last_when"] = float(trace.when)
        if trace.demonstrator: w.provenance["demonstrator"] = trace.demonstrator
        if trace.app_versions: w.provenance["app_versions"] = dict(trace.app_versions)
        if w.demonstrations >= self.cfg.hypothesis_demos: w.hypothesis = False
        self._log("workflow_demonstration_merged", {"workflow_id": w.workflow_id, "demonstrations": w.demonstrations})
        w.refresh_summary(); return w
    def record_run(self, workflow_id, success, when=None, note="", changed_conditions=False):
        w = self.workflows.get(str(workflow_id))
        if w is None: return None
        entry = {"when": float(when if when is not None else time.time()),
            "outcome": "success" if success else "failure", "note": str(note),
            "changed_conditions": bool(changed_conditions)}
        w.history.append(entry); w.history = w.history[-self.cfg.history_per_workflow:]
        if success:
            w.success_count += 1; w.consecutive_failures = 0
        else:
            w.failure_count += 1; w.consecutive_failures += 1
            if w.consecutive_failures >= self.cfg.demote_after_failures and w.standing != DEMOTED:
                w.standing = DEMOTED
                self._log("workflow_demoted", {"workflow_id": w.workflow_id, "consecutive_failures": w.consecutive_failures})
        self._log("workflow_run_recorded", {"workflow_id": w.workflow_id, "outcome": entry["outcome"]})
        w.refresh_summary(); return w
    def revise(self, workflow_id, trace, note="", when=None):
        """Fold a corrected demonstration in as a recorded revision. The
        spine may change; history and provenance are preserved."""
        w = self.workflows.get(str(workflow_id))
        if w is None: return None
        fresh = generalise(trace, config=self.cfg, name=w.name)
        event = {"when": float(when if when is not None else trace.when or time.time()),
            "note": str(note), "trace_id": trace.trace_id,
            "from_steps": len(w.steps), "to_steps": len(fresh.steps)}
        # The workflow keeps its stable id across revisions: the library
        # key and every recorded reference stay valid; the revision
        # event itself records that the spine changed.
        w.steps = fresh.steps; w.parameters = fresh.parameters; w.task = fresh.task
        w.revisions.append(event); w.demonstrations += 1
        w.provenance["trace_ids"] = list(w.provenance.get("trace_ids", [])) + [trace.trace_id]
        w.provenance["last_when"] = float(trace.when)
        if w.standing == DEMOTED:
            w.standing = CANDIDATE; w.consecutive_failures = 0
        if w.demonstrations >= self.cfg.hypothesis_demos: w.hypothesis = False
        self._log("workflow_revised", {"workflow_id": w.workflow_id, "note": str(note)})
        w.refresh_summary(); return w
    def retrieve(self, query_task, limit=5):
        scored = [(similarity(query_task, w), w) for w in self.workflows.values()]
        scored = [(s, w) for s, w in scored if s >= self.cfg.min_similarity]
        scored.sort(key=lambda sw: (-sw[0], sw[1].workflow_id))
        return [{"workflow_id": w.workflow_id, "score": s, "standing": w.standing,
                 "hypothesis": bool(w.hypothesis), "summary": w.summary} for s, w in scored[:int(limit)]]
    def save(self, location=None):
        loc = str(location or self.cfg.store_location or "")
        if not loc: return False
        payload = {"version": STORE_VERSION, "workflows": [w.to_dict() for w in self.all()]}
        d = os.path.dirname(os.path.abspath(loc))
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        with os.fdopen(fd, "w") as fh: json.dump(payload, fh, sort_keys=True)
        os.replace(tmp, loc); return True
    def load(self, location=None):
        loc = str(location or self.cfg.store_location or "")
        if not loc or not os.path.exists(loc): return False
        with open(loc) as fh: payload = json.load(fh)
        if int(payload.get("version", 0)) != STORE_VERSION:
            raise ValueError(f"unsupported workflow store version: {payload.get('version')!r}")
        self.workflows = {}
        for d in payload.get("workflows", []):
            w = Workflow.from_dict(d); self.workflows[w.workflow_id] = w
        return True
