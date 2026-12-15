"""SnowFall command dispatch: closed verbs, staleness, idempotency (SF-006).
Clean-room, original code. Builds on SF-002 envelope/journal/T8 results,
SF-004 frame seq + geometry_version, SF-005 snapshot registry.

A command carries cmd_id, task_id, the frame (seq + geometry_version +
optional frame timestamp) and optionally the snapshot/element it is based
on, a risk level, and exactly one verb from the CLOSED set:
    move, click, drag, scroll, key, type, activate, wait, annotate, say, done
`activate` is an accessibility action and is preferred over coordinates;
`wait`, `annotate` and `say` post no input; `done` ends the task.
An invented verb is rejected (bad_command), never improvised.

Wire form (SPEC 6.1): a `computer.commands` batch of WireCommands
{cmd_id, line, frame_seq?, target?, element?, mode?} - one line, one
command; the verb is the line's first token and the rest of the line is
carried opaquely as arguments. A batch with any command missing cmd_id
or line is invalid IN FULL: nothing executes, the failure travels on the
protocol error channel (SPEC 6.3), never as partial per-command results.
A per-command `mode` override may only LOWER the session mode on the
mode ladder; an override that would raise it is rejected.

Ordering: commands execute strictly in sequence order through the ONE
single dispatcher - a batch is sorted by its sequence numbers before
execution, and the recorded result order is that execution order.
Idempotency: a repeated cmd_id returns the cached result verbatim and
does not execute again (across batches too, for the dispatcher's life).
Commands after `done` (same task) are skipped and reported, never run.

Staleness (the gradeable predicate; nothing else makes a command stale):
  - frame_seq differs from the dispatcher's current (newest) frame seq;
  - geometry_version differs from the current geometry version
    (the window was resized since the command was planned);
  - the command's target binding differs from the current binding
    (the window was re-targeted);
  - the element id resolves stale in the SF-005 SnapshotRegistry
    (superseded snapshot, guessed or out-of-range id);
  - the frame's age exceeds the configured freshness window, when a
    window is configured and the command carries a frame timestamp.
A stale command produces NO input and a `stale` result (stale_target).

Results (T8): the five outcomes ok/failed/stale/rejected/cancelled are
preserved in `status`; `ok` is the boolean projection. Results carry
`observed.via`: ax-press (accessibility action), hid-events (pointer /
keyboard class), dry-run (assessed, no input posted), or none
(non-input verbs). Mode posture (SPEC 6.2/7.1): in dry-run, input verbs
are assessed and recorded with via=dry-run and post NO input; in guide,
input verbs are refused (rejected) - guide never acts; annotate/say/
wait/done are non-input and allowed in every mode.

This slice's dispatcher RECORDS each executed command to the client
interface (the executions list / recorder callback). Real OS input
injection is Wave 4; nothing here claims injection proof.

Journal discipline: the journal and the execution records NEVER contain
typed text or any argument payload - a `type` command is recorded as
verb + target + text length only, so a password typed into a secure
target (SF-005: secure fields are never even listed) cannot leak
through dispatch bookkeeping.
"""
from __future__ import annotations
import copy, time
from dataclasses import dataclass, field
from snowfall.protocol.core import Journal, ProtocolError, make_result

VERBS = ("move", "click", "drag", "scroll", "key", "type", "activate",
         "wait", "annotate", "say", "done")
VERB_SET = frozenset(VERBS)
INPUT_VERBS = frozenset(("move", "click", "drag", "scroll", "key", "type", "activate"))
COORD_VERBS = frozenset(("move", "click", "drag", "scroll"))
NON_INPUT_VERBS = frozenset(("wait", "annotate", "say", "done"))
RISK_LEVELS = ("low", "medium", "high")
MODE_RANK = {"dry-run": 0, "guide": 1, "background": 2, "drive": 3, "game": 3}
ERROR_CODES = ("stale_target", "no_target_app", "bad_command")

def mode_rank(mode: str) -> int:
    return MODE_RANK.get(str(mode).strip().lower(), -1)

@dataclass
class Command:
    cmd_id: str; verb: str; task_id: str = ""; seq: int = 0
    frame_seq: object = None; geometry_version: object = None
    frame_ts_s: object = None; frame_age_ms: object = None
    snapshot_id: str = ""; element: str = ""
    target: object = None; target_id: str = ""
    mode: str = ""; risk: str = "low"; line: str = ""; args: str = ""
    text_len: int = 0
    @property
    def effective_target_id(self) -> str:
        if self.target_id: return self.target_id
        if isinstance(self.target, dict): return str(self.target.get("app", "") or self.target.get("target_id", ""))
        return ""

def parse_line(line: str):
    """Split a wire line into (verb, args). One line, one command."""
    text = (line or "").strip()
    if not text: return "", ""
    parts = text.split(None, 1)
    return parts[0].strip().lower(), (parts[1] if len(parts) > 1 else "")

def command_from_wire(wire: dict, task_id: str = "", seq: int = 0) -> Command:
    verb, args = parse_line(str(wire.get("line", "")))
    target = wire.get("target")
    element = wire.get("element", "")
    element_id = ""
    if isinstance(element, dict):
        tid = element.get("table_id", ""); n = element.get("n", "")
        element_id = f"{tid}:{n}" if tid != "" else ""
    elif element:
        element_id = str(element)
    return Command(cmd_id=str(wire.get("cmd_id", "")), verb=verb,
                   task_id=str(wire.get("task_id", task_id)),
                   seq=int(wire.get("seq", seq)),
                   frame_seq=wire.get("frame_seq"), geometry_version=wire.get("geometry_version"),
                   frame_ts_s=wire.get("frame_ts_s"), frame_age_ms=wire.get("frame_age_ms"),
                   element=element_id, target=target,
                   target_id=str(wire.get("target_id", "")),
                   mode=str(wire.get("mode", "")), risk=str(wire.get("risk", "low")),
                   line=str(wire.get("line", "")), args=args,
                   text_len=len(args) if verb == "type" else 0)

def command_from_dict(d: dict, seq: int = 0) -> Command:
    verb = str(d.get("verb", "")).strip().lower()
    text = str(d.get("text", ""))
    return Command(cmd_id=str(d.get("cmd_id", "")), verb=verb,
                   task_id=str(d.get("task_id", "")), seq=int(d.get("seq", seq)),
                   frame_seq=d.get("frame_seq"), geometry_version=d.get("geometry_version"),
                   frame_ts_s=d.get("frame_ts_s"), frame_age_ms=d.get("frame_age_ms"),
                   snapshot_id=str(d.get("snapshot_id", "")), element=str(d.get("element", "")),
                   target=d.get("target"), target_id=str(d.get("target_id", "")),
                   mode=str(d.get("mode", "")), risk=str(d.get("risk", "low")),
                   line=str(d.get("line", "")), args=str(d.get("args", "")),
                   text_len=(len(text) if verb == "type" else int(d.get("text_len", 0))))

@dataclass
class BatchOutcome:
    results: list = field(default_factory=list)
    error: object = None  # ProtocolError when the batch is invalid in full
    @property
    def ok(self) -> bool:
        return self.error is None

class CommandDispatcher:
    """The single dispatcher. Every command - structured or wire -
    flows through dispatch_batch in strict sequence order. `recorder`
    is the client interface: a callable taking one execution record
    dict; executions are also kept on self.executions. Records never
    carry typed text or argument payloads."""
    def __init__(self, config=None, journal=None, snapshots=None, recorder=None,
                 session_mode: str = "", freshness_window_ms=None):
        self.journal = journal or Journal()
        self.snapshots = snapshots
        self.recorder = recorder
        mode = session_mode or (getattr(config, "mode", "") if config else "") or "dry-run"
        self.session_mode = str(mode).strip().lower()
        if freshness_window_ms is None and config is not None:
            freshness_window_ms = getattr(config, "command_freshness_window_ms", None)
        # A window of 0/None means NO age window configured: staleness is
        # then judged by seq/geometry/target/snapshot only.
        self.freshness_window_ms = float(freshness_window_ms) if freshness_window_ms else None
        self.current_frame_seq = None; self.current_geometry_version = None
        self.current_target_id = ""
        self.cache: dict = {}
        self.executions: list = []
        self.done_tasks: set = set()
        self._clock_ms = 0
    # -- world state the dispatcher judges staleness against --
    def note_frame(self, frame_seq, geometry_version=None, target_id: str = ""):
        self.current_frame_seq = frame_seq
        if geometry_version is not None: self.current_geometry_version = geometry_version
        if target_id: self.current_target_id = target_id
        self.journal.log("cmd_frame", f"frame_seq={frame_seq} geom_v={self.current_geometry_version} target={self.current_target_id}")
    def note_retarget(self, target_id: str):
        self.current_target_id = target_id
        self.journal.log("cmd_retarget", f"target={target_id}")
    # -- internals --
    def _at(self) -> int:
        self._clock_ms += 1; return self._clock_ms
    def _result(self, cmd: Command, status: str, error_code: str = "", via: str = "", skipped: bool = False) -> dict:
        body = make_result(cmd.cmd_id, status, error_code, at_ms=self._at())
        observed = {"via": via} if via else {}
        if cmd.verb == "activate" and status == "ok": observed["element"] = cmd.element
        if observed: body["observed"] = observed
        if skipped: body["skipped"] = True
        return body
    def _record(self, cmd: Command, via: str, effective_mode: str):
        record = {"cmd_id": cmd.cmd_id, "task_id": cmd.task_id, "verb": cmd.verb,
                  "seq": cmd.seq, "frame_seq": cmd.frame_seq, "element": cmd.element,
                  "target": cmd.target if cmd.verb != "type" else None,
                  "via": via, "mode": effective_mode, "risk": cmd.risk,
                  "text_len": cmd.text_len if cmd.verb == "type" else 0,
                  "posted_input": via in ("hid-events", "ax-press")}
        self.executions.append(record)
        if self.recorder is not None: self.recorder(record)
        self.journal.log("cmd_executed", f"cmd_id={cmd.cmd_id} verb={cmd.verb} via={via} mode={effective_mode} text_len={record['text_len']}")
        return record
    def _stale_reason(self, cmd: Command):
        if cmd.frame_seq is not None and self.current_frame_seq is not None and cmd.frame_seq != self.current_frame_seq:
            return "superseded-frame"
        if cmd.geometry_version is not None and self.current_geometry_version is not None and cmd.geometry_version != self.current_geometry_version:
            return "resized-geometry"
        tid = cmd.effective_target_id
        if tid and self.current_target_id and tid != self.current_target_id:
            return "retargeted-window"
        if cmd.frame_age_ms is not None and self.freshness_window_ms is not None and float(cmd.frame_age_ms) > float(self.freshness_window_ms):
            return "frame-age-window"
        if cmd.frame_ts_s is not None and self.freshness_window_ms is not None:
            age_ms = (time.monotonic() - float(cmd.frame_ts_s)) * 1000.0
            if age_ms > float(self.freshness_window_ms): return "frame-age-window"
        return ""
    def _execute_one(self, cmd: Command) -> dict:
        # Idempotency first: a known cmd_id never executes twice.
        if cmd.cmd_id in self.cache:
            self.journal.log("cmd_duplicate", f"cmd_id={cmd.cmd_id} cached result returned, no re-execution")
            return copy.deepcopy(self.cache[cmd.cmd_id])
        if cmd.task_id and cmd.task_id in self.done_tasks:
            res = self._result(cmd, "cancelled", "skipped_after_done", skipped=True)
            self.journal.log("cmd_skipped", f"cmd_id={cmd.cmd_id} after done task={cmd.task_id}")
            self.cache[cmd.cmd_id] = copy.deepcopy(res); return res
        if not cmd.cmd_id or cmd.verb not in VERB_SET:
            res = self._result(cmd, "rejected", "bad_command")
            self.journal.log("cmd_rejected", f"cmd_id={cmd.cmd_id} verb={cmd.verb!r} reason=closed-verb-set")
            if cmd.cmd_id: self.cache[cmd.cmd_id] = copy.deepcopy(res)
            return res
        if cmd.risk not in RISK_LEVELS:
            res = self._result(cmd, "rejected", "bad_command")
            self.journal.log("cmd_rejected", f"cmd_id={cmd.cmd_id} reason=bad-risk {cmd.risk!r}")
            self.cache[cmd.cmd_id] = copy.deepcopy(res); return res
        effective_mode = self.session_mode
        if cmd.mode:
            want = cmd.mode.strip().lower()
            if mode_rank(want) < 0 or mode_rank(want) > mode_rank(self.session_mode):
                res = self._result(cmd, "rejected", "bad_command")
                self.journal.log("cmd_rejected", f"cmd_id={cmd.cmd_id} reason=mode-override-raises {want!r} over {self.session_mode!r}")
                self.cache[cmd.cmd_id] = copy.deepcopy(res); return res
            effective_mode = want
        stale = self._stale_reason(cmd)
        if stale:
            res = self._result(cmd, "stale", "stale_target")
            self.journal.log("cmd_stale", f"cmd_id={cmd.cmd_id} verb={cmd.verb} reason={stale} no-input")
            self.cache[cmd.cmd_id] = copy.deepcopy(res); return res
        element_obj = None
        if cmd.element:
            if self.snapshots is None:
                res = self._result(cmd, "stale", "stale_target")
                self.cache[cmd.cmd_id] = copy.deepcopy(res); return res
            element_obj, stale_res = self.snapshots.resolve(cmd.element, cmd.cmd_id)
            if stale_res is not None:
                stale_res.setdefault("observed", {"via": "none"})
                self.journal.log("cmd_stale", f"cmd_id={cmd.cmd_id} reason=superseded-snapshot no-input")
                self.cache[cmd.cmd_id] = copy.deepcopy(stale_res); return stale_res
        if cmd.verb in COORD_VERBS and not cmd.element:
            t = cmd.target
            if not (isinstance(t, dict) and "x" in t and "y" in t):
                res = self._result(cmd, "failed", "no_target_app")
                self.journal.log("cmd_failed", f"cmd_id={cmd.cmd_id} verb={cmd.verb} reason=no-target")
                self.cache[cmd.cmd_id] = copy.deepcopy(res); return res
        if cmd.verb == "activate" and not cmd.element:
            res = self._result(cmd, "failed", "no_target_app")
            self.journal.log("cmd_failed", f"cmd_id={cmd.cmd_id} verb=activate reason=no-element")
            self.cache[cmd.cmd_id] = copy.deepcopy(res); return res
        if cmd.verb in INPUT_VERBS and effective_mode == "guide":
            res = self._result(cmd, "rejected", "bad_command")
            self.journal.log("cmd_rejected", f"cmd_id={cmd.cmd_id} verb={cmd.verb} reason=guide-never-acts")
            self.cache[cmd.cmd_id] = copy.deepcopy(res); return res
        if cmd.verb in NON_INPUT_VERBS:
            via = "none"
        elif effective_mode == "dry-run":
            via = "dry-run"
        elif cmd.verb == "activate":
            via = "ax-press"
        else:
            via = "hid-events"
        self._record(cmd, via, effective_mode)
        if cmd.verb == "done" and cmd.task_id: self.done_tasks.add(cmd.task_id)
        res = self._result(cmd, "ok", via=via)
        self.cache[cmd.cmd_id] = copy.deepcopy(res); return res
    # -- public dispatch --
    def dispatch(self, cmd: Command) -> dict:
        return self.dispatch_batch([cmd]).results[0]
    def dispatch_batch(self, commands) -> BatchOutcome:
        cmds = list(commands)
        for c in cmds:
            if not getattr(c, "cmd_id", ""):
                err = ProtocolError("bad_command", "batch command missing cmd_id; batch invalid in full, nothing executed")
                self.journal.log("cmd_batch_invalid", err.message); return BatchOutcome([], err)
        ordered = sorted(cmds, key=lambda c: c.seq)
        return BatchOutcome([self._execute_one(c) for c in ordered], None)
    def dispatch_wire_batch(self, body: dict) -> BatchOutcome:
        """SPEC 6.1 batch: {task_id?, commands:[WireCommand,...]}.
        Missing cmd_id/line anywhere invalidates the batch IN FULL."""
        wires = body.get("commands", []) if isinstance(body, dict) else []
        task_id = str(body.get("task_id", "")) if isinstance(body, dict) else ""
        for w in wires:
            if not isinstance(w, dict) or not w.get("cmd_id") or not w.get("line"):
                err = ProtocolError("bad_command", "wire batch command missing cmd_id or line; batch invalid in full, nothing executed")
                self.journal.log("cmd_batch_invalid", err.message); return BatchOutcome([], err)
        cmds = [command_from_wire(w, task_id=task_id, seq=i) for i, w in enumerate(wires)]
        return self.dispatch_batch(cmds)
