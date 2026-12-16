"""Brain skeleton: session lifecycle, tasks, journal, recovery (SF-008).
Clean-room, original code. Builds on SF-001 adoption, SF-002 frozen
state machine (PMM 4.2 + STOPPED), SF-003 negotiation, SF-006 tasks.

Lifecycle: DISCONNECTED -> PROBING -> PERMISSION_CHECK -> INTRO_DRY_RUN
-> READY <-> LIVE (+ typed pauses) -> TEARDOWN -> DISCONNECTED, with
FAILED reachable per SF-002 as amended by the SF-049 fix wave (no RECOVERING state; crash linkage rides the READY prev_session_summary payload). Intro dry run is mandatory for a
first client+provider pair; explicit user promotion moves it to READY.
A repeat session may skip the intro only when capabilities AND provider
are unchanged and the pair was previously promoted (pair registry).

Journal: local append-only JSONL of session transitions, capabilities
(fingerprint only) and mode changes. It never carries image data, audio
data, or key material: payloads are never logged, and a sanitiser
redacts long/base64-like blobs and forbidden field names.

Recovery is resume-as-new, never replay: killing the brain mid-session
leaves a persisted snapshot; a new brain offers a recovery summary
naming the task and the last completed action, starts a new session
linked to the previous one, and replays nothing. An uncompleted
irreversible action is never replayed; it can only be re-proposed
through the gate (requires_gate=True, replayed=False).

Teardown (ROADMAP SF-008, input-first order, same as SF-018/SF-022):
input first, then capture, then microphone, then socket. Either side
may end the session with a stated reason.
"""
from __future__ import annotations
import hashlib, json, re, uuid
from dataclasses import dataclass, field
from pathlib import Path
from snowfall.protocol.core import Journal, State, StateMachine
from snowfall.protocol.requirements import requirements_rev

TEARDOWN_ORDER = ("input", "capture", "microphone", "socket")
ACTING_MODES = ("background", "drive", "game")
ALL_MODES = ("dry-run", "guide", "background", "drive", "game")
_FORBIDDEN = ("data:image", "data:audio", "password", "secret", "api_key", "apikey", "install_token")
_BLOB = re.compile(r"[A-Za-z0-9+/=]{48,}")

def sanitize(text: str) -> str:
    out = str(text)
    low = out.lower()
    for bad in _FORBIDDEN:
        if bad in low:
            return "<redacted>"
    return _BLOB.sub("<redacted>", out)

def capabilities_fingerprint(capabilities) -> str:
    blob = json.dumps(capabilities or {}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]

class BrainJournal:
    """Append-only journal facade enforcing SF-008 content discipline."""
    def __init__(self, path=None):
        self._j = Journal(path)
        self.path = Path(path) if path else None
    @property
    def entries(self): return self._j.entries
    def log(self, kind, detail, state=""):
        return self._j.log(sanitize(kind), sanitize(detail), sanitize(state))
    def states(self): return self._j.states()

@dataclass
class Task:
    task_id: str
    request: str = ""
    commands: list = field(default_factory=list)
    confirmations: list = field(default_factory=list)
    results: list = field(default_factory=list)
    @property
    def last_completed_action(self):
        done = [r for r in self.results if r.get("status") == "ok"]
        return done[-1].get("cmd_id", "") if done else ""
    def to_dict(self):
        return {"task_id": self.task_id, "request": self.request, "commands": self.commands, "confirmations": self.confirmations, "results": self.results}
    @classmethod
    def from_dict(cls, d):
        t = cls(d["task_id"], d.get("request", "")); t.commands = d.get("commands", []); t.confirmations = d.get("confirmations", []); t.results = d.get("results", []); return t

@dataclass
class RecoverySummary:
    previous_session_id: str = ""
    task_id: str = ""
    task_request: str = ""
    last_completed_action: str = ""
    uncompleted_irreversible: list = field(default_factory=list)
    def to_dict(self): return dict(self.__dict__)

class PairRegistry:
    def __init__(self, path: Path):
        self.path = Path(path); self.data = {}
        if self.path.is_file():
            try: self.data = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception: self.data = {}
    def get(self, key): return self.data.get(key)
    def put(self, key, record):
        self.data[key] = record; self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, sort_keys=True), encoding="utf-8")

class BrainSessionManager:
    def __init__(self, config=None, state_dir=None, journal_path=None):
        self.config = config  # retained so surfaces (SF-045 posture) read the live config
        if state_dir is None:
            loc = getattr(config, "journal_location", "") if config else ""
            state_dir = Path(loc).parent if loc else Path.home() / ".local" / "state" / "snowfall"
        self.state_dir = Path(state_dir); self.state_dir.mkdir(parents=True, exist_ok=True)
        jp = journal_path or getattr(config, "journal_location", "") or str(self.state_dir / "brain-journal.jsonl")
        self.journal = BrainJournal(jp)
        self.machine = StateMachine(self.journal._j)
        self.registry = PairRegistry(self.state_dir / "pair-registry.json")
        self.session_id = ""; self.client_id = ""; self.provider = ""
        self.capabilities = {}; self.cap_fingerprint = ""
        self.previous_session_id = ""; self.mode = "dry-run"
        self.intro_required = False; self.dry_run_completed = False; self.promoted = False
        self.tasks = {}; self.teardown_steps = []; self.end_reason = ""; self.ended_by = ""
        self._snapshot_path = self.state_dir / "brain-session.json"
        self.gate = None
    @property
    def state(self): return self.machine.state
    def _pair_key(self): return f"{self.client_id}::{self.provider}"
    def _persist(self, clean_end=False):
        snap = {"session_id": self.session_id, "client_id": self.client_id, "provider": self.provider, "cap_fingerprint": self.cap_fingerprint, "previous_session_id": self.previous_session_id, "state": self.machine.state.value, "mode": self.mode, "clean_end": bool(clean_end), "tasks": [t.to_dict() for t in self.tasks.values()]}
        self._snapshot_path.write_text(json.dumps(snap, sort_keys=True), encoding="utf-8")
    # -- lifecycle --
    def start_session(self, client_id, provider, capabilities=None, previous_session_id=""):
        self.client_id = str(client_id); self.provider = str(provider or "")
        self.capabilities = capabilities or {}; self.cap_fingerprint = capabilities_fingerprint(self.capabilities)
        self.previous_session_id = previous_session_id or self.previous_session_id
        self.session_id = "sess_" + uuid.uuid4().hex[:12]
        self.journal.log("session_start", f"session={self.session_id} client={self.client_id} provider={self.provider} prev={self.previous_session_id or 'none'}", self.machine.state.value)
        self.journal.log("session_start", f"predicate_requirements_rev={requirements_rev(getattr(self.config, 'predicate_requirements', None))}", self.machine.state.value)
        self.journal.log("capabilities", f"fingerprint={self.cap_fingerprint}", self.machine.state.value)
        self.machine.transition(State.PROBING, "connect")
        self.machine.transition(State.PERMISSION_CHECK, "probe ok")
        rec = self.registry.get(self._pair_key())
        unchanged = bool(rec and rec.get("promoted") and rec.get("cap_fingerprint") == self.cap_fingerprint and rec.get("provider") == self.provider)
        if unchanged:
            self.intro_required = False; self.dry_run_completed = True; self.promoted = True
            self.machine.transition(State.READY, "repeat unchanged pair: intro skipped")
            self.journal.log("intro_skipped", "repeat unchanged client+provider pair", self.machine.state.value)
        else:
            self.intro_required = True; self.promoted = False
            self.machine.transition(State.INTRO_DRY_RUN, "first or changed pair")
        self._persist(); return self.session_id
    def complete_dry_run(self):
        if self.machine.state != State.INTRO_DRY_RUN: return False
        self.dry_run_completed = True
        self.journal.log("dry_run_complete", "introductory dry run completed; no input injected", self.machine.state.value)
        self._persist(); return True
    def promote(self, by="user"):
        if not self.intro_required: return self.machine.state == State.READY
        if not self.dry_run_completed: 
            self.journal.log("promotion_refused", "dry run not completed", self.machine.state.value); return False
        if not self.machine.transition(State.READY, f"explicit promotion by {by}"): return False
        self.promoted = True
        self.registry.put(self._pair_key(), {"provider": self.provider, "cap_fingerprint": self.cap_fingerprint, "promoted": True, "dry_run_completed": True})
        self.journal.log("promoted", f"explicit promotion by {by}", self.machine.state.value)
        self._persist(); return True
    def can_act(self):
        return self.machine.state in (State.READY, State.LIVE) and (self.promoted or not self.intro_required)
    def enter_live(self, mode="drive"):
        if mode not in ALL_MODES: return False
        if mode in ACTING_MODES and not self.can_act():
            self.journal.log("live_refused", f"mode={mode} requires promotion", self.machine.state.value); return False
        if self.machine.state == State.READY and not self.machine.transition(State.LIVE, f"mode {mode}"): return False
        self.set_mode(mode); return self.machine.state == State.LIVE
    def set_mode(self, mode):
        if mode not in ALL_MODES: return False
        old = self.mode; self.mode = mode
        self.journal.log("mode_change", f"{old}->{mode}", self.machine.state.value); self._persist(); return True
    # -- tasks --
    def create_task(self, request):
        tid = "task_" + uuid.uuid4().hex[:10]
        t = Task(tid, str(request)); self.tasks[tid] = t
        self.journal.log("task_created", f"task={tid}", self.machine.state.value); self._persist(); return t
    def _task(self, task_id): return self.tasks[task_id]
    def add_command(self, task_id, cmd_id, verb, irreversible=False):
        c = {"cmd_id": str(cmd_id), "verb": str(verb), "irreversible": bool(irreversible), "status": "proposed"}
        self._task(task_id).commands.append(c); self._persist(); return c
    def record_confirmation(self, task_id, cmd_id, verdict):
        self._task(task_id).confirmations.append({"cmd_id": str(cmd_id), "verdict": str(verdict)}); self._persist()
    def record_result(self, task_id, cmd_id, status):
        t = self._task(task_id); t.results.append({"cmd_id": str(cmd_id), "status": str(status)})
        for c in t.commands:
            if c["cmd_id"] == str(cmd_id): c["status"] = str(status)
        self._persist()
    # -- teardown --
    def end_session(self, reason, by="user"):
        self.end_reason = str(reason); self.ended_by = str(by)
        self.journal.log("session_end", f"by={by} reason={sanitize(reason)}", self.machine.state.value)
        if self.machine.state == State.DISCONNECTED: return list(TEARDOWN_ORDER)
        self.machine.transition(State.TEARDOWN, f"end by {by}: {reason}")
        self.teardown_steps = []
        for step in TEARDOWN_ORDER:
            self.teardown_steps.append(step); self.journal.log("teardown_step", step, State.TEARDOWN.value)
        self.machine.transition(State.DISCONNECTED, "teardown complete")
        self._persist(clean_end=True); return list(self.teardown_steps)
    # -- recovery --
    def recovery_summary(self):
        if not self._snapshot_path.is_file(): return None
        try: snap = json.loads(self._snapshot_path.read_text(encoding="utf-8"))
        except Exception: return None
        if snap.get("clean_end") or not snap.get("session_id"): return None
        if snap.get("session_id") == self.session_id and self.session_id: return None
        tasks = [Task.from_dict(d) for d in snap.get("tasks", [])]
        if not tasks: return RecoverySummary(previous_session_id=snap["session_id"])
        t = tasks[-1]; done_ids = {r["cmd_id"] for r in t.results if r.get("status") == "ok"}
        uncompleted = [c for c in t.commands if c.get("irreversible") and c["cmd_id"] not in done_ids and c.get("status") != "ok"]
        return RecoverySummary(previous_session_id=snap["session_id"], task_id=t.task_id, task_request=t.request, last_completed_action=t.last_completed_action, uncompleted_irreversible=uncompleted)
    def repropose_uncompleted(self, summary):
        """Never replay: return gate-bound proposals only, execute nothing."""
        out = []
        for c in (summary.uncompleted_irreversible if summary else []):
            out.append({"cmd_id": c["cmd_id"], "verb": c.get("verb", ""), "status": "reproposed_pending_gate", "requires_gate": True, "replayed": False})
            self.journal.log("reproposed", f"cmd={c['cmd_id']} via gate only; not replayed", self.machine.state.value)
        return out
    # -- SF-009 Hugr Gate binding --
    def attach_gate(self, gatekeeper):
        self.gate = gatekeeper; return gatekeeper
    def gate_status(self):
        if self.gate is None: return {"reachable": False, "acting_paused": True, "indicator": "Decision layer unreachable - acting is paused"}
        return self.gate.gate_status()
    def raise_mode_via_gate(self, requested_mode):
        """Mode raise is a /decide matter; unreachable gate = no raise."""
        if self.gate is None:
            self.journal.log("mode_raise_refused", f"{self.mode}->{requested_mode} no gate bound; fail closed", self.machine.state.value); return False
        ok, verdict = self.gate.decide_mode_raise(session_id=self.session_id, current_mode=self.mode, requested_mode=requested_mode)
        if not ok:
            self.journal.log("mode_raise_refused", f"{self.mode}->{requested_mode} gate verdict not allow", self.machine.state.value); return False
        return self.set_mode(requested_mode)
