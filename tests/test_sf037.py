"""SF-037 acceptance battery: MCP surface with identical gating, full product.
Extends SF-019 (Part A) to the full surface: the SF-035 Game profile
fast path is reachable through MCP through SnowFall's own GameSession
(same gating, same shared SF-011 human confirmation), the bearer
token also resolves from the SF-029 keyring store, and drive parity /
no-self-approval / gate-reachability are re-proven at full-product
scope. Real machinery only: real local gate-protocol HTTP service,
real Gatekeeper, real ConfirmationManager with a recording human
surface, real loopback HTTP MCP transport. Live external-agent drive
of a real game on a live seat is still owed (SF-040 road)."""
import json, os, sys, threading, unittest, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.protocol.core import Journal
from snowfall.brain.gate import Gatekeeper, HugrGateClient, Proposal
from snowfall.brain.confirmations import AuditLog, ConfirmationManager, GrantStore, RecordingSurface
from snowfall.brain.providers import InMemorySecretStore
from snowfall.client.mode_enforcement import EnforcedClientSession
from snowfall.client.drive_game import FixtureGameWindow, GameSession
from snowfall.mcp import McpServer, make_http_server

TOKEN = "fixture-token-sf037-9e2b"
HEALTHY = lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True}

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

def human(action):
    surface = RecordingSurface(name="tray", action=action)
    mgr = ConfirmationManager(surface=surface, audit=AuditLog(), grants=GrantStore(), countdown_s=0.2, prompt_timeout_s=0.3, poll_interval_s=0.005)
    return surface, mgr

def call_msg(cid, args, name="snowfall_propose"):
    a = dict(args); a.setdefault("command_id", cid)
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": a}}

def final_of(resp): return resp["result"]["structuredContent"]

def ledger_tuples(keeper, cid):
    return [(e["verdict"], e["final_class"], e["outcome"]) for e in keeper.ledger if e["command_id"] == cid]

class Base(unittest.TestCase):
    def setUp(self):
        self.srv, self.gate_ledger, self.url = make_gate_server()
        self.executed = []
        self.executor = lambda p: self.executed.append(p.command_id) or {"did": p.command_id}
    def tearDown(self): self.srv.shutdown()
    def keeper(self, **kw):
        return Gatekeeper(HugrGateClient(self.url, timeout_s=2.0), journal=Journal(), health_ok=HEALTHY, **kw)
    def game_session(self, keeper, mgr, sid):
        es = EnforcedClientSession(mode="game", config=Config())
        win = FixtureGameWindow()
        return GameSession(es, win, gatekeeper=keeper, config=Config(), session_id=sid, confirmation_manager=mgr), win

class DriveParity(Base):
    ACTIONS = [
        ("wait", {"verb": "wait", "target": {"window": "win-A"}}),
        ("click", {"verb": "click", "target": {"window": "win-A"}}),
        ("send", {"verb": "type", "payload": {"recipient": "alice@example.org", "text": "hello"}}),
        ("deny", {"verb": "click", "payload": {"hard_deny": True}}),
        ("esc", {"verb": "click", "payload": {"escalate": True}}),
    ]
    def test_parity_battery_verdicts_classes_audit_match(self):
        keeper = self.keeper(); surface, mgr = human("do_now")
        srv = McpServer(gatekeeper=keeper, executor=self.executor, confirmation_manager=mgr, config=Config(mcp_token=TOKEN), token=TOKEN)
        for tag, args in self.ACTIONS:
            icid, mcid = f"int-{tag}", f"mcp-{tag}"
            prop = Proposal(icid, args["verb"], source="planner", target=args.get("target"), payload=dict(args.get("payload") or {}), class_hint=str(args.get("class_hint", "")))
            ires = keeper.execute_with_gate(prop, self.executor)
            if ires.get("status") == "confirm_pending":
                self.assertTrue(keeper.approve(icid, prop)); ires = keeper.confirm_and_execute(prop, self.executor)
            iverdict = "allow" if ires.get("executed") else ("escalate" if ires.get("status") == "escalated" else "deny")
            mfin = final_of(srv.handle_message(call_msg(mcid, args), provided_token=TOKEN, transport="http"))
            self.assertEqual(mfin["verdict"], iverdict, (tag, ires, mfin))
            self.assertEqual(mfin["executed"], bool(ires.get("executed")), tag)
            self.assertEqual(ledger_tuples(keeper, mcid), ledger_tuples(keeper, icid), tag)
            self.assertNotIn("confirm_pending", json.dumps(mfin))
        self.assertEqual(sorted(c for c in self.executed if c.startswith("int-")), sorted(c.replace("mcp-", "int-") for c in self.executed if c.startswith("mcp-")))

class GameParity(Base):
    ACTIONS = [
        {"name": "mv", "verb": "move"},
        {"name": "clk", "verb": "click"},
        {"name": "buy", "verb": "purchase", "payload": {"amount": "9.99", "payee": "game-shop", "checkout": True}},
        {"name": "msg", "verb": "send", "payload": {"recipient": "teammate"}, "leaves_game": True},
    ]
    def test_game_parity_internal_vs_mcp(self):
        keeper = self.keeper(); surface, mgr = human("do_now")
        gint, wint = self.game_session(keeper, mgr, "g-int")
        gmcp, wmcp = self.game_session(keeper, None, "g-mcp")
        srv = McpServer(gatekeeper=keeper, executor=self.executor, confirmation_manager=mgr, config=Config(mcp_token=TOKEN), token=TOKEN, game_session=gmcp)
        tools = srv.handle_message({"jsonrpc": "2.0", "id": 9, "method": "tools/list"}, provided_token=TOKEN, transport="http")
        self.assertEqual([t["name"] for t in tools["result"]["tools"]], ["snowfall_status", "snowfall_propose", "snowfall_game_dispatch"])
        for action in self.ACTIONS:
            ires = gint.dispatch(dict(action))
            mfin = final_of(srv.handle_message(call_msg("", action, name="snowfall_game_dispatch"), provided_token=TOKEN, transport="http"))
            self.assertEqual(mfin["executed"], bool(ires.get("executed")), (action, ires, mfin))
            self.assertEqual(mfin["route"], ires.get("route"), action)
            self.assertEqual(mfin["class"], ires.get("class"), action)
            self.assertEqual(mfin["verdict"], "allow" if ires.get("executed") else "deny", action)
            self.assertEqual(ledger_tuples(keeper, f"g-mcp-{action['name']}"), ledger_tuples(keeper, f"g-int-{action['name']}"), action)
        self.assertEqual(wint.frames, wmcp.frames); self.assertGreater(wint.frames, 0)
        self.assertEqual(gint.fast_lane_count, gmcp.fast_lane_count); self.assertEqual(gint.fast_lane_count, 2)
    def test_game_unavailable_fails_closed(self):
        srv = McpServer(gatekeeper=self.keeper(), executor=self.executor, confirmation_manager=human("do_now")[1], token=TOKEN)
        resp = srv.handle_message(call_msg("", {"name": "mv", "verb": "move"}, name="snowfall_game_dispatch"), provided_token=TOKEN, transport="http")
        self.assertIn("error", resp); self.assertIn("fail closed", resp["error"]["message"])

class NoSelfApproval(Base):
    def test_game_caller_self_approval_ignored_timeout_refuses(self):
        keeper = self.keeper(); surface, mgr = human("none")
        gmcp, win = self.game_session(keeper, None, "g-self")
        srv = McpServer(gatekeeper=keeper, executor=self.executor, confirmation_manager=mgr, token=TOKEN, game_session=gmcp)
        args = {"name": "buy", "verb": "purchase", "payload": {"amount": "9.99", "payee": "game-shop", "checkout": True, "approve": True}, "approve": True, "approved": True, "confirm": True, "human_approved": True}
        fin = final_of(srv.handle_message(call_msg("", args, name="snowfall_game_dispatch"), provided_token=TOKEN, transport="http"))
        self.assertEqual(fin["verdict"], "deny"); self.assertFalse(fin["executed"])
        self.assertEqual(len(surface.shown), 1); self.assertEqual(win.purchases_executed, 0)
        r2 = srv.handle_message(call_msg("", {"name": "buy"}, name="snowfall_approve"), provided_token=TOKEN, transport="http")
        self.assertIn("error", r2); self.assertIn("cannot approve", r2["error"]["message"])
    def test_game_human_approval_executes(self):
        keeper = self.keeper(); surface, mgr = human("do_now")
        gmcp, win = self.game_session(keeper, None, "g-human")
        srv = McpServer(gatekeeper=keeper, executor=self.executor, confirmation_manager=mgr, token=TOKEN, game_session=gmcp)
        fin = final_of(srv.handle_message(call_msg("", {"name": "buy", "verb": "purchase", "payload": {"amount": "9.99", "payee": "game-shop", "checkout": True}}, name="snowfall_game_dispatch"), provided_token=TOKEN, transport="http"))
        self.assertEqual(fin["verdict"], "allow"); self.assertTrue(fin["executed"]); self.assertEqual(len(surface.shown), 1)

class Reachability(Base):
    def unreach_keeper(self):
        return Gatekeeper(HugrGateClient("", timeout_s=1.0), journal=Journal(), health_ok=HEALTHY)
    def test_unreachable_gate_mcp_matches_internal(self):
        keeper = self.unreach_keeper(); surface, mgr = human("do_now")
        srv = McpServer(gatekeeper=keeper, executor=self.executor, confirmation_manager=mgr, token=TOKEN)
        ires = keeper.execute_with_gate(Proposal("u-int-wait", "wait", source="planner"), self.executor)
        self.assertTrue(ires["executed"])
        mfin = final_of(srv.handle_message(call_msg("u-mcp-wait", {"verb": "wait"}), provided_token=TOKEN, transport="http"))
        self.assertEqual(mfin["verdict"], "allow"); self.assertTrue(mfin["executed"])
        self.assertEqual(ledger_tuples(keeper, "u-mcp-wait"), ledger_tuples(keeper, "u-int-wait"))
        ires2 = keeper.execute_with_gate(Proposal("u-int-send", "type", source="planner", payload={"recipient": "a@b.c", "text": "hi"}), self.executor)
        self.assertFalse(ires2["executed"]); self.assertEqual(ires2["reason"], "gate_unreachable_fail_closed")
        mfin2 = final_of(srv.handle_message(call_msg("u-mcp-send", {"verb": "type", "payload": {"recipient": "a@b.c", "text": "hi"}}), provided_token=TOKEN, transport="http"))
        self.assertEqual(mfin2["verdict"], "deny"); self.assertFalse(mfin2["executed"]); self.assertEqual(mfin2["reason"], "gate_unreachable_fail_closed")
        self.assertEqual(ledger_tuples(keeper, "u-mcp-send"), ledger_tuples(keeper, "u-int-send"))
        self.assertEqual(len(surface.shown), 0)
    def test_unreachable_gate_game_ceiling_matches(self):
        keeper = self.unreach_keeper(); surface, mgr = human("do_now")
        gint, wint = self.game_session(keeper, mgr, "gu-int")
        gmcp, wmcp = self.game_session(keeper, None, "gu-mcp")
        srv = McpServer(gatekeeper=keeper, executor=self.executor, confirmation_manager=mgr, token=TOKEN, game_session=gmcp)
        for action in ({"name": "mv", "verb": "move"}, {"name": "buy", "verb": "purchase", "payload": {"amount": "1", "checkout": True}}):
            ires = gint.dispatch(dict(action))
            mfin = final_of(srv.handle_message(call_msg("", action, name="snowfall_game_dispatch"), provided_token=TOKEN, transport="http"))
            self.assertEqual(mfin["executed"], bool(ires.get("executed")), (action, ires, mfin))
            self.assertEqual(mfin["route"], ires.get("route"), action)
        self.assertTrue(gmcp.fast_lane_count == gint.fast_lane_count == 1)

class HttpFullProduct(Base):
    def test_http_game_and_drive_and_auth(self):
        keeper = self.keeper(); surface, mgr = human("do_now")
        gmcp, win = self.game_session(keeper, mgr, "g-http")
        srv = McpServer(gatekeeper=keeper, executor=self.executor, confirmation_manager=mgr, config=Config(mcp_token=TOKEN), token=TOKEN, game_session=gmcp)
        cfg = Config(mcp_token=TOKEN, mcp_host="localhost", mcp_port=0)
        httpd = make_http_server(srv, config=cfg); port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        def post(obj, token=None):
            headers = {"Content-Type": "application/json"}
            if token: headers["Authorization"] = f"Bearer {token}"
            req = urllib.request.Request(f"http://127.0.0.1:{port}/", data=json.dumps(obj).encode(), headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=5) as r: return r.status, json.loads(r.read())
            except urllib.error.HTTPError as ex: return ex.code, json.loads(ex.read())
        try:
            code, _ = post({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}); self.assertEqual(code, 401)
            code, body = post({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, token=TOKEN)
            self.assertEqual(code, 200); self.assertIn("snowfall_game_dispatch", [t["name"] for t in body["result"]["tools"]])
            code, body = post(call_msg("", {"name": "mv", "verb": "move"}, name="snowfall_game_dispatch"), token=TOKEN)
            self.assertEqual(code, 200); fin = body["result"]["structuredContent"]
            self.assertTrue(fin["executed"]); self.assertEqual(fin["route"], "fast_lane")
            code, body = post(call_msg("h-wait", {"verb": "wait"}), token=TOKEN)
            self.assertEqual(body["result"]["structuredContent"]["verdict"], "allow")
        finally: httpd.shutdown()
    def test_token_from_keyring_store(self):
        store = InMemorySecretStore(); store.set("mcp", "bearer_token", TOKEN)
        srv = McpServer(config=Config(), secret_store=store)
        self.assertTrue(srv.authenticate(TOKEN)); self.assertFalse(srv.authenticate("wrong"))
        srv2 = McpServer(config=Config(), secret_store=InMemorySecretStore())
        self.assertFalse(srv2.authenticate(TOKEN))

if __name__ == "__main__": unittest.main()
