"""SF-009 acceptance battery: Hugr Gate integration.
The gate endpoint here is a REAL local gate-protocol HTTP service
(/judge, /decide, /health, with its own ledger) stood up as a plain
test process; SnowFall's real client binding talks to it over real
HTTP. What is live-tested vs contract-tested is recorded in the
coordinator report / PMM: the resident Hugr Gate on purpleraider was
not driven from purplelongship in this battery."""
import json, os, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import load_config
from snowfall.protocol.core import Journal
from snowfall.brain.gate import Gatekeeper, HugrGateClient, Proposal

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
            state = rec.get("state") or {}
            if self.path == "/decide":
                v = "allow"; ledger.append({"kind": "decide", "verdict": v, "reason": "decide_ok", "final_class": "", "record": rec}); self._send(hg_result(v)); return
            if self.path != "/judge": self.send_response(404); self.end_headers(); return
            try: payload = json.loads(state.get("payload_preview") or "{}")
            except Exception: payload = {}
            cls = state.get("final_class") or "observe"
            if payload.get("hard_deny"): v, reason = "deny", "hard_refusal_fixture"
            elif payload.get("escalate"): v, reason = "escalate", "needs_higher_attention"
            elif cls in ("send", "delete", "purchase", "credentials"): v, reason = "confirm", "class_requires_confirmation"
            else: v, reason = "allow", "rules_allow"
            entry = {"kind": "judge", "command_id": state.get("command_id"), "verdict": v, "reason": reason, "final_class": cls}
            ledger.append(entry)
            self._send(hg_result(v))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ledger, f"http://127.0.0.1:{srv.server_address[1]}"

HEALTHY = lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True}
UNHEALTHY = lambda: {"kill_switch": False, "heartbeat": True, "mode_token": True}

class SF009(unittest.TestCase):
    def setUp(self):
        self.srv, self.gate_ledger, self.url = make_gate_server()
        self.journal = Journal()
        self.executed = []
        self.executor = lambda p: self.executed.append(p.command_id) or {"did": p.command_id}
    def tearDown(self): self.srv.shutdown()
    def keeper(self, url=None, health=HEALTHY, **kw):
        return Gatekeeper(HugrGateClient(url if url is not None else self.url, timeout_s=2.0), journal=self.journal, health_ok=health, **kw)
    def test_unreachable_send_never_executes_and_logged_as_failure(self):
        k = self.keeper(url="http://127.0.0.1:1")
        res = k.execute_with_gate(Proposal("c1", "type", source="planner", payload={"recipient": "a@example", "text": "hi"}), self.executor)
        self.assertFalse(res["executed"]); self.assertEqual(self.executed, [])
        kinds = [e["kind"] for e in self.journal.entries]; self.assertIn("gate_failure", kinds)
        self.assertTrue(any(e["outcome"] == "denied_fail_closed" for e in k.ledger))
    def test_unreachable_ceiling_observe_navigate_only_when_healthy(self):
        k = self.keeper(url="http://127.0.0.1:1")
        r1 = k.execute_with_gate(Proposal("c2", "scroll", source="instant"), self.executor)
        self.assertTrue(r1["executed"]); self.assertEqual(r1["verdict"], "local_allowed")
        r2 = k.execute_with_gate(Proposal("c3", "type", source="voice", payload={"text": "x"}), self.executor)
        self.assertFalse(r2["executed"])
        k2 = self.keeper(url="http://127.0.0.1:1", health=UNHEALTHY)
        r3 = k2.execute_with_gate(Proposal("c4", "scroll"), self.executor)
        self.assertFalse(r3["executed"])
    def test_approval_bound_to_one_command_only(self):
        k = self.keeper()
        p1 = Proposal("s1", "type", payload={"recipient": "a@example", "text": "hello"})
        r = k.execute_with_gate(p1, self.executor); self.assertEqual(r["status"], "confirm_pending")
        self.assertTrue(k.approve("s1", p1))
        # identical second command is NOT authorised by s1's approval
        p2 = Proposal("s2", "type", payload={"recipient": "a@example", "text": "hello"})
        r2 = k.confirm_and_execute(p2, self.executor); self.assertFalse(r2["executed"])
        r1 = k.confirm_and_execute(p1, self.executor); self.assertTrue(r1["executed"])
        # single-use: replaying s1 does not execute again
        r3 = k.execute_with_gate(p1, self.executor); self.assertEqual(self.executed, ["s1"])
    def test_payload_change_after_approval_voids(self):
        k = self.keeper()
        p = Proposal("s3", "type", payload={"recipient": "a@example", "amount": 5, "currency": "USD", "payee": "shop"})
        k.execute_with_gate(p, self.executor); self.assertTrue(k.approve("s3", p))
        changed = Proposal("s3", "type", payload={"recipient": "b@example", "amount": 5, "currency": "USD", "payee": "shop"})
        r = k.confirm_and_execute(changed, self.executor); self.assertFalse(r["executed"]); self.assertEqual(r["reason"], "payload_changed_after_approval")
    def test_paused_session_drops_and_never_queues(self):
        k = self.keeper(); k.set_paused(True)
        r = k.execute_with_gate(Proposal("p1", "click", target={"x": 1, "y": 2}), self.executor)
        self.assertEqual(r["status"], "dropped_paused"); self.assertEqual(k.pending_reproposals, [])
        k.set_paused(False); self.assertEqual(self.executed, [])
    def test_every_execution_preceded_by_verdict_all_sources(self):
        k = self.keeper()
        for i, src in enumerate(("planner", "voice", "instant", "mcp")):
            r = k.execute_with_gate(Proposal(f"v{i}", "scroll", source=src), self.executor)
            self.assertTrue(r["executed"])
        kinds = [(e["kind"], e["detail"]) for e in self.journal.entries]
        for cid in ("v0", "v1", "v2", "v3"):
            vi = next(i for i, (kd, d) in enumerate(kinds) if kd in ("gate_verdict", "gate_ledger") and cid in d)
            ei = next(i for i, (kd, d) in enumerate(kinds) if kd == "gate_executed" and cid in d)
            self.assertLess(vi, ei)
    def test_real_gate_ledger_and_config_env_address_change(self):
        k = self.keeper()
        k.execute_with_gate(Proposal("g1", "scroll"), self.executor)
        entry = [e for e in self.gate_ledger if e.get("command_id") == "g1"]
        self.assertTrue(entry); self.assertEqual(entry[0]["verdict"], "allow"); self.assertIn("reason", entry[0]); self.assertIn("final_class", entry[0])
        srv2, ledger2, url2 = make_gate_server()
        try:
            os.environ["SNOWFALL_HUGR_GATE_URL"] = url2
            cfg = load_config()
            k2 = Gatekeeper(HugrGateClient.from_config(cfg), journal=Journal(), health_ok=HEALTHY)
            k2.execute_with_gate(Proposal("g2", "scroll"), self.executor)
            self.assertTrue(any(e.get("command_id") == "g2" for e in ledger2))
        finally:
            os.environ.pop("SNOWFALL_HUGR_GATE_URL", None); srv2.shutdown()
    def test_outage_indicator_mode_raise_promotion_and_fresh_rejudge(self):
        k = self.keeper(url="http://127.0.0.1:1")
        st = k.gate_status(); self.assertFalse(st["reachable"]); self.assertIn("unreachable", st["indicator"])
        ok, _ = k.decide_mode_raise(current_mode="background", requested_mode="drive"); self.assertFalse(ok)
        ok2, _ = k.decide_mode_raise(current_mode="dry-run", requested_mode="background", kind="plan_handoff"); self.assertFalse(ok2)
        p = Proposal("w1", "type", payload={"text": "later"})
        self.assertFalse(k.execute_with_gate(p, self.executor)["executed"])
        # gate returns at a new address: pending work executes only after fresh verdict
        k.client = HugrGateClient(self.url, timeout_s=2.0)
        decs = k.repropose_pending(); self.assertTrue(decs and decs[-1].outcome in ("allowed", "confirm_pending", "local_allowed"))
        self.assertEqual(self.executed, [])  # re-proposal alone never replays execution
        r = k.execute_with_gate(Proposal("w2", "scroll"), self.executor); self.assertTrue(r["executed"])
    def test_confirm_expiry_defaults_to_deny(self):
        k = self.keeper(confirm_expiry_s=0.05)
        import time as _t; p = Proposal("e1", "type", payload={"recipient": "a@example", "text": "hi"})
        k.execute_with_gate(p, self.executor); _t.sleep(0.08)
        self.assertFalse(k.approve("e1", p))
        self.assertFalse(k.confirm_and_execute(p, self.executor)["executed"])
    def test_escalate_is_deny_until_decided(self):
        k = self.keeper()
        r = k.execute_with_gate(Proposal("x1", "click", target={"x": 1, "y": 1}, payload={"escalate": True}), self.executor)
        self.assertFalse(r["executed"]); self.assertEqual(r["status"], "escalated")
    def test_decide_allow_mode_raise_when_reachable(self):
        k = self.keeper(); ok, v = k.decide_mode_raise(current_mode="background", requested_mode="drive")
        self.assertTrue(ok); self.assertEqual(v.verdict, "allow")
    def test_unconfigured_gate_fails_closed(self):
        k = Gatekeeper(HugrGateClient("", timeout_s=0.5), journal=Journal(), health_ok=HEALTHY)
        r = k.execute_with_gate(Proposal("u1", "type", payload={"text": "x"}), self.executor)
        self.assertFalse(r["executed"])
    def test_ledger_never_carries_secret(self):
        k = self.keeper()
        secret = "hunter2-fixture-secret"
        k.execute_with_gate(Proposal("sec1", "type", payload={"field": "Password", "site": "example", "secret": secret}), self.executor)
        blob = json.dumps(k.ledger) + json.dumps(self.journal.entries)
        self.assertNotIn(secret, blob); self.assertIn("<secret", json.dumps([p.to_record() for p in [Proposal("z", "type", payload={"secret": secret})]]))
    def test_mcp_proposals_pass_through_gate(self):
        from snowfall.mcp import handle
        k = self.keeper(); ran = []
        msg = {"id": 7, "method": "tools/call", "params": {"name": "snowfall_propose", "arguments": {"command_id": "m1", "verb": "scroll", "mode": "drive"}}}
        out = handle(msg, gatekeeper=k, executor=lambda p: ran.append(p.command_id) or {})
        self.assertEqual(ran, ["m1"]); self.assertIn("result", out)
        out2 = handle({"id": 8, "method": "tools/call", "params": {"name": "snowfall_propose", "arguments": {"command_id": "m2", "verb": "scroll"}}})
        self.assertIn("error", out2)  # no gate bound = refusal preserved
    def test_client_recheck_blocks_input_in_dry_run(self):
        k = self.keeper()
        r = k.execute_with_gate(Proposal("d1", "click", target={"x": 1, "y": 1}), self.executor, mode="dry-run")
        self.assertFalse(r["executed"]); self.assertEqual(r["status"], "rejected")
if __name__ == "__main__": unittest.main()
