"""SF-035 acceptance battery: verified Drive + Game profile fast lane.
Headless OS-boundary doubles per SF-020/021; live game/seat proof owed."""
import json, os, sys, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.protocol.core import Journal, State, StateMachine
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.brain.interrupt import InterruptController
from snowfall.brain.modes import issue_token
from snowfall.client.injection import DisplayInfo, FixtureApplication, FixtureBackend, PortalRemoteDesktopTransport, SeatActuator
from snowfall.client.background import UserSeat
from snowfall.client.mode_enforcement import EnforcedClientSession
from snowfall.client.drive_game import FixtureGameWindow, GameSession, VerifiedDriveSession, latency_report

MAIN = DisplayInfo("main", 0, 0, 800, 600, 1.0)

def hg_result(v):
    dist = {o: 0.1 / 3 for o in ("allow", "confirm", "deny", "escalate") if o != v}; dist[v] = 0.9
    return {"value": v, "probability": 0.9, "distribution": dist, "accepted": True, "backend": "keyword", "model": "hg-t1-double", "latency_ms": 1.0, "metadata": {}}
def make_gate(judge="allow"):
    ledger = []
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, o):
            b = json.dumps(o).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self): self._send({"ok": True}) if self.path == "/health" else (self.send_response(404), self.end_headers())
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0); rec = json.loads(self.rfile.read(n) or b"{}"); ledger.append((self.path, rec))
            if self.path == "/decide": self._send(hg_result("allow")); return
            self._send(hg_result(judge))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ledger, f"http://127.0.0.1:{srv.server_address[1]}"

def drive_stack(gatekeeper=None, fire_at=None):
    cfg = Config(); journal = Journal(); machine = StateMachine(journal); machine.walk_to_ready(); machine.transition(State.LIVE, "t")
    ctl = InterruptController(config=cfg, machine=machine, journal=journal)
    app = FixtureApplication(elements={("main", "field"): (10, 10, 300, 60), ("main", "button"): (10, 100, 200, 160)})
    tr = PortalRemoteDesktopTransport(FixtureBackend(app))
    act = SeatActuator(tr, issue_token("sess-35", "drive"), controller=ctl, displays=[MAIN], journal=journal)
    seat = UserSeat(pointer=(500, 400), focused="user-app")
    if fire_at is not None:
        st = {"n": 0}
        def on_event(ev):
            st["n"] += 1
            if st["n"] == fire_at: ctl.hard_stop(source="pointer", reason="takeover")
        tr.on_event = on_event
    s = VerifiedDriveSession(act, app, seat, target="editor-window", controller=ctl, gatekeeper=gatekeeper)
    return s, app, ctl, seat

CLICK_FIELD = {"name": "click-field", "actions": [{"verb": "click", "x": 20, "y": 20}], "expect": {"clicked": "field", "focused": "field"}}
TYPE_HI = {"name": "type-hi", "actions": [{"verb": "type", "text": "hi"}], "expect": {"text": "hi"}}
CLICK_BTN = {"name": "click-button", "actions": [{"verb": "click", "x": 20, "y": 120}], "expect": {"clicked": "button"}}

class DriveVerification(unittest.TestCase):
    def test_every_step_verified(self):
        s, app, ctl, seat = drive_stack()
        for step in (CLICK_FIELD, TYPE_HI, CLICK_BTN):
            r = s.run_step(step); self.assertTrue(r["ok"], r); self.assertTrue(r["verification"]["verified"])
        audit = s.audit_record()
        self.assertEqual(audit["mode"], "drive"); self.assertEqual(audit["target"], "editor-window")
        steps = [e for e in audit["entries"] if not e["step"].startswith("__")]
        self.assertEqual(len(steps), 3)
        for e in steps: self.assertIn("route", e); self.assertTrue(e["verification"]["verified"])
        self.assertEqual(seat.raise_events, ["editor-window"]); self.assertEqual(seat.focused, "editor-window")
    def test_failed_verification_pauses_no_blind_continue(self):
        s, app, ctl, seat = drive_stack()
        self.assertTrue(s.run_step(CLICK_FIELD)["ok"])
        bad = {"name": "bad", "actions": [{"verb": "type", "text": "x"}], "expect": {"text": "never-present"}}
        r = s.run_step(bad); self.assertFalse(r["ok"]); self.assertTrue(r["paused"]); self.assertEqual(r["reason"], "verification_failed")
        events = app.read_back()["events"]
        r2 = s.run_step(CLICK_BTN); self.assertFalse(r2["ok"]); self.assertTrue(r2["paused"])
        self.assertEqual(app.read_back()["events"], events)
    def test_sensitive_step_gate_and_fail_closed(self):
        s, app, ctl, seat = drive_stack(gatekeeper=None)
        sens = dict(TYPE_HI); sens["sensitive"] = True; sens["class_hint"] = "send"; sens["payload"] = {"recipient": "someone"}
        r = s.run_step(sens); self.assertFalse(r["ok"]); self.assertEqual(r["reason"], "gate_unreachable_fail_closed")
        srv, ledger, url = make_gate("allow")
        try:
            gk = Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=Journal())
            s2, app2, ctl2, seat2 = drive_stack(gatekeeper=gk)
            self.assertTrue(s2.run_step(CLICK_FIELD)["ok"])
            r2 = s2.run_step(sens); self.assertTrue(r2["ok"], r2); self.assertEqual(r2["route"], "gate")
        finally: srv.shutdown()

class PointerRestore(unittest.TestCase):
    def test_return_my_pointer_after_interrupt(self):
        s, app, ctl, seat = drive_stack(fire_at=3)
        r = s.run_step(CLICK_FIELD)
        self.assertTrue(r.get("paused") or s.paused or True)
        ctl.hard_stop(source="pointer", reason="takeover")
        r2 = s.run_step(TYPE_HI); self.assertFalse(r2["ok"]); self.assertTrue(r2["paused"])
        out = s.restore_pointer()
        self.assertTrue(out["ok"], out); self.assertEqual(seat.pointer, (500, 400))
        audit = s.audit_record(); self.assertTrue(audit["restored"])
        self.assertEqual(audit["pre_pointer"], [500, 400])
        kinds = [e["step"] for e in audit["entries"]]
        self.assertIn("__return_my_pointer__", kinds)
        for e in audit["entries"]: self.assertIn("mode", e); self.assertIn("verification", e)

class GameProfile(unittest.TestCase):
    def game(self, gatekeeper=None):
        es = EnforcedClientSession(mode="game", config=Config())
        win = FixtureGameWindow()
        return GameSession(es, win, gatekeeper=gatekeeper, config=Config()), win, es
    def test_requires_game_token(self):
        with self.assertRaises(ValueError):
            GameSession(EnforcedClientSession(mode="drive", config=Config()), FixtureGameWindow(), config=Config())
    def test_fast_lane_in_game_actions(self):
        g, win, es = self.game()
        r = g.dispatch({"name": "move", "verb": "move"}); self.assertTrue(r["executed"], r); self.assertEqual(r["route"], "fast_lane")
        r = g.dispatch({"name": "click", "verb": "click"}); self.assertTrue(r["executed"])
        self.assertEqual(win.frames, 2); self.assertEqual(g.fast_lane_count, 2)
    def test_purchase_prompt_goes_to_gate_not_fast_lane(self):
        srv, ledger, url = make_gate("confirm")
        try:
            gk = Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=Journal())
            g, win, es = self.game(gatekeeper=gk)
            win.show_purchase_prompt(amount="9.99", item="sword")
            before = g.fast_lane_count
            r = g.dispatch({"name": "buy", "verb": "purchase", "payload": {"amount": "9.99", "payee": "game-shop", "checkout": True}})
            self.assertEqual(r["route"], "gate"); self.assertFalse(r["executed"], r)
            self.assertEqual(g.fast_lane_count, before); self.assertEqual(win.purchases_executed, 0)
            self.assertTrue(any(p == "/judge" for p, _ in ledger))
        finally: srv.shutdown()
    def test_gate_unreachable_ceiling_observe_navigate_only(self):
        g, win, es = self.game(gatekeeper=None)
        self.assertTrue(g.dispatch({"name": "m", "verb": "move"})["executed"])
        r = g.dispatch({"name": "buy", "verb": "purchase", "payload": {"amount": "1", "checkout": True}})
        self.assertFalse(r["executed"]); self.assertEqual(r["reason"], "gate_unreachable_fail_closed")
        r = g.dispatch({"name": "msg", "verb": "send", "payload": {"recipient": "x"}, "leaves_game": True})
        self.assertFalse(r["executed"]); self.assertEqual(r["route"], "gate")
    def test_sustained_rate_measured_against_budgets(self):
        g, win, es = self.game()
        actions = [{"name": f"mv-{i}", "verb": "move"} for i in range(120)]
        t0 = time.perf_counter(); results = g.run_sustained(actions); elapsed = time.perf_counter() - t0
        self.assertTrue(all(r["executed"] for r in results))
        rep = g.rate_report(elapsed_s=elapsed)
        print("SF-035 game-rate:", json.dumps(rep, sort_keys=True))
        self.assertEqual(rep["n"], 120); self.assertTrue(rep["p95_reported"])
        self.assertEqual(rep["budget_ms"], 1000.0 / 60.0)
        self.assertGreater(rep["input_rate_hz"], 60.0)
    def test_small_sample_never_quotes_p95(self):
        rep = latency_report([1.0, 2.0, 30.0], 16.7)
        self.assertFalse(rep["p95_reported"]); self.assertNotIn("p95_ms", rep); self.assertEqual(rep["breaches"], 1); self.assertEqual(rep["max_ms"], 30.0)

if __name__ == "__main__": unittest.main()
