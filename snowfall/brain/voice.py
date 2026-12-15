"""Voice pipeline: streaming speech, acting while speaking (SF-024).
Clean-room, original code.

Wiring (ROADMAP SF-024 + SPEC Voice SS3.2/5/9):
 - Microphone transcripts flow client->brain as the v1 protocol provides:
   partials stream as words arrive, ONE final transcript closes each
   utterance. Raw audio-chunk streaming to a live provider is RESERVED:
   it is refused unless config voice_live_audio_streaming_enabled is True
   (Volmarr's open decision; default False - never enabled in this slice).
 - Transcriber and realtime roles plug into the SF-012 provider layer
   (ProviderOrchestrator): this module calls orchestrator.transcribe /
   orchestrator.call('realtime', ...) and never branches on a vendor.
   Transcription stacks converge on the in-house families only
   (whisper family + sherpa family, SPEC Voice SS3.1): any other stack
   name in config is refused - no fourth stack.
 - Acting while speaking: a provisional transcript with a complete verb
   phrase + resolvable target creates a SPECULATIVE plan (SF-014 rules)
   whose steps are visible plan activity immediately, but are held as
   'provisional' (not dispatched) until the utterance finalises or a
   correction replaces them. That makes the SF-024 correction guarantee
   exact: discarded provisional steps NEVER execute. On final, remaining
   steps dispatch through the ordinary SF-013/SF-009 gate path; steps at
   a confirmation boundary stay held_speculative until final (SF-014).
 - Amendments: new speech while a plan is open, or a correction inside an
   utterance ('no, the other file'), AMENDS / PAUSES / REPLACES the
   current plan explicitly (event logged, old steps discarded) - it is
   NEVER silently merged (no step is appended to a plan it did not
   belong to without a revision record).
 - Spoken stop: 'stop'/'wait'/'cancel' recognised with priority at the
   NEXT audio-frame boundary: feed_audio_frame checks the frame's
   transcript before any other processing, halts through SF-018
   (pause, source='voice') and, when a kill switch is bound, SF-022's
   voice surface is available as the hard-stop variant. The session is
   left PAUSED awaiting an explicit resume (SF-018 resume contract);
   halt latency is measured against the configured interruption budget.
 - Onset-frame binding: an utterance binds the capture frame seq current
   at its onset; its speculative plan is grounded on exactly that frame
   (base_frame_seq == onset_frame_seq), so a plan can never silently
   re-ground on a later frame.
 - AEC / self-hearing (SPEC Voice SS5.3): EchoGuard feeds the agent's own
   playback to the canceller as reference, capture is taken from the
   CANCELLED source when speakers are in use (never raw mic), AGC stays
   off in that path, and capture targets are re-resolved on any audio
   device/routing change (a cached device name is never trusted after a
   change). Capture identical to the playback reference is suppressed
   as self-hearing, never treated as user instruction.
 - Mic denied is a normal state: voice feeds refuse plainly and the
   text channel (submit_text) runs the identical planner/gate workflow.
 - Local-only: locality is verified from the SF-012 connection log
   (every attempted connection's host), never asserted.
"""
from __future__ import annotations
import base64, re, time
from dataclasses import dataclass, field
from snowfall.brain.providers import is_local_host
from snowfall.brain.speculative import has_complete_verb_phrase
from snowfall.brain.planner import parse_plan_line
from snowfall.brain.rulebook import CLASS_RANK, classify_action

STOP_PHRASES = ("stop", "wait", "cancel", "stop now", "halt")
ALLOWED_TRANSCRIBER_STACKS = ("whisper", "whisper.cpp", "faster-whisper", "sherpa", "sherpa-onnx")
CONFIRM_BOUNDARY_RANK = CLASS_RANK["send"]
_CORRECTION_RE = re.compile(r"^\s*(no\b|wait\b.*\bother\b|not that\b)|\bthe other (file|one|window|tab)\b", re.I)

def is_correction(text):
    return bool(_CORRECTION_RE.search(str(text or "")))

def is_stop_phrase(text):
    t = " ".join(str(text or "").strip().lower().strip(".!").split())
    return t in STOP_PHRASES

def validate_transcriber_stack(stack):
    s = str(stack or "").strip().lower()
    if not s: return ""
    if s not in ALLOWED_TRANSCRIBER_STACKS:
        raise ValueError(f"transcriber stack {stack!r} is not an in-house SnowFall stack {ALLOWED_TRANSCRIBER_STACKS}: no fourth stack (SF-024)")
    return s

@dataclass
class Utterance:
    utterance_id: str; onset_frame_seq: object = None; onset_ts: float = 0.0
    task_id: str = ""; partials: list = field(default_factory=list)
    final_text: str = ""; plan_id: str = ""; closed: bool = False
    amendment_of: str = ""

class EchoGuard:
    """Structural AEC posture + self-hearing suppression (SS5.3)."""
    def __init__(self, speakers=True, device_id="default"):
        self.speakers = bool(speakers); self.device_id = device_id
        self.reference = b""; self.reresolutions = 0; self.suppressed = 0
    @property
    def capture_source(self):
        return "cancelled" if self.speakers else "raw_headphones"
    @property
    def agc_enabled(self): return False if self.speakers else True
    def feed_playback(self, pcm: bytes): self.reference = bytes(pcm or b""); return len(self.reference)
    def on_device_change(self, new_device_id):
        # cached target never trusted after a change: re-resolve + drop reference alignment
        self.device_id = new_device_id; self.reference = b""; self.reresolutions += 1
        return {"device_id": self.device_id, "reresolved": True, "capture_source": self.capture_source}
    def process_capture(self, pcm: bytes):
        pcm = bytes(pcm or b"")
        if self.speakers and self.reference and pcm == self.reference:
            self.suppressed += 1
            return {"pcm": b"", "self_hearing": True, "source": self.capture_source, "agc": self.agc_enabled}
        return {"pcm": pcm, "self_hearing": False, "source": self.capture_source, "agc": self.agc_enabled}
    def state(self):
        return {"speakers": self.speakers, "capture_source": self.capture_source, "agc_enabled": self.agc_enabled,
                "device_id": self.device_id, "reresolutions": self.reresolutions, "suppressed_self_hearing": self.suppressed}

class ProviderTranscriberAdapter:
    """SF-012 transcriber role -> streaming-partial shape. One interface;
    the orchestrator owns vendor/endpoint/budget/locality logging."""
    def __init__(self, orchestrator): self.orchestrator = orchestrator
    def transcribe_audio(self, audio_bytes: bytes, audio_format="wav"):
        resp = self.orchestrator.transcribe(base64.b64encode(bytes(audio_bytes or b"")).decode(), audio_format=audio_format)
        return {"text": resp.text, "final": True, "role": resp.role, "vendor": resp.vendor, "model": resp.model,
                "latency_ms": resp.latency_ms, "over_budget": resp.over_budget}
    def realtime_call(self, prompt):
        resp = self.orchestrator.call("realtime", prompt)
        return {"text": resp.text, "role": resp.role}

class VoicePipeline:
    def __init__(self, planner, plan_provider=None, controller=None, config=None, journal=None,
                 orchestrator=None, mic_permission=True, echo_guard=None, task_id=""):
        self.planner = planner; self.plan_provider = plan_provider
        self.controller = controller; self.config = config; self.journal = journal
        self.orchestrator = orchestrator; self.mic_permission = bool(mic_permission)
        self.echo = echo_guard or EchoGuard()
        self.stack = validate_transcriber_stack(getattr(config, "voice_transcriber_stack", "") if config else "")
        self.frame_ms = int(getattr(config, "voice_frame_ms", 20) or 20) if config else 20
        self.budget_ms = float(getattr(config, "voice_interruption_budget_ms", 250.0) or 250.0) if config else 250.0
        self.events = []; self.utterances = {}; self._seq = 0
        self.task_id = task_id; self.active_plan_id = ""; self.paused = False
        self.audio_chunks_streamed = 0; self.halt_records = []
    # -- logging --
    def _log(self, kind, detail="", ts=None):
        ts = time.monotonic() if ts is None else float(ts)
        self.events.append({"kind": kind, "at": ts, "detail": str(detail)})
        if self.journal is not None:
            try: self.journal.log(f"voice_{kind}", str(detail))
            except Exception: pass
        return ts
    # -- reserved audio streaming --
    def enable_audio_chunk_streaming(self):
        enabled = bool(getattr(self.config, "voice_live_audio_streaming_enabled", False)) if self.config else False
        if not enabled:
            self._log("audio_chunk_streaming_refused", "reserved: live-provider audio streaming not enabled by Volmarr decision (v1 = transcripts only)")
            return {"enabled": False, "reason": "reserved_not_enabled_by_decision", "mode": "transcripts_only_v1"}
        self._log("audio_chunk_streaming_enabled", "config-enabled live-provider mode")
        return {"enabled": True, "mode": "live_audio_chunks"}
    # -- utterance lifecycle --
    def begin_utterance(self, frame_seq=None, ts=None, task_id=""):
        if not self.mic_permission:
            self._log("mic_denied_utterance_refused", "microphone permission denied; text channel remains fully available", ts)
            return None
        self._seq += 1; uid = f"utt-{self._seq}"
        onset_frame = self.planner.current_frame_seq if frame_seq is None else frame_seq
        if frame_seq is not None: self.planner.feed_frame_event(frame_seq, ts_s=ts)
        amendment_of = ""
        if self.active_plan_id and self.planner.plans.get(self.active_plan_id) and self.planner.plans[self.active_plan_id].status == "open":
            amendment_of = self.active_plan_id
            self._log("amendment_signal", f"new speech while plan {amendment_of} open: treated as amendment/pause signal, never silently merged", ts)
        u = Utterance(uid, onset_frame_seq=onset_frame, onset_ts=(time.monotonic() if ts is None else float(ts)),
                      task_id=task_id or self.task_id, amendment_of=amendment_of)
        self.utterances[uid] = u; return u
    def _plan_lines(self, text):
        if self.plan_provider is None: return []
        return list(self.plan_provider(text) or [])
    def _step_class(self, step):
        payload = {}
        if step.verb == "type": payload = {"text": step.args}
        low = step.args.lower()
        if "recipient=" in low: payload["recipient"] = "x"
        if step.verb in ("send", "submit", "post"): payload["send"] = True
        return classify_action(step.verb, payload)
    def _build_provisional(self, u, text, ts):
        lines = self._plan_lines(text)
        plan = self.planner.new_plan(intent_text=text, task_id=u.task_id or "", speculative=True)
        # onset-frame binding: plan grounded on the utterance onset frame, explicitly
        plan.base_frame_seq = u.onset_frame_seq
        for line in lines:
            try: step = parse_plan_line(line, seq=len(plan.steps))
            except ValueError as exc:
                self._log("provisional_line_rejected", str(exc), ts); continue
            cls = self._step_class(step)
            if CLASS_RANK[cls] >= CONFIRM_BOUNDARY_RANK:
                step.status = "held_speculative"; step.result = {"status": "held_speculative", "reason": f"class_{cls}_at_confirmation_boundary_until_final"}
            else:
                step.status = "provisional"; step.result = {"status": "provisional", "reason": "awaiting_final_transcript"}
            plan.steps.append(step)
        u.plan_id = plan.plan_id; self.active_plan_id = plan.plan_id
        self._log("plan_activity", f"plan={plan.plan_id} steps={len(plan.steps)} onset_frame={u.onset_frame_seq} text={text!r}", ts)
        return plan
    def _discard_provisional(self, plan, reason, ts):
        discarded = []
        for s in plan.steps:
            if s.status in ("provisional", "held_speculative", "pending", "held_stale", "confirm_pending"):
                s.status = "discarded"; discarded.append(s.step_id)
        plan.status = "interrupted"; plan.interruption = {"reason": reason, "at": float(ts), "discarded": discarded}
        self._log("plan_replaced", f"plan={plan.plan_id} reason={reason} discarded={discarded}", ts)
        return discarded
    def feed_partial(self, utterance, text, ts=None, target_resolvable=True):
        if utterance is None: return {"accepted": False, "reason": "no_utterance_mic_denied"}
        ts = time.monotonic() if ts is None else float(ts)
        if is_stop_phrase(text): return self._spoken_stop(utterance, text, ts, frame_ts=ts)
        self.planner.feed_transcript_event(text, final=False, ts_s=ts)
        utterance.partials.append({"text": text, "at": ts})
        self._log("transcript_partial", text, ts)
        if is_correction(text) and utterance.plan_id:
            old = self.planner.plans[utterance.plan_id]
            discarded = self._discard_provisional(old, "correction_replaced_steps", ts)
            plan = self._build_provisional(utterance, text, ts) if (has_complete_verb_phrase(text) or self._plan_lines(text)) else None
            return {"accepted": True, "kind": "correction", "discarded": discarded, "plan_id": utterance.plan_id,
                    "never_merged": True}
        if utterance.plan_id:
            # later partial of same utterance: update intent only; steps are
            # NOT silently merged - a changed plan requires correction/final
            self._log("partial_intent_update", f"plan={utterance.plan_id} text={text!r} (no silent merge)", ts)
            return {"accepted": True, "kind": "intent_update", "plan_id": utterance.plan_id, "never_merged": True}
        if has_complete_verb_phrase(text) and target_resolvable:
            plan = self._build_provisional(utterance, text, ts)
            return {"accepted": True, "kind": "speculative_plan", "plan_id": plan.plan_id}
        self._log("speculative_skipped", f"text={text!r}", ts)
        return {"accepted": True, "kind": "partial_only"}
    def feed_final(self, utterance, text, ts=None):
        if utterance is None: return {"accepted": False, "reason": "no_utterance_mic_denied"}
        ts = time.monotonic() if ts is None else float(ts)
        if is_stop_phrase(text): return self._spoken_stop(utterance, text, ts, frame_ts=ts)
        self.planner.feed_transcript_event(text, final=True, ts_s=ts)
        utterance.final_text = text; utterance.closed = True
        self._log("transcript_final", text, ts)
        plan = self.planner.plans.get(utterance.plan_id) if utterance.plan_id else None
        if plan is None:
            if has_complete_verb_phrase(text) or self._plan_lines(text):
                plan = self._build_provisional(utterance, text, ts)
            else:
                return {"accepted": True, "kind": "final_no_plan", "plan_id": ""}
        plan.speculative = False
        dispatched = []
        for step in list(plan.steps):
            if step.status == "provisional":
                step.status = "pending"; self.planner._dispatch_step(plan, step); dispatched.append(step.step_id)
            elif step.status == "held_speculative":
                # release through ordinary gate path on final (SF-014 finalise semantics)
                held_line = step.command_line + (f" | target={step.target_window}" if "target=" not in step.command_line else "")
                plan.steps.remove(step)
                ns = self.planner.feed_line(plan.plan_id, held_line)
                if ns is not None: dispatched.append(ns.step_id)
        self._log("plan_finalised", f"plan={plan.plan_id} dispatched={dispatched}", ts)
        return {"accepted": True, "kind": "final", "plan_id": plan.plan_id, "dispatched": dispatched}
    # -- audio frames + spoken stop at frame boundary --
    def feed_audio_frame(self, pcm=b"", transcript="", frame_seq=None, ts=None, frame_duration_ms=None):
        ts = time.monotonic() if ts is None else float(ts)
        dur = (self.frame_ms if frame_duration_ms is None else float(frame_duration_ms)) / 1000.0
        checked = self.echo.process_capture(pcm)
        if checked["self_hearing"]:
            self._log("self_hearing_suppressed", f"frame={frame_seq} source={checked['source']}", ts)
            return {"kind": "self_hearing_suppressed", "frame_seq": frame_seq}
        if transcript and is_stop_phrase(transcript):
            # honoured at THIS frame boundary: latency = time from frame start to boundary end check
            return self._spoken_stop(None, transcript, ts + dur, frame_ts=ts)
        return {"kind": "audio_frame", "frame_seq": frame_seq, "bytes": len(pcm or b""), "source": checked["source"]}
    def _spoken_stop(self, utterance, text, ts, frame_ts=None):
        start = float(frame_ts if frame_ts is not None else ts); halt_ts = float(ts)
        latency_ms = max(0.0, (halt_ts - start) * 1000.0)
        report = None
        if self.controller is not None:
            report = self.controller.pause(source="voice", pause_kind="user", reason=f"voice_stop:{text}")
        self.paused = True
        if self.active_plan_id and self.planner.plans.get(self.active_plan_id):
            plan = self.planner.plans[self.active_plan_id]
            if plan.status == "open": self.planner.interrupt(plan.plan_id, reason="voice_stop")
        rec = {"phrase": text, "latency_ms": round(latency_ms, 3), "budget_ms": self.budget_ms,
               "within_budget": latency_ms <= self.budget_ms, "state": "paused", "awaiting_explicit_resume": True,
               "controller_report": report}
        self.halt_records.append(rec); self._log("voice_stop_honoured", f"latency_ms={latency_ms:.3f} budget_ms={self.budget_ms}", halt_ts)
        return {"accepted": True, "kind": "voice_stop", **rec}
    def resume(self, **kw):
        if self.controller is None: return {"resumed": False, "reason": "no_controller"}
        r = self.controller.resume(**kw)
        if r.get("resumed"): self.paused = False
        return r
    # -- text channel (mic-denied parity) --
    def submit_text(self, text, plan_lines=None, ts=None):
        ts = time.monotonic() if ts is None else float(ts)
        self.planner.feed_transcript_event(text, final=True, ts_s=ts)
        plan = self.planner.new_plan(intent_text=text, task_id=self.task_id or "", speculative=False)
        lines = list(plan_lines) if plan_lines is not None else self._plan_lines(text)
        steps = [self.planner.feed_line(plan.plan_id, ln) for ln in lines]
        self.active_plan_id = plan.plan_id
        self._log("text_instruction", f"plan={plan.plan_id} steps={len([s for s in steps if s])}", ts)
        return {"accepted": True, "kind": "text", "plan_id": plan.plan_id, "steps": steps}
    # -- locality (SF-012 verification pattern) --
    def locality_report(self):
        if self.orchestrator is None: return {"checked": False, "reason": "no_orchestrator_bound"}
        log = list(getattr(self.orchestrator, "connection_log", []) or [])
        hosts = []
        for e in log:
            h = e.get("host", "") if isinstance(e, dict) else ""
            hosts.append(h)
        return {"checked": True, "connections": len(log), "hosts": hosts,
                "all_local": all(is_local_host(h) for h in hosts), "off_machine": [h for h in hosts if not is_local_host(h)]}
