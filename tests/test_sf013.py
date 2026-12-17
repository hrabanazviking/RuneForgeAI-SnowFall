"""SF-013 acceptance battery: planner loop, streamed plans as objects.
Uses the real SF-006 dispatcher and a real local gate-protocol HTTP
service (SF-009 pattern) for the gate path."""
import json, os, sys, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.protocol.core import Journal
from snowfall.protocol.commands import CommandDispatcher
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.brain.planner import PlannerLoop, parse_plan_line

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
            ledger.append({"command_id": state.get("command_id"), "verdict": v, "final_class": cls})
            self._send(hg_result(v))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ledger, f"http://127.0.0.1:{srv.server_address[1]}"

HEALTHY = lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True}

def make_planner(gatekeeper=None, config=None, hook=None):
    cfg = config or Config(mode="drive")
    disp = CommandDispatcher(config=cfg, session_mode="drive")
    pl = PlannerLoop(disp, gatekeeper=gatekeeper, config=cfg, journal=Journal(), executor_hook=hook)
    pl.feed_frame_event(1, geometry_version=1)
    return pl, disp

class SF013(unittest.TestCase):
    def test_spoken_fixture_first_step_dispatched_during_utterance_same_object(self):
        seen = []
        pl, disp = make_planner(hook=lambda plan, step: seen.append(plan))
        pl.feed_transcript_event("open the report and", final=False)
        plan = pl.new_plan(intent_text="open the report", speculative=True)
        step = pl.feed_line(plan.plan_id, "type hello | target=win-A | expect=text appears | risk=low")
        self.assertTrue(pl.utterance_in_progress)
        self.assertEqual(step.status, "dispatched")
        self.assertIsNotNone(step.dispatched_at)
        pl.feed_transcript_event("open the report and type hello", final=True)
        end = [e for e in pl.events if e["kind"] == "utterance_end"][0]["at"]
        self.assertLess(step.dispatched_at, end)  # overlap proven by timestamps
        ui = pl.ui_view(plan.plan_id)
        self.assertIs(ui, plan); self.assertIs(pl.mcp_view(plan.plan_id), plan)
        self.assertIs(seen[0], ui)  # interface object IS the executor-consumed object
        rec = pl.replay_log()[0]; self.assertEqual(rec["plan_id"], plan.plan_id); self.assertEqual(rec["steps"][0]["status"], "dispatched")
    def test_malformed_line_rejected_logged_neighbours_survive(self):
        pl, disp = make_planner()
        plan = pl.new_plan(intent_text="x")
        s1 = pl.feed_line(plan.plan_id, "wait 1 | target=win-A")
        bad = pl.feed_line(plan.plan_id, "frobnicate the thing | target=win-A")
        bad2 = pl.feed_line(plan.plan_id, "click x=1 y=2 | risk=extreme | target=win-A")
        s2 = pl.feed_line(plan.plan_id, "say done | target=win-A")
        self.assertIsNone(bad); self.assertIsNone(bad2)
        self.assertEqual(len(pl.rejected_lines), 2)
        self.assertEqual([s.status for s in (s1, s2)], ["dispatched", "dispatched"])
        self.assertEqual(len(disp.executions), 2)
        self.assertTrue(any(e["kind"] == "line_rejected" for e in pl.events))
    def test_per_window_serialisation_and_cross_window_parallel(self):
        active = {"n": 0}; lock = threading.Lock(); conc = []
        def hook(plan, step):
            with lock: active["n"] += 1; conc.append(active["n"])
            time.sleep(0.3)
            with lock: active["n"] -= 1
        pl, disp = make_planner(hook=hook)
        plan = pl.new_plan(intent_text="parallel")
        t0 = time.monotonic()
        ths = [threading.Thread(target=pl.feed_line, args=(plan.plan_id, f"wait 1 | target=win-{w}")) for w in ("A", "B")]
        [t.start() for t in ths]; [t.join() for t in ths]
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 0.55)  # different windows proceeded in parallel
        self.assertEqual(pl.max_inflight, {"win-A": 1, "win-B": 1})
        # same window never overlaps
        pl2, disp2 = make_planner(hook=hook)
        plan2 = pl2.new_plan(intent_text="serial")
        t0 = time.monotonic()
        ths = [threading.Thread(target=pl2.feed_line, args=(plan2.plan_id, "wait 1 | target=win-A")) for _ in range(2)]
        [t.start() for t in ths]; [t.join() for t in ths]
        self.assertGreaterEqual(time.monotonic() - t0, 0.55)
        self.assertEqual(pl2.max_inflight["win-A"], 1)
        self.assertEqual(len(disp2.executions), 2)
    def test_stale_plan_held_until_revalidate(self):
        cfg = Config(mode="drive", command_freshness_window_ms=250.0)
        disp = CommandDispatcher(config=cfg, session_mode="drive")
        pl = PlannerLoop(disp, config=cfg, journal=Journal())
        old = time.monotonic() - 10.0
        pl.feed_frame_event(7, geometry_version=1, ts_s=old)
        plan = pl.new_plan(intent_text="stale base")
        step = pl.feed_line(plan.plan_id, "type hi | target=win-A")
        self.assertEqual(step.status, "held_stale"); self.assertEqual(disp.executions, [])
        pl.feed_frame_event(8, geometry_version=1)  # fresh frame arrives
        out = pl.revalidate(plan.plan_id)
        self.assertEqual(step.status, "dispatched"); self.assertEqual(len(disp.executions), 1)
    def test_interrupt_discards_undispatched_and_blocks_later_steps(self):
        cfg = Config(mode="drive", command_freshness_window_ms=250.0)
        disp = CommandDispatcher(config=cfg, session_mode="drive")
        pl = PlannerLoop(disp, config=cfg, journal=Journal())
        pl.feed_frame_event(3, geometry_version=1, ts_s=time.monotonic() - 10.0)
        plan = pl.new_plan(intent_text="interrupt me")
        s1 = pl.feed_line(plan.plan_id, "type a | target=win-A")
        s2 = pl.feed_line(plan.plan_id, "type b | target=win-A")
        self.assertEqual([s1.status, s2.status], ["held_stale", "held_stale"])
        pl.interrupt(plan.plan_id, reason="user said stop")
        self.assertEqual(plan.status, "interrupted")
        self.assertEqual(plan.interruption["reason"], "user said stop")
        self.assertEqual(set(plan.interruption["discarded"]), {s1.step_id, s2.step_id})
        pl.feed_frame_event(4, geometry_version=1); pl.revalidate(plan.plan_id)
        late = pl.feed_line(plan.plan_id, "type c | target=win-A")
        self.assertIsNone(late); self.assertEqual(disp.executions, [])  # nothing queued executed
    def test_gate_allow_flows_and_unreachable_gate_fails_closed(self):
        srv, ledger, url = make_gate_server()
        try:
            keeper = Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=Journal(), health_ok=HEALTHY)
            pl, disp = make_planner(gatekeeper=keeper)
            plan = pl.new_plan(intent_text="gated")
            step = pl.feed_line(plan.plan_id, "type hello | target=win-A")
            self.assertEqual(step.status, "dispatched"); self.assertEqual(len(disp.executions), 1)
            self.assertTrue(any(e["command_id"] == step.step_id and e["verdict"] == "allow" for e in ledger))
        finally: srv.shutdown()
        keeper2 = Gatekeeper(HugrGateClient("", timeout_s=0.5), journal=Journal(), health_ok=HEALTHY)
        pl2, disp2 = make_planner(gatekeeper=keeper2)
        plan2 = pl2.new_plan(intent_text="ungated")
        step2 = pl2.feed_line(plan2.plan_id, "type hello | target=win-A")
        self.assertNotEqual(step2.result.get("status"), "ok"); self.assertEqual(disp2.executions, [])
    def test_plan_step_typed_fields_and_grammar(self):
        st = parse_plan_line("click x=10 y=20 | target=win-B | pre=focused | expect=dialog | timeout=5 | risk=high")
        self.assertEqual((st.verb, st.target_window, st.precondition, st.expected, st.timeout_s, st.risk), ("click", "win-B", "focused", "dialog", 5.0, "high"))
        self.assertEqual(st.coord, {"x": 10, "y": 20})
        pl, disp = make_planner()
        plan = pl.new_plan(intent_text="fields", speculative=False)
        step = pl.feed_line(plan.plan_id, "click x=10 y=20 | target=win-B | pre=focused | expect=dialog | timeout=5 | risk=high")
        self.assertEqual(step.status, "dispatched")
        self.assertEqual(plan.base_frame_seq, 1); self.assertFalse(plan.speculative)
    def test_replan_replaces_held_steps(self):
        cfg = Config(mode="drive", command_freshness_window_ms=250.0)
        disp = CommandDispatcher(config=cfg, session_mode="drive")
        pl = PlannerLoop(disp, config=cfg, journal=Journal())
        pl.feed_frame_event(1, geometry_version=1, ts_s=time.monotonic() - 10.0)
        plan = pl.new_plan(intent_text="old intent")
        s = pl.feed_line(plan.plan_id, "type a | target=win-A")
        new = pl.replan(plan.plan_id, intent_text="new intent")
        self.assertEqual(s.status, "discarded"); self.assertEqual(new.intent_text, "new intent")
        self.assertEqual(disp.executions, [])

if __name__ == "__main__": unittest.main()
