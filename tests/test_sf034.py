"""SF-034 acceptance battery: Background semantic then boxed.
Cursor-still (severity-one), halt-on-target-loss, coverage honesty in
the exact published form, promotion fail-closed when Hugr Gate is
unreachable, SF-032 token binding, SF-018 interrupt halt, boxed
isolation, no Tier 3. Headless doubles per SF-020/021/023/025."""
import json, os, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.protocol.core import Journal, State, StateMachine
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.brain.interrupt import InterruptController
from snowfall.client.background import (BackgroundSession, BoxedEnvironment, FixtureA11yApp, TargetBinding, UserSeat, TIER_ORDER, coverage_battery, cursor_still_verdict, ROUTE_SEMANTIC, ROUTE_BOXED)
from snowfall.client.mode_enforcement import EnforcedClientSession

def editor_elements():
    return {"field": {"role": "text field", "actions": (), "editable": True}, "save": {"role": "button", "actions": ("activate",), "editable": False}, "volume": {"role": "slider", "actions": ("set_value",), "editable": False}, "canvas": {"role": "canvas", "actions": (), "editable": False}}

def bg(gatekeeper=None, boxed=None, **kw):
    app = FixtureA11yApp(elements=editor_elements())
    seat = UserSeat(pointer=(500, 400), focused="other-app", clipboard="user-data")
    b = TargetBinding(app.app_id, app.window_id, app.pid)
    return BackgroundSession(b, app, seat=seat, boxed=boxed, gatekeeper=gatekeeper, **kw), app, seat

class CursorStill(unittest.TestCase):
    def test_multistep_task_user_keeps_working(self):
        s, app, seat = bg(); user_moves = []
        self.assertTrue(s.run_step({"name": "t", "element": "field", "action": "set_text", "arg": "hello"})["ok"])
        seat.user_move(600, 300); user_moves.append((600, 300))
        self.assertTrue(s.run_step({"name": "v", "element": "volume", "action": "set_value", "arg": "7"})["ok"])
        seat.user_move(620, 310); user_moves.append((620, 310))
        self.assertTrue(s.run_step({"name": "s", "element": "save", "action": "activate"})["ok"])
        self.assertTrue(s.run_step({"name": "sel", "element": "field", "action": "set_selection", "arg": [0, 5]})["ok"])
        v = s.cursor_still(user_pointer_moves=user_moves)
        self.assertTrue(v["ok"], v)
        self.assertEqual(seat.pointer, (620, 310)); self.assertEqual(seat.focused, "other-app")
        self.assertEqual(seat.clipboard, "user-data"); self.assertEqual(app.read_back()["field"]["value"], "hello")
    def test_verdict_detects_tampering(self):
        seat = UserSeat(clipboard="mine"); seat.clipboard = "stolen"
        v = cursor_still_verdict(seat, "mine", [])
        self.assertFalse(v["ok"]); self.assertEqual(v["severity"], "one"); self.assertIn("user_clipboard_changed", v["problems"])

class Halt(unittest.TestCase):
    def test_kill_mid_task_halts_names_loss_no_action_elsewhere(self):
        s, app, seat = bg()
        self.assertTrue(s.run_step({"element": "field", "action": "set_text", "arg": "x"})["ok"])
        calls_before = list(app.calls); app.kill()
        r = s.run_step({"element": "field", "action": "set_text", "arg": "y"})
        self.assertTrue(r["halted"]); self.assertIn("target_exited", r["reason"]); self.assertIn("will not retarget", r["explanation"])
        r2 = s.run_step({"element": "save", "action": "activate"})
        self.assertFalse(r2["ok"]); self.assertEqual(app.calls, calls_before)
    def test_interrupt_halts_session(self):
        cfg = Config(); j = Journal(); m = StateMachine(j); m.walk_to_ready(); m.transition(State.LIVE, "t")
        ctl = InterruptController(config=cfg, machine=m, journal=j)
        s, app, seat = bg(controller=ctl); ctl.hard_stop(source="pointer", reason="user takeover")
        r = s.run_step({"element": "field", "action": "set_text", "arg": "x"})
        self.assertTrue(r["halted"]); self.assertEqual(r["reason"], "interrupted"); self.assertEqual(app.calls, [])

class CoverageHonesty(unittest.TestCase):
    def fixtures_and_steps(self):
        fixtures = {fam: FixtureA11yApp(app_id=f"org.fixture.{fam}", window_id=f"win-{fam}", pid=1000, elements=editor_elements()) for fam in ("gtk", "qt", "chromium", "electron")}
        steps = [{"name": f"{fam}-type", "family": fam, "element": "field", "action": "set_text"} for fam in fixtures]
        steps += [{"name": f"{fam}-draw", "family": fam, "element": "canvas", "action": "drag_canvas"} for fam in fixtures]
        return fixtures, steps
    def test_report_line_exact_form_and_counts(self):
        fixtures, steps = self.fixtures_and_steps(); rep = coverage_battery(fixtures, steps)
        self.assertEqual(rep["report_line"], "Background: semantic partial \u2014 4 of 8 steps need Drive")
        self.assertTrue(rep["partial"]); self.assertEqual(rep["steps_need_drive"], 4); self.assertEqual(rep["steps_total"], 8)
        self.assertFalse(rep["live_proven"]); self.assertEqual(set(rep["compositors"]), {"gnome", "kde", "sway", "hyprland"})
        self.assertEqual(len(rep["audit_records"]), 4)
        for rec in rep["audit_records"]:
            self.assertEqual(rec["unknown_count"], 1); self.assertIn("partial", rec["report"])
        self.assertEqual(rep["session_start_report"]["kind"], "background_session_start_report")
    def test_full_coverage_line(self):
        fixtures, _ = self.fixtures_and_steps()
        rep = coverage_battery(fixtures, [{"name": "g-type", "family": "gtk", "element": "field", "action": "set_text"}])
        self.assertEqual(rep["report_line"], "Background: semantic full \u2014 0 of 1 steps need Drive"); self.assertFalse(rep["partial"])
    def test_session_start_report_attached(self):
        fixtures, steps = self.fixtures_and_steps(); s, app, seat = bg()
        rep = s.start_report(fixtures, steps)
        self.assertTrue(rep["report_line"].startswith("Background: semantic partial"))

class PromotionGate(unittest.TestCase):
    def test_needs_drive_step_offered_not_run_without_gate(self):
        s, app, seat = bg(gatekeeper=None)
        r = s.run_step({"name": "draw", "element": "canvas", "action": "drag_canvas"})
        self.assertTrue(r["stopped"]); self.assertFalse(r["offer"]["promotion"]["self_promotion"])
        class DeadDrive:
            def run_step(self, step, planned_route=None): raise AssertionError("must not run")
        p = s.promote_one_step({"name": "draw", "actions": []}, DeadDrive(), user_confirmed=True, confirmation="drive")
        self.assertFalse(p["executed"]); self.assertEqual(p["reason"], "gate_unreachable_fail_closed"); self.assertEqual(app.calls, [])
    def test_gate_service_down_fails_closed(self):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self): self.send_response(200); self.end_headers(); self.wfile.write(b'{"ok":true}')
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0); self.rfile.read(n)
                b = b'{"value":"allow","probability":0.9,"accepted":true,"backend":"keyword","model":"hg-t1-double","metadata":{}}'
                self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}"; srv.shutdown()
        gk = Gatekeeper(HugrGateClient(url, timeout_s=1.0), journal=Journal())
        s, app, seat = bg(gatekeeper=gk)
        class DeadDrive:
            def run_step(self, step, planned_route=None): raise AssertionError("must not run")
        p = s.promote_one_step({"name": "draw", "actions": []}, DeadDrive(), user_confirmed=True, confirmation="drive")
        self.assertFalse(p["executed"]); self.assertIn(p["reason"], ("gate_unreachable_fail_closed", "gate_did_not_allow"))

class TokenBindingAndTiers(unittest.TestCase):
    def test_enforced_token_matching_target_ok(self):
        es = EnforcedClientSession(session_id="s34", mode="background", target="org.fixture.Editor")
        s, app, seat = bg(enforced_session=es)
        self.assertFalse(s.halted); self.assertTrue(s.run_step({"element": "field", "action": "set_text", "arg": "ok"})["ok"])
    def test_enforced_token_other_target_halts_before_any_call(self):
        es = EnforcedClientSession(session_id="s34", mode="background", target="org.other.App")
        s, app, seat = bg(enforced_session=es)
        self.assertTrue(s.halted); self.assertEqual(s.halt_reason, "enforced_token_target_mismatch")
        r = s.run_step({"element": "field", "action": "set_text", "arg": "x"})
        self.assertFalse(r["ok"]); self.assertEqual(app.calls, [])
    def test_no_tier3(self):
        self.assertEqual(TIER_ORDER, (ROUTE_SEMANTIC, ROUTE_BOXED)); self.assertNotIn("seat", TIER_ORDER)
    def test_boxed_isolated(self):
        box = BoxedEnvironment(); elems = editor_elements(); elems["boxfield"] = {"role": "text field", "actions": (), "editable": True}
        box.launch(lambda profile: FixtureA11yApp(app_id="org.fixture.Editor", window_id="win-box", pid=7777, elements=elems, profile=profile))
        s, app, seat = bg(boxed=box)
        r = s.run_step({"name": "b", "element": "boxfield", "action": "set_text", "arg": "in box", "boxable": True, "clipboard": "box-clip"}, planned_route="boxed")
        self.assertTrue(r["ok"], r); self.assertEqual(r["route"], "boxed")
        self.assertEqual(box.clipboard, "box-clip"); self.assertEqual(seat.clipboard, "user-data")
        self.assertEqual(seat.pointer, (500, 400)); self.assertGreaterEqual(len(box.viewer_frames), 1)

if __name__ == "__main__":
    unittest.main()
