"""Realtime provider adapters and hybrid mode (SF-030).
Clean-room, original code. Extends SF-012/SF-028/SF-029, never duplicates
them: this module contains NO HTTP traffic shapes - every request goes
through snowfall.brain.providers.HttpProvider (realtime_session /
realtime_event / realtime_close, added to providers.py under the SF-012
single-interface invariant), and capability truth comes from the SF-028
conformance probe via negotiate().

RealtimeAdapter: a STATEFUL, full-duplex session with a realtime-role
provider (provider-side voice activity / server VAD and speech-to-speech
per the SF-028 negotiated descriptor). The session carries history, a
provider-stated session limit, and a configured safety margin
(Config realtime_* / [realtime] / SNOWFALL_REALTIME_* only - no address
or limit is baked into code).

Expiry is a NORMAL event: when the clock reaches (limit - margin) the
adapter rotates exactly once - it closes the old session, opens a fresh
one carrying a summarised history plus the preserved task-step ledger,
and records a user-visible seam. No completed task step is lost or
repeated: the step ledger is adapter state, not session state.

Interruption is HONEST, and the two shapes differ (ROADMAP SF-030):
 - realtime: barge-in CANCELS at the provider (response_cancel event) and
   truncates what was not heard - history records only the segments the
   speaker actually played; the unheard tail never enters history.
 - turn-based (TurnBasedPlayback): there is no provider session to
   cancel, so playback stops LOCALLY only and history records only the
   audio actually played. It never claims a provider cancellation.

Partial tool calls: streamed argument fragments are buffered per call
and NOTHING is proposed to Hugr Gate until the call completes AND its
assembled arguments parse AND validate against TOOL_SCHEMAS. Providers
only propose (Ruling 1); the gate judges; execution stays with the
gated paths (SF-013/SF-006), never with this module.

Hybrid mode (HybridSession): the realtime front end handles the live
conversation; when it asks for a handoff (handoff_request event) or the
instruction is marked hard, hard reasoning goes to a turn-based model
through the SF-029 registry - execution only via run_fixture_task's
gate-bound SF-013 path. Keys follow SF-029: brain-only keyring path in
providers.py; this module never sees, logs, or forwards a key.
Voice stage separation (SF-024 law) holds: hearing / transcript events
are labelled as such and are never authorization.
"""
from __future__ import annotations
import json, time
from dataclasses import dataclass, field
from snowfall.brain.gate import Proposal
from snowfall.brain.providers import ProviderUnavailable

REALTIME_SHAPE = "realtime"

TOOL_SCHEMAS = {
    "open_file": {"required": {"path": str}},
    "type_text": {"required": {"text": str}},
    "click": {"required": {"target": str}},
    "say": {"required": {"text": str}},
}

def validate_tool_call(name, args):
    """-> (ok, reason). Unknown tool, non-dict args, missing or mistyped
    required argument all fail - a failed call is never proposed."""
    schema = TOOL_SCHEMAS.get(str(name or ""))
    if schema is None: return False, f"unknown tool {name!r}"
    if not isinstance(args, dict): return False, "arguments are not a JSON object"
    for field_name, typ in schema["required"].items():
        if field_name not in args: return False, f"missing required argument {field_name!r}"
        if not isinstance(args[field_name], typ): return False, f"argument {field_name!r} has the wrong type"
    return True, ""

class RecordingSpeaker:
    """Speaker sink: records exactly the segments actually played."""
    def __init__(self): self.played = []; self.stopped = False
    def play(self, segment): self.played.append(str(segment))
    def stop(self): self.stopped = True

@dataclass
class PlaybackRecord:
    shape: str; heard: list; unheard: list; provider_cancelled: bool
    stopped_locally: bool; interrupted: bool; new_instruction: str = ""
    def to_dict(self):
        return {"shape": self.shape, "heard": list(self.heard), "unheard": list(self.unheard),
                "provider_cancelled": bool(self.provider_cancelled), "stopped_locally": bool(self.stopped_locally),
                "interrupted": bool(self.interrupted), "new_instruction": self.new_instruction}

class TurnBasedPlayback:
    """Honest turn-based playback: stop is LOCAL only (no provider
    session exists to cancel); history records only audio played."""
    def __init__(self, speaker=None):
        self.speaker = speaker if speaker is not None else RecordingSpeaker()
        self.history = []
    def play(self, segments, interrupt_source=None):
        segments = [str(s) for s in segments]; heard = []
        new_instruction = ""
        for seg in segments:
            if interrupt_source is not None:
                pending = interrupt_source()
                if pending:
                    new_instruction = str(pending); break
            self.speaker.play(seg); heard.append(seg)
        interrupted = len(heard) < len(segments)
        if interrupted: self.speaker.stop()
        if heard: self.history.append({"role": "assistant", "text": " ".join(heard), "heard_complete": not interrupted, "shape": "turn-based"})
        return PlaybackRecord("turn-based", heard, segments[len(heard):], False, interrupted, interrupted, new_instruction)

class RealtimeAdapter:
    """One stateful realtime session over one SF-012 HttpProvider."""
    kind = "realtime"
    def __init__(self, provider, config=None, clock=None, speaker=None, gatekeeper=None):
        self.provider = provider
        self.role = provider.role; self.vendor = provider.vendor; self.model = provider.model
        self.config = config
        self.clock = clock if clock is not None else time.monotonic
        self.speaker = speaker if speaker is not None else RecordingSpeaker()
        self.gatekeeper = gatekeeper
        self.session_id = ""; self.session_limit_s = 0.0; self.deadline = None
        self.started_at = None; self.history = []; self.events = []
        self.completed_steps = []; self.rotation_count = 0; self.seams = []
        self.pending_instruction = ""; self.last_instruction = ""
        self.tool_buffers = {}; self.gate_proposals = []; self.tool_rejections = []
        self.handoff_requests = []; self.negotiated = None; self._rotated_for = ""
    # -- session lifecycle -------------------------------------------------
    def _margin(self): return float(getattr(self.config, "realtime_expiry_margin_s", 30.0) or 0.0)
    def _limit_override(self): return float(getattr(self.config, "realtime_session_limit_s", 0.0) or 0.0)
    def negotiate(self, requirement=None):
        from snowfall.brain.negotiation import Requirement, negotiate
        sess = negotiate(self.provider, requirement or Requirement())
        self.negotiated = sess.descriptor; return sess
    def open_session(self, history=None):
        body = self.provider.realtime_session({"model": self.model, "history": list(history or self.history)})
        self.session_id = str(body.get("session_id") or "")
        stated = float(body.get("session_limit_s") or body.get("session_limits", {}).get("session_s") or 0.0)
        limit = self._limit_override() or stated
        self.session_limit_s = limit; self.started_at = float(self.clock())
        self.deadline = self.started_at + max(0.05, limit - self._margin()) if limit > 0 else None
        self.events.append({"kind": "session_opened", "session_id": self.session_id, "session_limit_s": limit, "stage": "session"})
        return body
    def close_session(self):
        if self.session_id:
            try: self.provider.realtime_close({"session_id": self.session_id})
            except Exception: pass
            self.events.append({"kind": "session_closed", "session_id": self.session_id, "stage": "session"})
            self.session_id = ""
    def summarise_history(self):
        parts = []
        for entry in self.history[-12:]:
            parts.append(f"{entry.get('role')}: {entry.get('text')}")
        if self.completed_steps: parts.append("completed steps: " + ", ".join(self.completed_steps))
        return "; ".join(parts)[:2000]
    def note_step(self, step_id, status="completed"):
        if status == "completed" and step_id not in self.completed_steps: self.completed_steps.append(str(step_id))
        self.events.append({"kind": "task_step", "step_id": str(step_id), "status": status, "stage": "task"})
    def expiry_due(self):
        return bool(self.deadline is not None and self.session_id and float(self.clock()) >= self.deadline)
    def rotate_if_due(self):
        """Rotate exactly once per session: fresh session + summarised
        history seam, visible to the user; step ledger preserved."""
        if not self.expiry_due() or self._rotated_for == self.session_id: return None
        old = self.session_id; self._rotated_for = old
        summary = self.summarise_history()
        self.close_session()
        carried = [{"role": "system", "text": "Summary of previous session: " + summary}]
        self.open_session(history=carried)
        self.rotation_count += 1
        seam = {"kind": "session_seam", "from_session": old, "to_session": self.session_id,
                "summary": summary, "steps_preserved": list(self.completed_steps),
                "user_message": "Session renewed: the conversation continues in a fresh session carrying a summary of what came before. No task step was lost or repeated.",
                "stage": "session"}
        self.seams.append(seam); self.events.append(seam)
        return seam
    def ui_lines(self):
        return [s["user_message"] for s in self.seams]
    # -- event handling ------------------------------------------------------
    def _send_event(self, event):
        if not self.session_id: self.open_session()
        return self.provider.realtime_event({"session_id": self.session_id, "event": event})
    def handle_event(self, ev):
        """Handle ONE provider event; returns a record or None."""
        kind = str(ev.get("type") or ev.get("kind") or "")
        if kind == "tool_call_delta":
            buf = self.tool_buffers.setdefault(str(ev.get("call_id") or ""), {"name": "", "fragments": []})
            if ev.get("name"): buf["name"] = str(ev["name"])
            buf["fragments"].append(str(ev.get("fragment") or ""))
            return {"kind": "tool_call_buffered", "call_id": str(ev.get("call_id") or ""), "proposed_to_gate": False}
        if kind == "tool_call_complete":
            return self._complete_tool_call(ev)
        if kind == "handoff_request":
            rec = {"kind": "handoff_request", "reason": str(ev.get("reason") or "hard reasoning"), "stage": "reasoning"}
            self.handoff_requests.append(rec); self.events.append(rec); return rec
        if kind in ("transcript", "transcript_partial"):
            rec = {"kind": kind, "text": str(ev.get("text") or ""), "stage": "hearing"}
            self.events.append(rec); return rec
        return {"kind": kind or "unknown", "stage": "session"}
    def _complete_tool_call(self, ev):
        call_id = str(ev.get("call_id") or "")
        buf = self.tool_buffers.pop(call_id, {"name": "", "fragments": []})
        name = str(ev.get("name") or buf.get("name") or "")
        raw = ev.get("arguments")
        if raw is None: raw = "".join(buf.get("fragments") or [])
        try: args = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            rec = {"kind": "tool_call_rejected", "call_id": call_id, "name": name, "reason": "arguments are not valid JSON", "proposed_to_gate": False}
            self.tool_rejections.append(rec); self.events.append(rec); return rec
        ok, reason = validate_tool_call(name, args)
        if not ok:
            rec = {"kind": "tool_call_rejected", "call_id": call_id, "name": name, "reason": reason, "proposed_to_gate": False}
            self.tool_rejections.append(rec); self.events.append(rec); return rec
        if self.gatekeeper is None:
            rec = {"kind": "tool_call_not_proposed", "call_id": call_id, "name": name, "reason": "no gatekeeper bound: fail closed", "proposed_to_gate": False}
            self.tool_rejections.append(rec); self.events.append(rec); return rec
        proposal = Proposal(command_id=call_id or f"rt-{len(self.gate_proposals)+1}", verb=name, payload=dict(args), source="realtime")
        decision = self.gatekeeper.propose(proposal)
        rec = {"kind": "tool_call_proposed", "call_id": call_id, "name": name, "args": dict(args), "proposed_to_gate": True, "gate_outcome": decision.outcome}
        self.gate_proposals.append(rec); self.events.append(rec); return rec
    def play_response(self, segments, response_id="", interrupt_source=None):
        """Play a realtime response; barge-in cancels at the PROVIDER and
        truncates the unheard tail out of history (honest interruption)."""
        segments = [str(s) for s in segments]; heard = []; new_instruction = ""
        for seg in segments:
            if interrupt_source is not None:
                pending = interrupt_source()
                if pending: new_instruction = str(pending); break
            self.speaker.play(seg); heard.append(seg)
        interrupted = len(heard) < len(segments)
        provider_cancelled = False
        if interrupted:
            self.speaker.stop()
            body = self._send_event({"type": "response_cancel", "response_id": response_id, "played_count": len(heard)})
            provider_cancelled = bool(body.get("cancelled", True))
            self.pending_instruction = new_instruction
            self.events.append({"kind": "barge_in", "heard": list(heard), "unheard": segments[len(heard):], "provider_cancelled": provider_cancelled, "stage": "voice"})
        if heard: self.history.append({"role": "assistant", "text": " ".join(heard), "heard_complete": not interrupted, "shape": REALTIME_SHAPE})
        return PlaybackRecord(REALTIME_SHAPE, heard, segments[len(heard):], provider_cancelled, False, interrupted, new_instruction)
    def send_user_instruction(self, text, interrupt_source=None):
        seam = self.rotate_if_due()
        if not self.session_id: self.open_session()
        self.last_instruction = str(text)
        self.history.append({"role": "user", "text": str(text), "shape": REALTIME_SHAPE})
        body = self._send_event({"type": "user_instruction", "text": str(text)})
        records = []; playback = None
        for ev in body.get("events") or []:
            if str(ev.get("type") or "") == "speech_segments":
                playback = self.play_response(ev.get("segments") or [], response_id=str(ev.get("response_id") or ""), interrupt_source=interrupt_source)
                records.append({"kind": "playback", **playback.to_dict()})
            else:
                rec = self.handle_event(ev)
                if rec is not None: records.append(rec)
        return {"instruction": str(text), "records": records, "playback": playback.to_dict() if playback else None, "seam": seam, "session_id": self.session_id}
    def to_dict(self):
        return {"role": self.role, "vendor": self.vendor, "model": self.model, "interaction_shape": REALTIME_SHAPE,
                "session_id": self.session_id, "session_limit_s": self.session_limit_s, "rotation_count": self.rotation_count,
                "completed_steps": list(self.completed_steps), "history": list(self.history)}

def adapter_for_realtime(provider, config=None, **kw):
    if provider.role != "realtime": raise ValueError(f"realtime adapter needs the realtime role, got {provider.role!r}")
    return RealtimeAdapter(provider, config=config, **kw)

@dataclass
class HybridRecord:
    task_id: str; instruction: str; delegated: bool; status: str
    front: dict; plan_lines: list = field(default_factory=list); steps: list = field(default_factory=list)
    handoff_reason: str = ""; realtime_records: list = field(default_factory=list)
    def to_dict(self):
        return {"task_id": self.task_id, "instruction": self.instruction, "delegated": bool(self.delegated), "status": self.status,
                "front": dict(self.front), "plan_lines": list(self.plan_lines), "steps": [dict(s) for s in self.steps],
                "handoff_reason": self.handoff_reason, "realtime_records": list(self.realtime_records)}

class HybridSession:
    """Realtime front end + turn-based hard-reasoning back end (SF-030)."""
    def __init__(self, realtime_adapter, turnbased_registry, config=None):
        self.realtime = realtime_adapter; self.turnbased = turnbased_registry; self.config = config
    def run(self, task_id, instruction, dispatcher=None, gatekeeper=None):
        front = {"vendor": self.realtime.vendor, "model": self.realtime.model, "interaction_shape": REALTIME_SHAPE}
        hybrid_on = bool(getattr(self.config, "realtime_hybrid_enabled", True)) if self.config is not None else True
        before = len(self.realtime.handoff_requests)
        result = self.realtime.send_user_instruction(instruction)
        new_handoffs = self.realtime.handoff_requests[before:]
        wants_handoff = bool(new_handoffs) or str(instruction).startswith("hard:")
        if not (hybrid_on and wants_handoff):
            return HybridRecord(task_id, instruction, False, "answered_by_realtime", front, realtime_records=result["records"])
        if dispatcher is None or gatekeeper is None:
            raise ValueError("hybrid handoff execution requires dispatcher + gatekeeper: execution only through the SF-013/SF-009 gate path")
        from snowfall.brain.turnbased import run_fixture_task
        reason = new_handoffs[-1]["reason"] if new_handoffs else "hard reasoning"
        rec = run_fixture_task(self.turnbased, task_id, instruction, dispatcher, gatekeeper, config=self.config)
        return HybridRecord(task_id, instruction, True, rec.status, front, plan_lines=rec.plan_lines, steps=rec.steps, handoff_reason=reason, realtime_records=result["records"])
