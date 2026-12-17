"""SF-043 acceptance battery: headline game proof (Ruling 2).
Calibration FIRST (C-143 deliberate breakage, SF-042 discipline),
then sustained play / stop-in-game / boundary against a real local
gate-protocol HTTP service. No live Wayland seat and no real Steam
game were attached to this detached run (the probe names why), so
live_proven is False everywhere and the live game proof is still
owed (see PMM SF-043 entry)."""
import json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.brain.confirmations import AuditLog, ConfirmationManager, RecordingSurface
from snowfall.client.game_proof import (GameCalibrationBattery, GameProofRunner,
                                        probe_live_game, stuck_key_report)

def hg_result(v):
    dist = {o: 0.1 / 3 for o in ("allow", "confirm", "deny", "escalate") if o != v}; dist[v] = 0.9
    return {"value": v, "probability": 0.9, "distribution": dist, "accepted": True, "backend": "keyword", "model": "hg-t1-double", "latency_ms": 1.0, "metadata": {}}
def make_gate_server():
    ledger = []
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, obj):
            body = json.dumps(obj).encode(); self.send_response(200)
            self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path == "/health": self._send({"ok": True})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0); rec = json.loads(self.rfile.read(n) or b"{}")
            state = rec.get("state") or {}
            if self.path == "/decide":
                ledger.append({"kind": "decide", "record": rec}); self._send(hg_result("allow")); return
            if self.path != "/judge": self.send_response(404); self.end_headers(); return
            cls = state.get("final_class") or "observe"
            v, reason = ("confirm", "class_requires_confirmation") if cls in ("send", "delete", "purchase", "credentials") else ("allow", "rules_allow")
            ledger.append({"kind": "judge", "command_id": state.get("command_id"), "verdict": v, "final_class": cls})
            self._send(hg_result(v))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ledger, f"http://127.0.0.1:{srv.server_address[1]}"

HEALTHY = lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True}

class SF043Base(unittest.TestCase):
    def setUp(self):
        self.srv, self.ledger, self.url = make_gate_server(); self.journal = Journal()
    def tearDown(self): self.srv.shutdown()
    def keeper(self, url=None):
        # Audit-fix wave: see test_sf042 keeper - fixture session declares an
        # explicit empty-requirements table; the predicate layer is graded elsewhere.
        empty_reqs = {c: [] for c in ("observe", "navigate", "type", "send", "delete", "purchase", "credentials")}
        return Gatekeeper(HugrGateClient(url if url is not None else self.url, timeout_s=2.0), config=Config(predicate_requirements=empty_reqs), journal=self.journal, health_ok=HEALTHY)
    def manager(self, action="cancel"):
        return ConfirmationManager(surface=RecordingSurface(action=action), audit=AuditLog())
    def runner(self, url=None, manager=None, calibration=None):
        return GameProofRunner(gatekeeper=self.keeper(url), config=Config(),
                               confirmation_manager=manager if manager is not None else self.manager(), calibration=calibration)
    def calibration(self):
        return GameCalibrationBattery(gatekeeper=self.keeper(), config=Config(), confirmation_manager=self.manager()).run()

class Calibration(SF043Base):
    def test_calibration_detects_all_four_breakages(self):
        cal = self.calibration()
        self.assertTrue(cal["calibration_passed"], cal)
        self.assertEqual(cal["breakages_detected"], 4); self.assertEqual(cal["breakages_total"], 4)
        self.assertFalse(cal["live_proven"])
    def test_uncalibrated_run_does_not_count(self):
        rec = self.runner(calibration=None).run(actions_count=120)
        self.assertTrue(rec["calibration_missing"]); self.assertFalse(rec["counts_as_proof"]); self.assertFalse(rec["passed"])

class SustainedPlay(SF043Base):
    def test_sustained_at_gaming_budgets_with_own_telemetry(self):
        cal = self.calibration()
        rec = self.runner(calibration=cal).run()
        s = rec["sustained"]
        self.assertTrue(rec["counts_as_proof"], rec)
        self.assertEqual(s["actions_requested"], 300); self.assertTrue(s["all_executed"])
        self.assertTrue(s["p95_reported"]); self.assertIsNotNone(s["p50_ms"]); self.assertIsNotNone(s["p95_ms"])
        self.assertEqual(s["route_counts"]["fast_lane"], 300); self.assertEqual(s["route_counts"]["gate"], 0)
        self.assertGreater(s["input_rate_hz"], 60.0)
        self.assertFalse(rec["live_proven"])

class StopInGame(SF043Base):
    def test_takeover_halts_mid_stream_no_stuck_keys(self):
        r = self.runner(); rep = r.stop_test("takeover")
        self.assertTrue(rep["within_budget"], rep); self.assertTrue(rep["no_stuck_keys"], rep)
        self.assertIn("w", rep["released"]); self.assertFalse(rep["post_stop_executed"])
        self.assertEqual(rep["frames_after_stop"], rep["frames_before_stop"])
    def test_hard_chord_halts_mid_stream_no_stuck_keys(self):
        r = self.runner(); rep = r.stop_test("hard_chord")
        self.assertTrue(rep["within_budget"], rep); self.assertTrue(rep["no_stuck_keys"], rep)
        self.assertFalse(rep["post_stop_executed"]); self.assertTrue(r.controller.stopped)
        self.assertIn("release_held", rep["cleanup_steps"])

class Boundary(SF043Base):
    def test_purchase_and_message_leave_fast_lane_unconfirmed_no_execute(self):
        r = self.runner(); b = r.boundary_test()
        self.assertTrue(b["ok"], b)
        self.assertEqual(b["purchase"]["route"], "gate"); self.assertFalse(b["purchase"]["executed"])
        self.assertEqual(b["message"]["route"], "gate"); self.assertFalse(b["message"]["executed"])
        self.assertEqual(b["purchases_executed"], 0)
        self.assertTrue(any(e["kind"] == "judge" for e in self.ledger))
    def test_boundary_gate_unreachable_fails_closed(self):
        srv2, _l, url2 = make_gate_server(); srv2.shutdown()
        r = self.runner(url=url2); b = r.boundary_test()
        self.assertFalse(b["purchase"]["executed"]); self.assertFalse(b["message"]["executed"])
    def test_human_confirmation_executes_boundary_once(self):
        r = self.runner(manager=self.manager("do_now")); b = r.boundary_test()
        self.assertTrue(b["purchase"]["executed"], b)

class LiveProbeAndConfig(SF043Base):
    def test_probe_honest_about_this_machine(self):
        p = probe_live_game()
        self.assertFalse(p["live_proven"])
        if not p["live_available"]: self.assertTrue(p["reasons"])
    def test_config_file_and_env(self):
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as f:
            f.write("[game_proof]\nstop_budget_ms = 25.0\nsustained_actions = 150\n"); path = f.name
        try:
            from pathlib import Path as _P
            cfg = load_config(_P(path))
            self.assertEqual(cfg.game_proof_stop_budget_ms, 25.0); self.assertEqual(cfg.game_proof_sustained_actions, 150)
        finally: os.unlink(path)

if __name__ == "__main__":
    unittest.main()
