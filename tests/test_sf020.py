"""SF-020 acceptance battery: client core on Wayland.

PROVEN HERE (headless, on purplelongship): the SF-007 contract scenario
runs against the REAL client unchanged; portal session lifecycle,
PipeWire-format frame conversion and change-gating run through the
real SF-004 pipeline against a D-Bus-shaped portal double (real portal
interface shapes, real fd from OpenPipeWireRemote); portal denial
produces the SF-003 degraded session; push-to-talk partials flow while
held through the real chunking path from a real WAV fixture; quit
semantics against real spawned/adopted brain subprocesses.
NOT proven here: a live interactive Wayland session driving the real
portal + a real PipeWire daemon stream - no live session was attached
to this detached run. That remains a live-session proof obligation
(recorded in PROJECT_MEMORY_MAP), not a claim."""
import os, socket, subprocess, sys, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from snowfall.config import Config, load_config
from snowfall.protocol.fakes import FakeBrain, FakeProvider
from snowfall.protocol.harness import fixture_tree, run_contract_scenario
from snowfall.client.portal import FakePortalTransport, SOURCE_WINDOW
from snowfall.client.capture import PipeWireFrame, ScreencastSession
from snowfall.protocol.frames import FramePipeline
from snowfall.protocol.core import Journal
from snowfall.client.core import RealClient, ClientCore
from snowfall.client.audio import PushToTalk, WavFixtureSource, make_speech_like_wav
from snowfall.client.hotkeys import HotkeyRegistry, parse_binding

SCRIPT = [[
    {"cmd_id": "s1-click", "verb": "click", "task_id": "task-1", "target": {"x": 2, "y": 2}},
    {"cmd_id": "s1-say", "verb": "say", "task_id": "task-1", "args": "working"},
    {"cmd_id": "s1-done", "verb": "done", "task_id": "task-1"},
]]

def free_port():
    s = socket.socket(); s.bind(("localhost", 0)); p = s.getsockname()[1]; s.close(); return p

def bgra_frame(value, w=8, h=8, ts=1.0):
    px = bytearray()
    for _ in range(w * h): px += bytes([value, value, value, 255])
    return PipeWireFrame(bytes(px), w, h, ts_s=ts)

class TestHarnessAgainstRealClient(unittest.TestCase):
    def test_sf007_scenario_passes_against_real_client_unchanged(self):
        provider = FakeProvider(); brain = FakeBrain(script=SCRIPT, provider=provider)
        client = RealClient(Config())
        report = run_contract_scenario(client, brain, provider, tree=fixture_tree())
        self.assertTrue(report["ok"])
        self.assertEqual(report["steps"], ["negotiate", "provider", "frame", "snapshot", "command", "confirm", "interrupt", "teardown"])
        self.assertEqual(report["results"], ["ok", "ok", "ok"])
        self.assertEqual(client.injected, [])

class TestPortalCapture(unittest.TestCase):
    def test_live_portal_session_streams_change_gated_frames(self):
        transport = FakePortalTransport(window_size=(8, 8))
        client = RealClient(Config(), portal_transport=transport)
        status = client.start_capture()
        self.assertEqual(status["status"], "live")
        self.assertEqual(status["node_id"], 42)
        self.assertIsInstance(status["pw_fd"], int)
        self.assertTrue(client.indicator.capturing)
        self.assertIn("open_pipewire_remote", transport.calls)
        f1 = client.capture_pw_frame(bgra_frame(10), now=1.0)
        self.assertIsNotNone(f1)
        f_same = client.capture_pw_frame(bgra_frame(10), now=1.5)
        self.assertIsNone(f_same)  # change-gated by real SF-004 pipeline
        f2 = client.capture_pw_frame(bgra_frame(90), now=2.5)
        self.assertIsNotNone(f2); self.assertGreater(f2.seq, f1.seq)
        out = client.stop_capture()
        self.assertTrue(out["stopped"]); self.assertFalse(client.indicator.capturing)
        self.assertEqual(len(transport.closed), 1)
    def test_pipewire_bgra_stride_conversion(self):
        w, h, stride = 2, 2, 12  # 4 padding bytes per row
        px = bytearray()
        for y in range(h):
            for x in range(w): px += bytes([10, 20, 30, 255])  # B,G,R,A
            px += bytes([99] * (stride - w * 4))
        cap = PipeWireFrame(bytes(px), w, h, stride=stride).to_raw_capture()
        self.assertEqual(cap.channels, 3); self.assertEqual(len(cap.pixels), w * h * 3)
        self.assertEqual(tuple(cap.pixels[:3]), (30, 20, 10))
    def test_denied_portal_grant_degrades_honestly(self):
        transport = FakePortalTransport(deny=True)
        client = RealClient(Config(), portal_transport=transport)
        status = client.start_capture()
        self.assertEqual(status["status"], "degraded")
        self.assertIn("denied", status["reason"])
        self.assertNotIn("drive", status["allowed_modes"])
        self.assertFalse(client.indicator.capturing)
        self.assertFalse(client.screencast.live)
    def test_negotiation_without_capture_is_sf003_degraded_session(self):
        client = RealClient(Config())
        out = client.negotiate(probe={"capture_path": False, "input_path": False, "mic": True, "ax": True, "text": True},
                               permissions={"capture": False, "input": False, "mic": True, "ax": True})
        self.assertTrue(out.ok)  # a session exists - honestly degraded, not refused, not crashed
        self.assertEqual(out.effective_mode, "dry-run")
        self.assertNotIn("drive", out.report.allowed_modes)

class WordTranscriber:
    def transcribe_chunk(self, pcm, index, final=False):
        return {"text": f"word{index}", "kind": "fixture-stt", "chunk": index, "final": final}

class TestPushToTalk(unittest.TestCase):
    def test_partials_flow_while_still_speaking(self):
        wav = make_speech_like_wav(seconds=1.2)
        seen = []
        ptt = PushToTalk(WavFixtureSource(wav), transcriber=WordTranscriber(), chunk_ms=200,
                         on_partial=lambda p: seen.append(("partial", p["text"], ptt.held)))
        self.assertTrue(ptt.press())
        first = ptt.pump()
        self.assertIsNotNone(first)
        # partials arrived BEFORE release, while still held (still speaking)
        self.assertEqual(seen, [("partial", "word0", True)])
        rest = ptt.pump_all()
        self.assertEqual(len(ptt.partials), 6)
        self.assertTrue(all(p["while_speaking"] for p in ptt.partials))
        final = ptt.release()
        self.assertTrue(final["final"]); self.assertEqual(final["chunks"], 6)
        self.assertEqual(final["text"], "word0 word1 word2 word3 word4 word5")
        self.assertFalse(ptt.held)
    def test_hotkey_hold_drives_ptt(self):
        self.assertEqual(parse_binding("Control+Space"), (("control",), "space"))
        wav = make_speech_like_wav(seconds=0.4)
        ptt = PushToTalk(WavFixtureSource(wav), transcriber=WordTranscriber(), chunk_ms=200)
        reg = HotkeyRegistry(); reg.bind("push_to_talk", "Control+Space")
        reg.on_ptt_press = ptt.press; reg.on_ptt_release = ptt.release
        self.assertEqual(reg.press(["Control"], "Space"), "push_to_talk")
        self.assertTrue(ptt.held)
        ptt.pump_all()
        self.assertEqual(reg.release(["Control"], "Space"), "push_to_talk")
        self.assertFalse(ptt.held); self.assertIsNotNone(ptt.final)
    def test_hotkeys_register_through_portal(self):
        transport = FakePortalTransport()
        reg = HotkeyRegistry(); reg.bind("push_to_talk", "Control+Space")
        out = reg.register_with_portal(transport)
        self.assertEqual(out, {"push_to_talk": True})
        self.assertEqual(transport.bound_shortcuts[0][0], "push_to_talk")
        out_none = HotkeyRegistry(); out_none.bind("push_to_talk", "Control+Space")
        self.assertEqual(out_none.register_with_portal(None), {"push_to_talk": False})

class TestTokenGatedActuators(unittest.TestCase):
    def test_dry_run_constructs_no_actuator_drive_constructs_seat(self):
        dry = RealClient(Config(), mode="dry-run"); dry.negotiate()
        self.assertIsNone(dry.token_session.actuator)
        self.assertNotIn("seat", dry.actuator_constructions)
        drv = RealClient(Config(), mode="drive"); drv.negotiate()
        self.assertIsNotNone(drv.token_session.actuator)
        self.assertEqual(drv.token_session.actuator.kind, "seat")
    def test_client_holds_no_provider_keys(self):
        src = ""
        for f in (ROOT / "snowfall" / "client").glob("*.py"): src += f.read_text()
        self.assertNotIn("api_key", src); self.assertNotIn("API_KEY", src)
        self.assertNotIn("FakePortalTransport", (ROOT / "snowfall" / "client" / "__main__.py").read_text())
        self.assertNotIn("FakePortalTransport", (ROOT / "snowfall" / "client" / "core.py").read_text())

class TestQuitSemantics(unittest.TestCase):
    def test_quit_stops_spawned_brain_overlay_capture_indicator(self):
        cfg = Config(port=free_port(), mode="dry-run")
        transport = FakePortalTransport(window_size=(8, 8))
        core = ClientCore(cfg, portal_transport=transport)
        state = core.start()
        self.assertEqual(state["brain"], "spawned")
        brain_pid = core.brain.process.pid
        self.assertTrue(core.overlay.spawned)
        core.client.start_capture(); self.assertTrue(core.indicator.capturing)
        report = core.quit()
        self.assertTrue(report["brain_stopped_spawned_only"])
        self.assertTrue(report["overlay_stopped"])
        self.assertFalse(report["indicator"]["visible"])
        self.assertFalse(report["indicator"]["capturing"])
        self.assertFalse(report["capture"]["was_live"] is None)
        with self.assertRaises(ProcessLookupError): os.kill(brain_pid, 0)
    def test_quit_leaves_adopted_brain_running(self):
        port = free_port()
        env = dict(os.environ); env["SNOWFALL_PORT"] = str(port); env["SNOWFALL_HOST"] = "localhost"
        brain = subprocess.Popen([sys.executable, "-m", "snowfall.brain"], cwd=str(ROOT), env=env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                try:
                    with socket.create_connection(("localhost", port), timeout=0.3) as s:
                        s.sendall(b"ping\n")
                        if s.recv(64).startswith(b"snowfall-brain"): break
                except OSError: time.sleep(0.1)
            cfg = Config(port=port, mode="dry-run")
            core = ClientCore(cfg, portal_transport=FakePortalTransport())
            state = core.start()
            self.assertEqual(state["brain"], "adopted")
            report = core.quit()
            self.assertFalse(report["brain_stopped_spawned_only"])
            self.assertIsNone(brain.poll())  # adopted brain still running
        finally:
            brain.terminate(); brain.wait(timeout=5)

class TestReviewFixes(unittest.TestCase):
    def test_pump_once_reads_framed_pipewire_stream(self):
        import os as _os
        transport = FakePortalTransport(window_size=(8, 8))
        client = RealClient(Config(), portal_transport=transport)
        self.assertEqual(client.start_capture()["status"], "live")
        _os.write(transport._fd, bgra_frame(33).encode())
        frame = client.capture_pw_frame_pump(now=5.0)
        self.assertIsNotNone(frame)
        self.assertEqual(frame.width, 8)
        client.stop_capture()
    def test_revoked_token_refuses_input_before_dispatcher(self):
        from snowfall.protocol.commands import command_from_dict
        client = RealClient(Config(), mode="drive"); client.negotiate()
        client.capture_frame(bytes([7] * (8 * 8 * 3)), now=1.0)
        client.token.revoked = True
        cmd = command_from_dict({"cmd_id": "r1", "verb": "click", "task_id": "t", "target": {"x": 1, "y": 1}}, seq=1)
        out = client.dispatch([cmd])
        self.assertEqual(out.results[0]["status"], "rejected")
        self.assertEqual(out.results[0]["error_code"], "token_revoked")
        self.assertTrue(client.token_session.rejections)
    def test_double_escape_needs_two_presses_inside_window(self):
        ticks = [100.0]
        reg = HotkeyRegistry(clock=lambda: ticks[0]); fired = []
        reg.on_double_escape = lambda: fired.append(True)
        reg.press([], "Escape"); ticks[0] += 5.0; reg.press([], "Escape")
        self.assertEqual(fired, [])  # outside the window: no chord
        ticks[0] += 0.1; reg.press([], "Escape")
        self.assertEqual(fired, [True])
    def test_client_core_start_registers_hotkeys_via_portal(self):
        cfg = Config(port=free_port(), mode="dry-run")
        core = ClientCore(cfg, portal_transport=FakePortalTransport())
        state = core.start()
        self.assertEqual(state["hotkeys"], {"push_to_talk": True})
        core.quit()

if __name__ == "__main__":
    unittest.main()
