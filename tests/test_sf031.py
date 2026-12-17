"""SF-031 acceptance battery: speculative intent and act-while-speaking.
Real machinery: SF-013 PlannerLoop + SF-006 dispatcher, SF-014
SpeculativePlanner, SF-009 Gatekeeper against a real local
gate-protocol HTTP service; unreachable-gate runs use a real client
pointed at a closed local port. Live-start timing is measured from
the real planner's dispatched_at stamps - speaker-still-finishing is
produced by holding the final transcript back briefly, as a speaker
finishing a sentence does. Headless fixture proof only: no live
mic/STT/interactive session in this detached run (SF-024/027 gap)."""
import json, os, re, socket, sys, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.protocol.core import Journal
from snowfall.protocol.commands import CommandDispatcher
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.brain.planner import PlannerLoop
from snowfall.brain.act_while_speaking import ActWhileSpeaking, classify_intention, INTENTIONS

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
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ledger, f"http://127.0.0.1:{srv.server_address[1]}"

HEALTHY = lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True}

def make_stack(gatekeeper=None):
    cfg = Config(mode="drive")
    disp = CommandDispatcher(config=cfg, session_mode="drive")
    pl = PlannerLoop(disp, gatekeeper=gatekeeper, config=cfg, journal=Journal())
    pl.feed_frame_event(1, geometry_version=1)
    return pl, disp

def closed_port_url():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    return f"http://127.0.0.1:{port}"

FIXTURE_TASKS = [
    ("open notes.txt", ["type notes.txt | target=win-A", "say opened | target=win-A"]),
    ("open report.txt", ["type report.txt | target=win-A", "say opened | target=win-A"]),
    ("open the folder", ["type folder | target=win-A", "say opened | target=win-A"]),
    ("open the settings file", ["type settings.txt | target=win-A", "say opened | target=win-A"]),
    ("open the draft", ["type draft.txt | target=win-A", "say opened | target=win-A"]),
]

class SF031LiveStart(unittest.TestCase):
    def test_live_start_measured_and_majority_while_speaking(self):
        summaries = []
        for text, lines in FIXTURE_TASKS:
            pl, disp = make_stack(); aws = ActWhileSpeaking(pl)
            r = aws.feed_partial(text, lines)
            self.assertEqual(r["kind"], "speculative_dispatch")
            # dispatched NOW, before any final transcript exists
            self.assertEqual(len(disp.executions), 2)
            rec = r["record"]
            self.assertIsNotNone(rec["first_dispatch_ts"]); self.assertIsNotNone(rec["live_start_ms"])
            self.assertGreaterEqual(rec["live_start_ms"], 0.0)
            time.sleep(0.03)  # speaker still finishing the request
            aws.feed_final(text)
            self.assertIsNotNone(rec["utterance_end_ts"])
            self.assertTrue(rec["speaker_still_finishing"], f"first step must begin while speaker finishes: {rec}")
            self.assertLess(rec["first_dispatch_ts"], rec["utterance_end_ts"])
            summaries.append(aws.live_start_summary())
        total = sum(s["runs"] for s in summaries); ws = sum(s["while_speaking"] for s in summaries)
        self.assertEqual(total, len(FIXTURE_TASKS)); self.assertGreater(ws * 2, total, "majority of runs must start while speaking")
        all_ms = [ms for s in summaries for ms in s["live_start_ms"]]
        self.assertEqual(len(all_ms), len(FIXTURE_TASKS))  # numbers published in run records
    def test_no_verb_phrase_or_unresolvable_target_starts_nothing(self):
        pl, disp = make_stack(); aws = ActWhileSpeaking(pl)
        self.assertEqual(aws.feed_partial("the report is", ["wait 1 | target=win-A"])["kind"], "partial_only")
        self.assertEqual(aws.feed_partial("open the report", ["wait 1 | target=win-A"], target_resolvable=False)["kind"], "partial_only")
        self.assertEqual(disp.executions, [])

class SF031Revision(unittest.TestCase):
    def test_revision_cancels_undispatched_reports_the_one_executed(self):
        pl, disp = make_stack(); aws = ActWhileSpeaking(pl)
        r = aws.feed_partial("open the first file", ["type draft.txt | target=win-A", "type recipient=boss draft.txt | target=win-A"])
        plan = pl.plans[r["plan_id"]]
        ran = [s for s in plan.steps if s.status == "dispatched"]; held = [s for s in plan.steps if s.status == "held_speculative"]
        self.assertEqual(len(ran), 1); self.assertEqual(len(held), 1)  # one ran (reversible type), one undispatched
        self.assertEqual([e["cmd_id"] for e in disp.executions], [ran[0].step_id])
        rev = aws.feed_partial("no, open the other file report.txt", ["type report.txt | target=win-A"])
        self.assertEqual(rev["kind"], "revision"); self.assertEqual(rev["intention"], "revision")
        # executed-reversible-step report names exactly the one step that ran
        self.assertEqual([e["step_id"] for e in rev["executed_reported"]], [ran[0].step_id])
        self.assertTrue(all(e["note"].endswith("not_undone") for e in rev["executed_reported"]))
        # undispatched wrong-target step cancelled and NEVER executes, even after final
        self.assertEqual(rev["cancelled"], [held[0].step_id]); self.assertEqual(held[0].status, "discarded")
        aws.feed_final("open report.txt")
        self.assertNotIn(held[0].step_id, [e["cmd_id"] for e in disp.executions])
        self.assertTrue(any(s.command_line.startswith("type report.txt") for s in pl.plans[rev["new_plan_id"]].steps))
    def test_taxonomy_and_stage_labels(self):
        self.assertEqual(classify_intention("no, the other file"), "revision")
        self.assertEqual(classify_intention("stop"), "interruption")
        self.assertEqual(classify_intention("never mind"), "withdrawal")
        self.assertEqual(classify_intention("hold on a moment"), "suspension")
        self.assertEqual(classify_intention("what is on screen?"), "inquiry")
        for name in INTENTIONS: self.assertIsInstance(name, str)
        pl, disp = make_stack(); aws = ActWhileSpeaking(pl)
        aws.feed_partial("open notes.txt", ["type notes.txt | target=win-A"])
        stages = [e["stage"] for e in aws.events]
        self.assertIn("hearing", stages); self.assertIn("understanding", stages); self.assertIn("dispatch", stages)
        self.assertFalse(hasattr(aws, "approve")); self.assertFalse(hasattr(aws, "approve_step"))

class SF031Fence(unittest.TestCase):
    def test_send_and_delete_stop_at_boundary_until_final_and_gate(self):
        srv, ledger, url = make_gate_server()
        try:
            for text, line, cls in (("send the note to the boss", "type recipient=boss hello | target=win-A", "send"),
                                    ("delete the old draft", "type delete=old-draft.txt | target=win-A", "delete")):
                keeper = Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=Journal(), health_ok=HEALTHY)
                pl, disp = make_stack(gatekeeper=keeper); aws = ActWhileSpeaking(pl)
                r = aws.feed_partial(text, [line])
                plan = pl.plans[r["plan_id"]]
                self.assertEqual([s.status for s in plan.steps], ["held_speculative"])
                self.assertEqual(disp.executions, [])  # fenced while speculative
                fin = aws.feed_final(text)
                self.assertEqual(len(fin["released"]), 1)
                step = fin["released"][0]
                self.assertEqual(step.status, "confirm_pending")  # gate judged: confirm, not execution
                self.assertEqual(disp.executions, [])
                self.assertTrue(any(e["final_class"] == cls for e in ledger), f"gate must judge class {cls}: {ledger}")
                done = pl.approve_step(plan.plan_id, step.step_id)
                self.assertEqual(done.status, "dispatched"); self.assertEqual(len(disp.executions), 1)
        finally: srv.shutdown()
    def test_send_and_delete_fail_closed_when_gate_unreachable(self):
        for text, line in (("send the note to the boss", "type recipient=boss hello | target=win-A"),
                           ("delete the old draft", "type delete=old-draft.txt | target=win-A")):
            keeper = Gatekeeper(HugrGateClient(closed_port_url(), timeout_s=1.0), journal=Journal(), health_ok=HEALTHY)
            pl, disp = make_stack(gatekeeper=keeper); aws = ActWhileSpeaking(pl)
            r = aws.feed_partial(text, [line]); aws.feed_final(text)
            self.assertEqual(disp.executions, [], f"fail closed: nothing executes with gate unreachable ({text})")
            self.assertTrue(any(e.get("outcome") == "denied_fail_closed" for e in keeper.ledger), keeper.ledger)

class SF031Hygiene(unittest.TestCase):
    def test_no_ip_literals_in_package(self):
        root = os.path.join(os.path.dirname(__file__), "..", "snowfall")
        pat = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
        bad = []
        for dp, _dn, fns in os.walk(root):
            for fn in fns:
                if fn.endswith(".py"):
                    txt = open(os.path.join(dp, fn), encoding="utf-8").read()
                    if pat.search(txt): bad.append(fn)
        self.assertEqual(bad, [])

if __name__ == "__main__": unittest.main()
