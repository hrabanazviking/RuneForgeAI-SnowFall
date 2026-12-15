"""SF-028 acceptance battery: provider abstraction + capability
negotiation. Real local HTTP provider services (SF-012 pattern); the
real HttpProvider + SF-028 negotiation layer talk to them over HTTP.
Declared flags may LIE in these fixtures - probe results must win."""
import json, os, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.brain.providers import HttpProvider
from snowfall.brain.negotiation import (CAPABILITIES, CapabilityRefusal, Requirement,
    negotiate, requirements_from_config, run_conformance_probe)

ALL={c: True for c in CAPABILITIES}

def make_server(actual, declared=None, limits=None):
    hits=[]
    decl=declared if declared is not None else dict(actual)
    class H(BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def _send(self,obj,code=200):
            body=json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            hits.append(("GET",self.path))
            if self.path=="/models": self._send({"data":[{"id":"model-a"}],"capabilities":decl,"session_limits":limits or {"session_s":1800,"max_turns":200},"retention":{"audio_days":0,"transcripts":"local-only"},"cost":{"unit":"per-minute","amount":0}})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n=int(self.headers.get("Content-Length") or 0); rec=json.loads(self.rfile.read(n) or b"{}")
            hits.append(("POST",self.path))
            if self.path=="/chat/completions":
                content=(rec.get("messages") or [{}])[-1].get("content")
                if isinstance(content,list):
                    kinds={p.get("type") for p in content if isinstance(p,dict)}
                    if "image_url" in kinds and not actual.get("image_input"): self._send({"error":"no image"},400); return
                    if "video_url" in kinds and not actual.get("video_input"): self._send({"error":"no video"},400); return
                msg={"content":"ok"}
                if rec.get("tools") and actual.get("tool_calling"): msg["tool_calls"]=[{"id":"t1","type":"function","function":{"name":"probe_tool","arguments":"{}"}}]
                self._send({"choices":[{"message":msg}]}); return
            if self.path=="/audio/transcriptions":
                if actual.get("native_audio_in"): self._send({"text":"probe transcript"})
                else: self._send({"error":"no audio in"},404)
                return
            if self.path=="/audio/speech":
                if actual.get("native_audio_out"): self._send({"audio_b64":"UklGRg=="})
                else: self._send({"error":"no audio out"},404)
                return
            if self.path=="/realtime/session":
                self._send({"granted":{c: bool(actual.get(c)) for c in ("server_vad","barge_in","live_transcript")},"session_limit_s":1800}); return
            if self.path=="/frames": self._send({"ok":True}); return
            self.send_response(404); self.end_headers()
    srv=ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=srv.serve_forever,daemon=True).start()
    return srv,hits,f"http://127.0.0.1:{srv.server_address[1]}"

class SF028(unittest.TestCase):
    def setUp(self): self.servers=[]
    def tearDown(self):
        for s in self.servers: s.shutdown()
    def provider(self, actual, declared=None, role="planner"):
        srv,hits,url=make_server(actual,declared); self.servers.append(srv)
        return HttpProvider(role,"ollama","model-a",url,2000),hits
    def test_conformance_probe_overrides_declared_lies(self):
        actual=dict(ALL); actual["video_input"]=False; actual["barge_in"]=False; actual["native_audio_out"]=False
        p,hits=self.provider(actual, declared=dict(ALL))  # provider claims everything
        d=run_conformance_probe(p)
        self.assertTrue(d.available); self.assertTrue(d.declared["video_input"])  # lie recorded as declared
        self.assertFalse(d.probed["video_input"]); self.assertFalse(d.capabilities["video_input"])
        self.assertFalse(d.capabilities["barge_in"]); self.assertFalse(d.capabilities["native_audio_out"])
        self.assertTrue(d.capabilities["tool_calling"]); self.assertTrue(d.capabilities["native_audio_in"])
        self.assertTrue(d.capabilities["server_vad"]); self.assertTrue(d.capabilities["live_transcript"])
        self.assertEqual(d.session_limits["session_s"],1800); self.assertEqual(d.retention["audio_days"],0); self.assertIn("amount",d.cost)
        self.assertTrue(d.probe_log); self.assertTrue(any("video_input: no" in x for x in d.display_lines()))
        self.assertIn(("POST","/chat/completions"),hits); self.assertIn(("POST","/realtime/session"),hits)
    def test_probe_wins_when_declared_understates(self):
        p,_=self.provider(dict(ALL), declared={c: False for c in CAPABILITIES})
        d=run_conformance_probe(p)
        self.assertTrue(all(d.capabilities[c] for c in CAPABILITIES), d.to_dict())
    def test_refusal_before_any_frame_or_audio_sent(self):
        actual=dict(ALL); actual["video_input"]=False
        p,hits=self.provider(actual)
        with self.assertRaises(CapabilityRefusal) as cm:
            negotiate(p, Requirement(required=("video_input","tool_calling")))
        self.assertEqual(cm.exception.missing,("video_input",))
        self.assertIn("video_input", str(cm.exception)); self.assertIn("cannot watch video", str(cm.exception))
        self.assertNotIn(("POST","/frames"),hits)  # no user frame ever sent
    def test_preferred_failure_degrades_in_plain_language(self):
        actual=dict(ALL); actual["barge_in"]=False
        p,_=self.provider(actual)
        sess=negotiate(p, Requirement(required=("tool_calling",), preferred=("barge_in",)))
        ev=[e for e in sess.events if e.get("capability")=="barge_in"]
        self.assertEqual(len(ev),1); self.assertIn("push-to-talk", ev[0]["fallback"]); self.assertIn("interrupt", ev[0]["plain_language"])
        self.assertTrue(any("push-to-talk" in line for line in sess.ui_lines()))
    def test_mid_configuration_degradation_no_silent_loss(self):
        p,hits=self.provider(dict(ALL))
        sess=negotiate(p, Requirement(required=("video_input","native_audio_in"), preferred=("barge_in","live_transcript")))
        self.assertTrue(sess.send_frame("QUJD",kind="video")["sent"]); self.assertIn(("POST","/frames"),hits)
        evs=sess.reconfigure(drop=("barge_in",))
        self.assertEqual(len(evs),1); self.assertIn("push-to-talk", evs[0]["user_message"])
        sess.reconfigure(drop=("video_input","live_transcript","native_audio_in"))
        self.assertFalse(sess.send_frame("QUJD",kind="video")["sent"])
        self.assertFalse(sess.send_audio("QUJD")["sent"])
        sess.note_transcript("partial", partial=True)
        losses=[e for e in sess.events if e.get("kind")=="modality_loss"]
        self.assertEqual({e["modality"] for e in losses},{"frame","audio","transcript"})
        ui="\n".join(sess.ui_lines()); self.assertIn("Lost frame",ui); self.assertIn("Lost audio",ui); self.assertIn("Lost transcript",ui)
    def test_requirements_from_config_and_unknown_capability(self):
        os.environ["SNOWFALL_PROVIDER_REQUIRED_CAPABILITIES"]="tool_calling, video_input"
        os.environ["SNOWFALL_PROVIDER_PREFERRED_CAPABILITIES"]="barge_in"
        try:
            req=requirements_from_config(load_config())
        finally:
            os.environ.pop("SNOWFALL_PROVIDER_REQUIRED_CAPABILITIES",None); os.environ.pop("SNOWFALL_PROVIDER_PREFERRED_CAPABILITIES",None)
        self.assertEqual(req.required,("tool_calling","video_input")); self.assertEqual(req.preferred,("barge_in",))
        with self.assertRaises(ValueError): Requirement(required=("teleportation",))
    def test_negotiation_layer_has_no_vendor_branching(self):
        src=open(os.path.join(os.path.dirname(__file__),"..","snowfall","brain","negotiation.py")).read().lower()
        for v in ("ollama","openai","anthropic","gemini","lmstudio","vllm"):
            self.assertNotIn(v, src)
if __name__=="__main__": unittest.main()
