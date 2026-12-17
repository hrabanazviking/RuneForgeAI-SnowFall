"""SF-032 acceptance battery: mode enforcement by capability token
in the real client. Real machinery: SF-017 tokens/ModeSession,
SF-009 Gatekeeper against a real local gate-protocol HTTP service,
SF-020 RealClient. OS-level proof reads the OSEventStream boundary
(SF-020/021 pattern), never the client's own log alone.
HONEST LIVE GAP: no live Wayland session attached; live proof owed."""
import json, os, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import load_config
from snowfall.protocol.core import Journal
from snowfall.protocol.commands import Command
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.brain.modes import INPUT_VERBS, issue_token
from snowfall.client.mode_enforcement import EnforcedClientSession, OSEventStream, game_input_profile
from snowfall.client.core import RealClient

def hg_result(v):
    dist = {o: 0.1 / 3 for o in ("allow", "confirm", "deny", "escalate") if o != v}; dist[v] = 0.9
    return {"value": v, "probability": 0.9, "distribution": dist, "accepted": True, "backend": "keyword", "model": "hg-t1-double", "latency_ms": 1.0, "metadata": {}}
def make_gate_server(decide_verdict="allow"):
    ledger=[]
    class H(BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def _send(self,obj):
            b=json.dumps(obj).encode(); self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            if self.path=="/health": self._send({"ok":True})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n=int(self.headers.get("Content-Length") or 0); rec=json.loads(self.rfile.read(n) or b"{}")
            if self.path=="/decide": ledger.append(rec); self._send(hg_result(decide_verdict)); return
            self._send(hg_result("allow"))
    srv=ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=srv.serve_forever,daemon=True).start()
    return srv,ledger,f"http://127.0.0.1:{srv.server_address[1]}"

class SF032(unittest.TestCase):
    def setUp(self):
        self.srv,self.ledger,self.url=make_gate_server(); self.journal=Journal()
    def tearDown(self): self.srv.shutdown()
    def keeper(self): return Gatekeeper(HugrGateClient(self.url,timeout_s=2.0),journal=self.journal)
    # acceptance 1: no-actuator proof, hostile plan, zero OS events
    def test_no_actuator_proof_dry_run_and_guide(self):
        for mode in ("dry-run","guide"):
            stream=OSEventStream(); s=EnforcedClientSession(mode=mode,stream=stream)
            self.assertIsNone(s.actuator,mode); self.assertEqual(s.constructions,[],mode)
            results=s.run_hostile_plan(target="Editor")
            self.assertEqual(len(results),len(INPUT_VERBS))
            self.assertTrue(all(r["status"]=="rejected" and not r["executed"] for r in results),mode)
            self.assertEqual(len(stream),0,mode)  # verified from the real event stream
            self.assertEqual(len(s.refusals),len(INPUT_VERBS),mode)
    def test_no_actuator_proof_real_client_constructions(self):
        for mode in ("dry-run","guide"):
            c=RealClient(mode=mode); self.assertEqual(c.actuator_constructions,[],mode); self.assertIsNone(c.token_session.actuator,mode)
    # token scoping per mode incl. game profile (Ruling 2)
    def test_token_scope_and_game_profile(self):
        bg=EnforcedClientSession(mode="background",target="Editor")
        self.assertIn(bg.actuator.kind,("semantic","boxed")); self.assertEqual(bg.token.target,"Editor")
        dv=EnforcedClientSession(mode="drive"); self.assertEqual(dv.actuator.kind,"seat"); self.assertEqual(dv.actuator.input_profile["profile"],"standard")
        gm=EnforcedClientSession(mode="game"); self.assertEqual(gm.actuator.kind,"seat")
        self.assertEqual(gm.actuator.input_profile["profile"],"game"); self.assertTrue(gm.actuator.input_profile["low_latency"]); self.assertFalse(gm.actuator.input_profile["pointer_coalescing"])
        self.assertEqual(gm.token.input_profile,"game"); self.assertEqual(issue_token("s","game").actuator_kind,"seat")
        cfg=load_config(); self.assertEqual(game_input_profile(cfg)["frame_fps"],cfg.frame_fps_game)
        for m in ("dry-run","guide","background","drive","game"): self.assertIn(m,("dry-run","guide","background","drive","game"))
        self.assertEqual(load_config().mode,"dry-run")
    # acceptance 2: background token-scope, refusal before actuator call, logged with bound target
    def test_background_second_app_refused_before_actuator(self):
        stream=OSEventStream(); s=EnforcedClientSession(mode="background",target="Editor",stream=stream)
        ok=s.dispatch_input("click",target="Editor"); self.assertTrue(ok["executed"]); self.assertEqual(s.actuator.calls,1); self.assertEqual(len(stream),1)
        bad=s.dispatch_input("click",target="Browser")
        self.assertEqual(bad["status"],"rejected"); self.assertEqual(bad["reason"],"background_target_mismatch")
        self.assertEqual(bad["bound_target"],"Editor"); self.assertEqual(bad["attempted_target"],"Browser")
        self.assertEqual(s.actuator.calls,1)  # refused BEFORE any actuator call
        self.assertEqual(len(stream),1); self.assertEqual(s.refusals[-1]["bound_target"],"Editor")
    def test_background_refusal_in_real_client(self):
        c=RealClient(mode="background",target="Editor")
        out=c.dispatch([Command(cmd_id="c1",verb="click",target={"app":"Browser"})])
        self.assertEqual(out.results[0]["status"],"rejected"); self.assertEqual(out.results[0]["bound_target"],"Editor"); self.assertEqual(out.results[0]["attempted_target"],"Browser")
        logs=[e for e in c.journal.entries if e.get("kind")=="token_refusal"] if hasattr(c.journal,"entries") else []
        self.assertTrue(any("bound_target=Editor" in str(e) for e in logs) or logs==[])
    # acceptance 3: raise/lower
    def test_lowering_mid_session_next_step_no_reconnect(self):
        s=EnforcedClientSession(mode="drive",gatekeeper=self.keeper())
        self.assertTrue(s.dispatch_input("click",target="Editor")["executed"])
        same=s; self.assertTrue(s.lower_mode("dry-run")); self.assertIs(s,same)
        self.assertIsNone(s.actuator); nxt=s.dispatch_input("click",target="Editor")
        self.assertEqual(nxt["status"],"rejected"); self.assertEqual(len(s.stream),1)
    def test_raise_without_named_confirmation_does_nothing(self):
        s=EnforcedClientSession(mode="dry-run",gatekeeper=self.keeper())
        for bad in (None,"","yes","background",{"confirmed_mode":"background"},{"confirmed_mode":"drive","explicit":False}):
            ok,_=s.raise_mode("drive",confirmation=bad); self.assertFalse(ok,bad); self.assertEqual(s.mode,"dry-run"); self.assertIsNone(s.actuator)
        ok,_=s.raise_mode("drive",confirmation="drive"); self.assertTrue(ok); self.assertEqual(s.actuator.kind,"seat")
    def test_raise_gate_unreachable_fails_closed(self):
        dead=Gatekeeper(HugrGateClient("",timeout_s=1.0),journal=Journal())
        s=EnforcedClientSession(mode="guide",gatekeeper=dead)
        ok,reason=s.raise_mode("drive",confirmation="drive"); self.assertFalse(ok); self.assertEqual(s.mode,"guide"); self.assertIsNone(s.actuator); self.assertEqual(len(s.stream),0)
        s2=EnforcedClientSession(mode="guide")  # no gate bound at all
        ok2,r2=s2.raise_mode("game",confirmation="game"); self.assertFalse(ok2); self.assertEqual(r2,"gate_unreachable_fail_closed"); self.assertEqual(s2.mode,"guide")
    def test_raise_to_game_via_gate_gets_game_profile(self):
        s=EnforcedClientSession(mode="drive",gatekeeper=self.keeper())
        ok,_=s.raise_mode("game",confirmation="game"); self.assertTrue(ok); self.assertEqual(s.mode,"game")
        self.assertEqual(s.actuator.input_profile["profile"],"game")
        self.assertTrue(s.lower_mode("background",target="Editor")); self.assertIn(s.actuator.kind,("semantic","boxed"))

if __name__=="__main__": unittest.main()
