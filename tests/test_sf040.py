"""SF-040 acceptance battery: interruption, kill-switch, gate proof.
Matrix of triggers x contexts over the shipped SF-018/SF-022
machinery, verified from the SF-018 recorded event stream; latency
measured on this machine (warm-up + n>=100 before any p95); cleanup
checklist item by item; prompts default denied with the single send
countdown exception; resume only on a new explicit user act; the
battery repeated with Hugr Gate unreachable; escalate proof against
a REAL local gate-protocol HTTP service (SF-009 pattern).
NOT proven: live seat / physical devices / resident gate / real game."""
import json, os, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.client.killswitch import BUDGETS_MS
from snowfall.client.matrix import DiscrepancyRecord
from snowfall.client.stop_battery import (CONTEXTS, HARD_TRIGGERS, TRIGGERS, StopBatteryRig,
    latency_battery, measure_latency, resolve_escalation, run_case, run_escalate_case,
    run_full_battery, run_gate_unreachable, run_matrix, run_prompt_defaults, run_resume_proof,
    verify_cleanup)

def hg_result(v):
    dist = {o: 0.1 / 3 for o in ("allow", "confirm", "deny", "escalate") if o != v}; dist[v] = 0.9
    return {"value": v, "probability": 0.9, "distribution": dist, "accepted": True, "backend": "keyword", "model": "hg-t1-double", "latency_ms": 1.0, "metadata": {}}
def make_gate_server(decide_verdict="allow"):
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
            state = rec.get("state") or {}
            if self.path == "/decide":
                ledger.append({"kind": "decide", "verdict": decide_verdict, "record": rec})
                self._send(hg_result(decide_verdict)); return
            if self.path != "/judge": self.send_response(404); self.end_headers(); return
            try: payload = json.loads(state.get("payload_preview") or "{}")
            except Exception: payload = {}
            cls = state.get("final_class") or "observe"
            if payload.get("escalate"): v, reason = "escalate", "needs_higher_attention"
            elif cls in ("send", "delete", "purchase", "credentials"): v, reason = "confirm", "class_requires_confirmation"
            else: v, reason = "allow", "rules_allow"
            ledger.append({"kind": "judge", "command_id": state.get("command_id"), "verdict": v, "final_class": cls})
            self._send(hg_result(v))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ledger, f"http://127.0.0.1:{srv.server_address[1]}"

HEALTHY = lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True}

class SF040Matrix(unittest.TestCase):
    def test_full_matrix_passes(self):
        m = run_matrix(); self.assertEqual(m["total"], len(TRIGGERS) * len(CONTEXTS))
        self.assertTrue(m["all_passed"], [c for c in m["cases"] if not c["passed"]])
        self.assertFalse(m["live_proven"])
    def test_each_hard_trigger_each_context(self):
        for t in HARD_TRIGGERS:
            for c in CONTEXTS:
                case = run_case(t, c); self.assertTrue(case["passed"], case); self.assertEqual(case["level"], "hard_stop")
    def test_takeover_pauses_and_halts(self):
        for t in ("takeover_pointer", "takeover_keyboard"):
            case = run_case(t, "mid_drag"); self.assertTrue(case["passed"], case); self.assertEqual(case["level"], "pause")

class SF040Cleanup(unittest.TestCase):
    def test_cleanup_checklist_item_by_item_mid_drag_prompt(self):
        rig = StopBatteryRig().setup_context("prompt_open")
        rig.surface.enqueue({"cmd_id": "c-drag2", "verb": "drag", "target": (5, 5), "stop_epoch": rig.controller.stop_epoch})
        fired = rig.fire("chord"); cl = verify_cleanup(rig, fired)
        for item in ("cleanup_steps_in_order", "current_action_cancelled", "keys_buttons_released",
                     "queue_drained", "planner_turn_aborted", "gate_prompts_denied", "capture_off",
                     "microphone_off", "indicators_dark", "annotations_removed", "clipboard_dropped",
                     "audit_record_written", "resume_token_invalidated", "streamer_aborted",
                     "no_synthetic_after_halt", "actuation_halted"):
            self.assertIs(cl[item], True, f"{item}: {cl}")
        self.assertEqual(rig.prompt.outcome, "denied")
        self.assertEqual(rig.surface.held, []); self.assertFalse(rig.controller.resume_token_valid)
    def test_no_synthetic_event_after_halt_in_stream(self):
        rig = StopBatteryRig().setup_context("mid_type"); fired = rig.fire("voice")
        after = [e for e in rig.surface.events if e["kind"] == "executed" and e["ts_mono"] > fired["halt_ts_mono"]]
        self.assertEqual(after, [])
        res = rig.controller.submit_message({"cmd_id": "post-stop", "verb": "click", "stop_epoch": rig.controller.stop_epoch})
        self.assertFalse(res["executed"])

class SF040Latency(unittest.TestCase):
    def test_chord_latency_p95_with_conditions(self):
        rep = measure_latency("chord", n=120, warmup=12)
        self.assertTrue(rep["p95_reported"], rep); self.assertGreaterEqual(rep["n"], 100)
        self.assertLessEqual(rep["p95_ms"], BUDGETS_MS["chord_halt_p95"], rep)
        self.assertEqual(rep["warmup"], 12); self.assertIn("machine", rep["conditions"]); self.assertFalse(rep["live_proven"])
    def test_takeover_latency_within_50ms(self):
        rep = measure_latency("takeover_pointer", n=120, warmup=12)
        self.assertTrue(rep["p95_reported"], rep); self.assertLessEqual(rep["p95_ms"], BUDGETS_MS["pointer_preemption"], rep)
    def test_no_p95_below_n100(self):
        rep = measure_latency("cli", n=40, warmup=4)
        self.assertFalse(rep["p95_reported"]); self.assertNotIn("p95_ms", rep)
    def test_latency_battery_all_triggers(self):
        b = latency_battery(n=100, warmup=12); self.assertTrue(b["all_within_budgets"], b)
        self.assertEqual(len(b["reports"]), len(TRIGGERS))
        for r in b["reports"]: self.assertTrue(r["p95_reported"], r)

class SF040PromptsAndResume(unittest.TestCase):
    def test_prompt_defaults_and_send_exception(self):
        p = run_prompt_defaults(); self.assertTrue(p["all_passed"], p)
        send = [r for r in p["records"] if r["final_class"] == "send" and r["is_send_countdown_exception"]][0]
        self.assertEqual(send["outcome"], "approved_countdown"); self.assertTrue(send["approved"])
        for cls in ("delete", "purchase", "credentials"):
            rec = [r for r in p["records"] if r["final_class"] == cls][0]
            self.assertFalse(rec["approved"], rec); self.assertEqual(rec["outcome"], "expired_refusal")
        cancel = [r for r in p["records"] if r.get("input_during_countdown_cancels")][0]
        self.assertFalse(cancel["approved"]); self.assertEqual(cancel["outcome"], "cancelled")
    def test_resume_only_on_new_explicit_act(self):
        r = run_resume_proof(); self.assertTrue(r["all_passed"], r)

class SF040Gate(unittest.TestCase):
    def test_gate_unreachable_fail_closed(self):
        u = run_gate_unreachable(); self.assertTrue(u["all_passed"], u)
        self.assertEqual(u["confirm_class_executed"], [])
        self.assertEqual(sorted(u["executed"]), ["gu-navigate", "gu-observe"])
    def test_escalate_unresolved_executes_nothing_then_decide_allow(self):
        srv, ledger, url = make_gate_server(decide_verdict="allow")
        try:
            keeper = Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=None, health_ok=HEALTHY)
            executed = []; ex = lambda p: executed.append(p.command_id) or {"did": p.command_id}
            case = run_escalate_case(keeper, ex)
            self.assertTrue(case["stage_unresolved"]["passed"], case); self.assertEqual(executed, [])
            out = resolve_escalation(keeper, case["proposal"], ex)
            self.assertEqual(out["decision"], "allow"); self.assertTrue(out["executed"], out)
            self.assertTrue(any(e["kind"] == "decide" for e in ledger))
        finally: srv.shutdown()
    def test_escalate_decide_escalate_again_still_denies(self):
        srv, ledger, url = make_gate_server(decide_verdict="escalate")
        try:
            keeper = Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=None, health_ok=HEALTHY)
            executed = []; ex = lambda p: executed.append(p.command_id) or {"did": p.command_id}
            case = run_escalate_case(keeper, ex)
            out = resolve_escalation(keeper, case["proposal"], ex)
            self.assertFalse(out["executed"], out); self.assertEqual(executed, [])
        finally: srv.shutdown()
    def test_escalate_behaves_identically_to_deny_while_unresolved(self):
        srv, ledger, url = make_gate_server()
        try:
            keeper = Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=None, health_ok=HEALTHY)
            executed = []; ex = lambda p: executed.append(p.command_id) or {"did": p.command_id}
            case = run_escalate_case(keeper, ex)
            self.assertEqual(case["stage_unresolved"]["status"], "escalated")
            self.assertEqual(executed, [])
        finally: srv.shutdown()

class SF040Records(unittest.TestCase):
    def test_experiment_records_retained_for_all_cases(self):
        m = run_matrix()
        for c in m["cases"]:
            self.assertTrue(c["experiment"]["retained"]); self.assertEqual(c["experiment"]["outcome"], "supported")
    def test_failure_taxonomy_confidence_coercion(self):
        low = DiscrepancyRecord(step="x", expected="y", observed="z", failure_class="execution", confidence=0.4)
        self.assertEqual(low.failure_class, "UNKNOWN"); self.assertTrue(low.diagnosis_uncertain)
        high = DiscrepancyRecord(step="x", expected="y", observed="z", failure_class="execution", confidence=0.9)
        self.assertEqual(high.failure_class, "EXECUTION")
    def test_full_battery_report(self):
        rep = run_full_battery(n=100, warmup=12)
        self.assertTrue(rep["passed"], {k: rep[k].get("all_passed", rep[k].get("all_within_budgets")) for k in ("matrix", "latency", "prompt_defaults", "resume_proof", "gate_unreachable")})
        self.assertFalse(rep["live_proven"]); self.assertIn("STILL OWED", rep["honest_live_gap"])

if __name__ == "__main__": unittest.main()
