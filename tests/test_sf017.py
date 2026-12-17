"""SF-017 acceptance battery: modes and capability tokens in the brain.
Real machinery only: SF-008 BrainSessionManager + SF-009 Gatekeeper
against a real local gate-protocol HTTP service (same fixture style
as SF-009), SF-013 PlannerLoop plan objects, SF-006 dispatcher.
No mock mode: the gate service is a real HTTP server in-process."""
import json, os, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import load_config
from snowfall.protocol.core import Journal
from snowfall.protocol.commands import CommandDispatcher, Command
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.brain.session import BrainSessionManager
from snowfall.brain.planner import PlannerLoop
from snowfall.brain.modes import (MODES, MODE_RANK, CapabilityToken, ClientSession, DryRunPlanDocument,
    ModeSession, SessionIndicator, issue_token, screen_state_hash)
import tempfile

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
            if self.path == "/decide":
                ledger.append({"kind": "decide", "verdict": decide_verdict, "record": rec}); self._send(hg_result(decide_verdict)); return
            if self.path != "/judge": self.send_response(404); self.end_headers(); return
            ledger.append({"kind": "judge", "record": rec}); self._send(hg_result("allow"))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ledger, f"http://127.0.0.1:{srv.server_address[1]}"

class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t
    def advance(self, s): self.t += s

SCREEN = {"app": "Editor", "window": "doc.txt", "geometry_version": 3}

class SF017(unittest.TestCase):
    def setUp(self):
        self.srv, self.ledger, self.url = make_gate_server()
        self.journal = Journal()
    def tearDown(self): self.srv.shutdown()
    def keeper(self): return Gatekeeper(HugrGateClient(self.url, timeout_s=2.0), journal=self.journal)
    # -- naming identical in CLI/config/protocol --
    def test_mode_names_identical_and_default_dry_run(self):
        self.assertEqual(MODES, ("dry-run", "guide", "background", "drive", "game"))  # SF-032: game joins the family (Ruling 2), already in config/session/protocol
        cfg = load_config(); self.assertEqual(cfg.mode, "dry-run")
        for m in MODES: self.assertIn(m, MODE_RANK)
        os.environ["SNOWFALL_MODE"] = "background"
        try: self.assertEqual(load_config().mode, "background")
        finally: os.environ.pop("SNOWFALL_MODE", None)
    # -- token scoping --
    def test_token_scoping_per_mode(self):
        dr = issue_token("s1", "dry-run"); self.assertFalse(dr.has_input_capability); self.assertEqual(dr.actuator_kind, "")
        g = issue_token("s1", "guide"); self.assertFalse(g.has_input_capability)
        bg = issue_token("s1", "background", target="Editor")
        self.assertTrue(bg.has_input_capability); self.assertIn(bg.actuator_kind, ("semantic", "boxed")); self.assertEqual(bg.target, "Editor")
        self.assertFalse(bg.allows_actuator("seat")); self.assertTrue(bg.allows_actuator("semantic"))
        dv = issue_token("s1", "drive"); self.assertEqual(dv.actuator_kind, "seat"); self.assertTrue(dv.allows_actuator("seat"))
        with self.assertRaises(ValueError): issue_token("s1", "background")
        with self.assertRaises(ValueError): issue_token("s1", "bogus")
    # -- acceptance 1: no actuator in dry-run/guide; planner bug -> rejection --
    def test_no_actuator_constructed_dry_run_and_guide(self):
        for mode in ("dry-run", "guide"):
            ms = ModeSession(mode=mode)
            self.assertEqual(ms.instrumentation, [], mode)
            self.assertIsNone(ms.client.actuator, mode)
            res = ms.dispatch_input("click", target="Editor")
            self.assertEqual(res["status"], "rejected", mode); self.assertFalse(res["executed"]); self.assertEqual(ms.executed, [])
            # also through the SF-006 dispatcher posture: guide rejects, dry-run posts no input
            d = CommandDispatcher(session_mode=mode)
            r = d.dispatch(Command(cmd_id=f"c-{mode}", verb="click", target={"x": 1, "y": 2}))
            self.assertEqual(d.executions[0]["posted_input"] if d.executions else False, False)
            if mode == "guide": self.assertEqual(r["status"], "rejected")
    def test_drive_and_background_construct_scoped_actuators(self):
        dv = ModeSession(mode="drive"); self.assertEqual(dv.instrumentation, ["seat"])
        r = dv.dispatch_input("click", target="Anywhere"); self.assertTrue(r["executed"])
        bg = ModeSession(mode="background", target="Editor"); self.assertEqual(bg.instrumentation, ["boxed"])
    # -- acceptance 4: background token refused for other target --
    def test_background_token_refused_for_other_target(self):
        bg = ModeSession(mode="background", target="Editor")
        ok = bg.dispatch_input("click", target="Editor"); self.assertTrue(ok["executed"])
        bad = bg.dispatch_input("click", target="Browser")
        self.assertEqual(bad["status"], "rejected"); self.assertEqual(bad["reason"], "background_target_mismatch"); self.assertEqual(len(bg.executed), 1)
        tok = bg.token; self.assertFalse(tok.check_target("Browser")[0]); self.assertTrue(tok.check_target("Editor")[0])
    # -- acceptance 2: plan approval executes zero; expiry/material change invalidates handoff --
    def test_plan_document_numbered_editable_and_approval_executes_zero(self):
        clock = Clock(); ms = ModeSession(mode="dry-run", clock=clock)
        doc = ms.make_plan_document([
            {"target": "Editor", "action": "click element=save", "expected": "file saved", "sensitive": False},
            {"target": "Editor", "action": "type hello", "expected": "text appears", "sensitive": True},
            {"target": "Mail", "action": "click element=send", "expected": "mail sent", "sensitive": True}], screen_state=SCREEN)
        self.assertEqual([s.number for s in doc.steps], [1, 2, 3])
        self.assertEqual(doc.steps[0].target, "Editor"); self.assertTrue(doc.steps[1].sensitive)
        doc.edit_step(2, expected="greeting appears"); self.assertEqual(doc.steps[1].expected, "greeting appears")
        doc.drop_step(3); self.assertEqual(len(doc.active_steps()), 2)
        res = doc.approve(current_screen_hash=screen_state_hash(SCREEN))
        self.assertTrue(res["approved"]); self.assertEqual(res["executed_steps"], 0); self.assertFalse(res["executes"]); self.assertFalse(res["raises_mode"])
        self.assertEqual(ms.executed, []); self.assertEqual(ms.mode, "dry-run")
        ok, reason = doc.validate_handoff(current_screen_hash=screen_state_hash(SCREEN)); self.assertTrue(ok, reason)
    def test_plan_from_sf013_plan_object(self):
        disp = CommandDispatcher(session_mode="dry-run")
        loop = PlannerLoop(disp)
        plan = loop.new_plan(intent_text="save the file", task_id="t1")
        loop.feed_lines(plan.plan_id, ["click element=save | target=Editor | expect=file saved | risk=low", "type hello | target=Editor | expect=text appears | risk=high"])
        ms = ModeSession(mode="dry-run")
        doc = ms.plan_from_sf013(loop.get_plan(plan.plan_id), screen_state=SCREEN)
        self.assertEqual(len(doc.steps), 2); self.assertEqual(doc.steps[0].action, "click element=save"); self.assertFalse(doc.steps[0].sensitive); self.assertTrue(doc.steps[1].sensitive)
        self.assertEqual(doc.plan_id, plan.plan_id)
    def test_plan_expiry_and_material_change_invalidate_handoff(self):
        clock = Clock(); ms = ModeSession(mode="dry-run", clock=clock)
        doc = ms.make_plan_document([{"target": "Editor", "action": "click element=save", "expected": "saved"}], screen_state=SCREEN)
        doc.approve(current_screen_hash=screen_state_hash(SCREEN))
        changed = dict(SCREEN); changed["window"] = "other.txt"; changed["geometry_version"] = 4
        ok, reason = doc.validate_handoff(current_screen_hash=screen_state_hash(changed))
        self.assertFalse(ok); self.assertEqual(reason, "material_window_change")
        clock.advance(601)
        ok2, reason2 = doc.validate_handoff(current_screen_hash=screen_state_hash(SCREEN))
        self.assertFalse(ok2); self.assertEqual(reason2, "plan_expired")
        res = doc.approve(current_screen_hash=screen_state_hash(SCREEN)); self.assertFalse(res["approved"])
        # TTL is config-driven (file/env only)
        os.environ["SNOWFALL_MODE_PLAN_TTL_S"] = "30"
        try: self.assertEqual(load_config().mode_plan_ttl_s, 30.0)
        finally: os.environ.pop("SNOWFALL_MODE_PLAN_TTL_S", None)
    # -- acceptance 3: raise needs explicit confirmation naming mode, via Hugr Gate; lowering free --
    def test_raise_without_confirmation_naming_mode_fails(self):
        ms = ModeSession(mode="dry-run", gatekeeper=self.keeper())
        for bad in (None, "", "yes", "background", {"confirmed_mode": "background"}, {"explicit": True}, {"confirmed_mode": "drive", "explicit": False}):
            ok, reason = ms.raise_mode("drive", confirmation=bad)
            self.assertFalse(ok, bad); self.assertEqual(ms.mode, "dry-run")
        ok, _ = ms.raise_mode("drive", confirmation="drive"); self.assertTrue(ok); self.assertEqual(ms.mode, "drive")
        self.assertTrue(any(e["kind"] == "decide" for e in self.ledger))
    def test_raise_fails_closed_without_gate(self):
        ms = ModeSession(mode="guide")
        ok, reason = ms.raise_mode("drive", confirmation="drive")
        self.assertFalse(ok); self.assertEqual(reason, "gate_unreachable_fail_closed"); self.assertEqual(ms.mode, "guide"); self.assertEqual(ms.instrumentation, [])
    def test_raise_via_sf008_session_manager_gate(self):
        with tempfile.TemporaryDirectory() as td:
            mgr = BrainSessionManager(state_dir=td)
            mgr.attach_gate(self.keeper()); mgr.mode = "dry-run"
            ms = ModeSession(mode="dry-run", session_manager=mgr)
            ok, _ = ms.raise_mode("background", confirmation={"confirmed_mode": "background", "explicit": True}, target="Editor")
            self.assertTrue(ok); self.assertEqual(ms.mode, "background"); self.assertEqual(mgr.mode, "background"); self.assertEqual(ms.token.target, "Editor")
    def test_gate_deny_blocks_raise(self):
        srv2, ledger2, url2 = make_gate_server(decide_verdict="deny")
        try:
            k = Gatekeeper(HugrGateClient(url2, timeout_s=2.0), journal=Journal())
            ms = ModeSession(mode="dry-run", gatekeeper=k)
            ok, _ = ms.raise_mode("drive", confirmation="drive"); self.assertFalse(ok); self.assertEqual(ms.mode, "dry-run")
        finally: srv2.shutdown()
    def test_lowering_free_immediate_next_step(self):
        ms = ModeSession(mode="drive", gatekeeper=self.keeper())
        self.assertTrue(ms.dispatch_input("click", target="Editor")["executed"])
        self.assertTrue(ms.lower_mode("dry-run"))  # no confirmation, no gate call needed
        self.assertEqual(ms.mode, "dry-run"); self.assertIsNone(ms.client.actuator)
        nxt = ms.dispatch_input("click", target="Editor")
        self.assertEqual(nxt["status"], "rejected"); self.assertEqual(len(ms.executed), 1)
        self.assertFalse(ms.lower_mode("drive"))  # lowering API refuses a raise
        ms2 = ModeSession(mode="background", target="Editor")
        self.assertTrue(ms2.lower_mode("guide")); self.assertEqual(ms2.instrumentation, ["boxed"])  # history: only the background actuator was ever built
        self.assertIsNone(ms2.client.actuator)
    # -- acceptance 5: indicator pill matrix --
    def test_indicator_pill_matrix_and_teardown(self):
        cases = [("dry-run", "", "dry-run"), ("guide", "", "guide"), ("background", "Editor", "background"), ("drive", "", "drive")]
        for mode, target, expect in cases:
            ms = ModeSession(mode=mode, target=target)
            ind = ms.indicator
            if mode in ("background", "drive"):
                self.assertTrue(ind.visible, mode); self.assertEqual(ind.mode, expect)
                self.assertIn(expect, ind.text)
                if mode == "background": self.assertEqual(ind.target, "Editor"); self.assertIn("Editor", ind.text)
                self.assertFalse(ind.dismiss()); self.assertTrue(ind.visible)  # non-dismissable
            ms.teardown(); self.assertFalse(ind.visible, mode); self.assertEqual(ind.text, "")
    def test_indicator_tracks_mode_changes_until_teardown(self):
        ms = ModeSession(mode="dry-run", gatekeeper=self.keeper())
        ok, _ = ms.raise_mode("background", confirmation="background", target="Editor"); self.assertTrue(ok)
        self.assertTrue(ms.indicator.visible); self.assertEqual(ms.indicator.mode, "background"); self.assertEqual(ms.indicator.target, "Editor")
        self.assertTrue(ms.lower_mode("guide")); self.assertEqual(ms.indicator.mode, "guide")
        self.assertFalse(ms.indicator.dismiss()); self.assertTrue(ms.indicator.visible)
        ms.teardown(); self.assertFalse(ms.indicator.visible)

if __name__ == "__main__": unittest.main()
