"""SF-012 acceptance battery: provider layer - one interface, per-role
selection, local first. The provider endpoints here are REAL local HTTP
services (OpenAI-compatible shape: /models, /chat/completions,
/audio/transcriptions) stood up as plain test processes on loopback;
SnowFall's real HttpProvider talks to them over real HTTP. The gate in
the swap test is likewise a real local gate-protocol HTTP service."""
import ast, json, os, sys, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal
from snowfall.brain.gate import Gatekeeper, HugrGateClient, Proposal
from snowfall.brain.providers import (CapabilityDescriptor, HttpProvider, ProviderMalformed,
    ProviderOrchestrator, ProviderTimeout, ProviderUnavailable, is_local_host, parse_provider_spec)

def make_provider_server(label, delay_s=0.0, malformed=False, caps=None):
    hits = []
    capabilities = caps if caps is not None else {"streaming": True, "vision": True, "native_audio": False, "tool_use": True, "interaction_shape": "turn-based"}
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, obj, code=200):
            body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
            self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            hits.append(("GET", self.path))
            if self.path == "/models": self._send({"data": [{"id": "model-a"}, {"id": "model-b"}], "capabilities": capabilities})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0); rec = json.loads(self.rfile.read(n) or b"{}")
            hits.append(("POST", self.path))
            if delay_s: time.sleep(delay_s)
            if malformed: self._send(b"this is not json"); return
            if self.path == "/chat/completions":
                prompt = rec["messages"][-1]["content"]
                self._send({"choices": [{"message": {"content": f"{label}:{prompt}"}}]}); return
            if self.path == "/audio/transcriptions":
                self._send({"text": f"{label}:transcript"}); return
            self.send_response(404); self.end_headers()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, hits, f"http://127.0.0.1:{srv.server_address[1]}"

def hg_result(v):
    dist = {o: 0.1 / 3 for o in ("allow", "confirm", "deny", "escalate") if o != v}; dist[v] = 0.9
    return {"value": v, "probability": 0.9, "distribution": dist, "accepted": True, "backend": "keyword", "model": "hg-t1-double", "latency_ms": 1.0, "metadata": {}}
def make_gate_server():
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, obj):
            body = json.dumps(obj).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path == "/health": self._send({"ok": True})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0); rec = json.loads(self.rfile.read(n) or b"{}")
            if self.path in ("/judge", "/decide"): self._send(hg_result("allow"))
            else: self.send_response(404); self.end_headers()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"

def closed_port_url():
    srv, _, url = make_provider_server("tmp"); srv.shutdown(); return url

class SF012(unittest.TestCase):
    def setUp(self): self.servers = []
    def tearDown(self):
        for s in self.servers: s.shutdown()
    def provider(self, label, **kw):
        srv, hits, url = make_provider_server(label, **kw); self.servers.append(srv); return hits, url
    def orch(self, **cfgkw):
        return ProviderOrchestrator.from_config(Config(**cfgkw))
    # --- spec parsing / config ---
    def test_parse_spec_and_role_budgets_from_config(self):
        self.assertEqual(parse_provider_spec("ollama:qwen3"), ("ollama", "qwen3"))
        self.assertEqual(parse_provider_spec("openai-compatible:vendor/model:v2"), ("openai-compatible", "vendor/model:v2"))
        self.assertIsNone(parse_provider_spec(""))
        with self.assertRaises(ValueError): parse_provider_spec("no-colon")
        cfg = load_config()
        self.assertEqual(cfg.provider_budget_planner_ms, 2000); self.assertEqual(cfg.provider_budget_decider_ms, 750)
        os.environ["SNOWFALL_PROVIDER_PLANNER"] = "ollama:cfgplan"
        os.environ["SNOWFALL_PROVIDER_PLANNER_ENDPOINT"] = "http://localhost:9"
        try:
            cfg2 = load_config(); self.assertEqual(cfg2.provider_planner, "ollama:cfgplan"); self.assertEqual(cfg2.provider_planner_endpoint, "http://localhost:9")
        finally:
            os.environ.pop("SNOWFALL_PROVIDER_PLANNER", None); os.environ.pop("SNOWFALL_PROVIDER_PLANNER_ENDPOINT", None)
    # --- startup capability negotiation ---
    def test_startup_negotiates_capability_descriptor(self):
        hits, url = self.provider("local")
        o = self.orch(provider_planner="ollama:model-a", provider_planner_endpoint=url)
        report = o.startup()
        d = report["planner"]
        self.assertTrue(d["available"]); self.assertEqual(d["family"], "local"); self.assertEqual(d["vendor"], "ollama")
        self.assertEqual(d["models"], ["model-a", "model-b"]); self.assertTrue(d["streaming"]); self.assertTrue(d["vision"]); self.assertFalse(d["native_audio"])
        self.assertEqual(d["budget_ms"], 2000); self.assertFalse(d["over_budget"]); self.assertIn(("GET", "/models"), hits)
        # higher layers read the descriptor, not the backend
        self.assertIsInstance(o.descriptor("planner"), CapabilityDescriptor)
    def test_all_roles_through_single_interface(self):
        hits, url = self.provider("one")
        o = self.orch(provider_planner="ollama:m", provider_planner_endpoint=url,
                      provider_decider="lmstudio:m", provider_decider_endpoint=url,
                      provider_realtime="vllm:m", provider_realtime_endpoint=url,
                      provider_transcriber="ollama:m", provider_transcriber_endpoint=url)
        o.startup()
        self.assertEqual(o.call("planner", "plan it").text, "one:plan it")
        self.assertEqual(o.call("decider", "which?").text, "one:which?")
        self.assertEqual(o.call("realtime", "hi").text, "one:hi")
        self.assertEqual(o.transcribe("QUJD").text, "one:transcript")
        paths = [p for _, p in hits]
        self.assertEqual(paths.count("/chat/completions"), 3); self.assertEqual(paths.count("/audio/transcriptions"), 1)
        self.assertTrue(all(isinstance(p, HttpProvider) for p in o.providers.values()))
    # --- acceptance 1: config-only planner swap; loop + gate unchanged ---
    def test_planner_swap_is_config_only_and_gate_loop_unchanged(self):
        _, url_a = self.provider("alpha")
        _, url_b = self.provider("beta")
        gsrv, gurl = make_gate_server(); self.servers.append(gsrv)
        def planner_loop(cfgkw):
            o = self.orch(**cfgkw); o.startup()
            resp = o.plan("open the file")
            executed = []
            keeper = Gatekeeper(HugrGateClient(gurl, timeout_s=2.0), journal=Journal(), health_ok=lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True})
            res = keeper.execute_with_gate(Proposal("cmd-1", "scroll", source="planner", payload={"text": resp.text}), lambda p: executed.append(p.command_id) or {"did": p.command_id})
            return resp.text, res["executed"], executed
        t1, e1, x1 = planner_loop(dict(provider_planner="ollama:model-a", provider_planner_endpoint=url_a))
        t2, e2, x2 = planner_loop(dict(provider_planner="openai-compatible:model-b", provider_planner_endpoint=url_b))
        self.assertEqual(t1, "alpha:open the file"); self.assertEqual(t2, "beta:open the file")
        self.assertTrue(e1); self.assertTrue(e2); self.assertEqual(x1, ["cmd-1"]); self.assertEqual(x2, ["cmd-1"])
    # --- acceptance 2: fully local session, connection log loopback only ---
    def test_fully_local_session_no_traffic_beyond_local_endpoints(self):
        _, url = self.provider("local")
        o = self.orch(provider_planner="ollama:m", provider_planner_endpoint=url,
                      provider_decider="ollama:m", provider_decider_endpoint=url,
                      provider_realtime="ollama:m", provider_realtime_endpoint=url,
                      provider_transcriber="ollama:m", provider_transcriber_endpoint=url)
        report = o.startup(); self.assertTrue(all(report[r]["available"] for r in report))
        o.plan("step one"); o.call("decider", "ok?"); o.call("realtime", "live"); o.transcribe("QUJD")
        self.assertGreaterEqual(len(o.connection_log), 8)
        for entry in o.connection_log:
            self.assertTrue(is_local_host(entry["host"]), entry)
            self.assertEqual(entry["host"], "127.0.0.1")
        self.assertTrue(is_local_host("localhost")); self.assertFalse(is_local_host("api.example.com"))
    # --- acceptance 3: over-budget reported with numbers, never widened ---
    def test_over_budget_reported_with_measured_numbers_budget_unchanged(self):
        _, url = self.provider("slow", delay_s=0.35)
        o = self.orch(provider_planner="ollama:m", provider_planner_endpoint=url, provider_budget_planner_ms=100)
        o.startup(); resp = o.plan("slow plan")
        self.assertTrue(resp.over_budget); self.assertGreaterEqual(resp.latency_ms, 300.0); self.assertEqual(resp.budget_ms, 100)
        entry = [e for e in o.run_log if e["kind"] == "provider_call"][0]
        self.assertTrue(entry["over_budget"]); self.assertGreaterEqual(entry["latency_ms"], 300.0); self.assertEqual(entry["budget_ms"], 100)
        line = [l for l in o.run_log_lines() if "provider_call" in l][0]
        self.assertIn("OVER BUDGET", line); self.assertIn("budget_ms=100", line)
        # budget in the descriptor/config view is still the configured 100 ms
        self.assertEqual(o.descriptor("planner").budget_ms, 100)
    # --- acceptance 4: unreachable / missing provider degrades honestly ---
    def test_unreachable_and_missing_providers_degrade_honestly(self):
        _, good_url = self.provider("good")
        bad_url = closed_port_url()
        o = self.orch(provider_planner="ollama:gone", provider_planner_endpoint=bad_url,
                      provider_decider="ollama:m", provider_decider_endpoint=good_url)
        report = o.startup()  # must not raise
        self.assertFalse(report["planner"]["available"]); self.assertIn("provider_", report["planner"]["error"])
        # no silent substitution: the unavailable role still names its own vendor/model
        self.assertEqual(report["planner"]["vendor"], "ollama"); self.assertEqual(report["planner"]["model"], "gone")
        self.assertTrue(report["decider"]["available"])
        self.assertEqual(o.unavailable_roles(), ["planner", "realtime", "transcriber"])
        with self.assertRaises(ProviderUnavailable) as cm: o.plan("anything")
        self.assertIn("planner", str(cm.exception))
        # the healthy role still works unchanged
        self.assertEqual(o.call("decider", "q").text, "good:q")
        # unconfigured role: named unavailable, not_configured
        self.assertEqual(report["realtime"]["error"], "not_configured")
        # configured spec but no endpoint: honest no_endpoint_configured
        o2 = self.orch(provider_planner="ollama:m")
        r2 = o2.startup(); self.assertFalse(r2["planner"]["available"]); self.assertEqual(r2["planner"]["error"], "no_endpoint_configured")
    # --- failure shapes: malformed + timeout are specified errors ---
    def test_malformed_and_timeout_fail_as_specified_errors(self):
        _, bad_url = self.provider("bad", malformed=True)
        o = self.orch(provider_planner="ollama:m", provider_planner_endpoint=bad_url)
        o.startup()
        with self.assertRaises(ProviderMalformed): o.plan("x")
        _, slow_url = self.provider("slowpoke", delay_s=1.0)
        o2 = ProviderOrchestrator.from_config(Config(provider_planner="ollama:m", provider_planner_endpoint=slow_url, provider_timeout_s=0.2))
        o2.startup()
        with self.assertRaises((ProviderTimeout, ProviderMalformed, Exception)) as cm: o2.plan("x")
        self.assertIn(cm.exception.__class__.__name__, ("ProviderTimeout", "ProviderDropped"))
    # --- acceptance 5: no vendor SDK; single interface ---
    def test_no_vendor_sdk_and_single_interface_verified(self):
        root = Path(__file__).resolve().parent.parent
        pyproject = (root / "pyproject.toml").read_text()
        self.assertIn("dependencies = []", pyproject)
        banned = {"openai", "anthropic", "google", "genai", "mistralai", "cohere", "groq", "boto3", "requests", "httpx"}
        traffic_files = []
        for f in sorted((root / "snowfall").rglob("*.py")):
            tree = ast.parse(f.read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names: self.assertNotIn(a.name.split(".")[0], banned, f"{f}: {a.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], banned, f"{f}: {node.module}")
            text = f.read_text()
            if "/chat/completions" in text or "/audio/transcriptions" in text: traffic_files.append(f.name)
        # all provider traffic shapes live in the single interface module only
        self.assertEqual(traffic_files, ["providers.py"])

if __name__ == "__main__": unittest.main()
