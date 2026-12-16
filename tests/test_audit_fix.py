"""Audit-fix wave battery (post-SF-049): Gemini audit of b24cc8c FAIL fixes.
Defect 1: one canonical pause lattice. Defect 2: predicate_requirements
wired into the runtime gate. Minors: LIVE-only controller actuation,
config string preservation. C-102: listening-double non-local refusal.
"""
import http.client, os, re, socket, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal, State, StateMachine, SessionPeer
from snowfall.protocol.core import PAUSE_ORDERS as CORE_PAUSE_ORDERS
from snowfall.brain.interrupt import InterruptController, pause_lattice
from snowfall.brain.gate import Gatekeeper, Proposal, Verdict
from snowfall.brain.session import BrainSessionManager
from snowfall.release_gate import generate_release_notes

def make_controller(pause_order="takeover_first"):
    cfg = Config(pause_order=pause_order); journal = Journal(); machine = StateMachine(journal)
    machine.walk_to_ready(); machine.transition(State.LIVE, "test")
    ctl = InterruptController(config=cfg, machine=machine, journal=journal)
    return ctl, machine

class FakeGateClient:
    configured = True
    def __init__(self, verdict="confirm"):
        self.verdict = verdict; self.judge_calls = []
    def judge(self, proposal):
        self.judge_calls.append(proposal.command_id)
        return Verdict(verdict=self.verdict, final_class=proposal.final_class, reason="fake_gate", command_id=proposal.command_id, payload_fingerprint=proposal.fingerprint)
    def health(self): return True

class LatticeParity(unittest.TestCase):
    def test_pause_lattice_equals_core_both_orders(self):
        for order in ("takeover_first", "fault_first"):
            self.assertEqual(pause_lattice(order), CORE_PAUSE_ORDERS[order], order)
    def test_unknown_order_raises(self):
        with self.assertRaises(ValueError): pause_lattice("bogus")
    def test_safety_escalates_from_takeover_both_orders(self):
        for order in ("takeover_first", "fault_first"):
            ctl, machine = make_controller(order)
            ctl.pause(pause_kind="takeover"); self.assertEqual(machine.state, State.PAUSED_TAKEOVER, order)
            rep = ctl.pause(pause_kind="safety")["controller"]
            self.assertEqual(machine.state, State.PAUSED_SAFETY, order)
            self.assertTrue(rep.get("escalated"), (order, rep)); self.assertEqual(rep.get("state"), "PAUSED_SAFETY")
    def test_safety_holds_over_takeover_noop_no_cleanup(self):
        for order in ("takeover_first", "fault_first"):
            ctl, machine = make_controller(order)
            ctl.pause(pause_kind="safety"); self.assertEqual(machine.state, State.PAUSED_SAFETY, order)
            runs = ctl.cleanup_runs
            rep = ctl.pause(pause_kind="takeover")["controller"]
            self.assertEqual(machine.state, State.PAUSED_SAFETY, order)
            self.assertFalse(rep.get("escalated"), (order, rep)); self.assertEqual(rep.get("noop"), "lower_or_equal_priority")
            self.assertEqual(ctl.cleanup_runs, runs, order)
    def test_refused_transition_reported_honestly(self):
        journal = Journal(); machine = StateMachine(journal)  # DISCONNECTED: pause transition illegal
        ctl = InterruptController(config=Config(), machine=machine, journal=journal)
        rep = ctl.pause(pause_kind="user")["controller"]
        self.assertEqual(machine.state, State.DISCONNECTED)
        self.assertTrue(rep.get("transition_refused"), rep); self.assertFalse(rep.get("escalated"))
        self.assertEqual(rep.get("state"), "DISCONNECTED")
        self.assertTrue(any(e["kind"] == "pause_transition_refused" for e in journal.entries))
    def test_actuation_live_only(self):
        ctl, machine = make_controller()
        self.assertTrue(ctl.actuation_allowed())
        machine.transition(State.READY, "back to ready")
        self.assertFalse(ctl.actuation_allowed())

class GatePredicateWiring(unittest.TestCase):
    def keeper(self, config, verdict="confirm"):
        journal = Journal(); client = FakeGateClient(verdict)
        return Gatekeeper(client, config=config, journal=journal), client, journal
    def test_empty_send_requirement_still_intercepted_by_gate_layer(self):
        k, client, _ = self.keeper(Config(predicate_requirements={"send": []}))
        dec = k.propose(Proposal("a1", "send", payload={"recipient": "x"}))
        self.assertIn(dec.outcome, ("confirm_pending", "denied"))
        self.assertFalse(dec.executed_allowed)
        self.assertEqual(client.judge_calls, ["a1"], "requirement layer must pass through to the gate, never allow by itself")
    def test_default_table_refuses_absent_before_gate_judges(self):
        k, client, journal = self.keeper(Config())
        dec = k.propose(Proposal("a2", "send", payload={"recipient": "x"}))
        self.assertEqual(dec.outcome, "denied"); self.assertIn("control-identity", dec.reason); self.assertIn("ABSENT", dec.reason)
        self.assertEqual(client.judge_calls, [], "gate judge must never be called on a requirement refusal")
        self.assertTrue(any(e.get("outcome") == "denied_predicate_requirements" for e in k.ledger))
        self.assertTrue(any(e["kind"] == "predicate_requirements_refusal" for e in journal.entries))
    def test_pass_result_reaches_gate(self):
        k, client, _ = self.keeper(Config())
        dec = k.propose(Proposal("a3", "send", payload={"recipient": "x"}, predicate_results={"control-identity": "PASS"}))
        self.assertEqual(client.judge_calls, ["a3"]); self.assertEqual(dec.outcome, "confirm_pending")
    def test_rev_journaled_at_gatekeeper_construction(self):
        _, _, journal = self.keeper(Config())
        self.assertTrue(any(e["kind"] == "session_start" and "predicate_requirements_rev=" in e["detail"] for e in journal.entries), journal.entries)
    def test_configless_gatekeeper_layer_inactive(self):
        k = Gatekeeper(FakeGateClient())
        self.assertIsNone(k.predicate_requirements)
    def test_rev_journaled_at_brain_session_start(self):
        with tempfile.TemporaryDirectory() as td:
            mgr = BrainSessionManager(config=Config(), state_dir=Path(td))
            mgr.start_session("client-x", "provider-y", capabilities={})
            self.assertTrue(any(e["kind"] == "session_start" and "predicate_requirements_rev=" in e["detail"] for e in mgr.journal.entries), mgr.journal.entries)
    def test_rev_journaled_at_session_peer(self):
        journal = Journal(); SessionPeer("brain", config=Config(), journal=journal)
        self.assertTrue(any(e["kind"] == "session_start" and "predicate_requirements_rev=" in e["detail"] for e in journal.entries), journal.entries)
    def test_injection_helper_derives_from_config(self):
        from snowfall.client.injection import predicate_requirements_from_config
        self.assertEqual(predicate_requirements_from_config(Config(predicate_requirements={"send": []}), "send"), [])
        self.assertEqual(predicate_requirements_from_config(Config(), "send"), ["control-identity"])
        self.assertEqual(predicate_requirements_from_config(Config(), "purchase"), ["control-identity", "payee-identity"])

class ConfigStringPreservation(unittest.TestCase):
    def test_toml_string_predicate_requirements_clear_error(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "c.toml"; p.write_text('[predicate_requirements]\nsend = "control-identity"\n')
            with self.assertRaises(ValueError) as cm: load_config(p)
            self.assertIn("must be a list", str(cm.exception))

class ReleaseNotesKnownLimitations(unittest.TestCase):
    def test_known_limitations_section_present_and_ordered(self):
        report = {"gate_version": "test", "date": "2026-12-15", "machine": "m", "profile": {"name": "p"}, "live_proven": False, "verdict": "pass", "criteria": [], "honest_note": "note"}
        notes = generate_release_notes(report)
        self.assertIn("## Known limitations", notes)
        self.assertIn("listening", notes)
        self.assertLess(notes.index("## Downgraded baselines"), notes.index("## Known limitations"))
        self.assertLess(notes.index("## Known limitations"), notes.index("## Failures and traces"))

class SingleDeclarationSite(unittest.TestCase):
    """Round-37 steering (Vince, conformance seat): behavioural parity
    tests cannot see a duplicate PAUSED priority lattice hiding inside
    one module; a grep can. The dict-literal priority assignments
    State.PAUSED_<X>: <digit> must be declared at exactly one site in
    the snowfall/ package: snowfall/protocol/core.py."""
    PATTERN = re.compile(r"PAUSED_(USER|FAULT|TAKEOVER|SAFETY)\s*:\s*\d")
    def test_paused_priorities_declared_only_in_core(self):
        root = Path(__file__).resolve().parent.parent / "snowfall"
        hits = {}
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts or path.suffix == ".pyc": continue
            found = self.PATTERN.findall(path.read_text())
            if found: hits[path.relative_to(root.parent).as_posix()] = found
        self.assertEqual(list(hits), ["snowfall/protocol/core.py"], hits)
        self.assertGreaterEqual(len(hits["snowfall/protocol/core.py"]), 8,
                                "positive control: core.py must carry 4 states x 2 orders")

class ReleaseNotesCorrections(unittest.TestCase):
    def test_corrections_section_present_ordered_and_substantive(self):
        report = {"gate_version": "test", "date": "2026-12-15", "machine": "m", "profile": {"name": "p"}, "live_proven": False, "verdict": "pass", "criteria": [], "honest_note": "note"}
        notes = generate_release_notes(report)
        self.assertIn("## Corrections", notes)
        self.assertIn("### CORRECTION:", notes)
        self.assertIn("C-077", notes); self.assertIn("C-041", notes); self.assertIn("C-185", notes)
        self.assertIn("b24cc8c", notes)
        self.assertLess(notes.index("## Named misses"), notes.index("## Corrections"))
        self.assertLess(notes.index("## Corrections"), notes.index("## Downgraded baselines"))


def _non_loopback_ipv4():
    # Candidates: UDP-socket trick first (TEST-NET target, no packets sent),
    # then hostname enumeration. The double must sit on an address the
    # pipeline actually classifies NON-local: is_local_host() counts RFC1918
    # addresses as local, so a LAN address can never be refused; pick the
    # first candidate is_local_host() itself rejects (e.g. the tailnet
    # CGNAT address, which ipaddress does not class as private).
    from snowfall.brain.providers import is_local_host
    candidates = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 80)); candidates.append(s.getsockname()[0])
    except Exception: pass
    finally: s.close()
    try:
        _, _, addrs = socket.gethostbyname_ex(socket.gethostname())
        candidates += addrs
    except Exception: pass
    try:
        import subprocess as _sp
        candidates += _sp.run(["hostname", "-I"], capture_output=True, text=True, timeout=5).stdout.split()
    except Exception: pass
    for a in candidates:
        if a and ":" not in a and not a.startswith("127.") and not is_local_host(a): return a
    return None

class C102ListeningDouble(unittest.TestCase):
    def test_non_local_endpoint_refused_before_any_connection_listening_double(self):
        from snowfall.brain.providers import ProviderOrchestrator
        from snowfall.brain.local_voice import CLIP_SET, ClipSpec, LocalVoicePipeline, NonLocalEndpointError, render_clip_wav
        ip = _non_loopback_ipv4()
        if not ip: self.skipTest("no non-loopback IPv4 address on this machine")
        accepted = []
        class RecordingServer(ThreadingHTTPServer):
            def get_request(self):
                req = super().get_request(); accepted.append(req[1]); return req
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self): self.send_response(404); self.end_headers()
            def do_POST(self): self.send_response(404); self.end_headers()
        srv = RecordingServer((ip, 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            port = srv.server_address[1]
            conn = http.client.HTTPConnection(ip, port, timeout=5); conn.request("GET", "/models"); resp = conn.getresponse(); resp.read(); conn.close()
            self.assertGreaterEqual(len(accepted), 1, "control connection must prove the listener is real")
            accepted.clear()
            cfg = Config(provider_transcriber="local:engine-a", provider_transcriber_endpoint=f"http://{ip}:{port}")
            o = ProviderOrchestrator.from_config(cfg)
            pipe = LocalVoicePipeline(cfg, o)
            task_clip = ClipSpec("task-01", ("open", "notes", "file", "now"))
            with self.assertRaises(NonLocalEndpointError): pipe.run_turn(render_clip_wav(task_clip))
            self.assertEqual(o.connection_log, [])
            self.assertEqual(accepted, [], "listening double received a connection: refusal did not precede connection")
        finally: srv.shutdown()

if __name__ == "__main__": unittest.main()
