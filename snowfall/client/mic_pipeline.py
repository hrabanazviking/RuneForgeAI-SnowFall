"""Client microphone pipeline and push-to-talk (SF-026).

Clean-room, original code. Client-side completion of the voice path:
SF-020 built capture chunking (audio.PushToTalk), the configured chord
(hotkeys, default Control+Space, remappable) and the tray indicator -
but the indicator was lit from the first partial callback rather than
exactly while the mic was live, there was no voice-activity
segmentation, no microphone permission path, and partials went to a
local callback, not to the brain. SF-024 built the BRAIN pipeline
(brain.voice.VoicePipeline): partials -> provisional plan, one final
closes the utterance, amendments never silently merge, mic-denied text
parity, and raw audio-chunk streaming to a live provider RESERVED /
refused unless voice_live_audio_streaming_enabled is True (default
False; only Volmarr can enable it). This module respects that default.

SF-026 wires the halves over the v1 protocol's transcript events:
permission first through the granted portal/permission path (denial is
a plain stated state, typed input keeps working); the indicator lit
EXACTLY while the mic is live; VAD segmentation; ordered partials with
monotonic sequence numbers and exactly ONE final; no audio/transcript
forwarded after release plus one frame interval (late chunks dropped
and counted); a press during an acting task emits an amendment/pause
signal BEFORE any partial and is never silently merged.

Fellowship line: hearing is not understanding, and understanding is
not authorization. This module only HEARS (capture + VAD) and forwards
transcripts; it never judges (Hugr Gate) and never executes. Events
are stage-labelled so the distinction is structural.

Headless proof note: no live microphone or interactive Wayland session
exists in a detached run; the battery drives the identical code path
with real WAV fixtures through the real chunker and doubles ONLY at
the OS boundaries (mic source, portal permission, brain sink
transport), the SF-020/SF-024 discipline. Live proof remains owed.
"""
from __future__ import annotations
import math, struct, time

VOICE_UNAVAILABLE_MESSAGE = ("Voice is unavailable: microphone permission denied. "
    "Typed input is fully available.")
VOICE_UNAVAILABLE_NO_SOURCE = ("Voice is unavailable: no microphone source is available. "
    "Typed input is fully available.")
STAGE_HEARING = "hearing"
STAGE_TRANSCRIPT = "transcript"
STAGE_AMENDMENT = "amendment_signal"

def pcm_rms(pcm: bytes) -> float:
    if not pcm: return 0.0
    n = len(pcm) // 2
    if n == 0: return 0.0
    samples = struct.unpack(f"<{n}h", pcm[:n * 2])
    return math.sqrt(sum(s * s for s in samples) / n)

class MicPermissionGate:
    """Microphone permission through the granted portal/permission path.
    Transport is the OS boundary: request_microphone() -> bool, raising
    PortalDenied on refusal. An explicit granted bool may be injected."""
    def __init__(self, transport=None, granted=None, journal=None):
        self.transport = transport; self._granted = granted
        self.journal = journal; self.checks = 0
    def check(self) -> dict:
        self.checks += 1
        if self._granted is not None:
            g = bool(self._granted)
            return {"granted": g, "source": "injected", "message": "" if g else VOICE_UNAVAILABLE_MESSAGE}
        if self.transport is None:
            return {"granted": False, "source": "no_transport", "message": VOICE_UNAVAILABLE_NO_SOURCE}
        try:
            g = bool(self.transport.request_microphone())
        except Exception as exc:
            if self.journal: self.journal.log("mic_permission_denied", repr(exc), "client")
            return {"granted": False, "source": "portal", "message": VOICE_UNAVAILABLE_MESSAGE}
        return {"granted": g, "source": "portal", "message": "" if g else VOICE_UNAVAILABLE_MESSAGE}
    def revoke(self):
        self._granted = False
        if self.transport is not None and hasattr(self.transport, "revoke_microphone"):
            self.transport.revoke_microphone()

class FakeMicPortal:
    """Test double at the portal boundary ONLY (SF-020 pattern)."""
    name = "fake-mic-portal-double"
    def __init__(self, granted=True):
        self.granted = bool(granted); self.requests = 0
    def request_microphone(self):
        self.requests += 1
        if not self.granted:
            from snowfall.client.portal import PortalDenied
            raise PortalDenied("user denied the microphone grant in the portal picker")
        return True
    def revoke_microphone(self): self.granted = False

class VoiceActivityDetector:
    """Energy VAD segmentation over PCM16 chunks: voiced when RMS clears
    the threshold; hangover consecutive unvoiced chunks close a segment;
    flush() closes any open segment at release. Hearing-stage facts only."""
    def __init__(self, threshold_rms: float = 300.0, hangover_chunks: int = 2):
        self.threshold_rms = float(threshold_rms); self.hangover_chunks = int(hangover_chunks)
        self.segments = []; self._open = None; self._silence_run = 0; self._index = 0
    def feed(self, pcm: bytes) -> dict:
        rms = pcm_rms(pcm); voiced = rms > self.threshold_rms; idx = self._index; self._index += 1
        event = None
        if voiced:
            self._silence_run = 0
            if self._open is None:
                self._open = {"start_chunk": idx, "end_chunk": idx, "voiced_chunks": 0, "peak_rms": 0.0}
                event = "segment_start"
            self._open["end_chunk"] = idx; self._open["voiced_chunks"] += 1
            self._open["peak_rms"] = max(self._open["peak_rms"], round(rms, 1))
        elif self._open is not None:
            self._silence_run += 1
            if self._silence_run >= self.hangover_chunks:
                event = "segment_end"; self._close()
        return {"chunk": idx, "voiced": voiced, "rms": round(rms, 1), "event": event, "in_segment": self._open is not None}
    def _close(self):
        if self._open is not None:
            self.segments.append(dict(self._open)); self._open = None; self._silence_run = 0
    def flush(self):
        self._close(); return list(self.segments)

class MicIndicator:
    """Indicator record: lit exactly while the mic is live, with a
    timestamped on/off history. A bound SF-020 TrayIndicator is driven
    through set_mic in lockstep."""
    def __init__(self, tray=None):
        self.tray = tray; self.lit = False; self.history = []
    def set(self, on: bool, ts: float):
        on = bool(on)
        if on == self.lit: return
        self.lit = on; self.history.append((float(ts), on))
        if self.tray is not None: self.tray.set_mic(on)

class ScriptedTranscriber:
    """Fixture transcriber: successive words of a fixed sentence, one per
    voiced chunk. Honestly labelled; stands in for the SF-012 transcriber
    role at the client seam, exactly as SF-020's WordTranscriber did."""
    kind = "fixture-stt"
    def __init__(self, sentence: str):
        self.words = str(sentence).split(); self._next = 0
    def transcribe_chunk(self, pcm: bytes, index: int, final: bool = False) -> dict:
        text = self.words[self._next] if self._next < len(self.words) else ""
        if text: self._next += 1
        return {"text": text, "kind": self.kind, "chunk": index, "final": final}
    def reset(self): self._next = 0

class RecordingBrainSink:
    """In-process v1 transcript-event sink recording every event in
    arrival order (transport double for the brain leg in tests;
    production binds VoicePipelineBrainSink or a wire transport with
    the same event shapes)."""
    def __init__(self, acting: bool = False):
        self.events = []; self._acting = bool(acting)
    def set_acting(self, acting: bool): self._acting = bool(acting)
    def is_acting(self) -> bool: return self._acting
    def receive(self, event: dict) -> dict:
        self.events.append(dict(event)); return {"accepted": True, "kind": event.get("kind", "")}
    def submit_text(self, text, plan_lines=None):
        self.receive({"kind": "typed_input", "stage": STAGE_TRANSCRIPT, "text": text})
        return {"accepted": True, "kind": "text", "completed": True, "text": text}

class VoicePipelineBrainSink:
    """Adapter onto the real SF-024 brain VoicePipeline: begin ->
    begin_utterance (which itself records an amendment signal when a
    plan is open), partial -> feed_partial, final -> feed_final, typed
    -> submit_text. Raw audio chunks forward ONLY through the brain's
    own reserved-streaming decision, never around it."""
    def __init__(self, voice_pipeline):
        self.vp = voice_pipeline; self.utterance = None; self.events = []
    def is_acting(self) -> bool:
        if not self.vp.active_plan_id: return False
        plan = self.vp.planner.plans.get(self.vp.active_plan_id)
        return bool(plan is not None and plan.status == "open")
    def receive(self, event: dict) -> dict:
        self.events.append(dict(event)); kind = event.get("kind")
        if kind == "utterance_begin":
            self.utterance = self.vp.begin_utterance(frame_seq=event.get("frame_seq"), ts=event.get("ts"), task_id=event.get("task_id", ""))
            if self.utterance is None: return {"accepted": False, "reason": "no_utterance_mic_denied"}
            return {"accepted": True, "kind": kind, "utterance_id": self.utterance.utterance_id, "amendment_of": self.utterance.amendment_of}
        if kind == "transcript_partial":
            return self.vp.feed_partial(self.utterance, event.get("text", ""), ts=event.get("ts"))
        if kind == "transcript_final":
            return self.vp.feed_final(self.utterance, event.get("text", ""), ts=event.get("ts"))
        if kind == "audio_chunk":
            return self.vp.enable_audio_chunk_streaming()
        return {"accepted": True, "kind": kind or ""}
    def submit_text(self, text, plan_lines=None):
        return self.vp.submit_text(text, plan_lines=plan_lines)

class MicPipeline:
    """The SF-026 client microphone pipeline (see module docstring)."""
    def __init__(self, config=None, source=None, transcriber=None, sink=None,
                 permission_gate=None, indicator=None, journal=None, vad=None, clock=None):
        self.config = config; self.source = source; self.transcriber = transcriber
        self.sink = sink if sink is not None else RecordingBrainSink()
        self.permission = permission_gate if permission_gate is not None else MicPermissionGate(granted=True)
        self.indicator = indicator if indicator is not None else MicIndicator()
        self.journal = journal
        self.vad = vad if vad is not None else VoiceActivityDetector()
        self._clock = clock or time.monotonic
        self.chunk_ms = int(getattr(config, "client_mic_chunk_ms", 200) or 200) if config is not None else 200
        self.frame_ms = int(getattr(config, "voice_frame_ms", 20) or 20) if config is not None else 20
        self.sample_rate = 16000
        self.ptt_binding = (getattr(config, "client_ptt_binding", "") if config is not None else "") or "Control+Space"
        self.state = "idle"; self.voice_available = None; self.unavailable_message = ""
        self.events = []; self._seq = 0; self._chunk_index = 0; self._words = []
        self._press_ts = None; self._release_ts = None; self._final_sent = False
        self.dropped_after_release = 0; self.audio_chunks_streamed = 0
        self.audio_streaming_refusals = 0; self.amendment_signals = []
    @property
    def chunk_bytes(self): return int(self.sample_rate * self.chunk_ms / 1000) * 2
    @property
    def frame_interval_s(self): return self.frame_ms / 1000.0
    @property
    def mic_live(self): return self.state == "live"
    def _now(self, ts): return float(ts) if ts is not None else float(self._clock())
    def _emit(self, event: dict) -> dict:
        self.events.append(dict(event)); return self.sink.receive(event)
    def start_session(self, ts=None) -> dict:
        verdict = self.permission.check()
        self.voice_available = bool(verdict["granted"]); self.unavailable_message = verdict.get("message", "")
        if not self.voice_available:
            self.state = "denied"; self.indicator.set(False, self._now(ts))
            if self.journal: self.journal.log("mic_denied_session", self.unavailable_message, "client")
        elif self.state == "denied": self.state = "idle"
        return {"voice_available": self.voice_available, "message": self.unavailable_message,
                "permission_source": verdict.get("source", ""), "typed_available": True}
    def status(self) -> dict:
        return {"state": self.state, "voice_available": self.voice_available, "message": self.unavailable_message,
                "mic_live": self.mic_live, "indicator_lit": self.indicator.lit, "typed_available": True,
                "ptt_binding": self.ptt_binding, "segments": len(self.vad.segments),
                "dropped_after_release": self.dropped_after_release, "audio_chunks_streamed": self.audio_chunks_streamed}
    def press(self, ts=None, frame_seq=None, task_id="") -> dict:
        ts = self._now(ts)
        if self.state == "live": return {"accepted": False, "reason": "already_held"}
        if self.voice_available is None: self.start_session(ts=ts)
        if not self.voice_available:
            self.indicator.set(False, ts)
            return {"accepted": False, "reason": "mic_denied", "message": self.unavailable_message or VOICE_UNAVAILABLE_MESSAGE, "typed_available": True}
        if callable(getattr(self.sink, "is_acting", None)) and self.sink.is_acting():
            signal = {"kind": "amendment_signal", "stage": STAGE_AMENDMENT, "ts": ts, "never_merged": True,
                      "detail": "new speech while a task is acting: amendment/pause signal, not a silent merge"}
            self.amendment_signals.append(signal); self._emit(signal)
        self.state = "live"; self._press_ts = ts; self._release_ts = None; self._final_sent = False
        self._words = []; self._chunk_index = 0
        self.vad = VoiceActivityDetector(self.vad.threshold_rms, self.vad.hangover_chunks)
        if self.transcriber is not None and hasattr(self.transcriber, "reset"): self.transcriber.reset()
        if self.source is not None and hasattr(self.source, "start"): self.source.start()
        if hasattr(self.source, "reset"): self.source.reset()
        self.indicator.set(True, ts)
        if self.journal: self.journal.log("mic_press", f"binding={self.ptt_binding}", "client")
        self._emit({"kind": "utterance_begin", "stage": STAGE_HEARING, "ts": ts, "frame_seq": frame_seq, "task_id": task_id})
        return {"accepted": True, "mic_live": True, "indicator_lit": True}
    def feed_chunk(self, pcm: bytes, ts=None):
        ts = self._now(ts)
        if self.state != "live":
            if self._release_ts is not None:
                self.dropped_after_release += 1
                return {"dropped": True, "late": ts > self._release_ts + self.frame_interval_s, "reason": "after_release"}
            return None
        vad_event = self.vad.feed(pcm); result = {"vad": vad_event, "partial": None}
        if not vad_event["voiced"] or self.transcriber is None: return result
        out = self.transcriber.transcribe_chunk(pcm, self._chunk_index); self._chunk_index += 1
        text = str(out.get("text", "")).strip()
        if not text: return result
        self._words.append(text); cumulative = " ".join(self._words); self._seq += 1
        partial = {"kind": "transcript_partial", "stage": STAGE_TRANSCRIPT, "seq": self._seq, "text": cumulative, "ts": ts, "while_speaking": True, "partial_kind": out.get("kind", "")}
        self._emit(partial); result["partial"] = partial; return result
    def pump(self, ts=None):
        if self.state != "live" or self.source is None: return None
        pcm = self.source.read(self.chunk_bytes)
        if not pcm: return None
        return self.feed_chunk(pcm, ts=ts)
    def pump_all(self, ts=None):
        out = []
        while True:
            r = self.pump(ts=ts)
            if r is None: break
            out.append(r)
        return out
    def release(self, ts=None):
        ts = self._now(ts)
        if self.state != "live": return None
        self.state = "idle"; self._release_ts = ts; self.vad.flush()
        if self.source is not None and hasattr(self.source, "stop"): self.source.stop()
        self.indicator.set(False, ts)
        final_text = " ".join(self._words).strip()
        if not self._final_sent:
            self._final_sent = True; self._seq += 1
            self._emit({"kind": "transcript_final", "stage": STAGE_TRANSCRIPT, "seq": self._seq, "text": final_text, "ts": ts, "final": True, "segments": len(self.vad.segments)})
        if self.journal: self.journal.log("mic_release", f"words={len(self._words)}", "client")
        return {"final": True, "text": final_text, "seq": self._seq, "segments": list(self.vad.segments)}
    def stream_audio_chunk(self, pcm: bytes, ts=None) -> dict:
        enabled = bool(getattr(self.config, "voice_live_audio_streaming_enabled", False)) if self.config is not None else False
        if not enabled:
            self.audio_streaming_refusals += 1
            return {"enabled": False, "reason": "reserved_not_enabled_by_decision", "mode": "transcripts_only_v1", "streamed": self.audio_chunks_streamed}
        self.audio_chunks_streamed += 1
        return self._emit({"kind": "audio_chunk", "stage": STAGE_HEARING, "ts": self._now(ts), "bytes": len(pcm or b"")})
    def submit_typed(self, text, plan_lines=None) -> dict:
        if hasattr(self.sink, "submit_text"): return self.sink.submit_text(text, plan_lines=plan_lines)
        return self._emit({"kind": "typed_input", "stage": STAGE_TRANSCRIPT, "text": text}) or {"accepted": True, "kind": "text"}
    def bind_hotkeys(self, registry):
        registry.bind("push_to_talk", self.ptt_binding)
        registry.on_ptt_press = lambda: self.press()
        registry.on_ptt_release = lambda: self.release()
        return registry
