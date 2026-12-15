"""Local transcription and local voice pipeline (SF-027).
Clean-room, original code.

The TURN-BASED local voice pipeline: a spoken turn is captured as a
real WAV, chunked by the real SF-020/SF-026 chunker, transcribed by the
SF-012 transcriber ROLE (a per-role `vendor:model` selection with a
config-only endpoint - interchangeable without code changes), planned
and decided from the LOCAL transcript, and executed only through the
ordinary gated SF-013/SF-006 path. Optional local spoken replies render
on this machine. A complete voice task therefore runs with NOTHING
leaving the machine, and that is proven, not asserted: the pipeline
refuses any non-local provider endpoint BEFORE connecting, and the run
record carries the SF-012 connection log with an external-connection
count of zero.

Stage law (SF-024, Veyrunn): "Hearing is not understanding, and
understanding is not authorization." The stages stay DISTINCT in every
run record - hearing (chunking/VAD over the WAV), transcription (the
transcriber role's text), interpretation (plan lines from the planner
role), judgment (SF-014 decider verdicts + the SF-009 gate inside the
planner's dispatch path), execution (SF-006 dispatcher results). This
module has NO execute/dispatch surface of its own. Raw audio streaming
to live providers stays refused by default
(voice_live_audio_streaming_enabled=False, SF-024); this pipeline is
transcripts-only. Transcriber engines stay confined to the in-house
families (whisper.cpp / faster-whisper / sherpa, SF-024): the stack
name is validated by the config loader and by SF-024's
validate_transcriber_stack - no fourth stack.

Transcript accuracy: the shipped recorded-clip set (CLIP_SET below) is
rendered to real WAV fixtures (deterministic tone-burst word encoding;
the clips are data, the DECODERS are the engines under test) and scored
per clip. The wave's stated threshold is WER <= 0.20 (config
local_voice_wer_threshold, file/env only). Every clip's WER is
recorded PER CLIP in the run record; clips above the threshold are
listed as failures by name - never averaged away.

HONEST ENGINE GAP: no real STT engine (whisper.cpp / faster-whisper /
sherpa) is installed on purplelongship at this banking, so the battery
drives the pipeline through the SF-012 transcriber provider interface
against real local HTTP transcription services (SF-012 pattern) whose
decoders genuinely decode the WAV bytes they receive over HTTP. Live
proof with a real local STT engine is still owed (see PMM SF-027).
"""
from __future__ import annotations
import base64, io, math, struct, wave
from dataclasses import dataclass, field
from snowfall.brain.providers import is_local_host
from snowfall.brain.voice import validate_transcriber_stack
from snowfall.client.audio import WavFixtureSource
from snowfall.client.mic_pipeline import VoiceActivityDetector

STAGES = ("hearing", "transcription", "interpretation", "judgment", "execution")
DEFAULT_WER_THRESHOLD = 0.20

# ---------------------------------------------------------------- WER --
def _norm_words(text):
    return [w.strip(".,!?;:").lower() for w in str(text or "").split() if w.strip(".,!?;")]

def word_error_rate(reference, hypothesis):
    """Word-level Levenshtein WER with the error breakdown kept."""
    ref, hyp = _norm_words(reference), _norm_words(hypothesis)
    n, m = len(ref), len(hyp)
    # dp[i][j] = edits to turn ref[:i] into hyp[:j]
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1): dp[i][0] = i
    for j in range(m + 1): dp[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
    # backtrace for S/D/I counts
    subs = dels = ins = 0; i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and ref[i - 1] == hyp[j - 1]: i -= 1; j -= 1
        elif i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + 1: subs += 1; i -= 1; j -= 1
        elif i > 0 and dp[i][j] == dp[i - 1][j] + 1: dels += 1; i -= 1
        else: ins += 1; j -= 1
    wer = (dp[n][m] / n) if n else (0.0 if m == 0 else 1.0)
    return {"wer": round(wer, 4), "substitutions": subs, "deletions": dels,
            "insertions": ins, "reference_words": n, "hypothesis_words": m}

# ------------------------------------------------------- shipped clips --
# Vocabulary of the shipped clip set: each word renders as one tone
# burst at a distinct frequency (rendering is fixture DATA; decoding is
# the engine's work). Degradations are part of the clip spec so the
# battery's failures are real properties of the audio, not of scoring.
CLIP_VOCABULARY = ("open", "close", "save", "notes", "report", "file",
                   "window", "the", "please", "now", "send", "delete")
WORD_FREQUENCIES = {w: 400.0 + 90.0 * i for i, w in enumerate(CLIP_VOCABULARY)}
BURST_S = 0.09; GAP_S = 0.03; SAMPLE_RATE = 16000

@dataclass(frozen=True)
class ClipSpec:
    clip_id: str; words: tuple; degradation: str = "clean"
    @property
    def reference(self): return " ".join(self.words)

CLIP_SET = (
    ClipSpec("clip-01", ("open", "notes", "file", "now")),
    ClipSpec("clip-02", ("save", "the", "report", "please")),
    ClipSpec("clip-03", ("close", "the", "window", "now")),
    ClipSpec("clip-04", ("open", "report", "file"), degradation="drop_word"),
    ClipSpec("clip-05", ("send", "the", "file", "now"), degradation="swap_word"),
    ClipSpec("clip-06", ("delete", "the", "notes", "file"), degradation="drop_two"),
    ClipSpec("clip-07", ("please", "save", "notes", "now"), degradation="noise"),
)

def _rendered_words(spec):
    words = list(spec.words)
    if spec.degradation == "drop_word": words = words[:-1]
    elif spec.degradation == "drop_two": words = words[::2]
    elif spec.degradation == "swap_word": words = ["close" if w == "send" else w for w in words]
    return words

def render_clip_wav(spec, sample_rate=SAMPLE_RATE):
    """Render a clip spec to a real mono 16-bit WAV (bytes). Noise
    degradation mixes a deterministic broadband hiss at ~0.35 of the
    burst amplitude - decoders must earn their transcript."""
    pcm = bytearray(); state = 1234567
    def noise_sample():
        nonlocal state
        state = (1103515245 * state + 12345) % (2 ** 31)
        return (state / float(2 ** 31)) * 2.0 - 1.0
    for word in _rendered_words(spec):
        freq = WORD_FREQUENCIES[word]
        for i in range(int(BURST_S * sample_rate)):
            t = i / sample_rate
            v = 0.7 * math.sin(2 * math.pi * freq * t)
            if spec.degradation == "noise": v += 0.25 * noise_sample()
            pcm += struct.pack("<h", int(12000 * max(-1.0, min(1.0, v))))
        for _ in range(int(GAP_S * sample_rate)):
            v = 0.25 * noise_sample() if spec.degradation == "noise" else 0.0
            pcm += struct.pack("<h", int(12000 * v))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sample_rate); w.writeframes(bytes(pcm))
    return buf.getvalue()

# ------------------------------------------------------------- speakers --
class RecordingSpeaker:
    """Test/local speaker sink: records spoken replies verbatim."""
    kind = "recording"
    def __init__(self): self.utterances = []
    def speak(self, text):
        self.utterances.append(str(text))
        return {"spoken": True, "kind": self.kind, "chars": len(str(text))}

class WavRenderSpeaker:
    """Renders a spoken reply to a real WAV file on this machine using
    the clip-set tone encoding for known words (unknown words render as
    a neutral burst). Honestly labelled: an encoded audio render, not
    a human-voice TTS engine - no real local TTS engine is installed."""
    kind = "wav_render_encoded"
    def __init__(self, path): self.path = str(path); self.utterances = []
    def speak(self, text):
        words = [w if w in WORD_FREQUENCIES else "the" for w in _norm_words(text)]
        spec = ClipSpec("reply", tuple(words[:12]) or ("the",))
        data = render_clip_wav(spec)
        with open(self.path, "wb") as fh: fh.write(data)
        self.utterances.append(str(text))
        return {"spoken": True, "kind": self.kind, "path": self.path, "bytes": len(data)}

# ------------------------------------------------------------- pipeline --
class NonLocalEndpointError(ValueError):
    code = "non_local_endpoint_refused"

class LocalVoicePipeline:
    """Turn-based local voice pipeline (see module docstring). One
    turn = one WAV in, one run record out. The pipeline orchestrates
    hearing/transcription/interpretation/judgment/execution as
    separate stages and owns no execution surface itself."""
    def __init__(self, config, orchestrator, planner=None, decider=None, speaker=None, journal=None):
        self.config = config; self.orchestrator = orchestrator
        self.planner = planner; self.decider = decider; self.speaker = speaker
        self.journal = journal; self.run_records = []
        self.stack = validate_transcriber_stack(getattr(config, "voice_transcriber_stack", "") if config else "")
        self.wer_threshold = float(getattr(config, "local_voice_wer_threshold", DEFAULT_WER_THRESHOLD) or DEFAULT_WER_THRESHOLD) if config else DEFAULT_WER_THRESHOLD
        self.spoken_replies_enabled = bool(getattr(config, "local_voice_spoken_replies_enabled", False)) if config else False
        self.chunk_ms = int(getattr(config, "client_mic_chunk_ms", 200) or 200) if config else 200

    # -- locality gate: refuse BEFORE any connection is attempted --
    def non_local_roles(self):
        bad = []
        for role in ("planner", "decider", "realtime", "transcriber"):
            ep = str(getattr(self.config, f"provider_{role}_endpoint", "") or "") if self.config else ""
            if not ep: continue
            from urllib.parse import urlparse
            host = urlparse(ep).hostname or ""
            if not is_local_host(host): bad.append({"role": role, "host": host})
        return bad
    def assert_local_only(self):
        bad = self.non_local_roles()
        if bad:
            raise NonLocalEndpointError(f"local voice pipeline refuses non-local provider endpoints: {bad}")
        return True
    def connection_report(self):
        log = list(getattr(self.orchestrator, "connection_log", []) or [])
        hosts = [str(e.get("host", "")) for e in log if isinstance(e, dict)]
        external = [h for h in hosts if not is_local_host(h)]
        return {"connections_attempted": len(log), "hosts": hosts,
                "external_connections": len(external), "external_hosts": external,
                "all_local": not external}

    # -- hearing + transcription stages --
    def hear(self, wav_bytes):
        """Chunk a real WAV through the real SF-020 chunker path
        (WavFixtureSource, config-sized chunks) with SF-026 VAD
        segmentation. Returns the hearing stage record + PCM total."""
        src = WavFixtureSource(bytes(wav_bytes))
        chunk_bytes = int(src.sample_rate * self.chunk_ms / 1000) * 2
        vad = VoiceActivityDetector()
        chunks = 0; voiced = 0; total = 0
        while True:
            pcm = src.read(chunk_bytes)
            if not pcm: break
            chunks += 1; total += len(pcm)
            if vad.feed(pcm)["voiced"]: voiced += 1
        vad.flush()
        return {"stage": "hearing", "chunks": chunks, "voiced_chunks": voiced,
                "pcm_bytes": total, "sample_rate": src.sample_rate, "chunk_ms": self.chunk_ms}
    def transcribe_wav(self, wav_bytes):
        self.assert_local_only()
        hearing = self.hear(wav_bytes)
        resp = self.orchestrator.transcribe(base64.b64encode(bytes(wav_bytes)).decode(), audio_format="wav")
        transcription = {"stage": "transcription", "text": resp.text, "role": resp.role,
                         "vendor": resp.vendor, "model": resp.model,
                         "latency_ms": round(float(resp.latency_ms), 3),
                         "budget_ms": int(resp.budget_ms), "over_budget": bool(resp.over_budget),
                         "stack": self.stack}
        return hearing, transcription

    # -- one full turn --
    def run_turn(self, wav_bytes, plan_provider=None, task_id=""):
        self.assert_local_only()
        hearing, transcription = self.transcribe_wav(wav_bytes)
        text = transcription["text"]
        # interpretation: plan lines from the planner role (or an
        # injected plan_provider seam, the SF-024 pattern)
        if plan_provider is not None:
            lines = list(plan_provider(text) or [])
        elif self.orchestrator is not None and self.planner is not None:
            lines = [ln.strip() for ln in self.orchestrator.plan(text).text.splitlines() if ln.strip()]
        else:
            lines = []
        interpretation = {"stage": "interpretation", "transcript": text, "plan_lines": lines}
        # judgment: SF-014 decider verdicts over the transcript; the
        # gate itself judges inside the planner dispatch path (SF-009)
        judgment = {"stage": "judgment", "decider": None, "gate": "planner_dispatch_path"}
        if self.decider is not None:
            addressed = self.decider.addressed_to_agent(text)
            judgment["decider"] = {"addressed_to_agent": addressed.to_record() if hasattr(addressed, "to_record") else dict(addressed)}
        # execution: ONLY through the SF-013 planner + SF-006 dispatcher
        execution = {"stage": "execution", "plan_id": "", "dispatched": [], "step_results": []}
        if self.planner is not None and lines:
            self.planner.feed_transcript_event(text, final=True)
            plan = self.planner.new_plan(intent_text=text, task_id=task_id or "", speculative=False)
            steps = [self.planner.feed_line(plan.plan_id, ln) for ln in lines]
            execution["plan_id"] = plan.plan_id
            execution["dispatched"] = [s.step_id for s in steps if s is not None]
            execution["step_results"] = [{"step_id": s.step_id, "status": s.status,
                                          "result": s.result} for s in steps if s is not None]
        record = {"kind": "local_voice_turn", "stages": [hearing, transcription, interpretation, judgment, execution],
                  "transcript": text, "mode": str(getattr(self.config, "mode", "") or ""),
                  "spoken_reply": None, "locality": self.connection_report()}
        if self.spoken_replies_enabled and self.speaker is not None:
            summary = f"done: {text}" if execution["dispatched"] else f"heard: {text}"
            record["spoken_reply"] = self.speaker.speak(summary)
        self.run_records.append(record)
        if self.journal is not None:
            try: self.journal.log("local_voice_turn", f"transcript={text!r} dispatched={len(execution['dispatched'])} external={record['locality']['external_connections']}")
            except Exception: pass
        return record

    # -- accuracy battery --
    def score_clip_set(self, clips=CLIP_SET, threshold=None):
        """Transcribe the shipped clip set through the configured
        transcriber role and score PER CLIP. Failures (WER above the
        threshold) are listed by name, never averaged away."""
        self.assert_local_only()
        thr = self.wer_threshold if threshold is None else float(threshold)
        per_clip = []; failures = []
        for spec in clips:
            wav = render_clip_wav(spec)
            hearing, transcription = self.transcribe_wav(wav)
            score = word_error_rate(spec.reference, transcription["text"])
            passed = score["wer"] <= thr
            entry = {"clip_id": spec.clip_id, "reference": spec.reference,
                     "hypothesis": transcription["text"], "degradation": spec.degradation,
                     "hearing_chunks": hearing["chunks"], **score, "passed": passed}
            per_clip.append(entry)
            if not passed: failures.append({"clip_id": spec.clip_id, "wer": score["wer"], "reference": spec.reference, "hypothesis": transcription["text"]})
        record = {"kind": "transcript_accuracy_battery", "threshold_wer": thr,
                  "transcriber": {"vendor": per_clip and "" or "", "stack": self.stack},
                  "clips": per_clip, "failures": failures,
                  "failure_count": len(failures), "clip_count": len(per_clip),
                  "locality": self.connection_report()}
        if per_clip:
            d = self.orchestrator.descriptor("transcriber") if self.orchestrator is not None else None
            if d is not None: record["transcriber"] = {"vendor": d.vendor, "model": d.model, "stack": self.stack}
        self.run_records.append(record)
        return record
