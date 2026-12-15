"""SF-026 acceptance battery: microphone pipeline and push-to-talk.

PROVEN HERE (headless, on purplelongship): the client-side mic path
wired to the real SF-024 brain VoicePipeline and, separately, to a
recording v1 sink - granted-permission press on the configured chord,
real WAV fixture capture through the real chunker, VAD segmentation,
ordered partials followed by exactly one final, the indicator lit
exactly while the mic is live, no audio/transcript after release plus
one frame interval, mic-denied typed parity against the real planner/
dispatcher, and the interrupt/amendment signal when speech starts
during an acting task. Reserved raw-audio streaming stays refused by
default (SF-024 ruling respected). Also proven: the SF-020 ClientCore
mic indicator now lights at press, not at the first partial (SF-026
defect fix in client/core.py).

NOT proven here: a live session on a real desktop with a real
microphone, a real portal picker grant, and a real local STT engine -
no live mic / interactive Wayland session was attached to this
detached run. That remains a live-session proof obligation (recorded
in PROJECT_MEMORY_MAP), not a claim.
"""
import os, struct, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.protocol.core import Journal
from snowfall.protocol.commands import CommandDispatcher
from snowfall.brain.planner import PlannerLoop
from snowfall.brain.voice import VoicePipeline
from snowfall.client.audio import WavFixtureSource, make_speech_like_wav
from snowfall.client.core import ClientCore, TrayIndicator
from snowfall.client.hotkeys import HotkeyRegistry
from snowfall.client.mic_pipeline import (
    MicIndicator, MicPermissionGate, MicPipeline, FakeMicPortal,
    RecordingBrainSink, ScriptedTranscriber, VoiceActivityDetector,
    VoicePipelineBrainSink, VOICE_UNAVAILABLE_MESSAGE, pcm_rms)

SENTENCE = "open notes.txt please"

def loud_chunk(ms=200, rate=16000, amp=12000):
    n = int(rate * ms / 1000)
    return b"".join(struct.pack("<h", amp if i % 2 else -amp) for i in range(n))

def quiet_chunk(ms=200, rate=16000):
    return b"\x00\x00" * int(rate * ms / 1000)

class SequenceSource:
    def __init__(self, chunks):
        self.chunks = list(chunks); self.started = 0; self.stopped = 0
    def start(self): self.started += 1
    def stop(self): self.stopped += 1
    def read(self, nbytes): return self.chunks.pop(0) if self.chunks else b""

def make_pipeline(sink=None, granted=True, config=None, chunks=None, tray=None):
    cfg = config or Config(mode="drive")
    src = SequenceSource(chunks if chunks is not None else [loud_chunk()] * 3)
    gate = MicPermissionGate(transport=FakeMicPortal(granted=granted))
    ind = MicIndicator(tray=tray)
    pipe = MicPipeline(config=cfg, source=src, transcriber=ScriptedTranscriber(SENTENCE),
                       sink=sink or RecordingBrainSink(), permission_gate=gate,
                       indicator=ind, journal=Journal())
    return pipe, src, ind

def make_brain():
    cfg = Config(mode="drive")
    disp = CommandDispatcher(config=cfg, session_mode="drive")
    pl = PlannerLoop(disp, config=cfg, journal=Journal())
    pl.feed_frame_event(7, geometry_version=1, ts_s=100.0)
    vp = VoicePipeline(pl, plan_provider=lambda t: ["type notes.txt | target=win-A"], config=cfg)
    return cfg, disp, pl, vp

class TestFixtureSessionAcceptance(unittest.TestCase):
    def test_ordered_partials_then_one_final_no_audio_after_release(self):
        sink = RecordingBrainSink(); pipe, src, ind = make_pipeline(sink=sink)
        self.assertTrue(pipe.start_session(ts=100.0)["voice_available"])
        self.assertTrue(pipe.press(ts=100.0)["accepted"]); self.assertTrue(ind.lit)
        pipe.pump(ts=100.2); pipe.pump(ts=100.4); pipe.pump(ts=100.6)
        fin = pipe.release(ts=100.8); self.assertFalse(ind.lit)
        kinds = [e["kind"] for e in sink.events]
        self.assertEqual(kinds, ["utterance_begin", "transcript_partial", "transcript_partial", "transcript_partial", "transcript_final"])
        partials = [e for e in sink.events if e["kind"] == "transcript_partial"]
        finals = [e for e in sink.events if e["kind"] == "transcript_final"]
        self.assertEqual([p["seq"] for p in partials], [1, 2, 3])
        self.assertTrue(all(p["while_speaking"] for p in partials))
        self.assertEqual([p["text"] for p in partials], ["open", "open notes.txt", "open notes.txt please"])
        self.assertEqual(len(finals), 1); self.assertEqual(finals[0]["text"], SENTENCE)
        self.assertGreater(finals[0]["seq"], partials[-1]["seq"])
        before = len(sink.events)
        late = pipe.feed_chunk(loud_chunk(), ts=100.8 + 0.021)
        self.assertTrue(late["dropped"]); self.assertTrue(late["late"])
        pipe.feed_chunk(loud_chunk(), ts=101.5)
        self.assertEqual(len(sink.events), before); self.assertEqual(pipe.dropped_after_release, 2)
        self.assertEqual(fin["text"], SENTENCE)
    def test_indicator_lit_exactly_while_mic_live(self):
        tray = TrayIndicator(); pipe, src, ind = make_pipeline(tray=tray)
        pipe.start_session(ts=10.0)
        self.assertFalse(ind.lit); self.assertFalse(tray.mic_live)
        pipe.press(ts=11.0); self.assertTrue(ind.lit); self.assertTrue(tray.mic_live)
        pipe.pump(ts=11.2); self.assertTrue(ind.lit)
        pipe.release(ts=12.0); self.assertFalse(ind.lit); self.assertFalse(tray.mic_live)
        self.assertEqual(ind.history, [(11.0, True), (12.0, False)])
    def test_double_release_emits_no_second_final(self):
        sink = RecordingBrainSink(); pipe, _, _ = make_pipeline(sink=sink)
        pipe.start_session(ts=1.0); pipe.press(ts=1.0); pipe.pump(ts=1.2); pipe.release(ts=1.4)
        self.assertIsNone(pipe.release(ts=1.6))
        self.assertEqual(len([e for e in sink.events if e["kind"] == "transcript_final"]), 1)
    def test_wav_fixture_through_real_chunker_path(self):
        sink = RecordingBrainSink(); cfg = Config(mode="drive")
        pipe = MicPipeline(config=cfg, source=WavFixtureSource(make_speech_like_wav(seconds=1.2)),
                           transcriber=ScriptedTranscriber(SENTENCE), sink=sink,
                           permission_gate=MicPermissionGate(granted=True), indicator=MicIndicator(), journal=Journal())
        pipe.start_session(ts=0.0); pipe.press(ts=0.0); pipe.pump_all(ts=0.5)
        fin = pipe.release(ts=1.0)
        self.assertEqual(fin["text"], SENTENCE); self.assertGreater(len(pipe.vad.segments), 0)
    def test_client_core_indicator_lights_at_press_not_first_partial(self):
        cfg = Config(mode="drive")
        core = ClientCore(cfg, mic_source=SequenceSource([loud_chunk()]))
        self.assertFalse(core.indicator.mic_live)
        core.hotkeys.press(["control"], "space")
        self.assertTrue(core.ptt.held); self.assertTrue(core.indicator.mic_live)
        core.hotkeys.release(["control"], "space")
        self.assertFalse(core.ptt.held); self.assertFalse(core.indicator.mic_live)

class TestVadSegmentation(unittest.TestCase):
    def test_segments_split_on_silence_hangover(self):
        vad = VoiceActivityDetector(threshold_rms=300.0, hangover_chunks=2)
        self.assertGreater(pcm_rms(loud_chunk()), 300.0); self.assertEqual(pcm_rms(quiet_chunk()), 0.0)
        vad.feed(loud_chunk()); vad.feed(loud_chunk()); vad.feed(quiet_chunk()); vad.feed(quiet_chunk())
        vad.feed(loud_chunk()); segs = vad.flush()
        self.assertEqual(len(segs), 2); self.assertEqual(segs[0]["voiced_chunks"], 2); self.assertEqual(segs[1]["voiced_chunks"], 1)
    def test_silence_produces_no_partials(self):
        sink = RecordingBrainSink(); pipe, _, _ = make_pipeline(sink=sink, chunks=[quiet_chunk(), quiet_chunk()])
        pipe.start_session(ts=0.0); pipe.press(ts=0.0); pipe.pump(ts=0.2); pipe.pump(ts=0.4)
        fin = pipe.release(ts=0.6)
        self.assertEqual([e for e in sink.events if e["kind"] == "transcript_partial"], []); self.assertEqual(fin["text"], "")

class TestMicDeniedParity(unittest.TestCase):
    def test_denied_press_refused_plainly_indicator_dark(self):
        sink = RecordingBrainSink(); pipe, _, ind = make_pipeline(sink=sink, granted=False)
        st = pipe.start_session(ts=5.0)
        self.assertFalse(st["voice_available"]); self.assertTrue(st["typed_available"]); self.assertIn("Voice is unavailable", st["message"])
        r = pipe.press(ts=5.1)
        self.assertFalse(r["accepted"]); self.assertEqual(r["reason"], "mic_denied")
        self.assertFalse(ind.lit); self.assertEqual(ind.history, [])
        self.assertEqual(pipe.status()["message"], VOICE_UNAVAILABLE_MESSAGE)
    def test_revoked_grant_restart_denied_typed_still_completes(self):
        cfg, disp, pl, vp = make_brain(); sink = VoicePipelineBrainSink(vp)
        gate = MicPermissionGate(transport=FakeMicPortal(granted=True))
        pipe = MicPipeline(config=cfg, source=SequenceSource([loud_chunk()]), transcriber=ScriptedTranscriber(SENTENCE),
                           sink=sink, permission_gate=gate, indicator=MicIndicator(), journal=Journal())
        self.assertTrue(pipe.start_session(ts=100.0)["voice_available"])
        gate.revoke(); st = pipe.start_session(ts=101.0)
        self.assertFalse(st["voice_available"]); self.assertIn("Voice is unavailable", st["message"])
        out = pipe.submit_typed("open notes.txt", plan_lines=["type notes.txt | target=win-A"])
        self.assertTrue(out["accepted"]); self.assertEqual(len(disp.executions), 1)

class TestInterruptAmendment(unittest.TestCase):
    def test_speech_during_acting_is_amendment_never_merged(self):
        sink = RecordingBrainSink(acting=True); pipe, _, _ = make_pipeline(sink=sink)
        pipe.start_session(ts=200.0); pipe.press(ts=200.0)
        kinds = [e["kind"] for e in sink.events]
        self.assertEqual(kinds[0], "amendment_signal"); self.assertTrue(sink.events[0]["never_merged"])
        pipe.pump(ts=200.2); kinds = [e["kind"] for e in sink.events]
        self.assertLess(kinds.index("amendment_signal"), kinds.index("transcript_partial"))
        self.assertEqual(len(pipe.amendment_signals), 1)
    def test_brain_backed_interrupt_amends_open_plan(self):
        cfg, disp, pl, vp = make_brain()
        typed = vp.submit_text("open notes.txt"); open_plan = pl.plans[typed["plan_id"]]
        self.assertEqual(open_plan.status, "open")
        sink = VoicePipelineBrainSink(vp)
        pipe = MicPipeline(config=cfg, source=SequenceSource([loud_chunk()] * 3), transcriber=ScriptedTranscriber(SENTENCE),
                           sink=sink, permission_gate=MicPermissionGate(granted=True), indicator=MicIndicator(), journal=Journal())
        pipe.start_session(ts=110.0); pipe.press(ts=110.0, frame_seq=7)
        self.assertEqual(len(pipe.amendment_signals), 1)
        pipe.pump(ts=110.2); pipe.pump(ts=110.4); pipe.pump(ts=110.6); pipe.release(ts=110.8)
        self.assertEqual(len(open_plan.steps), 1)
        self.assertTrue([e for e in vp.events if e["kind"] == "amendment_signal"])

class TestBrainEndToEnd(unittest.TestCase):
    def test_fixture_sentence_reaches_brain_as_partials_and_final(self):
        cfg, disp, pl, vp = make_brain(); sink = VoicePipelineBrainSink(vp)
        pipe = MicPipeline(config=cfg, source=SequenceSource([loud_chunk()] * 3), transcriber=ScriptedTranscriber(SENTENCE),
                           sink=sink, permission_gate=MicPermissionGate(granted=True), indicator=MicIndicator(), journal=Journal())
        pipe.start_session(ts=100.0); pipe.press(ts=100.0, frame_seq=7)
        pipe.pump(ts=100.2); pipe.pump(ts=100.4); pipe.pump(ts=100.6); pipe.release(ts=100.8)
        partials = [e for e in pl.events if e["kind"] == "transcript_partial"]
        finals = [e for e in pl.events if e["kind"] == "transcript_final"]
        self.assertEqual(len(partials), 3); self.assertEqual(len(finals), 1)
        utt = list(vp.utterances.values())[0]
        self.assertTrue(utt.closed); self.assertEqual(utt.final_text, SENTENCE)

class TestChordAndStreamingDiscipline(unittest.TestCase):
    def test_default_and_remapped_chord(self):
        pipe, _, _ = make_pipeline(); self.assertEqual(pipe.ptt_binding, "Control+Space")
        cfg = Config(mode="drive"); cfg.client_ptt_binding = "Control+Alt+V"
        pipe2, _, _ = make_pipeline(config=cfg); self.assertEqual(pipe2.ptt_binding, "Control+Alt+V")
        reg = HotkeyRegistry(Journal()); pipe2.bind_hotkeys(reg)
        self.assertEqual(reg.bindings["push_to_talk"], "Control+Alt+V")
        reg.press(["control", "alt"], "v"); self.assertTrue(pipe2.mic_live)
        reg.release(["control", "alt"], "v"); self.assertFalse(pipe2.mic_live)
    def test_reserved_audio_streaming_refused_by_default(self):
        pipe, _, _ = make_pipeline()
        r = pipe.stream_audio_chunk(loud_chunk(), ts=1.0)
        self.assertFalse(r["enabled"]); self.assertEqual(r["streamed"], 0); self.assertEqual(pipe.audio_chunks_streamed, 0)
        self.assertEqual(Config().voice_live_audio_streaming_enabled, False)
    def test_hearing_is_not_authorization_no_execution_surface(self):
        pipe, _, _ = make_pipeline()
        for name in ("execute", "dispatch", "decide", "approve", "inject"):
            self.assertFalse(hasattr(pipe, name), name)
        pipe.start_session(ts=0.0); pipe.press(ts=0.0); pipe.pump(ts=0.2); pipe.release(ts=0.4)
        stages = {e.get("stage") for e in pipe.sink.events}
        self.assertTrue(stages <= {"hearing", "transcript", "amendment_signal"})

if __name__ == "__main__":
    unittest.main()
