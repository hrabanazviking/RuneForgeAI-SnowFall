"""SF-045 battery: privacy surface and "what leaves your computer".

Acceptance (docs/ROADMAP.md SF-045):
- Drift test: a dummy provider added to the registry changes the
  generated account; the shipped docs/PRIVACY.md matches a fresh
  generation from the default config schema.
- Local-only proof: with the local-only profile selected, a full
  SF-039 benchmark family runs under network observation (every
  socket connection recorded) with zero external connections,
  matching the document's claim exactly.
- Posture test: the in-app posture view and the document agree for
  cloud, hybrid, and local configurations, field for field.
Honest scope: all proof is headless on purplelongship - real local
HTTP provider services and the real bench rig; no live seat, so
live_proven is False for the on-screen rendering of the posture view.
"""
import json, os, socket, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.brain.privacy import (RegistryEntry, SessionPosture,
    build_account, generate_markdown, registry_from_config)
from snowfall.brain.providers import ProviderOrchestrator
from snowfall.client.bench import CORPUS, BenchRunner

REPO = os.path.join(os.path.dirname(__file__), "..")

def make_provider_server():
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, obj):
            body = json.dumps(obj).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path == "/models": self._send({"data": [{"id": "m"}], "capabilities": {"vision": True, "tool_use": True}})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0); self.rfile.read(n)
            if self.path == "/chat/completions": self._send({"choices": [{"message": {"content": "ok"}}]})
            elif self.path == "/audio/transcriptions": self._send({"text": "open notes"})
            else: self.send_response(404); self.end_headers()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"

LOCAL = dict(provider_planner="ollama:local-m", provider_transcriber="whisper:local-s")

def local_cfg(url):
    return Config(provider_planner_endpoint=url, provider_transcriber_endpoint=url, **LOCAL)

class DriftTest(unittest.TestCase):
    def test_dummy_provider_changes_the_account(self):
        cfg = local_cfg("http://127.0.0.1:9")
        base = build_account(cfg); base_md = generate_markdown(base)
        reg = list(registry_from_config(cfg)) + [RegistryEntry(
            name="dummy_role", vendor="dummyvendor", model="dummy-1",
            endpoint="https://dummy.example.invalid", host="dummy.example.invalid",
            local=False, configured=True, receives=("frames",))]
        changed = build_account(cfg, registry=reg); changed_md = generate_markdown(changed)
        self.assertNotEqual(base_md, changed_md)
        self.assertIn("dummyvendor", changed_md); self.assertIn("dummy_role", changed_md)
        self.assertTrue(changed["sends_off_machine"])
        self.assertNotEqual(base["profile"], changed["profile"])

    def test_config_change_changes_the_account(self):
        a = build_account(local_cfg("http://127.0.0.1:9"))
        b = build_account(Config(provider_planner="openai:gpt-x",
                                 provider_planner_endpoint="https://api.example.invalid"))
        self.assertEqual(a["profile"], "local-only"); self.assertFalse(a["sends_off_machine"])
        self.assertEqual(b["profile"], "cloud"); self.assertTrue(b["sends_off_machine"])
        self.assertIn("frames", generate_markdown(b))

    def test_shipped_document_matches_fresh_generation(self):
        shipped = open(os.path.join(REPO, "docs", "PRIVACY.md")).read()
        fresh = generate_markdown(build_account(Config())) + "\n"
        self.assertEqual(shipped, fresh, "docs/PRIVACY.md drifted from the registry/config generation")

    def test_account_states_the_standing_facts(self):
        a = build_account(local_cfg("http://127.0.0.1:9")); md = generate_markdown(a)
        self.assertFalse(a["frames_saved_by_default"])
        self.assertEqual(a["logs_hold"], "action text and timings, not images")
        self.assertIn("keyring", a["keys_where"]); self.assertIn("brain only", a["keys_where"])
        self.assertIn("never saved", md); self.assertIn("Nothing is sent off this machine", md)
        # transcriber receives audio only; planner receives frames+transcripts
        by = {p["name"]: p for p in a["providers"]}
        self.assertEqual(by["transcriber"]["receives"], ["audio"])
        self.assertIn("frames", by["planner"]["receives"])
        self.assertIn("transcripts", by["planner"]["receives"])
        self.assertEqual(by["decider"]["receives"], [])  # unconfigured receives nothing

class LocalOnlyProofTest(unittest.TestCase):
    def test_benchmark_family_under_network_observation(self):
        srv, url = make_provider_server()
        cfg = local_cfg(url)
        account = build_account(cfg)
        self.assertTrue(account["local_only_claim"]); self.assertFalse(account["sends_off_machine"])
        orch = ProviderOrchestrator.from_config(cfg); orch.startup()
        self.assertEqual(orch.unavailable_roles(), ["decider", "realtime"])
        destinations = []
        real_connect = socket.create_connection
        def observing(address, *a, **kw):
            destinations.append(address[0]); return real_connect(address, *a, **kw)
        fams = {}
        for t in CORPUS: fams.setdefault(t.family, []).append(t)
        family = min(fams, key=lambda f: len(fams[f]))
        socket.create_connection = observing
        try:
            with tempfile.TemporaryDirectory() as td:
                runner = BenchRunner(td)
                for t in fams[family]:
                    recs = runner.run_task(t, runs=1)
                    self.assertTrue(all(r["live_proven"] is False for r in recs))
                    orch.plan("plan the task"); orch.transcribe("AAAA")
                runner.close()
        finally:
            socket.create_connection = real_connect; srv.shutdown()
        self.assertTrue(destinations, "observation recorded no connections at all")
        external = [d for d in destinations if d not in ("127.0.0.1", "localhost", "::1")]
        self.assertEqual(external, [], f"external connections observed: {external}")
        logged_hosts = {e.get("host") for e in orch.connection_log}
        self.assertTrue(all(h in ("127.0.0.1", "localhost") for h in logged_hosts if h))

class PostureAgreementTest(unittest.TestCase):
    CASES = {
        "local": dict(provider_planner="ollama:m", provider_planner_endpoint="http://127.0.0.1:11434"),
        "cloud": dict(provider_planner="openai:gpt-x", provider_planner_endpoint="https://api.example.invalid",
                      provider_transcriber="openai:whisper", provider_transcriber_endpoint="https://api.example.invalid"),
        "hybrid": dict(provider_planner="ollama:m", provider_planner_endpoint="http://127.0.0.1:11434",
                       provider_realtime="openai:rt", provider_realtime_endpoint="https://rt.example.invalid"),
    }
    def test_view_and_document_agree_field_for_field(self):
        for name, kw in self.CASES.items():
            cfg = Config(**kw)
            doc = build_account(cfg); view = SessionPosture(cfg).to_dict()
            self.assertEqual(doc, view, name)
            self.assertEqual(doc["profile"], name if name != "local" else "local-only")
            text = SessionPosture(cfg).render_text()
            self.assertIn(f"Data posture: {doc['profile']}", text)
            self.assertIn(doc["logs_hold"], text); self.assertIn(doc["keys_where"], text)
            md = generate_markdown(doc)
            for p in doc["providers"]:
                if p["configured"]:
                    for item in p["receives"]: self.assertIn(item, md)
    def test_posture_from_real_session_object(self):
        from snowfall.brain.session import BrainSessionManager
        mgr = BrainSessionManager(config=local_cfg("http://127.0.0.1:9"))
        posture = SessionPosture.from_session(mgr)
        self.assertEqual(posture.account["profile"], "local-only")

if __name__ == "__main__":
    unittest.main()
