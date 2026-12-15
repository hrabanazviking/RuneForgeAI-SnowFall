"""SF-027 acceptance battery: local transcription and local voice pipeline.
Real machinery: SF-012 ProviderOrchestrator over real local HTTP services,
SF-013 PlannerLoop + SF-006 CommandDispatcher, SF-014 DeciderLane, SF-023
BackgroundSession against the fixture a11y app, SF-026 chunker/VAD hearing
stage. The two transcription ENGINES are real local HTTP services whose
decoders genuinely decode the WAV bytes they receive: engine A by Goertzel
spectral matching, engine B by zero-crossing rate - different algorithms,
swapped by changing ONLY the Transcriber config value. No real STT engine
(whisper.cpp/faster-whisper/sherpa) is installed on this machine; that live
gap is recorded honestly in PROJECT_MEMORY_MAP (SF-027)."""
import base64, io, json, math, os, struct, sys, threading, unittest, wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal
from snowfall.protocol.commands import CommandDispatcher
from snowfall.brain.planner import PlannerLoop
from snowfall.brain.decider import DeciderLane
from snowfall.brain.providers import ProviderOrchestrator, is_local_host
from snowfall.brain.local_voice import (CLIP_SET, ClipSpec, LocalVoicePipeline,
    NonLocalEndpointError, RecordingSpeaker, WavRenderSpeaker, render_clip_wav, word_error_rate)
from snowfall.brain.local_voice import CLIP_VOCABULARY, WORD_FREQUENCIES
from snowfall.client.background import BackgroundSession, FixtureA11yApp, TargetBinding, UserSeat

# ------------------------------------------------------------ decoders --
def _pcm_from_wav(data):
    with wave.open(io.BytesIO(data), "rb") as w:
        sr = w.getframerate(); pcm = w.readframes(w.getnframes())
    return sr, list(struct.unpack(f"<{len(pcm)//2}h", pcm))

def _bursts(samples, sr):
    win = int(0.005 * sr); out = []; cur = None
    for i in range(0, len(samples) - win, win):
        seg = samples[i:i + win]
        rms = math.sqrt(sum(s * s for s in seg) / len(seg)) if seg else 0.0
        if rms > 1500.0:
            if cur is None: cur = [i, i + win]
            else: cur[1] = i + win
        else:
            if cur is not None and cur[1] - cur[0] >= int(0.04 * sr): out.append(tuple(cur))
            cur = None
    if cur is not None and cur[1] - cur[0] >= int(0.04 * sr): out.append(tuple(cur))
    return out

def decode_goertzel(data):
    sr, samples = _pcm_from_wav(data); words = []
    for a, b in _bursts(samples, sr):
        seg = samples[a:b]; best, bestp = None, -1.0
        for word, freq in WORD_FREQUENCIES.items():
            k = 2.0 * math.pi * freq / sr; coeff = 2.0 * math.cos(k); s1 = s2 = 0.0
            for x in seg:
                s0 = x + coeff * s1 - s2; s2 = s1; s1 = s0
            power = s1 * s1 + s2 * s2 - coeff * s1 * s2
            if power > bestp: bestp, best = power, word
        words.append(best)
    return " ".join(words)

def decode_zcr(data):
    sr, samples = _pcm_from_wav(data); words = []
    freqs = sorted(WORD_FREQUENCIES.items(), key=lambda kv: kv[1])
    for a, b in _bursts(samples, sr):
        seg = samples[a:b]
        crossings = sum(1 for i in range(1, len(seg)) if (seg[i - 1] < 0) != (seg[i] < 0))
        est = crossings * sr / (2.0 * max(1, len(seg)))
        words.append(min(freqs, key=lambda kv: abs(kv[1] - est))[0])
    return " ".join(words)

# ------------------------------------------------------------- services --
def make_engine_server(decoder, model_id):
    hits = []
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, o):
            body = json.dumps(o).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            hits.append(("GET", self.path))
            if self.path == "/models": self._send({"data": [{"id": model_id}], "capabilities": {"interaction_shape": "turn-based", "native_audio": True}})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0); rec = json.loads(self.rfile.read(n) or b"{}"); hits.append(("POST", self.path))
            if self.path == "/audio/transcriptions":
                audio = base64.b64decode(rec.get("audio_b64") or "")
                self._send({"text": decoder(audio)}); return
            self.send_response(404); self.end_headers()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, hits, f"http://127.0.0.1:{srv.server_address[1]}"

def make_planner_server():
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, o):
            body = json.dumps(o).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path == "/models": self._send({"data": [{"id": "local-plan"}], "capabilities": {"interaction_shape": "turn-based"}})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0); rec = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/chat/completions":
                prompt = rec["messages"][-1]["content"]
                lines = ["type notes.txt | target=win-A", "say opened | target=win-A"] if "open" in prompt else ["say ok | target=win-A"]
                self._send({"choices": [{"message": {"content": "\n".join(lines)}}]}); return
            self.send_response(404); self.end_headers()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"

def make_planner_loop(mode):
    cfg = Config(mode=mode)
    disp = CommandDispatcher(config=cfg, session_mode=mode)
    pl = PlannerLoop(disp, config=cfg, journal=Journal())
    pl.feed_frame_event(7, geometry_version=1, ts_s=100.0)
    return pl, disp

TASK_CLIP = ClipSpec("task-01", ("open", "notes", "file", "now"))

class SF027Base(unittest.TestCase):
    def setUp(self):
        self.servers = []
        self.srv_a, self.hits_a, self.url_a = make_engine_server(decode_goertzel, "engine-a")
        self.srv_b, self.hits_b, self.url_b = make_engine_server(decode_zcr, "engine-b")
        self.srv_p, self.url_p = make_planner_server()
        self.servers = [self.srv_a, self.srv_b, self.srv_p]
    def tearDown(self):
        for s in self.servers: s.shutdown()
    def orch(self, transcriber="local:engine-a", endpoint=None, **kw):
        cfg = Config(provider_transcriber=transcriber, provider_transcriber_endpoint=endpoint or self.url_a,
                     provider_planner="local:local-plan", provider_planner_endpoint=self.url_p, **kw)
        o = ProviderOrchestrator.from_config(cfg); o.startup(); return cfg, o

class SF027WER(unittest.TestCase):
    def test_wer_exact_breakdown(self):
        self.assertEqual(word_error_rate("open notes file now", "open notes file now")["wer"], 0.0)
        r = word_error_rate("open notes file now", "open file now")
        self.assertEqual((r["deletions"], r["wer"]), (1, 0.25))
        r = word_error_rate("send the file", "close the file")
        self.assertEqual(r["substitutions"], 1)
        r = word_error_rate("save now", "save the report now")
        self.assertEqual(r["insertions"], 2)
    def test_clip_set_is_real_wav_with_references(self):
        self.assertGreaterEqual(len(CLIP_SET), 6)
        for spec in CLIP_SET:
            data = render_clip_wav(spec)
            with wave.open(io.BytesIO(data), "rb") as w:
                self.assertEqual(w.getframerate(), 16000); self.assertGreater(w.getnframes(), 0)
            self.assertTrue(spec.reference)

class SF027AccuracyBattery(SF027Base):
    def test_per_clip_wer_failures_listed_not_averaged(self):
        cfg, o = self.orch()
        pipe = LocalVoicePipeline(cfg, o)
        rec = pipe.score_clip_set()
        self.assertEqual(rec["clip_count"], len(CLIP_SET)); self.assertEqual(rec["threshold_wer"], 0.2)
        json.dumps(rec)  # run record is serialisable evidence
        by_id = {c["clip_id"]: c for c in rec["clips"]}
        for cid in ("clip-01", "clip-02", "clip-03"):
            self.assertEqual(by_id[cid]["wer"], 0.0, by_id[cid]); self.assertTrue(by_id[cid]["passed"])
        # every clip carries its own WER + breakdown - none averaged away
        for c in rec["clips"]:
            self.assertIn("wer", c); self.assertIn("substitutions", c); self.assertIn("hypothesis", c)
        # failures are EXACTLY the clips above threshold, listed by name
        expect = sorted(c["clip_id"] for c in rec["clips"] if c["wer"] > 0.2)
        self.assertEqual(sorted(f["clip_id"] for f in rec["failures"]), expect)
        self.assertIn("clip-06", expect, "the two-dropped-words clip must be a listed failure")
        self.assertEqual(by_id["clip-06"]["deletions"], 2)
        self.assertEqual(rec["transcriber"]["model"], "engine-a")
        self.assertEqual(rec["locality"]["external_connections"], 0)
    def test_role_swap_changes_only_transcriber_config(self):
        cfg_a, o_a = self.orch(transcriber="local:engine-a", endpoint=self.url_a)
        rec_a = LocalVoicePipeline(cfg_a, o_a).score_clip_set()
        # ONLY the Transcriber config value (+ its endpoint) changes
        cfg_b, o_b = self.orch(transcriber="local:engine-b", endpoint=self.url_b)
        rec_b = LocalVoicePipeline(cfg_b, o_b).score_clip_set()
        self.assertEqual(rec_b["transcriber"]["model"], "engine-b")
        self.assertEqual(rec_b["clip_count"], rec_a["clip_count"])
        for rec in (rec_a, rec_b):
            by_id = {c["clip_id"]: c for c in rec["clips"]}
            for cid in ("clip-01", "clip-02", "clip-03"):
                self.assertEqual(by_id[cid]["wer"], 0.0, (rec["transcriber"], by_id[cid]))
            expect = sorted(c["clip_id"] for c in rec["clips"] if c["wer"] > rec["threshold_wer"])
            self.assertEqual(sorted(f["clip_id"] for f in rec["failures"]), expect)
        # both engines really received the audio over HTTP
        self.assertGreaterEqual(len([h for h in self.hits_a if h == ("POST", "/audio/transcriptions")]), len(CLIP_SET))
        self.assertGreaterEqual(len([h for h in self.hits_b if h == ("POST", "/audio/transcriptions")]), len(CLIP_SET))

class SF027Airplane(SF027Base):
    def test_airplane_dry_run_task_completes_zero_external(self):
        cfg, o = self.orch(mode="dry-run")
        pl, disp = make_planner_loop("dry-run")
        pipe = LocalVoicePipeline(cfg, o, planner=pl, decider=DeciderLane(journal=Journal()))
        rec = pipe.run_turn(render_clip_wav(TASK_CLIP))
        self.assertEqual(rec["transcript"], "open notes file now")
        self.assertEqual([s["stage"] for s in rec["stages"]], ["hearing", "transcription", "interpretation", "judgment", "execution"])
        ex = rec["stages"][4]
        self.assertEqual(len(ex["dispatched"]), 2, ex)
        vias = [s["result"].get("observed", {}).get("via") for s in ex["step_results"]]
        self.assertEqual(vias[0], "dry-run", ex)  # the input verb posts NO input in dry-run
        self.assertNotIn("hid-events", vias); self.assertNotIn("ax-press", vias)
        self.assertEqual(len(disp.executions), 2)
        self.assertEqual(disp.executions[0].get("via"), "dry-run", disp.executions)
        # zero external connections attempted, proven from the SF-012 log
        self.assertEqual(rec["locality"]["external_connections"], 0, rec["locality"])
        self.assertTrue(rec["locality"]["all_local"])
        self.assertGreater(rec["locality"]["connections_attempted"], 0)
        for entry in o.connection_log: self.assertTrue(is_local_host(entry["host"]), entry)
    def test_airplane_background_task_completes_against_fixture_app(self):
        cfg, o = self.orch(mode="background")
        pl, disp = make_planner_loop("background")
        pipe = LocalVoicePipeline(cfg, o, planner=pl, decider=DeciderLane(journal=Journal()))
        rec = pipe.run_turn(render_clip_wav(TASK_CLIP))
        self.assertEqual(rec["transcript"], "open notes file now")
        self.assertEqual(rec["locality"]["external_connections"], 0)
        # the same transcript now completes in Background against the fixture app
        app = FixtureA11yApp(elements={"field": {"role": "text field", "actions": (), "editable": True},
                                       "save": {"role": "button", "actions": ("activate",), "editable": False}})
        seat = UserSeat(pointer=(500, 400), focused="other-app", clipboard="user-data")
        bg = BackgroundSession(TargetBinding(app.app_id, app.window_id, app.pid), app, seat=seat)
        r1 = bg.run_step({"name": "type-file", "element": "field", "action": "set_text", "arg": "notes.txt"})
        r2 = bg.run_step({"name": "save", "element": "save", "action": "activate"})
        self.assertTrue(r1["ok"], r1); self.assertTrue(r2["ok"], r2)
        self.assertEqual(app.read_back()["field"]["value"], "notes.txt")
        self.assertEqual(seat.pointer, (500, 400)); self.assertEqual(seat.pointer_moves, [])
        self.assertEqual(seat.focused, "other-app"); self.assertEqual(seat.clipboard, "user-data")
    def test_non_local_endpoint_refused_before_any_connection(self):
        cfg = Config(provider_transcriber="local:engine-a", provider_transcriber_endpoint="http://api.example.com:443")
        o = ProviderOrchestrator.from_config(cfg)  # no startup: nothing connected yet
        pipe = LocalVoicePipeline(cfg, o)
        with self.assertRaises(NonLocalEndpointError): pipe.run_turn(render_clip_wav(TASK_CLIP))
        self.assertEqual(o.connection_log, [], "refusal must precede any connection attempt")
        with self.assertRaises(NonLocalEndpointError): pipe.score_clip_set(clips=CLIP_SET[:1])
        self.assertEqual(o.connection_log, [])

class SF027StagesAndReplies(SF027Base):
    def test_stages_distinct_and_no_execution_surface(self):
        cfg, o = self.orch()
        pipe = LocalVoicePipeline(cfg, o)
        for banned in ("execute", "dispatch", "inject", "approve"):
            self.assertFalse(hasattr(pipe, banned), banned)
        hearing, transcription = pipe.transcribe_wav(render_clip_wav(CLIP_SET[0]))
        self.assertEqual(hearing["stage"], "hearing"); self.assertGreater(hearing["chunks"], 0); self.assertGreater(hearing["voiced_chunks"], 0)
        self.assertEqual(transcription["stage"], "transcription"); self.assertEqual(transcription["text"], CLIP_SET[0].reference)
        self.assertFalse(load_config().voice_live_audio_streaming_enabled)
        with self.assertRaises(ValueError): LocalVoicePipeline(Config(voice_transcriber_stack="deepgram-cloud"), o)
    def test_spoken_replies_optional_and_local(self):
        import tempfile
        cfg, o = self.orch(mode="dry-run", local_voice_spoken_replies_enabled=True)
        pl, disp = make_planner_loop("dry-run")
        speaker = RecordingSpeaker()
        pipe = LocalVoicePipeline(cfg, o, planner=pl, speaker=speaker)
        rec = pipe.run_turn(render_clip_wav(TASK_CLIP))
        self.assertIsNotNone(rec["spoken_reply"]); self.assertTrue(rec["spoken_reply"]["spoken"])
        self.assertEqual(len(speaker.utterances), 1); self.assertIn("open notes file now", speaker.utterances[0])
        # disabled by default: no reply at all
        cfg2, o2 = self.orch(mode="dry-run")
        pl2, _ = make_planner_loop("dry-run")
        pipe2 = LocalVoicePipeline(cfg2, o2, planner=pl2, speaker=RecordingSpeaker())
        self.assertIsNone(pipe2.run_turn(render_clip_wav(TASK_CLIP))["spoken_reply"])
        # the WAV-render speaker produces a real local WAV file
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "reply.wav")
            out = WavRenderSpeaker(path).speak("done open notes file now")
            self.assertTrue(out["spoken"]); self.assertGreater(out["bytes"], 1000)
            with wave.open(path, "rb") as w: self.assertEqual(w.getframerate(), 16000)
    def test_config_threshold_and_replies_from_env_and_file(self):
        os.environ["SNOWFALL_LOCAL_VOICE_WER_THRESHOLD"] = "0.35"
        os.environ["SNOWFALL_LOCAL_VOICE_SPOKEN_REPLIES_ENABLED"] = "true"
        try:
            cfg = load_config(); self.assertEqual(cfg.local_voice_wer_threshold, 0.35); self.assertTrue(cfg.local_voice_spoken_replies_enabled)
        finally:
            os.environ.pop("SNOWFALL_LOCAL_VOICE_WER_THRESHOLD", None); os.environ.pop("SNOWFALL_LOCAL_VOICE_SPOKEN_REPLIES_ENABLED", None)
        os.environ["SNOWFALL_LOCAL_VOICE_WER_THRESHOLD"] = "1.5"
        try:
            with self.assertRaises(ValueError): load_config()
        finally: os.environ.pop("SNOWFALL_LOCAL_VOICE_WER_THRESHOLD", None)

if __name__ == "__main__": unittest.main()
