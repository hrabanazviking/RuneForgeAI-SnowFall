"""SF-074 battery: Kista integration (C-205). Real code paths:
Kista is the single store and SnowFall only a client; retrieval
by exact target identity with a field-identity predicate; every
fill judged by Hugr Gate under the credentials class BEFORE any
secret is fetched (deny / escalate / unreachable / unconfirmed
all fetch nothing); the secret injected via the injection lane
only, wiped after, and absent from journal, gate ledger, lane
log, reports, perception packets and workflow traces; site
mismatch and ambiguity refuse; the HTTP binding proven against
a real loopback Kista fixture server; config via TOML/env only.
Fixture world; live_proven=False."""
import json, os, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.gate import Gatekeeper, HugrGateClient, Verdict
from snowfall.brain.kista import (CallableInjectionLane, FixtureInjectionLane,
    FixtureKistaBackend, KistaClient, KistaConfig, KistaRefused,
    KistaService, SecretValue, TargetIdentity, assert_no_leak)
from snowfall.config import load_config

SECRET = "correct-horse-battery-staple-74"
IDENT = TargetIdentity(app="browser", site="example-bank.test", field="password",
    field_predicate={"type": "password", "autocomplete": "current-password"})
DESC = {"type": "password", "autocomplete": "current-password", "name": "passwd"}

class StubGateClient:
    def __init__(self, verdict): self.verdict = verdict; self.configured = True; self.judged = []
    def health(self): return True
    def judge(self, proposal):
        self.judged.append(proposal)
        return Verdict(verdict=self.verdict, final_class="credentials", reason="stub gate",
            command_id=proposal.command_id, payload_fingerprint=proposal.fingerprint,
            expires_in_s=60.0, summary="enter credentials for password at example-bank.test",
            risk_reason="credentials class", issued_mono=time.monotonic())

def stocked(verdict="allow"):
    backend = FixtureKistaBackend(); backend.register(IDENT, SECRET)
    gate = Gatekeeper(client=StubGateClient(verdict))
    lane = FixtureInjectionLane({})
    return KistaService(backend=backend, gatekeeper=gate, lane=lane), backend, gate, lane

class FillTests(unittest.TestCase):
    def test_allow_fill_injects_and_reports_no_secret(self):
        svc, backend, gate, lane = stocked()
        rep = svc.fill(IDENT, DESC)
        self.assertEqual(rep.status, "injected"); self.assertTrue(rep.injected); self.assertTrue(rep.fetched)
        self.assertEqual(rep.secret_len, len(SECRET)); self.assertFalse(rep.live_proven)
        self.assertEqual(lane.field_obj["value"], SECRET)  # the field is the destination
        self.assertEqual(backend.fetches, [("browser", "example-bank.test", "password")])
        self.assertEqual(gate.ledger[-1]["final_class"], "credentials")
    def test_secret_absent_from_every_record(self):
        svc, backend, gate, lane = stocked(); rep = svc.fill(IDENT, DESC)
        packet = {"perception": rep.to_dict(), "elements": [{"name": "password", "role": "entry"}]}
        trace = {"workflow": "login", "steps": [rep.to_dict()]}
        for blob in (svc.log, gate.ledger, lane.log, rep.to_dict(), packet, trace):
            self.assertTrue(assert_no_leak(blob, SECRET), blob)
        self.assertNotIn(SECRET, json.dumps(gate.client.judged[0].to_record()))
    def test_gate_judged_before_any_fetch(self):
        svc, backend, gate, lane = stocked(verdict="deny")
        rep = svc.fill(IDENT, DESC)
        self.assertEqual(rep.status, "denied"); self.assertFalse(rep.fetched); self.assertFalse(rep.injected)
        self.assertEqual(backend.fetches, []); self.assertEqual(lane.field_obj, {})
    def test_escalate_fetches_nothing(self):
        svc, backend, gate, lane = stocked(verdict="escalate")
        rep = svc.fill(IDENT, DESC)
        self.assertEqual(rep.status, "escalated"); self.assertEqual(backend.fetches, []); self.assertEqual(lane.field_obj, {})
    def test_unreachable_gate_fails_closed(self):
        backend = FixtureKistaBackend(); backend.register(IDENT, SECRET)
        gate = Gatekeeper(client=HugrGateClient(""))
        lane = FixtureInjectionLane({})
        svc = KistaService(backend=backend, gatekeeper=gate, lane=lane)
        rep = svc.fill(IDENT, DESC)
        self.assertEqual(rep.status, "denied"); self.assertIn("fail_closed", rep.reason)
        self.assertEqual(backend.fetches, []); self.assertEqual(lane.field_obj, {})
    def test_confirm_flow_fetches_only_after_approval(self):
        svc, backend, gate, lane = stocked(verdict="confirm")
        rep = svc.fill(IDENT, DESC)
        self.assertEqual(rep.status, "confirm_pending"); self.assertEqual(backend.fetches, []); self.assertEqual(lane.field_obj, {})
        denied = svc.confirm_and_fill(rep.command_id)  # no approval yet
        self.assertEqual(denied.status, "denied"); self.assertFalse(denied.injected)
        self.assertEqual(backend.fetches, [])
        self.assertTrue(gate.approve(rep.command_id, svc._pending[rep.command_id]))
        rep2 = svc.confirm_and_fill(rep.command_id)
        self.assertEqual(rep2.status, "injected"); self.assertEqual(lane.field_obj["value"], SECRET)
        self.assertTrue(assert_no_leak(svc.log, SECRET))
    def test_no_gate_no_fill(self):
        backend = FixtureKistaBackend(); backend.register(IDENT, SECRET)
        svc = KistaService(backend=backend, gatekeeper=None, lane=FixtureInjectionLane({}))
        with self.assertRaises(KistaRefused): svc.fill(IDENT, DESC)
        self.assertEqual(backend.fetches, [])
    def test_predicate_failure_refuses_before_gate_and_fetch(self):
        svc, backend, gate, lane = stocked()
        with self.assertRaises(KistaRefused): svc.fill(IDENT, {"type": "text", "autocomplete": "off"})
        self.assertEqual(gate.client.judged, []); self.assertEqual(backend.fetches, [])
    def test_site_mismatch_refuses(self):
        svc, backend, gate, lane = stocked()
        with self.assertRaises(KistaRefused): svc.fill(IDENT, DESC, target_site="evil.test")
        self.assertEqual(backend.fetches, []); self.assertEqual(lane.field_obj, {})
    def test_incomplete_identity_refused(self):
        svc, backend, gate, lane = stocked()
        with self.assertRaises(KistaRefused): svc.fill(TargetIdentity(app="browser", site="", field="password"), DESC)
    def test_missing_record_fails_without_injection(self):
        svc, backend, gate, lane = stocked()
        other = TargetIdentity(app="browser", site="other.test", field="password")
        rep = svc.fill(other, DESC)
        self.assertEqual(rep.status, "failed"); self.assertFalse(rep.injected); self.assertEqual(lane.field_obj, {})
    def test_ambiguous_identity_refuses(self):
        svc, backend, gate, lane = stocked()
        backend.register(IDENT, "second-secret", record_id="kista:dup")
        rep = svc.fill(IDENT, DESC)
        self.assertNotEqual(rep.status, "injected"); self.assertEqual(lane.field_obj, {}); self.assertEqual(backend.fetches, [])
    def test_describe_is_identity_only(self):
        svc, backend, gate, lane = stocked()
        metas = svc.describe(IDENT)
        self.assertEqual(len(metas), 1); self.assertEqual(metas[0]["field"], "password")
        self.assertTrue(assert_no_leak(metas, SECRET)); self.assertEqual(backend.fetches, [])
    def test_callable_lane_and_secret_wrapper(self):
        typed = []
        backend = FixtureKistaBackend(); backend.register(IDENT, SECRET)
        gate = Gatekeeper(client=StubGateClient("allow"))
        svc = KistaService(backend=backend, gatekeeper=gate, lane=CallableInjectionLane(typed.append))
        rep = svc.fill(IDENT, DESC)
        self.assertEqual(rep.status, "injected"); self.assertEqual(typed, [SECRET])
        sv = SecretValue(SECRET); self.assertNotIn(SECRET, repr(sv)); self.assertEqual(len(sv), len(SECRET))
        sv.wipe(); self.assertTrue(sv.wiped); self.assertEqual(sv.reveal(), "")
    def test_disabled_service_refused(self):
        svc, backend, gate, lane = stocked(); svc.config = KistaConfig(enabled=False)
        with self.assertRaises(KistaRefused): svc.fill(IDENT, DESC)

class HttpBindingTests(unittest.TestCase):
    def test_real_loopback_kista_server(self):
        store = {("browser", "example-bank.test", "password"): SECRET}
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def _send(self, obj):
                body = json.dumps(obj).encode(); self.send_response(200)
                self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            def do_GET(self): self._send({"ok": True})
            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                key = (req.get("app"), req.get("site"), req.get("field"))
                if self.path == "/lookup":
                    self._send({"records": [{"record_id": "r1", **dict(zip(("app", "site", "field"), key))}] if key in store else []})
                elif self.path == "/retrieve":
                    self._send({"record_id": "r1", "secret": store[key]} if key in store else {"secret": ""})
                else: self._send({})
        srv = ThreadingHTTPServer(("localhost", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            addr = f"http://localhost:{srv.server_address[1]}"
            client = KistaClient(addr); self.assertTrue(client.health())
            gate = Gatekeeper(client=StubGateClient("allow")); lane = FixtureInjectionLane({})
            svc = KistaService(backend=client, gatekeeper=gate, lane=lane)
            rep = svc.fill(IDENT, DESC)
            self.assertEqual(rep.status, "injected"); self.assertEqual(lane.field_obj["value"], SECRET)
            self.assertTrue(assert_no_leak((svc.log, gate.ledger, rep.to_dict()), SECRET))
        finally: srv.shutdown()

class ConfigTests(unittest.TestCase):
    def test_defaults_env_toml(self):
        c = load_config(); self.assertTrue(c.kista_enabled); self.assertEqual(c.kista_address, ""); self.assertTrue(c.kista_require_gate)
        os.environ["SNOWFALL_KISTA_TIMEOUT_S"] = "7.5"
        try: self.assertEqual(load_config().kista_timeout_s, 7.5)
        finally: del os.environ["SNOWFALL_KISTA_TIMEOUT_S"]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "c.toml"); p.write_text('[kista]\ntimeout_s = 3.0\n')
            self.assertEqual(load_config(p).kista_timeout_s, 3.0)
    def test_require_gate_cannot_be_disabled(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "c.toml"); p.write_text("[kista]\nrequire_gate = false\n")
            with self.assertRaises(ValueError): load_config(p)
    def test_state_honest(self):
        svc, *_ = stocked(); s = svc.state(); self.assertFalse(s["live_proven"]); self.assertTrue(s["require_gate"])

if __name__ == "__main__": unittest.main()
