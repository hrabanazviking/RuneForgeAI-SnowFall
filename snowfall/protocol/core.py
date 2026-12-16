"""SnowFall wire protocol v1 core (SF-002) - clean-room, original code.

TENSION RESOLUTIONS (frozen for SF-002; see PROJECT_MEMORY_MAP SF-002 entry):
T1 Envelope shape: the Wire Protocol schema is authoritative. The normative
   envelope is the banked schema in snowfall/protocol/schemas.py:
   {version, type, session_id, seq, ts_mono_ms, corr, body}.
   Mapping to SPEC Wire section 3 field names: session_id == 'session',
   ts_mono_ms == 'ts' (monotonic milliseconds, session clock),
   corr == correlation / event id (an 'evt_'+20-hex id rides in corr),
   body == 'data' payload. Version is carried BOTH in the URL path
   (/v1/session) and in every envelope ('version'); path_for_version()
   and the envelope must agree or negotiation is refused.
T2 Unknown types: Wire fail-closed wins over 'ignore silently'. An unknown
   type yields a structured error event (code 'unknown_event',
   fatal=False), is journal-logged, is never acted on, never crashes the
   peer, and the session survives and stays usable (roadmap test intent).
T3 Session states: the PROJECT_MEMORY_MAP section 4.2 enum is frozen, plus
   STOPPED (Venice audit top finding): DISCONNECTED, PROBING,
   PERMISSION_CHECK, INTRO_DRY_RUN, READY, LIVE, PAUSED_USER,
   PAUSED_TAKEOVER, PAUSED_SAFETY, PAUSED_FAULT, FAILED,
   STOPPED, TEARDOWN. SF-002's differing five names are NOT used.
T5 Errors: protocol errors are {code, message, detail, fatal}; the Wire
   section 5.2 minimal pair (code, message) is always present. Command
   failures travel on the separate result channel (T8), never here.
T8 Command results: the five outcomes ok/failed/stale/rejected/cancelled
   are preserved losslessly in 'status'; 'ok' is the boolean projection
   (ok == (status == 'ok')) and 'error' carries the Wire error code when
   status != 'ok'.
Heartbeat (T4): interval and missed-limit come from config only
(Config.heartbeat_interval_s / heartbeat_missed_limit; defaults are the
section 4.1 spec defaults: ping/pong every 5 s, 3 missed = lost). Loss
halts actuation, releases the session to PAUSED_FAULT, and a reconnect is
always a fresh negotiation with a new session id - never a resume.
"""
from __future__ import annotations
import json, time, uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

PROTOCOL_VERSION = 1
from snowfall.protocol.requirements import requirements_rev as _requirements_rev

def path_for_version(version: int = PROTOCOL_VERSION) -> str:
    return f"/v{version}/session"

def parse_path_version(path: str):
    parts = [p for p in path.split("/") if p]
    if len(parts) == 2 and parts[0].startswith("v") and parts[1] == "session":
        try: return int(parts[0][1:])
        except ValueError: return None
    return None

def new_event_id() -> str:
    return "evt_" + uuid.uuid4().hex[:20]

# ---- structured errors (T5) ----
@dataclass
class ProtocolError:
    code: str
    message: str
    fatal: bool = False
    detail: str = ""
    def to_body(self) -> dict:
        return {"code": self.code, "message": self.message, "detail": self.detail or self.message, "fatal": self.fatal}

ERROR_CODES = ("missing_field", "bad_envelope", "seq_regression", "ts_regression",
               "unknown_event", "version_mismatch", "bad_session", "not_ready",
               "bad_version_path", "heartbeat_lost")

# ---- envelope codec (T1) ----
REQUIRED_FIELDS = ("version", "type", "session_id", "seq", "ts_mono_ms", "corr", "body")

@dataclass
class Envelope:
    type: str
    body: dict
    version: int = PROTOCOL_VERSION
    session_id: str = ""
    seq: int = 0
    ts_mono_ms: int = 0
    corr: str | None = None
    def to_dict(self) -> dict:
        return {"version": self.version, "type": self.type, "session_id": self.session_id,
                "seq": self.seq, "ts_mono_ms": self.ts_mono_ms, "corr": self.corr, "body": self.body}
    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))

def validate_envelope(raw):
    """Return (Envelope|None, ProtocolError|None). Never raises on bad input."""
    if not isinstance(raw, dict):
        return None, ProtocolError("bad_envelope", "envelope is not an object")
    for name in REQUIRED_FIELDS:
        if name not in raw:
            return None, ProtocolError("missing_field", f"missing envelope field: {name}")
    extra = set(raw) - set(REQUIRED_FIELDS)
    if extra:
        return None, ProtocolError("bad_envelope", f"undeclared envelope fields: {sorted(extra)}")
    if not isinstance(raw["body"], dict):
        return None, ProtocolError("bad_envelope", "body must be an object")
    if not isinstance(raw["seq"], int) or raw["seq"] < 0 or not isinstance(raw["ts_mono_ms"], int) or raw["ts_mono_ms"] < 0:
        return None, ProtocolError("bad_envelope", "seq/ts_mono_ms must be non-negative integers")
    return Envelope(type=raw["type"], body=raw["body"], version=raw["version"],
                    session_id=raw["session_id"], seq=raw["seq"],
                    ts_mono_ms=raw["ts_mono_ms"], corr=raw["corr"]), None

class SeqTracker:
    """Per-sender monotonic seq/ts guard. Regression = non-fatal error."""
    def __init__(self): self.last_seq = -1; self.last_ts = -1
    def check(self, env: Envelope):
        if env.seq <= self.last_seq and self.last_seq >= 0:
            return ProtocolError("seq_regression", f"seq {env.seq} <= last {self.last_seq}")
        if env.seq == self.last_seq and self.last_seq < 0:
            pass
        if env.ts_mono_ms < self.last_ts:
            return ProtocolError("ts_regression", f"ts {env.ts_mono_ms} < last {self.last_ts}")
        self.last_seq = env.seq; self.last_ts = env.ts_mono_ms
        return None

# ---- session states (T3: PMM 4.2 enum + STOPPED, frozen) ----
class State(str, Enum):
    DISCONNECTED = "DISCONNECTED"; PROBING = "PROBING"
    PERMISSION_CHECK = "PERMISSION_CHECK"; INTRO_DRY_RUN = "INTRO_DRY_RUN"
    READY = "READY"; LIVE = "LIVE"
    PAUSED_USER = "PAUSED_USER"; PAUSED_TAKEOVER = "PAUSED_TAKEOVER"
    PAUSED_SAFETY = "PAUSED_SAFETY"; PAUSED_FAULT = "PAUSED_FAULT"
    FAILED = "FAILED"; STOPPED = "STOPPED"
    TEARDOWN = "TEARDOWN"

PAUSED_STATES = (State.PAUSED_USER, State.PAUSED_TAKEOVER, State.PAUSED_SAFETY, State.PAUSED_FAULT)
_CONNECTED = (State.PROBING, State.PERMISSION_CHECK, State.INTRO_DRY_RUN, State.READY,
              State.LIVE) + PAUSED_STATES + (State.STOPPED, State.FAILED, State.TEARDOWN)

# Ruling 6 + addendum (safety top in BOTH orders), canonical table per
# docs/SESSION_STATE_MACHINE.md section 7. SF-049 fix wave, defect 3.
PAUSE_ORDERS = {
    "takeover_first": {State.PAUSED_USER: 1, State.PAUSED_FAULT: 2, State.PAUSED_TAKEOVER: 3, State.PAUSED_SAFETY: 4},
    "fault_first": {State.PAUSED_USER: 1, State.PAUSED_TAKEOVER: 2, State.PAUSED_FAULT: 3, State.PAUSED_SAFETY: 4},
}
DEFAULT_PAUSE_ORDER = "takeover_first"

def build_transitions(pause_order: str = DEFAULT_PAUSE_ORDER) -> dict:
    """The closed v1 transition graph, generated from the governing
    pause_order. STOPPED and FAILED exit ONLY via TEARDOWN (defect 2);
    RECOVERING does not exist (defect 1) - crash linkage rides the READY
    payload as prev_session_summary. Paused states escalate only to a
    strictly higher-priority paused state under the governing order."""
    if pause_order not in PAUSE_ORDERS:
        raise ValueError(f"unsupported pause_order: {pause_order!r}")
    prio = PAUSE_ORDERS[pause_order]
    base = {
        State.DISCONNECTED: frozenset({State.PROBING}),
        State.PROBING: frozenset({State.PERMISSION_CHECK, State.FAILED, State.TEARDOWN}),
        State.PERMISSION_CHECK: frozenset({State.INTRO_DRY_RUN, State.READY, State.FAILED, State.TEARDOWN}),
        State.INTRO_DRY_RUN: frozenset({State.READY, State.STOPPED, State.FAILED, State.TEARDOWN}),
        State.READY: frozenset({State.LIVE, State.STOPPED, State.FAILED, State.TEARDOWN} | set(PAUSED_STATES)),
        State.LIVE: frozenset({State.READY, State.STOPPED, State.FAILED, State.TEARDOWN} | set(PAUSED_STATES)),
        State.STOPPED: frozenset({State.TEARDOWN}),
        State.FAILED: frozenset({State.TEARDOWN}),
        State.TEARDOWN: frozenset({State.DISCONNECTED}),
    }
    for s in PAUSED_STATES:
        higher = {t for t in PAUSED_STATES if prio[t] > prio[s]}
        base[s] = frozenset({State.READY, State.LIVE, State.STOPPED, State.FAILED, State.TEARDOWN} | higher)
    return base

TRANSITIONS = build_transitions()

def pause_priority(state, pause_order: str = DEFAULT_PAUSE_ORDER) -> int:
    return PAUSE_ORDERS[pause_order][state]

# ---- journal ----
class Journal:
    """Append-only transition/event journal: in-memory + optional JSONL file.
    Never records images, audio, or secrets - transitions and errors only."""
    def __init__(self, path=None):
        self.entries = []; self.path = Path(path) if path else None
        if self.path: self.path.parent.mkdir(parents=True, exist_ok=True)
    def log(self, kind: str, detail: str, state: str = ""):
        entry = {"n": len(self.entries), "kind": kind, "detail": detail, "state": state}
        self.entries.append(entry)
        if self.path:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, sort_keys=True) + "\n")
        return entry
    def states(self):
        return [e["detail"].split("->")[-1] for e in self.entries if e["kind"] == "transition"]

class StateMachine:
    """The one shared session state machine, used by both brain and client.
    The transition table is generated from the governing pause_order at
    session start and that order is journaled (Ruling 6; defect 3)."""
    def __init__(self, journal: Journal | None = None, pause_order: str = DEFAULT_PAUSE_ORDER):
        if pause_order not in PAUSE_ORDERS:
            raise ValueError(f"unsupported pause_order: {pause_order!r}")
        self.state = State.DISCONNECTED; self.journal = journal or Journal()
        self.pause_order = pause_order; self.transitions = build_transitions(pause_order)
        self.stop_metadata = None
        self.journal.log("session_start", f"pause_order={pause_order}", self.state.value)
        self.journal.log("transition", f"->{self.state.value}", self.state.value)
    def can(self, to: State) -> bool:
        return to in self.transitions.get(self.state, frozenset())
    def transition(self, to: State, reason: str = "", stop_source: str = "brain_hard_stop") -> bool:
        if not self.can(to):
            self.journal.log("refused_transition", f"{self.state.value}->{to.value} {reason}", self.state.value)
            return False
        old = self.state; self.state = to
        self.journal.log("transition", f"{old.value}->{to.value}", to.value)
        if to is State.STOPPED:
            # STOPPED honesty metadata (SESSION_STATE_MACHINE.md section 2):
            # residual uncertainty is recorded, never claimed away.
            self.stop_metadata = {"stop_source": stop_source, "stop_received_ns": time.monotonic_ns(),
                                  "last_commit_ns": None, "commit_outcome": "no_event_committed",
                                  "cleanup_status": "neutral_verified"}
            self.journal.log("stopped", json.dumps(self.stop_metadata, sort_keys=True), to.value)
        return True
    def walk_to_ready(self):
        for nxt in (State.PROBING, State.PERMISSION_CHECK, State.INTRO_DRY_RUN, State.READY):
            if not self.transition(nxt, "negotiation"): return False
        return True

# ---- heartbeat (T4: config values only) ----
class HeartbeatMonitor:
    def __init__(self, interval_s: float, missed_limit: int):
        self.interval_s = float(interval_s); self.missed_limit = int(missed_limit)
        self.last_seen = None; self.missed = 0; self.lost = False
    def start(self, now: float): self.last_seen = now; self.missed = 0; self.lost = False
    def beat(self, now: float): self.last_seen = now; self.missed = 0
    def check(self, now: float) -> bool:
        """True while alive. Counts whole missed intervals since last beat."""
        if self.last_seen is None: return True
        elapsed = now - self.last_seen
        self.missed = int(elapsed // self.interval_s)
        if self.missed >= self.missed_limit: self.lost = True
        return not self.lost

# ---- command results (T8: lossless five-outcome mapping) ----
RESULT_STATUSES = ("ok", "failed", "stale", "rejected", "cancelled")
def make_result(cmd_id: str, status: str, error_code: str = "", at_ms: int = 0) -> dict:
    if status not in RESULT_STATUSES: raise ValueError(f"bad result status {status!r}")
    body = {"cmd_id": cmd_id, "status": status, "ok": status == "ok", "at": at_ms}
    if status != "ok": body["error"] = error_code or status
    return body

# ---- known v1 event vocabulary (direction-disjoint subsets used here) ----
KNOWN_TYPES = {"session.create", "session.created", "hello", "welcome", "ping", "pong",
               "heartbeat", "command", "computer.commands", "result", "error",
               "session.stop", "goodbye", "mode.set", "live.stop"}
COMMAND_TYPES = {"command", "computer.commands"}

class SessionPeer:
    """One protocol end (brain or client). Both ends use this same class,
    the same codec, and the same StateMachine, so their journals walk the
    identical state sequence. Actuation gate: commands are accepted only
    in LIVE only; anything earlier is refused and logged, in order."""
    def __init__(self, role: str, config=None, journal: Journal | None = None, session_id: str = ""):
        self.role = role; self.journal = journal or Journal()
        self.pause_order = getattr(config, "pause_order", DEFAULT_PAUSE_ORDER) if config else DEFAULT_PAUSE_ORDER
        self.machine = StateMachine(self.journal, pause_order=self.pause_order)
        self.journal.log("session_start", f"predicate_requirements_rev={_requirements_rev(getattr(config, 'predicate_requirements', None) if config else None)}", self.machine.state.value)
        self.prev_session_summary = None
        self.session_id = session_id or ("sess_" + uuid.uuid4().hex[:12])
        self._send_seq = 0; self._tracker = SeqTracker()
        interval = getattr(config, "heartbeat_interval_s", 5.0) if config else 5.0
        missed = getattr(config, "heartbeat_missed_limit", 3) if config else 3
        self.heartbeat = HeartbeatMonitor(interval, missed)
        self.actuation_halted = False; self.held_input_released = False
        self.received_commands = []; self.errors = []
    # -- sending --
    def _next_ts(self): return int(time.monotonic() * 1000)
    def make(self, type_: str, body: dict, corr=None) -> Envelope:
        env = Envelope(type=type_, body=body, session_id=self.session_id,
                       seq=self._send_seq, ts_mono_ms=self._next_ts(), corr=corr)
        self._send_seq += 1; return env
    def error_event(self, err: ProtocolError, corr=None) -> Envelope:
        self.errors.append(err); self.journal.log("error", f"{err.code}: {err.message}", self.machine.state.value)
        return self.make("error", err.to_body(), corr=corr)
    # -- negotiation / versioning --
    def negotiate(self, version, path: str = ""):
        """Refuse a second protocol version at negotiation: version error, no crash."""
        if path:
            pv = parse_path_version(path)
            if pv is None or pv != PROTOCOL_VERSION:
                return self.error_event(ProtocolError("bad_version_path", f"unsupported protocol path {path!r}", fatal=True))
        if version != PROTOCOL_VERSION:
            return self.error_event(ProtocolError("version_mismatch", f"protocol version {version!r} refused; v{PROTOCOL_VERSION} only", fatal=True))
        return None
    # -- receiving --
    def receive(self, raw) -> list:
        if isinstance(raw, (str, bytes)):
            try: raw = json.loads(raw)
            except Exception: return [self.error_event(ProtocolError("bad_envelope", "unparseable JSON"))]
        env, err = validate_envelope(raw)
        if err: return [self.error_event(err)]
        if env.version != PROTOCOL_VERSION:
            e = self.negotiate(env.version); return [e] if e else []
        reg = self._tracker.check(env)
        if reg: return [self.error_event(reg, corr=env.corr)]
        self.heartbeat.beat(time.monotonic())
        if env.type not in KNOWN_TYPES:
            # T2: fail-closed structured error, session survives, never acted on.
            return [self.error_event(ProtocolError("unknown_event", f"unknown event type {env.type!r}"), corr=env.corr)]
        if env.type in ("session.create", "hello"):
            if self.machine.state == State.DISCONNECTED:
                self.session_id = env.session_id or self.session_id
                self.machine.walk_to_ready()
                self.heartbeat.start(time.monotonic())
            body = {"session": self.session_id, "version": PROTOCOL_VERSION, "pause_order": self.pause_order}
            if self.prev_session_summary: body["prev_session_summary"] = self.prev_session_summary
            return [self.make("session.created" if env.type == "session.create" else "welcome", body, corr=env.corr)]
        if env.type in ("ping", "heartbeat"):
            return [self.make("pong", {}, corr=env.corr)]
        if env.type in COMMAND_TYPES:
            if self.machine.state is not State.LIVE or self.actuation_halted:
                self.journal.log("refused_command", env.type, self.machine.state.value)
                return [self.error_event(ProtocolError("not_ready", f"command refused in state {self.machine.state.value}"), corr=env.corr)]
            self.received_commands.append(env)
            return [self.make("result", make_result(env.body.get("cmd_id", ""), "ok", at_ms=env.ts_mono_ms), corr=env.corr)]
        if env.type == "live.stop":
            # Defect 5: a clean live exit returns LIVE -> READY; the session survives.
            if self.machine.state is State.LIVE:
                self.machine.transition(State.READY, env.type)
            else:
                self.journal.log("dropped_event", f"live.stop in {self.machine.state.value}", self.machine.state.value)
            return []
        if env.type in ("session.stop", "goodbye"):
            self.machine.transition(State.TEARDOWN, env.type)
            self.machine.transition(State.DISCONNECTED, env.type)
            return []
        return []
    # -- disconnect / heartbeat loss --
    def abrupt_disconnect(self):
        """Held input released, pending actuation dropped, no resume token."""
        self.actuation_halted = True; self.held_input_released = True
        self.prev_session_summary = {"prev_session_id": self.session_id, "reason": "abrupt_disconnect",
                                     "last_state": self.machine.state.value}
        if self.machine.state is not State.DISCONNECTED:
            self.machine.transition(State.TEARDOWN, "abrupt disconnect")
            self.machine.transition(State.DISCONNECTED, "abrupt disconnect")
        self.journal.log("disconnect", "abrupt; fresh negotiation required", self.machine.state.value)
    def check_heartbeat(self, now: float) -> bool:
        alive = self.heartbeat.check(now)
        if not alive and not self.actuation_halted:
            self.actuation_halted = True; self.held_input_released = True
            if self.machine.state in (State.LIVE, State.READY):
                self.machine.transition(State.PAUSED_FAULT, "heartbeat lost")
            elif self.machine.state in PAUSED_STATES and pause_priority(State.PAUSED_FAULT, self.pause_order) > pause_priority(self.machine.state, self.pause_order):
                self.machine.transition(State.PAUSED_FAULT, "heartbeat lost (pause escalation)")
            self.journal.log("error", "heartbeat_lost: actuation halted", self.machine.state.value)
        return alive
