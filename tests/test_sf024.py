"""SF-024 acceptance battery: voice pipeline, streaming speech, acting
while speaking. Real machinery: SF-013 PlannerLoop + SF-006 dispatcher,
SF-018 InterruptController, SF-012 ProviderOrchestrator against real
local HTTP provider services (loopback). Deterministic timestamps are
passed explicitly so plan-before-utterance-end is measured from the
run log, not wall-clock luck. Live mic/Wayland proof still owed
(headless detached run - see PROJECT_MEMORY_MAP SF-024)."""
import json, os, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal, State, StateMachine
from snowfall.protocol.commands import CommandDispatcher
from snowfall.brain.planner import PlannerLoop
from snowfall.brain.interrupt import InterruptController
from snowfall.brain.providers import ProviderOrchestrator
from snowfall.brain.voice import (ALLOWED_TRANSCRIBER_STACKS, EchoGuard, ProviderTranscriberAdapter,
    VoicePipeline, is_correction, is_stop_phrase, validate_transcriber_stack)

def make_planner():
    cfg = Config(mode="drive")
    disp = CommandDispatcher(config=cfg, session_mode="drive")
    pl = PlannerLoop(disp, config=cfg, journal=Journal())
    pl.feed_frame_event(7, geometry_version=1, ts_s=100.0)
    return pl, disp

def provider_for(text):
    # deterministic intent->plan-lines provider (planner-role stand-in at
    # the plan_provider seam; production binds SF-012 planner role text)
    if "other file" in text or "report.txt" in text:
        return ["type report.txt | target=win-A", "say opened | target=win-A"]
    if "notes.txt" in text:
        return ["type notes.txt | target=win-A", "say opened | target=win-A"]
    if "send" in text:
        return ["type recipient=boss hello | target=win-A"]
    return ["type notes.txt | target=win-A"]

def make_controller(planner=None):
    cfg = Config(mode="drive"); journal = Journal(); machine = StateMachine(journal)
    machine.walk_to_ready(); machine.transition(State.LIVE, "test")
    ctl = InterruptController(config=cfg, machine=machine, journal=journal, planner=planner)
    return ctl, machine

def make_provider_server():
    hits = []
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, o):
            b=json.dumps(o).encode(); self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            hits.append(("GET", self.path))
            self._send({"data":[{"id":"m"}], "capabilities":{"streaming":True,"interaction_shape":"turn-based"}}) if self.path=="/models" else (self.send_response(404), self.end_headers())
        def do_POST(self):
            n=int(self.headers.get("Content-Length") or 0); rec=json.loads(self.rfile.read(n) or b"{}"); hits.append(("POST", self.path))
            if self.path=="/audio/transcriptions": self._send({"text":"open notes.txt"}); return
            if self.path=="/chat/completions": self._send({"choices":[{"message":{"content":"realtime-ok"}}]}); return
            self.send_response(404); self.end_headers()
    srv=ThreadingHTTPServer(("127.0.0.1",0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, hits, f"http://127.0.0.1:{srv.server_address[1]}"

class SF024Streaming(unittest.TestCase):
    def test_plan_activity_before_utterance_ends_from_log_timestamps(self):
        pl, disp = make_planner(); vp = VoicePipeline(pl, plan_provider=provider_for, config=Config(mode="drive"))
        u = vp.begin_utterance(frame_seq=7, ts=100.0)
        r = vp.feed_partial(u, "open notes.txt", ts=100.2)
        self.assertEqual(r["kind"], "speculative_plan")
        # visible plan activity, but nothing dispatched yet (provisional)
        plan = pl.plans[r["plan_id"]]
        self.assertEqual([s.status for s in plan.steps], ["provisional", "provisional"])
        self.assertEqual(len(disp.executions), 0)
        act = [e for e in vp.events if e["kind"]=="plan_activity"][0]
        vp.feed_final(u, "open notes.txt and click save", ts=101.0)
        end = [e for e in pl.events if e["kind"]=="utterance_end"][0]
        self.assertLess(act["at"], end["at"], "plan activity must precede utterance end in run log")
        self.assertLess(act["at"], 101.0)
        self.assertEqual([s.status for s in plan.steps], ["dispatched", "dispatched"])
        self.assertEqual(len(disp.executions), 2)
    def test_onset_frame_binding(self):
        pl, disp = make_planner(); vp = VoicePipeline(pl, plan_provider=provider_for, config=Config(mode="drive"))
        u = vp.begin_utterance(frame_seq=7, ts=100.0)
        r = vp.feed_partial(u, "open notes.txt", ts=100.1)
        plan = pl.plans[r["plan_id"]]
        self.assertEqual(u.onset_frame_seq, 7); self.assertEqual(plan.base_frame_seq, 7)
        pl.feed_frame_event(99, geometry_version=2, ts_s=100.5)  # later frame must not re-ground the plan
        self.assertEqual(plan.base_frame_seq, 7)
    def test_final_closes_utterance_one_final_only(self):
        pl, disp = make_planner(); vp = VoicePipeline(pl, plan_provider=provider_for, config=Config(mode="drive"))
        u = vp.begin_utterance(frame_seq=7, ts=100.0); vp.feed_partial(u, "open notes.txt", ts=100.1)
        vp.feed_final(u, "open notes.txt", ts=100.4)
        self.assertTrue(u.closed); self.assertEqual(u.final_text, "open notes.txt")
        finals = [e for e in pl.events if e["kind"]=="transcript_final"]
        self.assertEqual(len(finals), 1)
    def test_reserved_audio_chunk_streaming_refused_by_default(self):
        pl, disp = make_planner(); vp = VoicePipeline(pl, plan_provider=provider_for, config=Config(mode="drive"))
        r = vp.enable_audio_chunk_streaming()
        self.assertFalse(r["enabled"]); self.assertEqual(r["mode"], "transcripts_only_v1"); self.assertEqual(vp.audio_chunks_streamed, 0)
    def test_speculative_send_held_until_final(self):
        pl, disp = make_planner(); vp = VoicePipeline(pl, plan_provider=provider_for, config=Config(mode="drive"))
        u = vp.begin_utterance(frame_seq=7, ts=100.0)
        r = vp.feed_partial(u, "send the message", ts=100.1)
        plan = pl.plans[r["plan_id"]]
        self.assertEqual(plan.steps[0].status, "held_speculative"); self.assertEqual(len(disp.executions), 0)

class SF024Correction(unittest.TestCase):
    def test_mid_utterance_correction_replaces_steps_discarded_never_execute(self):
        pl, disp = make_planner(); vp = VoicePipeline(pl, plan_provider=provider_for, config=Config(mode="drive"))
        u = vp.begin_utterance(frame_seq=7, ts=100.0)
        r1 = vp.feed_partial(u, "open notes.txt", ts=100.2)
        old_plan = pl.plans[r1["plan_id"]]; old_ids = [s.step_id for s in old_plan.steps]
        self.assertTrue(is_correction("no, the other file"))
        r2 = vp.feed_partial(u, "no, the other file report.txt open report.txt", ts=100.5)
        self.assertEqual(r2["kind"], "correction"); self.assertEqual(set(r2["discarded"]), set(old_ids))
        self.assertTrue(all(s.status=="discarded" for s in old_plan.steps))
        vp.feed_final(u, "open report.txt", ts=101.0)
        executed_cmds = [str(e) for e in disp.executions]
        self.assertNotIn("notes.txt", " ".join(executed_cmds))
        self.assertEqual(len(disp.executions), 2)  # only corrected plan's steps
        new_plan = pl.plans[vp.active_plan_id]
        self.assertIn("report.txt", new_plan.steps[0].command_line)
    def test_new_speech_during_plan_is_amendment_never_silent_merge(self):
        pl, disp = make_planner(); vp = VoicePipeline(pl, plan_provider=provider_for, config=Config(mode="drive"))
        u = vp.begin_utterance(frame_seq=7, ts=100.0); vp.feed_partial(u, "open notes.txt", ts=100.1); vp.feed_final(u, "open notes.txt", ts=100.3)
        before = len(pl.plans[vp.active_plan_id].steps)
        u2 = vp.begin_utterance(frame_seq=7, ts=102.0)
        self.assertEqual(u2.amendment_of, vp.active_plan_id)
        self.assertTrue(any(e["kind"]=="amendment_signal" for e in vp.events))
        self.assertEqual(len(pl.plans[vp.active_plan_id].steps), before, "no silent merge into running plan")

class SF024Stop(unittest.TestCase):
    def test_spoken_stop_at_frame_boundary_pauses_within_budget_awaiting_resume(self):
        pl, disp = make_planner(); ctl, machine = make_controller(planner=pl)
        vp = VoicePipeline(pl, plan_provider=provider_for, config=Config(mode="drive"), controller=ctl)
        u = vp.begin_utterance(frame_seq=7, ts=100.0); vp.feed_partial(u, "open notes.txt", ts=100.1)
        r = vp.feed_audio_frame(pcm=b"\x01\x00"*160, transcript="stop", frame_seq=8, ts=200.0)
        self.assertEqual(r["kind"], "voice_stop"); self.assertTrue(r["within_budget"], r); self.assertLessEqual(r["latency_ms"], 250.0)
        self.assertTrue(vp.paused); self.assertTrue(r["awaiting_explicit_resume"])
        self.assertIn("PAUSED", machine.state.value)
        # explicit resume only, with fresh frame + spot check (SF-018 contract)
        bad = vp.resume(explicit_user=False, fresh_frame=object(), capability_spot_check=True)
        self.assertFalse(bad["resumed"])
        good = vp.resume(explicit_user=True, source="interface", fresh_frame=object(), capability_spot_check=True)
        self.assertTrue(good["resumed"], good); self.assertFalse(vp.paused)
    def test_stop_phrases_and_non_stop(self):
        self.assertTrue(is_stop_phrase("stop")); self.assertTrue(is_stop_phrase("Wait.")); self.assertFalse(is_stop_phrase("stop by the store"))

class SF024MicDeniedAndLocal(unittest.TestCase):
    def test_mic_denied_text_workflow_wave3_scenarios_unchanged(self):
        pl, disp = make_planner(); vp = VoicePipeline(pl, plan_provider=provider_for, config=Config(mode="drive"), mic_permission=False)
        self.assertIsNone(vp.begin_utterance(frame_seq=7, ts=100.0))
        r = vp.submit_text("open notes.txt and click save", plan_lines=provider_for("open notes.txt"), ts=100.0)
        self.assertTrue(r["accepted"]); self.assertEqual(len(disp.executions), 2)
        plan = pl.plans[r["plan_id"]]; self.assertEqual([s.status for s in plan.steps], ["dispatched", "dispatched"])
    def test_local_transcription_via_sf012_no_off_machine_traffic(self):
        srv, hits, url = make_provider_server()
        try:
            cfg = Config(mode="drive", provider_transcriber="ollama:m", provider_transcriber_endpoint=url,
                         provider_realtime="ollama:m", provider_realtime_endpoint=url)
            orch = ProviderOrchestrator.from_config(cfg); orch.startup()
            adapter = ProviderTranscriberAdapter(orch)
            out = adapter.transcribe_audio(b"fake-wav-bytes")
            self.assertEqual(out["text"], "open notes.txt"); self.assertEqual(out["role"], "transcriber")
            self.assertEqual(adapter.realtime_call("hi")["text"], "realtime-ok")
            pl, disp = make_planner(); vp = VoicePipeline(pl, plan_provider=provider_for, config=cfg, orchestrator=orch)
            u = vp.begin_utterance(frame_seq=7, ts=100.0); vp.feed_partial(u, out["text"], ts=100.1); vp.feed_final(u, out["text"], ts=100.3)
            self.assertEqual(len(disp.executions), 2)
            loc = vp.locality_report(); self.assertTrue(loc["checked"]); self.assertTrue(loc["all_local"], loc); self.assertEqual(loc["off_machine"], [])
            self.assertIn(("POST", "/audio/transcriptions"), hits)
        finally: srv.shutdown()
    def test_no_fourth_stack_and_config(self):
        self.assertEqual(validate_transcriber_stack("sherpa-onnx"), "sherpa-onnx")
        with self.assertRaises(ValueError): validate_transcriber_stack("some-cloud-stt")
        for s in ALLOWED_TRANSCRIBER_STACKS: validate_transcriber_stack(s)
        cfg = load_config(); self.assertEqual(cfg.voice_frame_ms, 20); self.assertFalse(cfg.voice_live_audio_streaming_enabled)
        os.environ["SNOWFALL_VOICE_TRANSCRIBER_STACK"]="whisper.cpp"
        try: self.assertEqual(load_config().voice_transcriber_stack, "whisper.cpp")
        finally: os.environ.pop("SNOWFALL_VOICE_TRANSCRIBER_STACK", None)
        os.environ["SNOWFALL_VOICE_TRANSCRIBER_STACK"]="bogus-stack"
        try:
            with self.assertRaises(ValueError): load_config()
        finally: os.environ.pop("SNOWFALL_VOICE_TRANSCRIBER_STACK", None)

class SF024EchoGuard(unittest.TestCase):
    def test_aec_cancelled_source_agc_off_self_hearing_suppressed(self):
        g = EchoGuard(speakers=True, device_id="mic-1")
        self.assertEqual(g.capture_source, "cancelled"); self.assertFalse(g.agc_enabled)
        g.feed_playback(b"agent-voice-pcm")
        r = g.process_capture(b"agent-voice-pcm")
        self.assertTrue(r["self_hearing"]); self.assertEqual(r["pcm"], b"")
        r2 = g.process_capture(b"user-voice")
        self.assertFalse(r2["self_hearing"])
    def test_device_change_reresolves_never_trusts_cache(self):
        g = EchoGuard(speakers=True, device_id="mic-1"); g.feed_playback(b"x")
        out = g.on_device_change("mic-2")
        self.assertTrue(out["reresolved"]); self.assertEqual(g.device_id, "mic-2"); self.assertEqual(g.reference, b"")
    def test_pipeline_suppresses_self_hearing_frame(self):
        pl, disp = make_planner(); vp = VoicePipeline(pl, plan_provider=provider_for, config=Config(mode="drive"))
        vp.echo.feed_playback(b"agent")
        r = vp.feed_audio_frame(pcm=b"agent", frame_seq=1, ts=100.0)
        self.assertEqual(r["kind"], "self_hearing_suppressed")

if __name__ == "__main__": unittest.main()
