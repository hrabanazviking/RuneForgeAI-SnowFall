"""Interruption contract: kill switch and pause model in the brain (SF-018).
Clean-room, original code. Brain side; client side lands in SF-022.
Interrupt bus: in-process pub/sub plus a Unix socket in the runtime
directory, carrying typed interrupts - level (pause | hard_stop), source
(chord | pointer | keyboard | voice | interface | cli), monotonic ts.
Shared contract for every subscriber (planner, actuator path, streamer,
audio, MCP surface): cancel current action, release everything held,
drain queue, abort current planner turn with a reason. The full cleanup
checklist is ONE shared routine (InterruptController.run_cleanup),
input-first teardown (SF-008 precedent).
Preemption pause: session survives; pause target chosen by kind and
escalated through the PAUSED_* lattice. Ruling 6: lattice is NOT
hard-coded - driven by config setting pause_order, "takeover_first"
(default) or "fault_first"; escalation only upward, lower triggers
journaled as no-ops. Hard stop: enters STOPPED, nothing injected, no
queued action runs, open gate prompt closes as denied (audited,
two-phase intent->outcome), resume token invalidated, resumption
requires a new explicit user act - never automatic.
Vince lanes: stop_epoch monotonic, never reset mid-session, resume
bumps it; per-event re-sampling before each command executes; outcomes
cancelled (drained) vs neutralised (replayed/stale, never executes) vs
injected_after_stop (unreachable by construction, audited if seen).
"""
from __future__ import annotations
import json, os, socket, threading, time, uuid
from dataclasses import dataclass, field
from pathlib import Path
from snowfall.protocol.core import Journal, State, build_transitions
from snowfall.protocol.core import PAUSE_ORDERS as CORE_PAUSE_ORDERS

LEVELS = ("pause", "hard_stop")
SOURCES = ("chord", "pointer", "keyboard", "voice", "interface", "cli")
PAUSE_ORDERS = ("takeover_first", "fault_first")
USER_SOURCES = frozenset(SOURCES)
_SOURCE_PAUSE_STATE = {"takeover": State.PAUSED_TAKEOVER, "fault": State.PAUSED_FAULT, "safety": State.PAUSED_SAFETY, "user": State.PAUSED_USER}
CLEANUP_ORDER = ("cancel_current_action", "release_held", "end_drag", "drain_queue", "abort_planner_turn", "close_gate_prompts_denied", "stop_capture", "stop_microphone", "stop_indicators", "remove_annotations", "drop_uncommitted_clipboard", "write_audit_record", "invalidate_resume_token")
OUTCOMES = ("cancelled", "neutralised", "injected_after_stop", "executed")

def pause_lattice(pause_order):
    # Single source of truth: snowfall.protocol.core.PAUSE_ORDERS (audit-fix
    # wave, defect 1 - the duplicate _LATTICES ladder disagreed with core).
    if pause_order not in CORE_PAUSE_ORDERS: raise ValueError(f"unknown pause_order {pause_order!r}; expected one of {PAUSE_ORDERS}")
    return dict(CORE_PAUSE_ORDERS[pause_order])

def runtime_dir():
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if xdg: return Path(xdg).expanduser()
    state = os.environ.get("XDG_STATE_HOME")
    base = Path(state).expanduser() if state else Path.home() / ".local" / "state"
    return base / "snowfall"

@dataclass
class Interrupt:
    level: str; source: str; reason: str = ""
    ts_mono: float = field(default_factory=time.monotonic)
    stop_epoch: int = 0; pause_kind: str = "user"
    def __post_init__(self):
        if self.level not in LEVELS: raise ValueError(f"bad interrupt level {self.level!r}")
        if self.source not in SOURCES: raise ValueError(f"bad interrupt source {self.source!r}")
        if self.pause_kind not in _SOURCE_PAUSE_STATE: raise ValueError(f"bad pause_kind {self.pause_kind!r}")
    def to_dict(self):
        return {"level": self.level, "source": self.source, "reason": self.reason, "ts_mono": self.ts_mono, "stop_epoch": self.stop_epoch, "pause_kind": self.pause_kind}
    @classmethod
    def from_dict(cls, d):
        return cls(level=d["level"], source=d["source"], reason=d.get("reason", ""), ts_mono=float(d.get("ts_mono", time.monotonic())), stop_epoch=int(d.get("stop_epoch", 0)), pause_kind=d.get("pause_kind", "user"))

class GatePrompt:
    def __init__(self, prompt_id, command_id="", summary=""):
        self.prompt_id = str(prompt_id); self.command_id = str(command_id); self.summary = str(summary); self.outcome = "open"; self.closed_by = ""
    def close_as_denied(self, by="interrupt"):
        if self.outcome == "open": self.outcome = "denied"; self.closed_by = by
        return self.outcome

class ActuationSurface:
    """Actuator path as a recorded event stream. Tests verify
    interruption FROM THIS STREAM, never from internal counters.
    execute_next() re-samples the controller gate per event."""
    def __init__(self, controller=None):
        self.controller = controller; self.events = []; self.queue = []; self.held = []
        self.drag = None; self.current_action = None
        self.capture_on = False; self.microphone_on = False; self.indicators_on = False
        self.annotations = []; self.uncommitted_clipboard = None
    def _rec(self, kind, detail=""):
        ev = {"n": len(self.events), "kind": kind, "detail": detail, "ts_mono": time.monotonic()}; self.events.append(ev); return ev
    def start_session_surfaces(self):
        self.capture_on = True; self.microphone_on = True; self.indicators_on = True; self._rec("surfaces_started", "capture+microphone+indicators")
    def enqueue(self, cmd):
        self.queue.append(dict(cmd)); self._rec("queued", str(cmd.get("cmd_id", ""))); return cmd
    def execute_next(self):
        if not self.queue: return None
        cmd = self.queue[0]
        if self.controller is not None:
            verdict = self.controller.sample_before_execute(cmd)
            if verdict != "executed":
                self.queue.pop(0); self._rec("not_executed", f"{cmd.get('cmd_id','')}:{verdict}")
                return {"cmd_id": cmd.get("cmd_id", ""), "outcome": verdict}
        self.queue.pop(0); self.current_action = cmd; verb = str(cmd.get("verb", ""))
        if verb == "drag":
            self.drag = {"cmd_id": cmd.get("cmd_id", ""), "at": cmd.get("target")}
            if "mouse-left" not in self.held: self.held.append("mouse-left")
            self._rec("drag_started", str(cmd.get("cmd_id", "")))
        if cmd.get("hold"):
            name = str(cmd["hold"])
            if name not in self.held: self.held.append(name)
            self._rec("held", name)
        if verb == "type": self._rec("typed", f"len={len(str(cmd.get('text','')))}")
        self._rec("executed", str(cmd.get("cmd_id", ""))); self.current_action = None
        return {"cmd_id": cmd.get("cmd_id", ""), "outcome": "executed"}
    def execute_all(self):
        out = []
        while self.queue:
            r = self.execute_next()
            if r is None: break
            out.append(r)
        return out
    def cancel_current(self):
        if self.current_action is not None:
            self._rec("current_action_cancelled", str(self.current_action.get("cmd_id", ""))); self.current_action = None
    def release_held(self):
        released = list(self.held); self.held.clear(); self._rec("released_held", ",".join(released)); return released
    def end_drag(self):
        if self.drag is not None: self._rec("drag_ended_in_place", str(self.drag.get("cmd_id", ""))); self.drag = None
    def drain_queue(self):
        drained = [str(c.get("cmd_id", "")) for c in self.queue]; self.queue.clear(); self._rec("queue_drained", ",".join(drained)); return drained

class Component:
    """Generic interrupt subscriber (streamer / audio / MCP surface)."""
    def __init__(self, name):
        self.name = str(name); self.active = True; self.interrupts = []
    def on_interrupt(self, interrupt, report):
        self.active = False; self.interrupts.append(interrupt.level); return {"component": self.name, "honoured": interrupt.level}

class InterruptBus:
    """In-process pub/sub plus a Unix socket in the runtime directory."""
    def __init__(self, runtime_path=None, journal=None):
        self.journal = journal or Journal(); self.subscribers = {}; self.published = []
        self.socket_path = Path(runtime_path) if runtime_path else runtime_dir() / "interrupt.sock"
        self._server = None; self._thread = None; self._stop = threading.Event()
    def subscribe(self, name, handler):
        self.subscribers[str(name)] = handler; return handler
    def publish(self, interrupt):
        self.published.append(interrupt); reports = {}
        for name, handler in list(self.subscribers.items()):
            try: reports[name] = handler(interrupt)
            except Exception as exc: reports[name] = {"error": str(exc)}
        return reports
    def start_socket(self):
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        if self.socket_path.exists(): self.socket_path.unlink()
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); srv.bind(str(self.socket_path)); srv.listen(8); srv.settimeout(0.2); self._server = srv
        def loop():
            while not self._stop.is_set():
                try: conn, _ = srv.accept()
                except socket.timeout: continue
                except OSError: break
                with conn:
                    data = b""
                    while True:
                        chunk = conn.recv(65536)
                        if not chunk: break
                        data += chunk
                    for line in data.decode("utf-8", "replace").splitlines():
                        if line.strip():
                            try: self.publish(Interrupt.from_dict(json.loads(line)))
                            except Exception as exc: self.journal.log("interrupt_socket_error", str(exc))
        self._thread = threading.Thread(target=loop, daemon=True); self._thread.start(); return self.socket_path
    def stop_socket(self):
        self._stop.set()
        if self._server is not None:
            try: self._server.close()
            except OSError: pass
            self._server = None
        if self.socket_path.exists():
            try: self.socket_path.unlink()
            except OSError: pass
    def send(self, interrupt):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.connect(str(self.socket_path)); s.sendall((json.dumps(interrupt.to_dict()) + "\n").encode())

class InterruptController:
    """Owns bus, pause lattice, stop_epoch, resume tokens, gate-prompt
    registry, audit trail and the ONE cleanup routine."""
    def __init__(self, config=None, machine=None, journal=None, planner=None, actuator=None, runtime_path=None):
        self.config = config
        self.pause_order = getattr(config, "pause_order", "takeover_first") if config is not None else "takeover_first"
        self.lattice = pause_lattice(self.pause_order)
        self.journal = journal or Journal(); self.machine = machine; self.planner = planner
        self.actuator = actuator if actuator is not None else ActuationSurface(); self.actuator.controller = self
        self.bus = InterruptBus(runtime_path=runtime_path, journal=self.journal); self.bus.subscribe("controller", self._handle)
        self.components = {}; self.stop_epoch = 0; self.audit = []; self.gate_prompts = {}
        self.resume_token = "resume_" + uuid.uuid4().hex[:16]; self.resume_token_valid = True
        self.stopped = False; self.cleanup_runs = 0; self.last_cleanup = None
        self.session_fresh_frame = None; self.capability_spot_check = None
        if self.machine is not None:
            # SF-049 fix wave: the controller owns the session's governing
            # order, so the shared machine's table is generated from it -
            # a machine built with the default order must not silently
            # refuse a legal escalation under the configured one.
            self.machine.pause_order = self.pause_order; self.machine.transitions = build_transitions(self.pause_order)
            self.journal.log("session_start", f"pause_order={self.pause_order}", self.machine.state.value)
    def register_component(self, name, component):
        self.components[str(name)] = component
        self.bus.subscribe(str(name), lambda intr, c=component: c.on_interrupt(intr, {}) if hasattr(c, "on_interrupt") else None)
        return component
    def register_gate_prompt(self, prompt):
        self.gate_prompts[prompt.prompt_id] = prompt; self._audit("intent", prompt.command_id, "prompt_open", prompt_id=prompt.prompt_id); return prompt
    def set_planner(self, planner): self.planner = planner; return planner
    def _audit(self, phase, command_id, outcome, **extra):
        rec = {"phase": phase, "command_id": str(command_id), "outcome": outcome, "stop_epoch": self.stop_epoch, "ts_mono": time.monotonic()}; rec.update(extra); self.audit.append(rec); return rec
    @property
    def state(self):
        return self.machine.state if self.machine is not None else (State.STOPPED if self.stopped else State.LIVE)
    def actuation_allowed(self):
        if self.stopped: return False
        if self.machine is not None and self.machine.state not in (State.LIVE,): return False
        return True
    def sample_before_execute(self, cmd):
        epoch = cmd.get("stop_epoch", self.stop_epoch)
        if self.stopped or epoch != self.stop_epoch:
            self._audit("outcome", cmd.get("cmd_id", ""), "neutralised", reason="stopped_or_stale_epoch"); return "neutralised"
        if not self.actuation_allowed():
            self._audit("outcome", cmd.get("cmd_id", ""), "neutralised", reason="not_actuating"); return "neutralised"
        return "executed"
    def trigger(self, interrupt): return self.bus.publish(interrupt)
    def pause(self, source="interface", pause_kind="user", reason=""):
        return self.trigger(Interrupt(level="pause", source=source, reason=reason, pause_kind=pause_kind))
    def hard_stop(self, source="chord", reason="kill_switch"):
        return self.trigger(Interrupt(level="hard_stop", source=source, reason=reason))
    def _handle(self, interrupt):
        return self._hard_stop(interrupt) if interrupt.level == "hard_stop" else self._pause(interrupt)
    def _pause(self, interrupt):
        if self.stopped:
            self.journal.log("pause_noop_stopped", interrupt.pause_kind, self.state.value); return {"honoured": "pause", "noop": "stopped"}
        target = _SOURCE_PAUSE_STATE[interrupt.pause_kind]
        if self.machine is not None and self.machine.state in self.lattice:
            if self.lattice[target] <= self.lattice[self.machine.state]:
                self.journal.log("pause_escalation_noop", f"{self.machine.state.value} holds over {target.value} order={self.pause_order}", self.machine.state.value)
                return {"honoured": "pause", "noop": "lower_or_equal_priority", "state": self.machine.state.value}
            self.run_cleanup(interrupt, target_state=target)
            if not self.machine.transition(target, f"pause escalation {interrupt.pause_kind}"):
                self.journal.log("pause_transition_refused", f"{self.machine.state.value}->{target.value} escalation {interrupt.pause_kind} refused", self.machine.state.value)
                return {"honoured": "pause", "state": self.machine.state.value, "transition_refused": True, "escalated": False}
            return {"honoured": "pause", "state": target.value, "escalated": True}
        self.run_cleanup(interrupt, target_state=target)
        if self.machine is not None:
            if not self.machine.transition(target, f"pause {interrupt.pause_kind} via {interrupt.source}"):
                self.journal.log("pause_transition_refused", f"{self.machine.state.value}->{target.value} pause {interrupt.pause_kind} refused", self.machine.state.value)
                return {"honoured": "pause", "state": self.machine.state.value, "transition_refused": True, "escalated": False}
        return {"honoured": "pause", "state": target.value}
    def _hard_stop(self, interrupt):
        if self.stopped:
            self.journal.log("hard_stop_idempotent_noop", interrupt.source, self.state.value)
            return {"honoured": "hard_stop", "idempotent": True, "cleanup_runs": self.cleanup_runs}
        self.stop_epoch += 1; interrupt.stop_epoch = self.stop_epoch
        self.run_cleanup(interrupt, target_state=State.STOPPED); self.stopped = True
        if self.machine is not None: self.machine.transition(State.STOPPED, f"hard stop via {interrupt.source}")
        return {"honoured": "hard_stop", "idempotent": False, "stop_epoch": self.stop_epoch}
    def run_cleanup(self, interrupt, target_state=None):
        """THE one shared cleanup routine: full checklist, input-first,
        exactly once per interrupt. Every caller goes through here."""
        self.cleanup_runs += 1; steps = []; a = self.actuator
        a.cancel_current(); steps.append("cancel_current_action")
        released = a.release_held(); steps.append("release_held")
        a.end_drag(); steps.append("end_drag")
        drained = a.drain_queue()
        for cid in drained: self._audit("outcome", cid, "cancelled", reason=f"interrupt_{interrupt.level}")
        steps.append("drain_queue")
        aborted = []
        if self.planner is not None:
            for plan in list(getattr(self.planner, "plans", {}).values()):
                if getattr(plan, "status", "") == "open":
                    self.planner.interrupt(plan.plan_id, reason=f"interrupt_{interrupt.level}:{interrupt.source}"); aborted.append(plan.plan_id)
        steps.append("abort_planner_turn")
        denied = []
        for prompt in list(self.gate_prompts.values()):
            if prompt.outcome == "open":
                self._audit("intent", prompt.command_id, "prompt_interrupt_close", prompt_id=prompt.prompt_id)
                prompt.close_as_denied(by=f"interrupt_{interrupt.level}")
                self._audit("outcome", prompt.command_id, "denied", prompt_id=prompt.prompt_id, reason="gate_prompt_closed_by_interrupt"); denied.append(prompt.prompt_id)
        steps.append("close_gate_prompts_denied")
        if a.capture_on: a.capture_on = False; a._rec("capture_stopped", interrupt.level)
        steps.append("stop_capture")
        if a.microphone_on: a.microphone_on = False; a._rec("microphone_stopped", interrupt.level)
        steps.append("stop_microphone")
        if a.indicators_on: a.indicators_on = False; a._rec("indicators_stopped", interrupt.level)
        steps.append("stop_indicators")
        if a.annotations: a.annotations.clear(); a._rec("annotations_removed", interrupt.level)
        steps.append("remove_annotations")
        if a.uncommitted_clipboard is not None: a.uncommitted_clipboard = None; a._rec("uncommitted_clipboard_dropped", interrupt.level)
        steps.append("drop_uncommitted_clipboard")
        self._audit("outcome", "", f"interrupt_{interrupt.level}", source=interrupt.source, reason=interrupt.reason, released=released, drained=drained, aborted_plans=aborted, gate_prompts_denied=denied, cleanup_steps=list(steps) + ["write_audit_record"])
        steps.append("write_audit_record")
        if interrupt.level == "hard_stop":
            self.resume_token_valid = False; self.resume_token = ""; a._rec("resume_token_invalidated", f"epoch={self.stop_epoch}")
        steps.append("invalidate_resume_token")
        assert tuple(steps) == CLEANUP_ORDER, steps
        report = {"level": interrupt.level, "source": interrupt.source, "steps": steps, "released": released, "drained": drained, "aborted_plans": aborted, "gate_prompts_denied": denied}
        self.last_cleanup = report; self.journal.log("interrupt_cleanup", f"level={interrupt.level} source={interrupt.source} steps={len(steps)}", self.state.value)
        return report
    def submit_message(self, message):
        """Captured brain/MCP message submitted (or replayed) for
        actuation. Never restarts actuation after a hard stop."""
        cmd = {"cmd_id": str(message.get("cmd_id", "")), "verb": str(message.get("verb", "")), "stop_epoch": int(message.get("stop_epoch", self.stop_epoch)), "text": message.get("text", ""), "hold": message.get("hold"), "target": message.get("target")}
        verdict = self.sample_before_execute(cmd)
        if verdict != "executed": return {"cmd_id": cmd["cmd_id"], "outcome": verdict, "executed": False}
        self.actuator.enqueue(cmd); res = self.actuator.execute_next()
        outcome = res["outcome"] if res else "neutralised"
        if outcome == "executed": self._audit("outcome", cmd["cmd_id"], "executed")
        return {"cmd_id": cmd["cmd_id"], "outcome": outcome, "executed": outcome == "executed"}
    def resume(self, explicit_user, source="interface", resume_token="", fresh_frame=None, capability_spot_check=None):
        """Never automatic. Hard stop: fresh explicit user act only
        (old token invalidated). Pause: valid token or explicit act.
        Both: fresh frame + capability spot-check. Pre-pause queue was
        discarded by cleanup, never restored. Success bumps stop_epoch."""
        if source not in USER_SOURCES or not explicit_user:
            self.journal.log("resume_refused", "not an explicit user act", self.state.value); return {"resumed": False, "reason": "explicit_user_act_required"}
        if not self.stopped and self.machine is not None and self.machine.state not in self.lattice and self.machine.state != State.STOPPED:
            return {"resumed": False, "reason": "not_paused_or_stopped"}
        if not self.stopped:
            if not (not resume_token or (resume_token == self.resume_token and self.resume_token_valid)):
                return {"resumed": False, "reason": "resume_token_invalid"}
        if fresh_frame is None: return {"resumed": False, "reason": "fresh_frame_required"}
        check = capability_spot_check() if callable(capability_spot_check) else capability_spot_check
        if isinstance(check, dict):
            if not check or not all(bool(v) for v in check.values()): return {"resumed": False, "reason": "capability_spot_check_failed"}
        elif check is not True: return {"resumed": False, "reason": "capability_spot_check_required"}
        leftover = self.actuator.drain_queue()
        for cid in leftover: self._audit("outcome", cid, "cancelled", reason="discarded_on_resume")
        self.stop_epoch += 1; self.stopped = False; self.session_fresh_frame = fresh_frame; self.capability_spot_check = check
        self.resume_token = "resume_" + uuid.uuid4().hex[:16]; self.resume_token_valid = True
        self.actuator.start_session_surfaces()
        if self.machine is not None:
            if self.machine.state is State.STOPPED:
                # Canonical table (SF-049 fix wave): STOPPED exits ONLY via
                # TEARDOWN. A resume after a hard stop therefore closes the
                # stopped session and walks a fresh negotiation to READY.
                for nxt in (State.TEARDOWN, State.DISCONNECTED, State.PROBING, State.PERMISSION_CHECK, State.READY):
                    self.machine.transition(nxt, "explicit resume after hard stop: fresh session")
            else:
                self.machine.transition(State.READY, "explicit resume: fresh frame + capability spot-check")
        self._audit("outcome", "", "resumed", stop_epoch=self.stop_epoch)
        self.journal.log("resumed", f"epoch={self.stop_epoch} fresh_frame+spot_check ok", self.state.value)
        return {"resumed": True, "stop_epoch": self.stop_epoch, "resume_token": self.resume_token, "discarded_on_resume": leftover}
