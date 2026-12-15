"""SF-003 acceptance battery. Real negotiation code, no mocks-as-proof:
probe inputs are plain measured fixtures fed through the real negotiator."""
import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from snowfall.config import Config
from snowfall.protocol.negotiation import (SeatRegistry, SessionNegotiation,
    generate_install_token, resolve_capture)

TOKEN = "test-install-token-0123456789abcdef"
FULL_PROBE = {"capture_path": True, "input_path": True, "ax": True, "mic": True, "provider_reachable": True}
ALL_PERMS = {"capture": True, "input": True, "mic": True, "ax": True}
DISPLAY = {"id": "main", "width_pt": 1920, "height_pt": 1080, "scale": 1.0, "origin": [0, 0], "is_main": True}

def cfg(): return Config(install_token=TOKEN, probe_budget_s=5.0)
def hello(**over):
    body = {"client": {"name": "snowfall-client", "version": "1"}, "token": TOKEN,
            "displays": [dict(DISPLAY)], "modes": ["dry-run", "guide", "background", "drive", "game"],
            "mode": "dry-run", "input_backend": "wayland-portal", "seat": "seat-0",
            "capabilities": ["capture", "input", "ax", "mic", "text"]}
    body.update(over); return body
def negotiate(reg=None, **kw):
    n = SessionNegotiation(cfg(), registry=reg or SeatRegistry())
    return n, n.negotiate("session.create", kw.pop("body", hello()), probe_data=FULL_PROBE, permissions=dict(ALL_PERMS), elapsed_s=0.25, **kw)

class TestToken(unittest.TestCase):
    def test_wrong_token_refused_no_session(self):
        n = SessionNegotiation(cfg(), registry=SeatRegistry())
        out = n.negotiate("session.create", hello(token="wrong-token"), probe_data=FULL_PROBE, permissions=dict(ALL_PERMS))
        self.assertTrue(out.refused); self.assertEqual(out.error.code, "auth_failed"); self.assertTrue(out.error.fatal)
        self.assertEqual(n.registry.live(), {})
    def test_configured_token_reaches_ready_within_budget(self):
        n, out = negotiate()
        self.assertTrue(out.ok); self.assertEqual(out.state, "READY")
        self.assertLessEqual(out.report.probe_elapsed_s, out.report.probe_budget_s)
        self.assertFalse(out.report.probe_over_budget)
        self.assertEqual(out.welcome["session"], out.session_id)
        self.assertEqual(out.welcome["decider"], "hugr-gate")
    def test_token_never_in_journal(self):
        n, out = negotiate()
        blob = str(n.journal.entries)
        self.assertNotIn(TOKEN, blob); self.assertNotIn(TOKEN, str(out.welcome))
    def test_generated_token_is_random_per_install(self):
        self.assertNotEqual(generate_install_token(), generate_install_token())
        self.assertGreaterEqual(len(generate_install_token()), 32)

class TestFirstMessageAndRefusals(unittest.TestCase):
    def test_non_hello_first_message_refused(self):
        n = SessionNegotiation(cfg())
        out = n.begin("input.text.append", hello())
        self.assertEqual(out.error.code, "session_not_established")
    def test_unsupported_mode(self):
        n = SessionNegotiation(cfg())
        out = n.negotiate("session.create", hello(mode="turbo"), probe_data=FULL_PROBE, permissions=dict(ALL_PERMS))
        self.assertEqual(out.error.code, "unsupported_mode"); self.assertEqual(n.registry.live(), {})
    def test_unsupported_capability(self):
        n = SessionNegotiation(cfg())
        out = n.negotiate("session.create", hello(required_capabilities=["teleport"]), probe_data=FULL_PROBE, permissions=dict(ALL_PERMS))
        self.assertEqual(out.error.code, "unsupported_capability")
    def test_bad_session_create(self):
        for bad in (hello(displays=[]), hello(modes=["drive"]), hello(client={}), hello(displays=[{"id": "x"}])):
            n = SessionNegotiation(cfg())
            out = n.negotiate("session.create", bad, probe_data=FULL_PROBE, permissions=dict(ALL_PERMS))
            self.assertEqual(out.error.code, "bad_session_create", bad)
    def test_version_mismatch(self):
        n = SessionNegotiation(cfg())
        out = n.negotiate("session.create", hello(protocol_version=2), probe_data=FULL_PROBE, permissions=dict(ALL_PERMS))
        self.assertEqual(out.error.code, "version_mismatch"); self.assertEqual(n.registry.live(), {})

class TestPermissionsAndDegradation(unittest.TestCase):
    def test_mic_revoked_mid_negotiation_text_works_voice_unavailable(self):
        n = SessionNegotiation(cfg(), registry=SeatRegistry())
        self.assertIsNone(n.begin("session.create", hello()))
        n.revoke_permission("mic", False)
        n.probe(FULL_PROBE, elapsed_s=0.2)
        out = n.finalize()
        self.assertTrue(out.ok); self.assertEqual(out.state, "READY")
        self.assertFalse(out.report.voice_available); self.assertTrue(out.report.text_available)
        self.assertEqual(out.report.mic, "denied")
        self.assertIn("mic", out.welcome["capabilities"]["blocked"])
    def test_no_wayland_input_degrades_to_guide_dry_run_only(self):
        probe = dict(FULL_PROBE, input_path=False)
        n, out = negotiate(body=hello(mode="drive"))
        # rebuild with degraded probe
        n2 = SessionNegotiation(cfg(), registry=SeatRegistry())
        out2 = n2.negotiate("session.create", hello(mode="drive"), probe_data=probe, permissions=dict(ALL_PERMS), elapsed_s=0.2)
        self.assertTrue(out2.ok); self.assertEqual(out2.report.allowed_modes, ["dry-run", "guide"])
        self.assertEqual(out2.effective_mode, "dry-run")
        self.assertIn("Input control", out2.welcome["indicator"])
    def test_denied_capture_blocks_acting_modes_plain_language(self):
        perms = dict(ALL_PERMS, capture=False)
        n = SessionNegotiation(cfg(), registry=SeatRegistry())
        out = n.negotiate("session.create", hello(mode="drive"), probe_data=FULL_PROBE, permissions=perms, elapsed_s=0.2)
        self.assertEqual(out.report.capture, "denied")
        self.assertNotIn("drive", out.report.allowed_modes)
        self.assertIn("Screen capture", out.welcome["indicator"])

class TestDisplayAnomaly(unittest.TestCase):
    def test_geometry_mismatch_pauses_and_asks(self):
        n, out = negotiate(capture_sizes={"main": (1280, 720)})
        self.assertTrue(out.ok); self.assertNotEqual(out.report.anomaly, "")
        self.assertEqual(out.state, "PAUSED_FAULT")
        self.assertIn("Paused", out.report.indicator())
        self.assertEqual(n.registry.live(), {})
    def test_matching_geometry_no_anomaly(self):
        n, out = negotiate(capture_sizes={"main": (1920, 1080)})
        self.assertEqual(out.report.anomaly, ""); self.assertEqual(out.state, "READY")
    def test_scaled_display_expected_px(self):
        disp = dict(DISPLAY, width_pt=1280, height_pt=800, scale=1.5)
        n, out = negotiate(body=hello(displays=[disp]), capture_sizes={"main": (1920, 1200)})
        self.assertEqual(out.report.anomaly, ""); self.assertEqual(out.state, "READY")

class TestSeatAndCaptureRule(unittest.TestCase):
    def test_second_session_same_seat_refused_naming_existing(self):
        reg = SeatRegistry()
        n1, out1 = negotiate(reg=reg)
        self.assertTrue(out1.ok)
        n2 = SessionNegotiation(cfg(), registry=reg)
        out2 = n2.negotiate("session.create", hello(), probe_data=FULL_PROBE, permissions=dict(ALL_PERMS))
        self.assertTrue(out2.refused); self.assertEqual(out2.error.code, "session_already_live")
        self.assertIn(out1.session_id, out2.error.message)
        reg.release("seat-0", out1.session_id)
        n3, out3 = negotiate(reg=reg); self.assertTrue(out3.ok)
    def test_capture_rule_target_app_omitted_means_app(self):
        self.assertEqual(resolve_capture("Firefox", None), "app")
        self.assertEqual(resolve_capture(None, None), "screen")
        self.assertEqual(resolve_capture("Firefox", "screen"), "screen")
        n, out = negotiate(body=hello(target_app="Firefox"))
        self.assertEqual(out.capture, "app")

if __name__ == "__main__": unittest.main()
