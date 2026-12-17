"""SF-019 acceptance battery: MCP surface with identical gating.
Real machinery only: real local gate-protocol HTTP service (SF-009
pattern), real SF-009 Gatekeeper, real SF-011 ConfirmationManager with
a recording human surface, real SF-013 PlannerLoop + SF-006 dispatcher
for the planner path, real SF-018 InterruptController, and a real
loopback HTTP transport for the MCP server's bearer-auth checks."""
import json, os, sys, threading, unittest, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal, State, StateMachine
from snowfall.protocol.commands import CommandDispatcher
from snowfall.brain.gate import Gatekeeper, HugrGateClient, Proposal
from snowfall.brain.confirmations import AuditLog, ConfirmationManager, GrantStore, RecordingSurface
from snowfall.brain.planner import PlannerLoop
from snowfall.brain.interrupt import InterruptController
from snowfall.mcp import McpBindError, McpServer, handle, make_http_server, validate_bind

TOKEN = "fixture-token-sf019-7c1d"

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
            if self.path == "/decide": self._send(hg_result("allow")); return
            if self.path != "/judge": self.send_response(404); self.end_headers(); return
            try: payload = json.loads(state.get("payload_preview") or "{}")
            except Exception: payload = {}
            cls = state.get("final_class") or "observe"
            if payload.get("hard_deny"): v, reason = "deny", "hard_refusal_fixture"
            elif payload.get("escalate"): v, reason = "escalate", "needs_higher_attention"
            elif cls in ("send", "delete", "purchase", "credentials"): v, reason = "confirm", "class_requires_confirmation"
            else: v, reason = "allow", "rules_allow"
            ledger.append({"command_id": state.get("command_id"), "verdict": v, "final_class": cls, "source": state.get("source")})
            self._send(hg_result(v))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ledger, f"http://127.0.0.1:{srv.server_address[1]}"

HEALTHY = lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True}
SEND_ARGS = {"verb": "type", "payload": {"recipient": "alice@example.org", "text": "hello there"}}

def call_msg(cid, args, name="snowfall_propose"):
    a = dict(args); a["command_id"] = cid
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": a}}

def final_of(resp):
    return resp["result"]["structuredContent"]

class SF019(unittest.TestCase):
    def setUp(self):
        self.srv, self.gate_ledger, self.url = make_gate_server()
        self.executed = []
        self.executor = lambda p: self.executed.append(p.command_id) or {"did": p.command_id}
    def tearDown(self): self.srv.shutdown()
    def keeper(self):
        return Gatekeeper(HugrGateClient(self.url, timeout_s=2.0), journal=Journal(), health_ok=HEALTHY)
    def human(self, action):
        surface = RecordingSurface(name="tray", action=action)
        mgr = ConfirmationManager(surface=surface, audit=AuditLog(), grants=GrantStore(), countdown_s=0.2, prompt_timeout_s=0.25, poll_interval_s=0.005)
        return surface, mgr
    def server(self, action="do_now", **kw):
        surface, mgr = self.human(action)
        srv = McpServer(gatekeeper=kw.pop("gatekeeper", self.keeper()), executor=kw.pop("executor", self.executor), confirmation_manager=mgr, config=Config(mcp_token=TOKEN), token=TOKEN, **kw)
        return srv, surface
    # 1. send over MCP prompts the human; caller gets only the final verdict
    def test_send_prompts_human_caller_gets_only_final_verdict(self):
        srv, surface = self.server("do_now")
        resp = srv.handle_message(call_msg("m1", SEND_ARGS), provided_token=TOKEN, transport="http")
        fin = final_of(resp)
        self.assertEqual(len(surface.shown), 1); self.assertIn("alice@example.org", surface.shown[0].summary)
        self.assertEqual(fin["verdict"], "allow"); self.assertTrue(fin["executed"]); self.assertEqual(self.executed, ["m1"])
        self.assertNotIn("confirm_pending", json.dumps(resp)); self.assertNotIn("confirm", fin["status"])
    def test_send_human_cancels_caller_gets_deny_not_executed(self):
        srv, surface = self.server("cancel")
        resp = srv.handle_message(call_msg("m2", SEND_ARGS), provided_token=TOKEN, transport="http")
        fin = final_of(resp)
        self.assertEqual(len(surface.shown), 1); self.assertEqual(fin["verdict"], "deny"); self.assertFalse(fin["executed"]); self.assertEqual(self.executed, [])
        self.assertIn("human_confirmation", fin["reason"])
    def test_no_confirmation_surface_denies(self):
        srv = McpServer(gatekeeper=self.keeper(), executor=self.executor, confirmation_manager=None, token=TOKEN)
        fin = final_of(srv.handle_message(call_msg("m3", SEND_ARGS), provided_token=TOKEN, transport="http"))
        self.assertEqual(fin["verdict"], "deny"); self.assertEqual(fin["reason"], "confirmation_surface_unavailable"); self.assertEqual(self.executed, [])
    # 2. no self-approval path
    def test_caller_cannot_self_approve(self):
        srv, surface = self.server("none")
        args = {"verb": "type", "payload": {"target": "report.txt"}, "class_hint": "delete", "approve": True, "approved": True, "confirm": True, "human_approved": True}
        fin = final_of(srv.handle_message(call_msg("m4", args), provided_token=TOKEN, transport="http"))
        self.assertEqual(fin["verdict"], "deny"); self.assertFalse(fin["executed"]); self.assertEqual(self.executed, []); self.assertEqual(len(surface.shown), 1)
        r2 = srv.handle_message(call_msg("m5", SEND_ARGS, name="snowfall_approve"), provided_token=TOKEN, transport="http")
        self.assertIn("error", r2); self.assertIn("cannot approve", r2["error"]["message"]); self.assertEqual(self.executed, [])
        tools = srv.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, provided_token=TOKEN, transport="http")
        self.assertEqual([t["name"] for t in tools["result"]["tools"]], ["snowfall_status", "snowfall_propose"])
    # 3. same verdict via planner, voice and MCP in one run
    def test_same_verdict_planner_voice_mcp(self):
        keeper = self.keeper(); srv, _ = self.server(gatekeeper=keeper)
        cfg = Config(mode="drive"); disp = CommandDispatcher(cfg, session_mode="drive")
        pl = PlannerLoop(disp, gatekeeper=keeper, config=cfg, journal=Journal())
        pl.feed_frame_event(1); plan = pl.new_plan(intent_text="fixture click")
        step = pl.feed_line(plan.plan_id, "wait 1 | target=win-A")
        self.assertEqual(step.status, "dispatched"); self.assertEqual(len(disp.executions), 1)
        voice = keeper.execute_with_gate(Proposal("v1", "wait", source="voice", target={"window": "win-A"}), self.executor)
        self.assertTrue(voice["executed"]); self.assertIn(voice["verdict"], ("allow", "allowed"))  # gatekeeper outcome spelling; MCP final maps it to the gate verdict allow
        fin = final_of(srv.handle_message(call_msg("m6", {"verb": "wait", "target": {"window": "win-A"}}), provided_token=TOKEN, transport="http"))
        self.assertEqual(fin["verdict"], "allow"); self.assertTrue(fin["executed"])
        sources = {e["command_id"]: e["source"] for e in self.gate_ledger}
        self.assertEqual(sources.get("v1"), "voice"); self.assertEqual(sources.get("m6"), "mcp")
        # send-class final verdict parity: voice path (gate approve by human) vs MCP path (SF-011 human)
        vp = Proposal("v2", "type", source="voice", payload=dict(SEND_ARGS["payload"]))
        vr = keeper.execute_with_gate(vp, self.executor); self.assertEqual(vr["status"], "confirm_pending")
        self.assertTrue(keeper.approve("v2", vp)); vr2 = keeper.confirm_and_execute(vp, self.executor); self.assertTrue(vr2["executed"])
        fin2 = final_of(srv.handle_message(call_msg("m7", SEND_ARGS), provided_token=TOKEN, transport="http"))
        self.assertEqual(fin2["verdict"], "allow"); self.assertTrue(fin2["executed"])
    def test_deny_and_escalate_verdicts_pass_through(self):
        srv, _ = self.server()
        d = final_of(srv.handle_message(call_msg("m8", {"verb": "click", "payload": {"hard_deny": True}}), provided_token=TOKEN, transport="http"))
        self.assertEqual(d["verdict"], "deny"); self.assertFalse(d["executed"])
        e = final_of(srv.handle_message(call_msg("m9", {"verb": "click", "payload": {"escalate": True}}), provided_token=TOKEN, transport="http"))
        self.assertEqual(e["verdict"], "escalate"); self.assertFalse(e["executed"]); self.assertEqual(self.executed, [])
    # 4. bearer token + bind rules
    def test_http_without_bearer_token_fails(self):
        srv, _ = self.server()
        cfg = Config(mcp_token=TOKEN, mcp_host="localhost", mcp_port=0)
        httpd = make_http_server(srv, config=cfg); port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        def post(headers):
            req = urllib.request.Request(f"http://127.0.0.1:{port}/", data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(), headers={"Content-Type": "application/json", **headers}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=5) as r: return r.status, json.loads(r.read())
            except urllib.error.HTTPError as ex: return ex.code, json.loads(ex.read())
        try:
            code, _ = post({}); self.assertEqual(code, 401)
            code, _ = post({"Authorization": "Bearer wrong-token"}); self.assertEqual(code, 401)
            code, body = post({"Authorization": f"Bearer {TOKEN}"}); self.assertEqual(code, 200); self.assertIn("tools", body["result"])
        finally: httpd.shutdown()
        r = srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, transport="http")
        self.assertEqual(r["error"]["code"], -32002)
    def test_nonloopback_bind_default_fails_and_explains(self):
        with self.assertRaises(McpBindError) as cm: validate_bind("203.0.113.10", Config())
        self.assertIn("off by default", str(cm.exception)); self.assertIn("encrypted", str(cm.exception))
        with self.assertRaises(McpBindError) as cm2: validate_bind("203.0.113.10", Config(mcp_allow_nonloopback=True))
        self.assertIn("encrypted transport", str(cm2.exception))
        ok = validate_bind("203.0.113.10", Config(mcp_allow_nonloopback=True, mcp_tls_cert="cert.pem", mcp_tls_key="key.pem"))
        self.assertTrue(ok["tls"]); self.assertFalse(ok["loopback"])
        self.assertTrue(validate_bind("localhost", Config())["loopback"])
        with self.assertRaises(McpBindError): make_http_server(McpServer(token=TOKEN), host="203.0.113.10", port=0, config=Config(mcp_token=TOKEN))
    def test_mcp_config_from_env_only(self):
        os.environ["SNOWFALL_MCP_TOKEN"] = TOKEN; os.environ["SNOWFALL_MCP_PORT"] = "8791"
        try:
            c = load_config(); self.assertEqual(c.mcp_token, TOKEN); self.assertEqual(c.mcp_port, 8791); self.assertEqual(c.mcp_host, "localhost")
        finally:
            os.environ.pop("SNOWFALL_MCP_TOKEN", None); os.environ.pop("SNOWFALL_MCP_PORT", None)
    # 5. SF-018 interruption cancels in-flight MCP actions like planner ones
    def test_interrupt_cancels_inflight_mcp_identically_to_planner(self):
        journal = Journal(); machine = StateMachine(journal); machine.walk_to_ready(); machine.transition(State.LIVE, "test")
        ctl = InterruptController(config=Config(pause_order="takeover_first"), machine=machine, journal=journal)
        started = threading.Event(); calls = []
        srv_holder = {}
        def blocking_executor(p):
            calls.append(p.command_id); started.set()
            ev = srv_holder["srv"].surface.cancel_event(p.command_id)
            if ev is not None: ev.wait(timeout=5)
            return {"did": p.command_id}
        srv, _ = self.server(gatekeeper=self.keeper(), executor=blocking_executor, interrupt_controller=ctl)
        srv_holder["srv"] = srv
        ctl.actuator.start_session_surfaces(); ctl.actuator.enqueue({"cmd_id": "planner-q1", "verb": "click", "stop_epoch": ctl.stop_epoch})
        out = {}
        th = threading.Thread(target=lambda: out.update(final_of(srv.handle_message(call_msg("m10", {"verb": "click"}), provided_token=TOKEN, transport="http"))))
        th.start(); self.assertTrue(started.wait(timeout=5))
        ctl.hard_stop(source="chord"); th.join(timeout=5); self.assertFalse(th.is_alive())
        self.assertEqual(out["status"], "cancelled"); self.assertFalse(out["executed"])
        self.assertIn("m10", srv.surface.cancelled)
        cancelled = [r["command_id"] for r in ctl.audit if r["outcome"] == "cancelled"]
        self.assertIn("planner-q1", cancelled)
        self.assertEqual(machine.state, State.STOPPED)
        fin = final_of(srv.handle_message(call_msg("m11", {"verb": "click"}), provided_token=TOKEN, transport="http"))
        self.assertEqual(fin["status"], "cancelled"); self.assertFalse(fin["executed"]); self.assertEqual(calls, ["m10"])
    # SF-008 stub behaviour preserved through the module-level handle()
    def test_sf008_stub_behaviour_preserved(self):
        r = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual([t["name"] for t in r["result"]["tools"]], ["snowfall_status", "snowfall_propose"])
        r2 = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "snowfall_propose", "arguments": {"command_id": "x1", "verb": "click"}}})
        self.assertIn("Hugr Gate", r2["error"]["message"])

if __name__ == "__main__": unittest.main()
