"""SF-022 acceptance battery: overlay process + client kill switch.
Kill-switch vertical FIRST in file order. Real machinery only:
SF-018 InterruptController, SF-021 SeatActuator/transports against
the fixture OS-boundary stream, SF-022 KillSwitch/ChordDetector/
PreemptionSensor/OverlayState + the real overlay subprocess.
Live compositor proof still owed (see killswitch.py docstring)."""
import os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal, State, StateMachine
from snowfall.brain.interrupt import InterruptController
from snowfall.brain.modes import issue_token
from snowfall.client.injection import DisplayInfo, FixtureApplication, FixtureBackend, PortalRemoteDesktopTransport
from snowfall.client.killswitch import (BANNER_TEXT, BUDGETS_MS, KillSwitch, LatencyReport,
    PreemptionSensor, ShortcutPortalDouble, STOP_SHORTCUT_ID, p95, sway_binding_lines)
from snowfall.overlay import OverlayState, external_screenshot, own_capture, strategy_for
from snowfall.overlay.process import OverlayProcess

MAIN = DisplayInfo("main", 0, 0, 800, 600, 1.0)

def make_stack():
    cfg = Config(); journal = Journal(); machine = StateMachine(journal)
    machine.walk_to_ready(); machine.transition(State.LIVE, "test")
    ctl = InterruptController(config=cfg, machine=machine, journal=journal)
    overlay = OverlayState(compositor="sway", mode="drive")
    ks = KillSwitch(ctl, overlay_state=overlay, journal=journal)
    return ks, ctl, machine, journal, overlay

def fixture_app():
    return FixtureApplication(elements={("main", "field"): (10, 10, 300, 60), ("main", "button"): (10, 100, 200, 160)})

def long_sequence():
    return [{"verb": "click", "x": 50, "y": 30},
            {"verb": "drag", "x1": 20, "y1": 120, "x2": 200, "y2": 180, "steps": 12},
            {"verb": "type", "text": "snowfall-must-stop-midway"}]

def run_vertical(tc, fire):
    """Drag-and-type halted mid-stream; asserted from the OS-boundary
    (fixture/transport) event stream, never internal counters alone."""
    ks, ctl, machine, journal, overlay = make_stack()
    app = fixture_app(); tr = PortalRemoteDesktopTransport(FixtureBackend(app))
    tok = issue_token("sess-1", "drive")
    from snowfall.client.injection import SeatActuator
    act = SeatActuator(tr, tok, controller=ctl, displays=[MAIN], journal=journal)
    state = {"n": 0, "rec": None}
    def on_event(ev):
        state["n"] += 1
        if state["n"] == 4 and state["rec"] is None:
            state["rec"] = fire(ks)
    tr.on_event = on_event
    epoch_before = ctl.stop_epoch
    res = act.execute("cmd-ks", long_sequence(), verdict={"verdict": "allow", "command_id": "cmd-ks"})
    rec = state["rec"]; tc.assertIsNotNone(rec, "trigger never fired")
    tc.assertEqual(rec["epoch_after"], epoch_before + 1, "kill switch must bump stop_epoch (Vince 001)")
    tc.assertTrue(ctl.stopped); tc.assertEqual(machine.state, State.STOPPED)
    tc.assertIn(res.outcome, ("neutralised", "injected_after_stop"), res)
    tc.assertEqual(act.held, [], "held keys/buttons must be released")
    halt_ts = rec["halt_ts_mono"]
    after = [e for e in tr.sent if e["ts_mono"] > halt_ts]
    actuation_after = [e for e in after if e.get("pressed") or e["kind"] in ("motion", "axis")]
    tc.assertEqual(actuation_after, [], f"synthetic actuation after halt ts: {actuation_after}")
    tc.assertLess(rec["latency_ms"], BUDGETS_MS["chord_halt_p95"])
    rb = app.read_back()
    tc.assertNotEqual(rb["text"].get("field", ""), "snowfall-must-stop-midway")
    return ks, ctl, res, tr

class SF022KillSwitchVertical(unittest.TestCase):
    def test_halted_by_chord(self):
        def fire(ks):
            ks.feed_key([], "Escape"); return ks.feed_key([], "Escape") or ks.triggers[-1]
        ks, ctl, res, tr = run_vertical(self, lambda k: (k.feed_key([], "Escape"), k.feed_key([], "Escape"), k.triggers[-1])[2])
        self.assertEqual(ks.triggers[-1]["surface"], "chord")
    def test_halted_by_overlay_button(self):
        run_vertical(self, lambda k: k.press_stop_button())
    def test_halted_by_voice(self):
        run_vertical(self, lambda k: k.voice_stop("stop"))
    def test_halted_by_cli(self):
        run_vertical(self, lambda k: k.cli_stop())
    def test_halted_by_dbus_alias(self):
        ks, ctl, machine, journal, overlay = make_stack()
        rec = ks.dbus_stop(); self.assertEqual(rec["source"], "cli"); self.assertTrue(ctl.stopped)
    def test_voice_non_stop_phrase_does_nothing(self):
        ks, ctl, machine, journal, overlay = make_stack()
        self.assertIsNone(ks.voice_stop("keep going please")); self.assertFalse(ctl.stopped)
    def test_no_actuation_after_stop_and_idempotent(self):
        ks, ctl, machine, journal, overlay = make_stack()
        ks.cli_stop(); runs = ctl.cleanup_runs
        ks.cli_stop(); ks.press_stop_button()
        self.assertEqual(ctl.cleanup_runs, runs, "repeated triggers idempotent - shared cleanup ran once")
        from snowfall.client.injection import SeatActuator
        app = fixture_app(); tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        act = SeatActuator(tr, issue_token("s", "drive"), controller=ctl, displays=[MAIN])
        res = act.execute("cmd-x", [{"verb": "click", "x": 50, "y": 30}], verdict={"verdict": "allow", "command_id": "cmd-x"})
        self.assertNotEqual(res.outcome, "executed"); self.assertEqual(tr.sent, [])

class SF022Chord(unittest.TestCase):
    def test_double_escape_within_window(self):
        ks, ctl, *_ = make_stack(); t = time.monotonic()
        self.assertIsNone(ks.feed_key([], "Escape", ts=t))
        ks.feed_key([], "Escape", ts=t + 0.2); self.assertTrue(ctl.stopped)
    def test_slow_double_escape_does_not_fire(self):
        ks, ctl, *_ = make_stack(); t = time.monotonic()
        ks.feed_key([], "Escape", ts=t); ks.feed_key([], "Escape", ts=t + 1.5)
        self.assertFalse(ctl.stopped)
    def test_hold_escape_fires_via_poll(self):
        ks, ctl, *_ = make_stack(); t = time.monotonic()
        ks.feed_key([], "Escape", pressed=True, ts=t)
        self.assertIsNone(ks.chord.poll(ts=t + 0.3)); self.assertFalse(ctl.stopped)
        ks.chord.poll(ts=t + 0.7); self.assertTrue(ctl.stopped)
    def test_fallback_chord_and_remap(self):
        ks, ctl, *_ = make_stack()
        ks.feed_key(["Control", "Alt"], "Escape"); self.assertTrue(ctl.stopped)
        ks2, ctl2, *_ = make_stack()
        ks2.chord.fallback_chord = "Control+Shift+Q"
        ks2.feed_key(["Control", "Alt"], "Escape"); self.assertFalse(ctl2.stopped)
        ks2.feed_key(["Control", "Shift"], "Q"); self.assertTrue(ctl2.stopped)

class SF022PortalDegradation(unittest.TestCase):
    def test_registration_verified_by_listing_never_assumed(self):
        ks, ctl, *_ = make_stack(); portal = ShortcutPortalDouble()
        self.assertFalse(ks.hard_stop_path_ok)
        self.assertTrue(ks.register_via_portal(portal))
        self.assertIn(STOP_SHORTCUT_ID, ks.registered_shortcuts); self.assertTrue(ks.unattended_allowed())
    def test_portal_loss_banners_and_blocks_unattended(self):
        ks, ctl, machine, journal, overlay = make_stack(); portal = ShortcutPortalDouble()
        ks.register_via_portal(portal); self.assertTrue(ks.poll_portal())
        portal.unregister(STOP_SHORTCUT_ID)
        self.assertFalse(ks.poll_portal()); self.assertTrue(ks.degraded)
        self.assertEqual(overlay.banner, BANNER_TEXT); self.assertFalse(ks.unattended_allowed())
        self.assertIn(machine.state, (State.PAUSED_SAFETY, State.PAUSED_TAKEOVER, State.PAUSED_FAULT, State.PAUSED_USER))
        ks.register_via_portal(portal)  # restore + verify by listing again
        self.assertFalse(ks.degraded); self.assertEqual(overlay.banner, ""); self.assertTrue(ks.unattended_allowed())
    def test_sway_bindings_and_x11_grabs(self):
        lines = sway_binding_lines(); self.assertTrue(any("bindsym" in l and "stop" in l for l in lines))
        ks, ctl, *_ = make_stack(); self.assertTrue(ks.register_x11())
        self.assertTrue(ks.unattended_allowed()); self.assertEqual(len(ks.x11_grabs.grabs), 2)

class SF022Preemption(unittest.TestCase):
    def _synthetic_events(self):
        ks, ctl, machine, journal, overlay = make_stack()
        app = fixture_app(); tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        from snowfall.client.injection import SeatActuator
        act = SeatActuator(tr, issue_token("s", "drive"), controller=ctl, displays=[MAIN])
        act.execute("c1", [{"verb": "drag", "x1": 20, "y1": 120, "x2": 400, "y2": 400, "steps": 8}], verdict={"verdict": "allow", "command_id": "c1"})
        return tr.sent
    def test_own_injected_motion_never_trips(self):
        ks, ctl, machine, *_ = make_stack()
        for ev in self._synthetic_events():
            self.assertEqual(ks.feed_os_event(dict(ev)), "synthetic_ignored")
        self.assertEqual(machine.state, State.LIVE); self.assertEqual(ks.sensor.preemptions, [])
    def test_second_physical_device_always_trips(self):
        ks, ctl, machine, *_ = make_stack()
        r = ks.feed_os_event({"kind": "motion", "x": 100, "y": 100, "device_id": "usb-mouse-2", "synthetic": False})
        self.assertEqual(r, "preempted"); self.assertEqual(machine.state, State.PAUSED_TAKEOVER)
    def test_physical_motion_threshold_and_jitter(self):
        ks, ctl, machine, *_ = make_stack()
        self.assertEqual(ks.feed_os_event({"kind": "motion", "x": 10, "y": 10}), "physical_below_threshold")
        self.assertEqual(ks.feed_os_event({"kind": "motion", "x": 12, "y": 11}), "physical_below_threshold")
        self.assertEqual(ks.feed_os_event({"kind": "motion", "x": 200, "y": 11}), "preempted")
    def test_geometry_is_not_meaning_vince010(self):
        s = PreemptionSensor()
        big_synthetic = {"kind": "motion", "x": 900, "y": 900, "synthetic": True, "source": "snowfall", "expected_path": "libei:ei_device"}
        self.assertEqual(s.feed(big_synthetic), "synthetic_ignored")
        tiny_physical_other = {"kind": "motion", "x": 1, "y": 1, "device_id": "trackpad-9"}
        self.assertEqual(s.feed(tiny_physical_other), "preempted")

class SF022CountdownCancel(unittest.TestCase):
    def _open(self):
        ks, ctl, machine, journal, overlay = make_stack()
        cd, prompt = ks.open_countdown("p1", "cmd-send", "Send to Ada", seconds=8.0)
        return ks, ctl, overlay, cd, prompt
    def test_countdown_display_cancel_denies(self):
        ks, ctl, overlay, cd, prompt = self._open()
        self.assertEqual(overlay.countdown.state, "running")
        ks.cancel_countdown_via_display(cd)
        self.assertEqual(prompt.outcome, "denied"); self.assertEqual(cd.state, "cancelled")
        self.assertTrue(any(r.get("outcome") == "denied" and r.get("command_id") == "cmd-send" for r in ctl.audit))
    def test_stop_button_cancels_countdown_denied(self):
        ks, ctl, overlay, cd, prompt = self._open(); ks.press_stop_button()
        self.assertEqual(prompt.outcome, "denied")
    def test_chord_cancels_countdown_denied(self):
        ks, ctl, overlay, cd, prompt = self._open(); t = time.monotonic()
        ks.feed_key([], "Escape", ts=t); ks.feed_key([], "Escape", ts=t + 0.1)
        self.assertEqual(prompt.outcome, "denied")

class SF022Overlay(unittest.TestCase):
    def test_frame_contents_and_invariants(self):
        st = OverlayState(compositor="sway", mode="drive")
        st.move_ghost_cursor(10, 20); st.highlight(1, 2, 30, 40, "field"); st.annotate(5, 6, "note"); st.badge(1, 7, 8, "first")
        f = st.render_frame()
        for key in ("ghost_cursor", "highlights", "annotations", "badges", "mode_badge", "stop_button", "banner"):
            self.assertIn(key, f)
        self.assertEqual(f["badges"][0]["n"], 1); self.assertTrue(f["stop_button"]["always_available"])
        self.assertTrue(f["input_transparent"]); self.assertFalse(f["takes_focus"]); self.assertTrue(f["excluded_from_capture"])
        self.assertEqual(f["strategy"], "layer-shell")
    def test_strategies(self):
        self.assertEqual(strategy_for("GNOME"), "gnome-fallback")
        self.assertEqual(strategy_for("kwin"), "kde-fallback")
        self.assertEqual(strategy_for("sway"), "layer-shell"); self.assertEqual(strategy_for(""), "layer-shell")
    def test_external_visible_own_capture_absent_focus_never_taken(self):
        st = OverlayState(compositor="mutter", mode="background")
        desktop = {"pixels": "desktop-only"}
        for _ in range(3):
            f = st.render_frame()
            ext = external_screenshot(desktop, f); own = own_capture(desktop, f)
            self.assertTrue(ext["overlay_visible"]); self.assertIsNotNone(ext["overlay"])
            self.assertFalse(own["overlay_visible"]); self.assertIsNone(own["overlay"])
            self.assertEqual(f["focus_owner"], "fixture")
    def test_overlay_process_real_subprocess(self):
        with tempfile.TemporaryDirectory() as td:
            ff = os.path.join(td, "frames.jsonl")
            with OverlayProcess(frame_file=ff) as proc:
                frame = proc.wait_frame(timeout_s=8.0)
                self.assertIsNotNone(frame); self.assertTrue(proc.alive())
                self.assertTrue(frame["stop_button"]["visible"]); self.assertFalse(frame["takes_focus"])
                ms = proc.stop()
            self.assertLess(ms, BUDGETS_MS["teardown"])

class SF022LatencyAndTeardown(unittest.TestCase):
    def test_p95_helper(self):
        self.assertEqual(p95([1.0] * 20), 1.0); self.assertEqual(p95([]), 0.0)
        self.assertLessEqual(p95([float(i) for i in range(1, 101)]), 96.0)
    def test_budgets_published_and_met(self):
        samples = []
        for _ in range(20):
            ks, ctl, *_ = make_stack(); rec = ks.cli_stop(); samples.append(rec["latency_ms"])
        rep = LatencyReport(); rep.chord_halt_ms = samples
        pub = rep.publish(); self.assertEqual(pub["budgets_ms"]["chord_halt_p95"], 100.0)
        self.assertTrue(pub["within_budgets"], pub); self.assertLess(pub["chord_halt_p95_ms"], 100.0)
    def test_teardown_input_before_network(self):
        ks, ctl, *_ = make_stack(); ks.cli_stop()
        calls = []
        out = ks.teardown(network=lambda: calls.append("net"), stream=lambda: calls.append("stream"))
        self.assertTrue(out["input_before_network"]); self.assertEqual(calls, ["stream", "net"])
        self.assertEqual(out["order"][0], "input_halt"); self.assertLess(out["ms"], BUDGETS_MS["teardown"])
    def test_config_killswitch_settings(self):
        cfg = load_config()
        self.assertEqual(cfg.killswitch_fallback_chord, "Control+Alt+Escape")
        os.environ["SNOWFALL_KILLSWITCH_ESC_WINDOW_S"] = "0.9"
        try: self.assertEqual(load_config().killswitch_esc_window_s, 0.9)
        finally: del os.environ["SNOWFALL_KILLSWITCH_ESC_WINDOW_S"]
        os.environ["SNOWFALL_KILLSWITCH_ESC_WINDOW_S"] = "9.9"
        try: self.assertRaises(ValueError, load_config)
        finally: del os.environ["SNOWFALL_KILLSWITCH_ESC_WINDOW_S"]

if __name__ == "__main__": unittest.main()
