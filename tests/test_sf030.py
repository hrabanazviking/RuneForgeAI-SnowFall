"""SF-030 acceptance battery: realtime provider adapters + hybrid mode.
Real local HTTP provider doubles (SF-012 pattern) stand behind the real
HttpProvider realtime shapes; a real local gate-protocol HTTP service
stands behind the SF-009 Gatekeeper. No real realtime cloud provider is
attached to this run - the honest gap is recorded in PROJECT_MEMORY_MAP.
"""
import json, os, re, sys, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal
from snowfall.protocol.commands import CommandDispatcher
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.brain.providers import HttpProvider, InMemorySecretStore
from snowfall.brain.turnbased import TurnBasedRegistry
from snowfall.brain.realtime import (RealtimeAdapter, HybridSession, RecordingSpeaker,
    TurnBasedPlayback, validate_tool_call, adapter_for_realtime)

HEALTHY = lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True}
SEGMENTS = ["Alpha one.", "Bravo two.", "Charlie three.", "Delta four.", "Echo five."]
PLAN_LINES = ["type notes.txt | target=win-A", "say opened | target=win-A"]

def make_provider_server():
    state = {"sessions": [], "events": [], "closes": [], "n": 0}
    caps = {"streaming": True, "vision": False, "native_audio": True, "tool_use": True, "interaction_shape": "realtime"}
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, obj, code=200):
            body = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path == "/models": self._send({"data": [{"id": "model-a"}], "capabilities": caps, "session_limits": {"session_s": 100}, "retention": {"audio_days": 0}, "cost": {"unit": "per-minute", "amount": 0}})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0); rec = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/chat/completions":
                prompt = (rec.get("messages") or [{}])[-1].get("content", "")
                if isinstance(prompt, list): prompt = "probe"
                if prompt.startswith("decide:"): content = "allow: fixture task is low risk"
                elif "open" in prompt: content = "\n".join(PLAN_LINES)
                else: content = "say ok | target=win-A"
                msg = {"content": content}
                if rec.get("tools"): msg["tool_calls"] = [{"id": "t1", "type": "function", "function": {"name": "probe_tool", "arguments": "{}"}}]
                self._send({"choices": [{"message": msg}]}); return
            if self.path == "/audio/transcriptions": self._send({"text": "open notes file now"}); return
            if self.path == "/audio/speech": self._send({"audio_b64": "UklGRg=="}); return
            if self.path == "/frames": self._send({"ok": True}); return
            if self.path == "/realtime/session":
                state["n"] += 1; state["sessions"].append(rec)
                self._send({"session_id": f"sess-{state['n']}", "session_limit_s": 100, "granted": {"server_vad": True, "barge_in": True, "live_transcript": True}}); return
            if self.path == "/realtime/event":
                ev = rec.get("event") or {}; state["events"].append(ev)
                if ev.get("type") == "response_cancel": self._send({"cancelled": True, "heard_segments": ev.get("played_count")}); return
                if ev.get("type") == "user_instruction":
                    text = str(ev.get("text") or "")
                    if "long reply" in text: self._send({"events": [{"type": "speech_segments", "response_id": "r1", "segments": SEGMENTS}]}); return
                    if text.startswith("hard:"): self._send({"events": [{"type": "handoff_request", "reason": "hard reasoning requested"}]}); return
                    if "tool" in text: self._send({"events": [{"type": "tool_call_delta", "call_id": "c1", "name": "open_file", "fragment": "{\"path\": \"no"}, {"type": "tool_call_delta", "call_id": "c1", "fragment": "tes.txt\"}"}, {"type": "tool_call_complete", "call_id": "c1"}]}); return
                    self._send({"events": [{"type": "speech_segments", "response_id": "r2", "segments": ["Opening the notes now."]}]}); return
                self._send({"events": []}); return
            if self.path == "/realtime/close": state["closes"].append(rec); self._send({"closed": True}); return
            self.send_response(404); self.end_headers()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state, f"http://127.0.0.1:{srv.server_address[1]}"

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
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"

class FakeClock:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t

class SF030(unittest.TestCase):
    def setUp(self): self.servers = []
    def tearDown(self):
        for s in self.servers: s.shutdown()
    def provider(self, url, role="realtime"):
        return HttpProvider(role, "openai", "model-a", url, 1000)
    def adapter(self, url, cfg=None, clock=None, speaker=None, gatekeeper=None):
        return RealtimeAdapter(self.provider(url), config=cfg or Config(realtime_expiry_margin_s=30.0), clock=clock, speaker=speaker, gatekeeper=gatekeeper)
    def gatekeeper(self):
        srv, url = make_gate_server(); self.servers.append(srv)
        return Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=Journal(), health_ok=HEALTHY)
    def server(self):
        srv, state, url = make_provider_server(); self.servers.append(srv); return state, url
    # --- session + SF-028 negotiation compat ---
    def test_session_opens_stateful_and_negotiates(self):
        state, url = self.server(); a = self.adapter(url)
        sess = a.negotiate()
        self.assertTrue(sess.descriptor.has("server_vad")); self.assertTrue(sess.descriptor.has("barge_in"))
        a.open_session(); self.assertTrue(a.session_id); self.assertEqual(a.session_limit_s, 100.0)
        self.assertEqual(a.to_dict()["interaction_shape"], "realtime")
        with self.assertRaises(ValueError): adapter_for_realtime(HttpProvider("planner", "openai", "m", url, 1000))
    # --- barge-in: provider cancels, unheard tail absent from history ---
    def test_barge_in_truncates_unheard_tail(self):
        state, url = self.server(); speaker = RecordingSpeaker(); a = self.adapter(url, speaker=speaker)
        src = lambda: "open the notes instead" if len(speaker.played) >= 2 else None
        res = a.send_user_instruction("give me the long reply", interrupt_source=src)
        pb = res["playback"]
        self.assertTrue(pb["interrupted"]); self.assertTrue(pb["provider_cancelled"]); self.assertFalse(pb["stopped_locally"])
        self.assertEqual(pb["heard"], SEGMENTS[:2]); self.assertEqual(pb["unheard"], SEGMENTS[2:])
        self.assertTrue(speaker.stopped)
        self.assertTrue(any(e.get("type") == "response_cancel" for e in state["events"]))
        hist_text = " ".join(e.get("text", "") for e in a.history)
        self.assertIn("Alpha one.", hist_text); self.assertNotIn("Charlie three.", hist_text); self.assertNotIn("Echo five.", hist_text)
        self.assertEqual(a.pending_instruction, "open the notes instead")
        res2 = a.send_user_instruction(a.pending_instruction)
        self.assertEqual(a.last_instruction, "open the notes instead")
        self.assertEqual(res2["playback"]["heard"], ["Opening the notes now."])
    def test_turnbased_playback_stops_locally_only(self):
        speaker = RecordingSpeaker(); pb = TurnBasedPlayback(speaker)
        src = lambda: "stop" if len(speaker.played) >= 1 else None
        rec = pb.play(SEGMENTS, interrupt_source=src)
        self.assertTrue(rec.interrupted); self.assertTrue(rec.stopped_locally); self.assertFalse(rec.provider_cancelled)
        self.assertEqual(rec.heard, SEGMENTS[:1]); self.assertEqual(rec.unheard, SEGMENTS[1:])
        self.assertNotIn("Bravo two.", " ".join(e.get("text", "") for e in pb.history))
    # --- expiry: rotation/summary seam once, no step lost or repeated ---
    def test_expiry_rotation_seam_once_steps_preserved(self):
        state, url = self.server(); clock = FakeClock(); a = self.adapter(url, clock=clock)
        a.open_session(); a.note_step("step-1"); a.note_step("step-2")
        clock.t = 10.0; r1 = a.send_user_instruction("hello there"); self.assertIsNone(r1["seam"])
        clock.t = 75.0; r2 = a.send_user_instruction("continue please")
        self.assertIsNotNone(r2["seam"]); self.assertEqual(a.rotation_count, 1); self.assertEqual(len(a.seams), 1)
        self.assertEqual(a.completed_steps, ["step-1", "step-2"]); self.assertEqual(r2["seam"]["steps_preserved"], ["step-1", "step-2"])
        self.assertIn("Session renewed", a.ui_lines()[0])
        self.assertGreaterEqual(len(state["sessions"]), 2)
        carried = state["sessions"][-1].get("history") or []
        self.assertTrue(carried and "Summary of previous session" in carried[0]["text"] and "hello there" in carried[0]["text"])
        self.assertEqual(len(state["closes"]), 1)
        clock.t = 80.0; r3 = a.send_user_instruction("and again"); self.assertIsNone(r3["seam"]); self.assertEqual(a.rotation_count, 1)
    # --- partial tool call: nothing proposed until complete + validated ---
    def test_partial_tool_call_gated_only_when_complete(self):
        state, url = self.server(); gk = self.gatekeeper(); a = self.adapter(url, gatekeeper=gk)
        a.handle_event({"type": "tool_call_delta", "call_id": "c1", "name": "open_file", "fragment": "{\"path\": \"no"})
        a.handle_event({"type": "tool_call_delta", "call_id": "c1", "fragment": "tes.txt\"}"})
        self.assertEqual(a.gate_proposals, []); self.assertEqual(gk.ledger, [])
        rec = a.handle_event({"type": "tool_call_complete", "call_id": "c1"})
        self.assertTrue(rec["proposed_to_gate"]); self.assertEqual(rec["args"], {"path": "notes.txt"}); self.assertEqual(len(a.gate_proposals), 1); self.assertEqual(len(gk.ledger), 1)
        bad = a.handle_event({"type": "tool_call_complete", "call_id": "c2", "name": "open_file", "arguments": "{\"wrong\": 1}"})
        self.assertFalse(bad["proposed_to_gate"]); self.assertEqual(len(a.gate_proposals), 1); self.assertEqual(a.tool_rejections[-1]["call_id"], "c2")
        ok, _ = validate_tool_call("open_file", {"path": "x"}); self.assertTrue(ok)
        ok, _ = validate_tool_call("nope", {}); self.assertFalse(ok)
    def test_tool_stream_via_session_events(self):
        state, url = self.server(); gk = self.gatekeeper(); a = self.adapter(url, gatekeeper=gk)
        res = a.send_user_instruction("use the tool please")
        self.assertEqual(len(a.gate_proposals), 1); self.assertEqual(a.gate_proposals[0]["args"], {"path": "notes.txt"})
    # --- hybrid: realtime front end hands hard reasoning to turn-based ---
    def test_hybrid_handoff_executes_through_gate_path(self):
        state, url = self.server()
        cfg = Config(mode="dry-run", realtime_expiry_margin_s=30.0, provider_planner="ollama:model-a", provider_decider="ollama:model-a", provider_planner_endpoint=url, provider_decider_endpoint=url)
        reg = TurnBasedRegistry.from_config(cfg, secret_store=InMemorySecretStore()); reg.startup()
        a = self.adapter(url, cfg=cfg); disp = CommandDispatcher(config=cfg, session_mode="dry-run")
        hy = HybridSession(a, reg, config=cfg)
        rec = hy.run("task-hybrid-1", "hard: open notes file now", dispatcher=disp, gatekeeper=self.gatekeeper())
        d = rec.to_dict(); self.assertTrue(d["delegated"]); self.assertEqual(d["status"], "completed")
        self.assertEqual(d["plan_lines"], PLAN_LINES); self.assertTrue(all(s["status"] == "dispatched" for s in d["steps"]))
        plain = hy.run("task-hybrid-2", "hello there")
        self.assertFalse(plain.to_dict()["delegated"]); self.assertEqual(plain.status, "answered_by_realtime")
    # --- config only: limits/margins from env; no HTTP shapes / IPs here ---
    def test_config_env_and_invariants(self):
        old = dict(os.environ); os.environ["SNOWFALL_REALTIME_EXPIRY_MARGIN_S"] = "12.5"; os.environ["SNOWFALL_REALTIME_SESSION_LIMIT_S"] = "600"
        try: cfg = load_config()
        finally: os.environ.clear(); os.environ.update(old)
        self.assertEqual(cfg.realtime_expiry_margin_s, 12.5); self.assertEqual(cfg.realtime_session_limit_s, 600.0)
        src = open(os.path.join(os.path.dirname(__file__), "..", "snowfall", "brain", "realtime.py")).read()
        for bad in ("import urllib", "import http.client", "urlopen", "import requests"):
            self.assertNotIn(bad, src)
        self.assertIsNone(re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", src))

if __name__ == "__main__": unittest.main()
