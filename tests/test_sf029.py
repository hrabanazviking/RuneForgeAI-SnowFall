"""SF-029 acceptance battery: turn-based provider adapters (local first,
then cloud). Real local HTTP provider services (SF-012/SF-028 pattern)
stand behind the real HttpProvider; cloud adapters are exercised against
real HTTP services carrying cloud vendor names + keyring keys - no real
cloud account is attached to this run (honest gap in PROJECT_MEMORY_MAP).
Declared SF-028 capabilities in fixtures may be probed via negotiation."""
import json, os, re, sys, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.protocol.core import Journal
from snowfall.protocol.commands import CommandDispatcher
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.brain.providers import InMemorySecretStore, provider_keyring_username
from snowfall.brain.turnbased import (CloudTurnBasedAdapter, LocalOpenAICompatibleAdapter,
    TurnBasedRegistry, adapter_for, classify_provider, find_hygiene_violations,
    latency_battery, run_fixture_task, TurnBasedRunRecord)
from snowfall.brain.providers import HttpProvider
from snowfall.brain.negotiation import Requirement, negotiate

SECRET = "sk-sf029-SECRETKEYMATERIAL-xyz"
HEALTHY = lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True}
PLAN_LINES = ["type notes.txt | target=win-A", "say opened | target=win-A"]

def make_provider_server(delay_s=0.0, caps=None):
    hits=[]; auth=[]
    capabilities = caps if caps is not None else {"streaming": False, "vision": False, "native_audio": True, "tool_use": True, "interaction_shape": "turn-based"}
    class H(BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def _send(self,obj,code=200):
            body=json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            hits.append(("GET",self.path)); auth.append(self.headers.get("Authorization"))
            if self.path=="/models": self._send({"data":[{"id":"model-a"}],"capabilities":capabilities,"session_limits":{"session_s":1800},"retention":{"audio_days":0},"cost":{"unit":"per-minute","amount":0}})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n=int(self.headers.get("Content-Length") or 0); rec=json.loads(self.rfile.read(n) or b"{}")
            hits.append(("POST",self.path)); auth.append(self.headers.get("Authorization"))
            if delay_s: time.sleep(delay_s)
            if self.path=="/chat/completions":
                prompt=(rec.get("messages") or [{}])[-1].get("content","")
                if isinstance(prompt,list):
                    kinds={part.get("type") for part in prompt if isinstance(part,dict)}
                    if "video_url" in kinds: self._send({"error":"no video"},400); return
                    prompt="probe"
                if prompt.startswith("decide:"): content="allow: fixture task is low risk"
                elif "open" in prompt: content="\n".join(PLAN_LINES)
                else: content="say ok | target=win-A"
                msg={"content":content}
                if rec.get("tools"): msg["tool_calls"]=[{"id":"t1","type":"function","function":{"name":"probe_tool","arguments":"{}"}}]
                self._send({"choices":[{"message":msg}]}); return
            if self.path=="/audio/transcriptions": self._send({"text":"open notes file now"}); return
            if self.path=="/audio/speech": self._send({"audio_b64":"UklGRg=="}); return
            if self.path=="/realtime/session": self._send({"granted":{"server_vad":True,"barge_in":True,"live_transcript":True},"session_limit_s":1800}); return
            if self.path=="/frames": self._send({"ok":True}); return
            self.send_response(404); self.end_headers()
    srv=ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=srv.serve_forever,daemon=True).start()
    return srv,hits,auth,f"http://127.0.0.1:{srv.server_address[1]}"

def hg_result(v):
    dist = {o: 0.1 / 3 for o in ("allow", "confirm", "deny", "escalate") if o != v}; dist[v] = 0.9
    return {"value": v, "probability": 0.9, "distribution": dist, "accepted": True, "backend": "keyword", "model": "hg-t1-double", "latency_ms": 1.0, "metadata": {}}
def make_gate_server():
    class H(BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def _send(self,obj):
            body=json.dumps(obj).encode(); self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path=="/health": self._send({"ok":True})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n=int(self.headers.get("Content-Length") or 0); rec=json.loads(self.rfile.read(n) or b"{}")
            if self.path in ("/judge","/decide"): self._send(hg_result("allow"))
            else: self.send_response(404); self.end_headers()
    srv=ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=srv.serve_forever,daemon=True).start()
    return srv,f"http://127.0.0.1:{srv.server_address[1]}"

class SF029(unittest.TestCase):
    def setUp(self): self.servers=[]
    def tearDown(self):
        for s in self.servers: s.shutdown()
    def server(self, **kw):
        srv,hits,auth,url=make_provider_server(**kw); self.servers.append(srv); return hits,auth,url
    def registry(self, vendor, url, store=None, **cfgkw):
        cfg=Config(mode="dry-run", provider_planner=f"{vendor}:model-a", provider_decider=f"{vendor}:model-a",
                   provider_transcriber=f"{vendor}:model-a", provider_planner_endpoint=url,
                   provider_decider_endpoint=url, provider_transcriber_endpoint=url, **cfgkw)
        reg=TurnBasedRegistry.from_config(cfg, secret_store=store if store is not None else InMemorySecretStore())
        reg.startup(); return reg, cfg
    def gatekeeper(self):
        srv,url=make_gate_server(); self.servers.append(srv)
        return Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=Journal(), health_ok=HEALTHY)
    # --- local families first-class + independent per-role selection ---
    def test_local_families_first_class_and_classification(self):
        for vendor in ("ollama","lmstudio","lm-studio","vllm","llamacpp","llama.cpp","llama-cpp","local"):
            self.assertEqual(classify_provider(vendor, ""), "local", vendor)
            p=HttpProvider("planner", vendor, "model-a", "http://localhost:9", 2000)
            self.assertIsInstance(adapter_for(p), LocalOpenAICompatibleAdapter, vendor)
        self.assertEqual(classify_provider("openai","api.example.com"), "cloud")
        p=HttpProvider("planner","openai","model-a","https://api.example.com",2000)
        self.assertIsInstance(adapter_for(p), CloudTurnBasedAdapter)
    def test_per_role_independent_selection(self):
        hits,auth,url=self.server()
        cfg=Config(provider_planner="ollama:plan-model", provider_decider="vllm:decide-model",
                   provider_transcriber="lmstudio:stt-model", provider_planner_endpoint=url,
                   provider_decider_endpoint=url, provider_transcriber_endpoint=url)
        reg=TurnBasedRegistry.from_config(cfg, secret_store=InMemorySecretStore()); reg.startup()
        self.assertEqual((reg.adapter("planner").vendor, reg.adapter("planner").model), ("ollama","plan-model"))
        self.assertEqual((reg.adapter("decider").vendor, reg.adapter("decider").model), ("vllm","decide-model"))
        self.assertEqual((reg.adapter("transcriber").vendor, reg.adapter("transcriber").model), ("lmstudio","stt-model"))
        self.assertTrue(all(isinstance(reg.adapter(r), LocalOpenAICompatibleAdapter) for r in ("planner","decider","transcriber")))
        self.assertEqual(reg.adapter("transcriber").transcribe("UklGRg==").text, "open notes file now")
    # --- same-task three-provider run, comparable field for field ---
    def test_same_task_three_providers_comparable(self):
        records=[]
        for vendor in ("ollama","openai","anthropic"):
            hits,auth,url=self.server()
            store=InMemorySecretStore({provider_keyring_username(vendor,"planner"): SECRET, provider_keyring_username(vendor,"decider"): SECRET})
            reg,cfg=self.registry(vendor, url, store=store)
            disp=CommandDispatcher(config=cfg, session_mode="dry-run")
            rec=run_fixture_task(reg, "task-fixture-1", "open notes file now", disp, self.gatekeeper(), config=cfg)
            self.assertEqual(rec.status,"completed", rec.to_dict())
            self.assertEqual(rec.plan_lines, PLAN_LINES)
            records.append(rec.to_dict())
        shapes=[TurnBasedRunRecord.comparable_shape(r) for r in records]
        # step ids differ per run (uuids) but shape/types must be identical;
        # normalise step_id values out by comparing shapes only.
        self.assertEqual(shapes[0], shapes[1]); self.assertEqual(shapes[1], shapes[2])
        for r in records:
            self.assertEqual([s["command"] for s in r["steps"]], ["type notes.txt","say opened"])
            self.assertTrue(all(s["status"]=="dispatched" for s in r["steps"]))
            self.assertEqual(r["decider_text"], "allow: fixture task is low risk")
        self.assertEqual(records[0]["planner"]["provider_class"], "local")
        self.assertEqual(records[1]["planner"]["provider_class"], "cloud")
        self.assertEqual(records[2]["planner"]["vendor"], "anthropic")
    def test_no_ungated_execution_path(self):
        hits,auth,url=self.server(); reg,cfg=self.registry("ollama", url)
        disp=CommandDispatcher(config=cfg, session_mode="dry-run")
        with self.assertRaises(ValueError): run_fixture_task(reg,"t","open notes file now",disp,None,config=cfg)
    # --- latency battery: honest p50/p95 vs budgets ---
    def test_latency_battery_within_and_missing_budget(self):
        hits,auth,url=self.server()
        reg,cfg=self.registry("ollama", url)
        for role,budget in (("planner",2000),("decider",750)):
            rep=latency_battery(reg.adapter(role), ["open notes file now"], repeats=5)
            print(rep.line())
            self.assertEqual(rep.n,5); self.assertLessEqual(rep.p50_ms, rep.p95_ms)
            self.assertEqual(rep.budget_ms, budget); self.assertTrue(rep.meets_budget, rep.line())
        hits2,auth2,url2=self.server(delay_s=0.9)
        reg2,cfg2=self.registry("openai", url2)
        rep=latency_battery(reg2.adapter("decider"), ["decide: x"], repeats=2)
        print(rep.line())
        self.assertFalse(rep.meets_budget)  # reported as missing, not rounded into a pass
        self.assertIn("MISSES BUDGET", rep.line())
    # --- key hygiene: WS traffic + logs grepped ---
    def test_key_hygiene_ws_and_logs(self):
        hits,auth,url=self.server()
        store=InMemorySecretStore({provider_keyring_username("openai","planner"): SECRET, provider_keyring_username("openai","decider"): SECRET, provider_keyring_username("openai","transcriber"): SECRET})
        reg,cfg=self.registry("openai", url, store=store)
        disp=CommandDispatcher(config=cfg, session_mode="dry-run")
        rec=run_fixture_task(reg,"task-hygiene","open notes file now",disp,self.gatekeeper(),config=cfg)
        # the brain DID present the key to the provider (brain-only use)
        self.assertIn("Bearer "+SECRET, auth)
        ws_frames=[json.dumps(reg.websocket_report()), json.dumps({"kind":"run_record","record":rec.to_dict()}), json.dumps(reg.capability_report())]
        log_texts=list(reg.run_log_lines())+[json.dumps(e) for e in reg.run_log]
        violations=find_hygiene_violations(ws_frames+log_texts, [SECRET])
        self.assertEqual(violations, [], violations)
        for frame in ws_frames: self.assertNotIn(SECRET, frame)
        # keyring store itself is the only holder: adapters expose no key
        self.assertTrue(reg.adapter("planner").to_dict()["has_credential"])
        self.assertNotIn(SECRET, json.dumps(reg.adapter("planner").to_dict()))
    # --- SF-028 negotiation compatibility ---
    def test_sf028_negotiation_compatibility(self):
        hits,auth,url=self.server()
        reg,cfg=self.registry("ollama", url)
        sess=reg.adapter("planner").negotiate(Requirement(required=("tool_calling",)))
        self.assertTrue(sess.descriptor.capabilities["tool_calling"])
        self.assertIn(("POST","/chat/completions"), hits)
        with self.assertRaises(Exception):
            reg.adapter("planner").negotiate(Requirement(required=("video_input",)))
    # --- invariants: no HTTP in turnbased, no IP literals, no 4th STT ---
    def test_invariants(self):
        root=os.path.join(os.path.dirname(__file__),"..")
        tb=open(os.path.join(root,"snowfall","brain","turnbased.py")).read()
        for bad in ("urllib","http.client","requests","urlopen"):
            self.assertNotIn(bad, tb, bad)
        ip_re=re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
        for dirpath,_,files in os.walk(os.path.join(root,"snowfall")):
            for f in files:
                if f.endswith(".py"):
                    src=open(os.path.join(dirpath,f)).read()
                    self.assertIsNone(ip_re.search(src), f"IP literal in {f}")
        from snowfall.brain.voice import validate_transcriber_stack
        with self.assertRaises(ValueError): validate_transcriber_stack("some-fourth-stack")
if __name__=="__main__": unittest.main()
