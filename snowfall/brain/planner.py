"""SnowFall planner loop: streamed plans as first-class objects (SF-013).
Clean-room, original code. Two lanes:
 - planner lane: works from streaming inputs (change-gated frame events
   from SF-004 and transcript events whose partials are PROVISIONAL until
   they settle/finalise) and emits a plan as a typed, inspectable object.
 - dispatch: each complete plan line is parsed, gate-checked and
   dispatched immediately; at most one action in flight per target window.

Plan object (the SAME object is consumed by the UI view, dry-run, the
replay log, MCP and the executor - identity, not copies):
  plan_id, task_id, base_frame_seq, base_frame_ts_s (monotonic), intent
  text, speculative flag, and steps. Each PlanStep carries a command in
  the one-command-per-line grammar (SF-006 closed verb set), a target
  window, a precondition, an expected outcome, a timeout and a risk level.

Line grammar (one line, one step):
  <verb> [args...] | target=<window> [| pre=<text>] [| expect=<text>]
                     [| timeout=<seconds>] [| risk=<low|medium|high>]
  args may carry x=<int> y=<int> (coordinate target) or element=<id>.
A malformed line (empty, unknown verb, missing target, bad timeout/risk)
is rejected and logged WITHOUT discarding well-formed steps around it.

Gate: when a Gatekeeper (SF-009, rulebook SF-010, confirmations SF-011)
is bound, every step is proposed through it first (providers/plans
propose, Hugr Gate decides); a confirm verdict holds the step as
confirm_pending until approve_step() runs the SF-009 confirm path.
With no gatekeeper bound the step goes straight to the SF-006 dispatcher
(the SF-007 fake-harness posture); production wiring binds a gate.

Freshness: SF-006's machinery and config ONLY - the dispatcher judges
seq/geometry/retarget/snapshot staleness, and the age bound is the
configured command_freshness_window_ms (SF-006 [commands] config;
250 ms desktop / 100 ms Game are profile values of that same setting,
per the fellowship freshness doctrine: temporal/spatial/semantic/
authorization freshness is contextual). A plan whose base frame is
past the bound or superseded is HELD (steps not dispatched) until
revalidate() re-grounds it on a fresh frame or replan() replaces it.

Interruption: interrupt() discards every undispatched step, records the
interruption against the plan, and no queued step executes afterwards.

Forward dependency (recorded, not built here): SF-015's verification
ladder consumes dispatched-step outcomes from this same plan object.
"""
from __future__ import annotations
import threading, time, uuid
from dataclasses import dataclass, field
from snowfall.protocol.commands import VERB_SET, Command, parse_line
from snowfall.protocol.core import Journal

def _new_id(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:12]}"

@dataclass
class PlanStep:
    step_id: str; command_line: str; verb: str = ""; args: str = ""
    target_window: str = ""; precondition: str = ""; expected: str = ""
    timeout_s: float = 30.0; risk: str = "low"
    status: str = "pending"  # pending|held_stale|confirm_pending|dispatched|rejected|discarded
    result: object = None; dispatched_at: object = None; seq: int = 0
    coord: object = None; element: str = ""
    def to_record(self):
        return {"step_id": self.step_id, "command": self.command_line, "verb": self.verb,
                "target": self.target_window, "precondition": self.precondition,
                "expected": self.expected, "timeout_s": self.timeout_s, "risk": self.risk,
                "status": self.status, "result_status": (self.result or {}).get("status") if isinstance(self.result, dict) else None}

@dataclass
class Plan:
    plan_id: str; task_id: str; intent_text: str = ""
    base_frame_seq: object = None; base_frame_ts_s: object = None
    geometry_version: object = None; speculative: bool = False
    steps: list = field(default_factory=list)
    status: str = "open"  # open|interrupted|completed
    interruption: object = None
    created_at: float = field(default_factory=time.monotonic)
    def to_record(self):
        return {"plan_id": self.plan_id, "task_id": self.task_id, "intent": self.intent_text,
                "base_frame_seq": self.base_frame_seq, "speculative": self.speculative,
                "status": self.status, "interruption": self.interruption,
                "steps": [s.to_record() for s in self.steps]}

def parse_plan_line(line, seq=0):
    """Parse one streamed plan line -> PlanStep, or raise ValueError."""
    raw = (line or "").strip()
    if not raw: raise ValueError("empty line")
    parts = [p.strip() for p in raw.split("|")]
    verb, args = parse_line(parts[0])
    if verb not in VERB_SET: raise ValueError(f"unknown verb {verb!r}")
    meta = {}
    for seg in parts[1:]:
        if "=" not in seg: raise ValueError(f"bad segment {seg!r}")
        k, v = seg.split("=", 1); meta[k.strip().lower()] = v.strip()
    target = meta.get("target", "")
    if not target: raise ValueError("missing target")
    timeout_s = 30.0
    if "timeout" in meta:
        try: timeout_s = float(meta["timeout"])
        except ValueError: raise ValueError(f"bad timeout {meta['timeout']!r}")
        if timeout_s <= 0: raise ValueError("timeout must be positive")
    risk = meta.get("risk", "low").lower()
    if risk not in ("low", "medium", "high"): raise ValueError(f"bad risk {risk!r}")
    coord = None; element = ""
    toks = {}
    for tok in args.split():
        if "=" in tok:
            k, v = tok.split("=", 1); toks[k.lower()] = v
    if "x" in toks and "y" in toks:
        try: coord = {"x": int(toks["x"]), "y": int(toks["y"])}
        except ValueError: raise ValueError("bad coordinates")
    if "element" in toks: element = toks["element"]
    return PlanStep(step_id=_new_id("step"), command_line=parts[0], verb=verb, args=args,
                    target_window=target, precondition=meta.get("pre", ""),
                    expected=meta.get("expect", ""), timeout_s=timeout_s, risk=risk,
                    seq=seq, coord=coord, element=element)

class PlannerLoop:
    """Streaming planner + per-window serialised, gate-checked dispatch."""
    def __init__(self, dispatcher, gatekeeper=None, config=None, journal=None, executor_hook=None):
        self.dispatcher = dispatcher
        self.gatekeeper = gatekeeper
        self.config = config
        self.journal = journal or Journal()
        self.executor_hook = executor_hook  # called as hook(plan, step) at dispatch
        win = getattr(config, "command_freshness_window_ms", None) if config is not None else None
        if win is None and dispatcher is not None: win = getattr(dispatcher, "freshness_window_ms", None)
        self.freshness_window_ms = float(win) if win else None
        self.plans = {}
        self.events = []  # six-clock-lite run log: (kind, mono_ts, detail)
        self.rejected_lines = []
        self.current_frame_seq = None; self.current_frame_ts_s = None; self.current_geometry = None
        self._locks = {}; self._locks_guard = threading.Lock()
        self._inflight = {}; self.max_inflight = {}
        self._utterance_open = False; self._utterance_started_at = None
    # -- streaming inputs --
    def _log(self, kind, detail=""):
        ts = time.monotonic(); self.events.append({"kind": kind, "at": ts, "detail": detail})
        self.journal.log(f"planner_{kind}", str(detail)); return ts
    def feed_frame_event(self, frame_seq, geometry_version=None, ts_s=None):
        self.current_frame_seq = frame_seq; self.current_geometry = geometry_version
        self.current_frame_ts_s = float(ts_s) if ts_s is not None else time.monotonic()
        if self.dispatcher is not None: self.dispatcher.note_frame(frame_seq, geometry_version)
        self._log("frame", f"seq={frame_seq}")
    def feed_transcript_event(self, text, final=False, ts_s=None):
        ts = float(ts_s) if ts_s is not None else time.monotonic()
        if not self._utterance_open:
            self._utterance_open = True; self._utterance_started_at = ts
            self.events.append({"kind": "utterance_start", "at": ts, "detail": ""})
        self.events.append({"kind": "transcript_final" if final else "transcript_partial", "at": ts, "detail": text})
        if final:
            self._utterance_open = False
            self.events.append({"kind": "utterance_end", "at": ts, "detail": text})
        return ts
    @property
    def utterance_in_progress(self): return self._utterance_open
    # -- plan lifecycle --
    def new_plan(self, intent_text="", task_id="", speculative=False, frame_seq=None, frame_ts_s=None):
        plan = Plan(plan_id=_new_id("plan"), task_id=task_id or _new_id("task"),
                    intent_text=intent_text,
                    base_frame_seq=self.current_frame_seq if frame_seq is None else frame_seq,
                    base_frame_ts_s=self.current_frame_ts_s if frame_ts_s is None else frame_ts_s,
                    geometry_version=self.current_geometry, speculative=bool(speculative))
        self.plans[plan.plan_id] = plan
        self._log("plan_created", f"plan={plan.plan_id} speculative={plan.speculative}")
        return plan
    def get_plan(self, plan_id): return self.plans[plan_id]
    def ui_view(self, plan_id): return self.plans[plan_id]       # UI consumes the same object
    def mcp_view(self, plan_id): return self.plans[plan_id]      # MCP consumes the same object
    def replay_log(self): return [p.to_record() for p in self.plans.values()]
    # -- freshness (SF-006 machinery/config) --
    def _plan_stale_reason(self, plan):
        if plan.base_frame_seq is not None and self.current_frame_seq is not None and plan.base_frame_seq != self.current_frame_seq:
            return "superseded-frame"
        if plan.base_frame_ts_s is not None and self.freshness_window_ms is not None:
            age_ms = (time.monotonic() - float(plan.base_frame_ts_s)) * 1000.0
            if age_ms > self.freshness_window_ms: return "frame-age-window"
        return ""
    def revalidate(self, plan_id, frame_seq=None, frame_ts_s=None):
        """Re-ground a held plan on a fresh frame; held steps then dispatch."""
        plan = self.plans[plan_id]
        plan.base_frame_seq = self.current_frame_seq if frame_seq is None else frame_seq
        plan.base_frame_ts_s = time.monotonic() if frame_ts_s is None else float(frame_ts_s)
        self._log("revalidated", f"plan={plan_id} frame={plan.base_frame_seq}")
        out = []
        for step in plan.steps:
            if step.status == "held_stale":
                step.status = "pending"; out.append(self._dispatch_step(plan, step))
        return out
    def replan(self, plan_id, intent_text=""):
        old = self.plans[plan_id]
        for s in old.steps:
            if s.status in ("pending", "held_stale"): s.status = "discarded"
        old.status = "interrupted"; old.interruption = {"reason": "replanned", "at": time.monotonic(), "discarded": [s.step_id for s in old.steps if s.status == "discarded"]}
        return self.new_plan(intent_text=intent_text or old.intent_text, task_id=old.task_id, speculative=old.speculative)
    def interrupt(self, plan_id, reason="user_interrupt"):
        plan = self.plans[plan_id]
        discarded = []
        for s in plan.steps:
            if s.status in ("pending", "held_stale", "confirm_pending"): s.status = "discarded"; discarded.append(s.step_id)
        plan.status = "interrupted"
        plan.interruption = {"reason": reason, "at": time.monotonic(), "discarded": discarded}
        self._log("interrupted", f"plan={plan_id} discarded={len(discarded)}")
        return plan
    # -- streaming plan lines --
    def feed_line(self, plan_id, line):
        plan = self.plans[plan_id]
        if plan.status == "interrupted":
            self.rejected_lines.append({"plan_id": plan_id, "line": line, "reason": "plan_interrupted"})
            self._log("line_rejected", f"plan={plan_id} reason=plan_interrupted")
            return None
        try:
            step = parse_plan_line(line, seq=len(plan.steps))
        except ValueError as exc:
            self.rejected_lines.append({"plan_id": plan_id, "line": line, "reason": str(exc)})
            self._log("line_rejected", f"plan={plan_id} reason={exc}")
            return None
        plan.steps.append(step)
        self._dispatch_step(plan, step)
        return step
    def feed_lines(self, plan_id, lines):
        return [self.feed_line(plan_id, ln) for ln in lines]
    # -- dispatch: per-target serialisation + gate + SF-006 dispatcher --
    def _lock_for(self, target):
        with self._locks_guard:
            return self._locks.setdefault(target, threading.Lock())
    def _dispatch_step(self, plan, step):
        if plan.status == "interrupted": step.status = "discarded"; return step
        stale = self._plan_stale_reason(plan)
        if stale:
            step.status = "held_stale"; step.result = {"status": "stale", "reason": stale}
            self._log("step_held_stale", f"step={step.step_id} reason={stale}")
            return step
        lock = self._lock_for(step.target_window)
        with lock:
            if plan.status == "interrupted": step.status = "discarded"; return step
            self._inflight[step.target_window] = self._inflight.get(step.target_window, 0) + 1
            self.max_inflight[step.target_window] = max(self.max_inflight.get(step.target_window, 0), self._inflight[step.target_window])
            try:
                step.result = self._gate_and_dispatch(plan, step)
            finally:
                self._inflight[step.target_window] -= 1
        if step.status == "pending": step.status = "dispatched"
        return step
    def _make_command(self, plan, step):
        target = dict(step.coord) if step.coord else None
        if target is not None: target["window"] = step.target_window
        return Command(cmd_id=step.step_id, verb=step.verb, task_id=plan.task_id, seq=step.seq,
                       frame_seq=plan.base_frame_seq, geometry_version=plan.geometry_version,
                       frame_ts_s=plan.base_frame_ts_s, target=target, target_id=step.target_window,
                       element=step.element, risk=step.risk, line=step.command_line, args=step.args,
                       text_len=len(step.args) if step.verb == "type" else 0)
    def _gate_and_dispatch(self, plan, step):
        cmd = self._make_command(plan, step)
        def executor(proposal):
            if self.executor_hook is not None: self.executor_hook(plan, step)
            step.dispatched_at = time.monotonic()
            self.events.append({"kind": "step_dispatched", "at": step.dispatched_at, "detail": step.step_id})
            return self.dispatcher.dispatch(cmd) if self.dispatcher is not None else {"status": "ok"}
        if self.gatekeeper is None:
            return executor(None)
        from snowfall.brain.gate import Proposal
        payload = {"text": step.args} if step.verb == "type" else {}
        for _tok in step.args.split():
            if _tok.startswith("recipient="): payload["recipient"] = _tok.split("=", 1)[1]
            if _tok.startswith("amount="): payload["amount"] = _tok.split("=", 1)[1]
            if _tok.startswith("delete="): payload["delete"] = True  # SF-031: delete-class marker token (speculative.py convention)
        proposal = Proposal(command_id=step.step_id, verb=step.verb, task_id=plan.task_id,
                            source="planner", target={"window": step.target_window},
                            payload=payload, frame_seq=plan.base_frame_seq,
                            speculative=plan.speculative, target_window_identified=bool(step.target_window))
        step._proposal = proposal
        res = self.gatekeeper.execute_with_gate(proposal, executor, mode=(getattr(self.config, "mode", "") or "drive"))
        if isinstance(res, dict) and res.get("status") == "confirm_pending":
            step.status = "confirm_pending"; return res
        if isinstance(res, dict) and res.get("executed") and isinstance(res.get("record"), dict):
            return res["record"]
        return res
    def approve_step(self, plan_id, step_id):
        plan = self.plans[plan_id]; step = next(s for s in plan.steps if s.step_id == step_id)
        if self.gatekeeper is None or not hasattr(step, "_proposal"): return step
        if not self.gatekeeper.approve(step_id, step._proposal):
            step.status = "rejected"; step.result = {"status": "denied", "reason": "approval_failed"}; return step
        def executor(proposal):
            if self.executor_hook is not None: self.executor_hook(plan, step)
            step.dispatched_at = time.monotonic()
            return self.dispatcher.dispatch(self._make_command(plan, step)) if self.dispatcher is not None else {"status": "ok"}
        res = self.gatekeeper.confirm_and_execute(step._proposal, executor, mode=(getattr(self.config, "mode", "") or "drive"))
        step.result = res.get("record") if isinstance(res, dict) and isinstance(res.get("record"), dict) else res
        step.status = "dispatched" if isinstance(res, dict) and res.get("executed") else "rejected"
        return step
