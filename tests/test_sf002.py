"""SF-002 acceptance battery. Real codec + real shared state machine, no mocks."""
import json, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from snowfall.config import Config
from snowfall.protocol.core import (Journal, ProtocolError, SessionPeer, State,
    make_result, parse_path_version, path_for_version, validate_envelope)

def raw(type_, seq, ts, session="sess_test", version=1, body=None, corr=None):
    return {"version": version, "type": type_, "session_id": session, "seq": seq,
            "ts_mono_ms": ts, "corr": corr, "body": body or {}}

def hello_peer(role="brain"):
    p = SessionPeer(role)
    out = p.receive(raw("session.create", 0, 1000))
    assert out and out[0].type == "session.created", out
    assert p.machine.state == State.READY
    return p

class TestEnvelope(unittest.TestCase):
    def test_missing_field_nonfatal_session_survives(self):
        p = SessionPeer("brain")
        bad = raw("ping", 0, 1000); del bad["corr"]
        out = p.receive(bad)
        self.assertEqual(out[0].type, "error")
        self.assertEqual(out[0].body["code"], "missing_field")
        self.assertFalse(out[0].body["fatal"])
        out2 = p.receive(raw("session.create", 0, 1000))
        self.assertEqual(out2[0].type, "session.created")
        self.assertEqual(p.machine.state, State.READY)
    def test_seq_regression_nonfatal(self):
        p = hello_peer()
        p.receive(raw("ping", 1, 2000))
        out = p.receive(raw("ping", 1, 3000))
        self.assertEqual(out[0].body["code"], "seq_regression"); self.assertFalse(out[0].body["fatal"])
        out = p.receive(raw("ping", 2, 4000)); self.assertEqual(out[0].type, "pong")
    def test_ts_regression_nonfatal(self):
        p = hello_peer()
        out = p.receive(raw("ping", 1, 500))
        self.assertEqual(out[0].body["code"], "ts_regression"); self.assertFalse(out[0].body["fatal"])
    def test_version_in_path_and_envelope(self):
        self.assertEqual(path_for_version(), "/v1/session")
        self.assertEqual(parse_path_version("/v1/session"), 1)
        self.assertIsNone(parse_path_version("/v9/session")) if False else self.assertEqual(parse_path_version("/v9/session"), 9)
        env, err = validate_envelope(raw("ping", 0, 1)); self.assertIsNone(err); self.assertEqual(env.version, 1)

class TestCommandGate(unittest.TestCase):
    def test_no_command_before_ready_refused_logged(self):
        p = SessionPeer("client")
        out = p.receive(raw("command", 0, 1000, body={"cmd_id": "c1"}))
        self.assertEqual(out[0].body["code"], "not_ready")
        self.assertEqual(p.received_commands, [])
        self.assertTrue(any(e["kind"] == "refused_command" for e in p.journal.entries))
    def test_command_after_ready_ok(self):
        # SF-049 fix wave, defect 4: commands are accepted in LIVE only;
        # READY refuses (SPEC 3.1). The peer walks to LIVE first here.
        p = hello_peer()
        out = p.receive(raw("command", 1, 2000, body={"cmd_id": "c1"}))
        self.assertEqual(out[0].body["code"], "not_ready"); self.assertEqual(p.received_commands, [])
        self.assertTrue(p.machine.transition(State.LIVE, "go live"))
        out = p.receive(raw("command", 2, 3000, body={"cmd_id": "c1"}))
        self.assertEqual(out[0].type, "result"); self.assertTrue(out[0].body["ok"]); self.assertEqual(out[0].body["status"], "ok")

class TestUnknownType(unittest.TestCase):
    def test_invented_type_fail_closed_session_usable(self):
        p = hello_peer()
        out = p.receive(raw("invented.thing", 1, 2000))
        self.assertEqual(out[0].body["code"], "unknown_event"); self.assertFalse(out[0].body["fatal"])
        self.assertTrue(any(e["kind"] == "error" for e in p.journal.entries))
        out = p.receive(raw("ping", 2, 3000)); self.assertEqual(out[0].type, "pong")
        self.assertEqual(p.machine.state, State.READY)

class TestStateSequences(unittest.TestCase):
    def test_both_ends_identical_sequence_and_abrupt_disconnect(self):
        brain, client = hello_peer("brain"), hello_peer("client")
        for p in (brain, client):
            self.assertTrue(p.machine.transition(State.LIVE, "go live"))
        brain.abrupt_disconnect(); client.abrupt_disconnect()
        self.assertEqual(brain.journal.states(), client.journal.states())
        self.assertEqual(brain.journal.states()[-1], "DISCONNECTED")
        # SF-049 fix wave, defect 1: RECOVERING is gone; an abrupt drop
        # runs input-first cleanup through TEARDOWN -> DISCONNECTED and
        # the crash linkage rides the next READY payload.
        self.assertIn("TEARDOWN", brain.journal.states())
        self.assertNotIn("RECOVERING", brain.journal.states())
        self.assertEqual(brain.prev_session_summary["prev_session_id"], brain.session_id)
        self.assertTrue(brain.held_input_released)
    def test_stopped_state_exists_and_is_reachable(self):
        p = hello_peer()
        self.assertTrue(p.machine.transition(State.STOPPED, "hard stop"))
        self.assertTrue(p.machine.transition(State.TEARDOWN, "cleanup"))

class TestVersioning(unittest.TestCase):
    def test_second_version_refused_at_negotiation_no_crash(self):
        p = SessionPeer("brain")
        out = p.receive(raw("session.create", 0, 1000, version=2))
        self.assertEqual(out[0].body["code"], "version_mismatch"); self.assertTrue(out[0].body["fatal"])
        self.assertEqual(p.machine.state, State.DISCONNECTED)
        err = p.negotiate(1, "/v1/session"); self.assertIsNone(err)
        err = p.negotiate(2); self.assertEqual(err.body["code"], "version_mismatch")

class TestHeartbeat(unittest.TestCase):
    def test_heartbeat_loss_halts_and_reconnect_is_fresh(self):
        cfg = Config(heartbeat_interval_s=0.05, heartbeat_missed_limit=3)
        p = SessionPeer("client", config=cfg)
        p.receive(raw("session.create", 0, 1000))
        p.machine.transition(State.LIVE, "go live")
        p.heartbeat.start(1000.0)
        self.assertTrue(p.check_heartbeat(1000.05))
        self.assertFalse(p.check_heartbeat(1001.0))
        self.assertTrue(p.actuation_halted); self.assertTrue(p.held_input_released)
        self.assertEqual(p.machine.state, State.PAUSED_FAULT)
        fresh = SessionPeer("client", config=cfg)
        self.assertNotEqual(fresh.session_id, p.session_id)
        self.assertEqual(fresh.machine.state, State.DISCONNECTED)
        self.assertEqual(fresh.received_commands, [])

class TestResultsAndJournal(unittest.TestCase):
    def test_result_mapping_lossless(self):
        for st in ("ok", "failed", "stale", "rejected", "cancelled"):
            r = make_result("c", st)
            self.assertEqual(r["status"], st); self.assertEqual(r["ok"], st == "ok")
    def test_journal_jsonl_on_disk(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "j.jsonl"
            p = SessionPeer("brain", journal=Journal(path))
            p.receive(raw("session.create", 0, 1000))
            lines = path.read_text().strip().splitlines()
            self.assertTrue(lines)
            kinds = [json.loads(x)["kind"] for x in lines]
            self.assertIn("transition", kinds)

if __name__ == "__main__": unittest.main()
