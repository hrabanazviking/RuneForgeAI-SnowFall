"""SF-014 acceptance battery: decider lane, speculative intent, instant commands.
Gate path uses a real local gate-protocol HTTP service (SF-013 pattern);
latency comparison uses a fast in-process gate client so the structural
planner-vs-instant difference is what is measured."""
import json, os, statistics, sys, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.protocol.core import Journal
from snowfall.protocol.commands import CommandDispatcher
from snowfall.brain.gate import Gatekeeper, HugrGateClient, Verdict
from snowfall.brain.planner import PlannerLoop
from snowfall.brain.decider import DeciderLane, DeciderVerdict, FALLBACK_ANSWERS
from snowfall.brain.speculative import SpeculativePlanner, has_complete_verb_phrase
from snowfall.brain.instant import InstantCommandEngine, match_instant

def hg_result(v):
    dist = {o: 0.1 / 3 for o in ("allow", "confirm", "deny", "escalate") if o != v}; dist[v] = 0.9
    return {"value": v, "probability": 0.9, "distribution": dist, "accepted": True, "backend": "keyword", "model": "hg-t1-double", "latency_ms": 1.0, "metadata": {}}
def make_gate_server():
    ledger = []
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, obj):
            body = json.dumps(obj).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path == "/health": self._send({"ok": True})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0); rec = json.loads(self.rfile.read(n) or b"{}")
            if self.path != "/judge": self.send_response(404); self.end_headers(); return
            state = rec.get("state") or {}
            cls = state.get("final_class") or "observe"
            v = "confirm" if cls in ("send", "delete", "purchase", "credentials") else "allow"
            ledger.append({"command_id": state.get("command_id"), "verdict": v, "final_class": cls, "source": state.get("source")})
            self._send(hg_result(v))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ledger, f"http://127.0.0.1:{srv.server_address[1]}"

HEALTHY = lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True}

class FastClient:
    configured = True
    def health(self): return True
    def judge(self, proposal):
        cls = proposal.final_class
        v = "confirm" if cls in ("send", "delete", "purchase", "credentials") else "allow"
        return Verdict(verdict=v, final_class=cls, reason="fast_fixture", command_id=proposal.command_id, payload_fingerprint=proposal.fingerprint, summary="s", risk_reason="r", issued_mono=time.monotonic())

def make_stack(gatekeeper=None):
    cfg = Config(mode="drive")
    disp = CommandDispatcher(config=cfg, session_mode="drive")
    pl = PlannerLoop(disp, gatekeeper=gatekeeper, config=cfg, journal=Journal())
    pl.feed_frame_event(1, geometry_version=1)
    return pl, disp

class SF014Decider(unittest.TestCase):
    def test_each_question_type_typed_verdict_confidence_reason(self):
        lane = DeciderLane(journal=Journal())
        v1 = lane.addressed_to_agent("snowfall, open the report")
        v2 = lane.step_done(expected="dialog opens", observed="the dialog opens now")
        v3 = lane.action_risky("type", {"recipient": "boss", "text": "hi"})
        v4 = lane.plan_stale(base_frame_seq=1, current_frame_seq=2)
        for v, q in ((v1, "addressed_to_agent"), (v2, "step_done"), (v3, "action_risky"), (v4, "plan_stale")):
            self.assertIsInstance(v, DeciderVerdict); self.assertEqual(v.question, q)
            self.assertIsInstance(v.answer, bool); self.assertTrue(0.0 <= v.confidence <= 1.0); self.assertTrue(v.reason)
        self.assertTrue(v1.answer); self.assertTrue(v2.answer); self.assertTrue(v3.answer); self.assertTrue(v4.answer)
        self.assertFalse(lane.addressed_to_agent("they were talking among themselves").answer)
        self.assertFalse(lane.action_risky("scroll", {}).answer)
    def test_decider_outage_fallback_and_planner_not_blocked(self):
        def boom(q, ctx): raise RuntimeError("model down")
        lane = DeciderLane(backend=boom, journal=Journal())
        for q in ("addressed_to_agent", "step_done", "action_risky", "plan_stale"):
            v = lane.ask(q, {})
            self.assertEqual(v.source, "fallback"); self.assertEqual(v.answer, FALLBACK_ANSWERS[q]); self.assertIn("fallback", v.reason)
        self.assertEqual(len(lane.outages), 4)
        # malformed backend answer also falls back
        lane2 = DeciderLane(backend=lambda q, ctx: ("maybe", 9.9, "x"))
        self.assertEqual(lane2.ask("step_done", {}).source, "fallback")
        # planner lane proceeds while the decider is down
        pl, disp = make_stack()
        plan = pl.new_plan(intent_text="still works")
        step = pl.feed_line(plan.plan_id, "wait 1 | target=win-A")
        self.assertEqual(step.status, "dispatched"); self.assertEqual(len(disp.executions), 1)
    def test_decider_verdict_never_authorises(self):
        lane = DeciderLane()
        v = lane.action_risky("scroll", {})
        self.assertFalse(v.answer)
        self.assertFalse(hasattr(lane, "execute")); self.assertFalse(hasattr(v, "execute"))

class SF014Speculative(unittest.TestCase):
    def test_verb_phrase_gate_and_revision_cancels_and_replans(self):
        self.assertTrue(has_complete_verb_phrase("open the report"))
        self.assertFalse(has_complete_verb_phrase("the report is"))
        pl, disp = make_stack()
        sp = SpeculativePlanner(pl)
        self.assertIsNone(sp.on_provisional("the report is", ["wait 1 | target=win-A"]))
        self.assertIsNone(sp.on_provisional("open the report", ["wait 1 | target=win-A"], target_resolvable=False))
        plan = sp.on_provisional("open the first file", ["type draft | target=win-A", "wait 1 | target=win-A"])
        self.assertTrue(plan.speculative)
        # make second step undispatched by holding: use a fresh plan whose steps are held via stale frame instead
        report, new_plan = sp.on_revision(plan.plan_id, "open the second file", ["type revised | target=win-A"])
        kinds = [e["kind"] for e in pl.events]
        self.assertIn("speculative_cancelled", kinds); self.assertIn("speculative_replanned", kinds)
        self.assertIsNotNone(new_plan); self.assertEqual(new_plan.intent_text, "open the second file")
        self.assertTrue(any(s.command_line.startswith("type revised") for s in new_plan.steps))
    def test_revision_reports_executed_reversible_never_undoes(self):
        pl, disp = make_stack()
        sp = SpeculativePlanner(pl)
        plan = sp.on_provisional("open the file", ["type hello | target=win-A", "wait 1 | target=win-A"])
        before = len(disp.executions)
        self.assertGreaterEqual(before, 1)
        report, new_plan = sp.on_revision(plan.plan_id, "open the other file", ["wait 1 | target=win-A"])
        self.assertTrue(report["executed_reported"])
        self.assertTrue(all(e["note"].endswith("not_undone") for e in report["executed_reported"]))
        # no inverse/extra execution was dispatched by the revision itself beyond the new plan's own wait step
        self.assertEqual(len(disp.executions), before + 1)
    def test_revision_cancels_undispatched_held_step(self):
        pl, disp = make_stack()
        sp = SpeculativePlanner(pl)
        plan = sp.on_provisional("send the draft", ["type recipient=boss draft | target=win-A"])
        held = [s for s in plan.steps if s.status == "held_speculative"]
        self.assertEqual(len(held), 1)
        report, new_plan = sp.on_revision(plan.plan_id, "open the folder", ["wait 1 | target=win-A"])
        self.assertEqual(report["cancelled"], [held[0].step_id])
        self.assertEqual(held[0].status, "discarded")
        self.assertEqual(disp.executions, [e for e in disp.executions if e["verb"] == "wait"])
        self.assertIsNotNone(new_plan)
    def test_speculative_send_step_stops_at_gate_until_final_then_confirms(self):
        srv, ledger, url = make_gate_server()
        try:
            keeper = Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=Journal(), health_ok=HEALTHY)
            pl, disp = make_stack(gatekeeper=keeper)
            sp = SpeculativePlanner(pl)
            plan = sp.on_provisional("send the note to the boss", ["type recipient=boss hello | target=win-A", "wait 1 | target=win-A"])
            held = [s for s in plan.steps if s.status == "held_speculative"]
            self.assertEqual(len(held), 1); self.assertEqual(disp.executions, [e for e in disp.executions if e["verb"] == "wait"])
            self.assertFalse(any(e["verb"] == "type" for e in disp.executions))
            released = sp.finalise(plan.plan_id, final_text="send the note to the boss")
            self.assertEqual(len(released), 1)
            step = released[0]
            self.assertEqual(step.status, "confirm_pending")  # ordinary confirmation, not execution
            self.assertFalse(any(e["verb"] == "type" for e in disp.executions))
            self.assertTrue(any(e["final_class"] == "send" for e in ledger))
            done = pl.approve_step(plan.plan_id, step.step_id)
            self.assertEqual(done.status, "dispatched")
            self.assertTrue(any(e["verb"] == "type" for e in disp.executions))
        finally: srv.shutdown()

class SF014Instant(unittest.TestCase):
    def test_instant_executes_faster_than_planner_and_gate_verdict_logged(self):
        keeper = Gatekeeper(FastClient(), journal=Journal(), health_ok=HEALTHY)
        cfg = Config(mode="drive")
        disp = CommandDispatcher(config=cfg, session_mode="drive")
        eng = InstantCommandEngine(disp, gatekeeper=keeper, journal=Journal(), config=cfg)
        res = eng.handle_input("scroll down", source="speech", target_window="win-A")
        self.assertTrue(res["executed"]); self.assertEqual(res["verdict"], "allowed")
        self.assertTrue(any(e.get("command_id") == res["cmd_id"] and e.get("source") == "instant" for e in keeper.ledger))
        self.assertTrue(any(e["verb"] == "scroll" for e in disp.executions))
        # latency: median of repeated runs, instant vs same action via planner
        inst, plan_lat = [], []
        for _ in range(25):
            r = eng.handle_input("next tab", source="typed", target_window="win-A"); inst.append(r["latency_s"])
        keeper2 = Gatekeeper(FastClient(), journal=Journal(), health_ok=HEALTHY)
        pl, disp2 = make_stack(gatekeeper=keeper2)
        for _ in range(25):
            plan = pl.new_plan(intent_text="next tab")
            t0 = time.perf_counter(); pl.feed_line(plan.plan_id, "key ctrl+Tab | target=win-A"); plan_lat.append(time.perf_counter() - t0)
        self.assertLess(statistics.median(inst), statistics.median(plan_lat))
    def test_instant_still_passes_gate_and_fails_closed_without_gate(self):
        srv, ledger, url = make_gate_server()
        try:
            keeper = Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=Journal(), health_ok=HEALTHY)
            cfg = Config(mode="drive")
            disp = CommandDispatcher(config=cfg, session_mode="drive")
            eng = InstantCommandEngine(disp, gatekeeper=keeper, journal=Journal(), config=cfg)
            res = eng.handle_input("next tab", source="speech", target_window="win-A")
            self.assertTrue(res["executed"])
            self.assertTrue(any(e["command_id"] == res["cmd_id"] and e["source"] == "instant" for e in ledger))
        finally: srv.shutdown()
        disp2 = CommandDispatcher(config=Config(mode="drive"), session_mode="drive")
        eng2 = InstantCommandEngine(disp2, gatekeeper=None)
        res2 = eng2.handle_input("scroll down", source="speech")
        self.assertFalse(res2["executed"]); self.assertEqual(disp2.executions, [])
    def test_screen_text_triggers_nothing_only_user_input_can(self):
        keeper = Gatekeeper(FastClient(), journal=Journal(), health_ok=HEALTHY)
        cfg = Config(mode="drive")
        disp = CommandDispatcher(config=cfg, session_mode="drive")
        eng = InstantCommandEngine(disp, gatekeeper=keeper, journal=Journal(), config=cfg)
        self.assertIsNone(eng.feed_screen_text("scroll down"))
        self.assertIsNone(eng.handle_input("scroll down", source="screen"))
        self.assertIsNone(eng.handle_input("next tab", source="ocr"))
        self.assertIsNone(eng.handle_input("scroll down", source="document"))
        self.assertEqual(disp.executions, []); self.assertEqual(keeper.ledger, [])
        self.assertIsNotNone(match_instant("scroll down"))
        r = eng.handle_input("scroll down", source="typed")
        self.assertTrue(r["executed"])

if __name__ == "__main__": unittest.main()
