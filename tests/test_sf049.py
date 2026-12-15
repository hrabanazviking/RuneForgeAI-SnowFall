"""SF-049 acceptance battery: v1 release preparation.

Three parts, matching the slice's real scope:
(1) The pre-gate queue (round-34 classification C-172, BLOCKING): the
    SF-002 fix wave - six canonical defects in snowfall/protocol/core.py
    closed against docs/SESSION_STATE_MACHINE.md - and the conformance
    corpus banked under tests/conformance/ grading the shipped modules.
(2) Ruling 7 wiring: predicate_requirements is a config setting -
    default table, journaled revision, parse-fail on bogus entries.
(3) The release itself: manifest contents test, clean-room test, and
    the final smoke test on the exact bundle installed fresh.
Headless fixture proof throughout; live_proven is False everywhere.
"""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from snowfall.config import Config, load_config
from snowfall.protocol.core import (SessionPeer, State, StateMachine, build_transitions)
from snowfall.protocol.requirements import (DEFAULT_PREDICATE_REQUIREMENTS, decide,
                                            requirements_rev, validate_predicate_requirements)
from snowfall import release


def raw(type_, seq, ts, session="sess_49", version=1, body=None):
    return {"version": version, "type": type_, "session_id": session, "seq": seq,
            "ts_mono_ms": ts, "corr": None, "body": body or {}}


class FixWave(unittest.TestCase):
    def test_defect1_no_recovering_and_crash_summary_rides_ready(self):
        self.assertNotIn("RECOVERING", State.__members__)
        p = SessionPeer("brain")
        p.receive(raw("session.create", 0, 1000))
        p.machine.transition(State.LIVE, "go live")
        p.abrupt_disconnect()
        self.assertEqual(p.machine.state, State.DISCONNECTED)
        self.assertEqual(p.journal.states()[-2:], ["TEARDOWN", "DISCONNECTED"])
        out = p.receive(raw("session.create", 1, 2000))
        self.assertEqual(out[0].body["prev_session_summary"]["prev_session_id"], p.session_id)
    def test_defect2_stopped_and_failed_exit_only_via_teardown(self):
        for order in ("takeover_first", "fault_first"):
            t = build_transitions(order)
            self.assertEqual(t[State.STOPPED], frozenset({State.TEARDOWN}))
            self.assertEqual(t[State.FAILED], frozenset({State.TEARDOWN}))
    def test_defect3_setting_driven_lattice_journaled(self):
        m = StateMachine(pause_order="fault_first")
        self.assertTrue(any(e["kind"] == "session_start" and "pause_order=fault_first" in e["detail"]
                            for e in m.journal.entries))
        with self.assertRaises(ValueError):
            StateMachine(pause_order="bogus")
        with self.assertRaises(ValueError):
            build_transitions("bogus")
    def test_defect4_commands_live_only(self):
        p = SessionPeer("brain")
        p.receive(raw("session.create", 0, 1000))
        out = p.receive(raw("command", 1, 2000, body={"cmd_id": "x"}))
        self.assertEqual(out[0].body["code"], "not_ready")
        p.machine.transition(State.LIVE, "go live")
        out = p.receive(raw("command", 2, 3000, body={"cmd_id": "x"}))
        self.assertTrue(out[0].body["ok"])
    def test_defect5_live_stop_returns_to_ready_session_survives(self):
        p = SessionPeer("brain")
        p.receive(raw("session.create", 0, 1000))
        p.machine.transition(State.LIVE, "go live")
        p.receive(raw("live.stop", 1, 2000))
        self.assertEqual(p.machine.state, State.READY)
        out = p.receive(raw("ping", 2, 3000))
        self.assertEqual(out[0].type, "pong")
    def test_defect6_heartbeat_escalates_per_governing_order(self):
        for order, start, expect in (("takeover_first", State.PAUSED_USER, State.PAUSED_FAULT),
                                     ("takeover_first", State.PAUSED_TAKEOVER, State.PAUSED_TAKEOVER),
                                     ("fault_first", State.PAUSED_TAKEOVER, State.PAUSED_FAULT)):
            cfg = Config(heartbeat_interval_s=0.05, heartbeat_missed_limit=3, pause_order=order)
            p = SessionPeer("client", config=cfg)
            p.receive(raw("session.create", 0, 1000))
            p.machine.transition(start, "setup")
            p.heartbeat.start(1000.0)
            self.assertFalse(p.check_heartbeat(1001.0))
            self.assertEqual(p.machine.state, expect, (order, start))
    def test_stopped_honesty_metadata_recorded(self):
        m = StateMachine()
        for nxt in (State.PROBING, State.PERMISSION_CHECK, State.READY, State.STOPPED):
            self.assertTrue(m.transition(nxt, "setup"))
        md = m.stop_metadata
        self.assertEqual(md["commit_outcome"], "no_event_committed")
        self.assertIn(md["cleanup_status"], ("neutral_verified", "session_revoked", "neutrality_unverified"))
        self.assertIsInstance(md["stop_received_ns"], int)
        self.assertTrue(any(e["kind"] == "stopped" for e in m.journal.entries))


class RequirementsWiring(unittest.TestCase):
    def test_default_table_covers_every_class(self):
        norm = validate_predicate_requirements(None)
        self.assertEqual(set(norm), set(DEFAULT_PREDICATE_REQUIREMENTS))
        self.assertEqual(norm["purchase"], ("control-identity", "payee-identity"))
        self.assertEqual(norm["observe"], ())
    def test_bogus_entries_fail_at_parse(self):
        with self.assertRaises(ValueError):
            validate_predicate_requirements({"send": ["nope"]})
        with self.assertRaises(ValueError):
            validate_predicate_requirements({"nope": []})
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "c.toml"
            bad.write_text('[predicate_requirements]\nsend = ["bogus"]\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(bad)
            good = Path(d) / "g.toml"
            good.write_text('[predicate_requirements]\nsend = []\n', encoding="utf-8")
            cfg = load_config(good)
            self.assertEqual(cfg.predicate_requirements["send"], ())
            self.assertEqual(decide("send", {}, cfg.predicate_requirements)["allowed_to_gate"], True)
    def test_refusal_follows_configured_table_and_rev_journaled(self):
        self.assertTrue(decide("send", {"control-identity": "FAIL"})["refused"])
        self.assertFalse(decide("send", {}, {"send": []})["refused"])
        self.assertNotEqual(requirements_rev(None), requirements_rev({"send": []}))
        cfg = load_config(Path(ROOT) / "config.example.toml") if (ROOT / "config.example.toml").exists() else Config()
        self.assertEqual(cfg.predicate_requirements["credentials"], ("field-identity",))


class Corpus(unittest.TestCase):
    def test_corpus_banks_and_grades_shipped_modules(self):
        conf = ROOT / "tests" / "conformance"
        self.assertTrue((conf / "transitions.json").is_file())
        vectors = list((conf / "v1").rglob("*.json"))
        self.assertGreaterEqual(len(vectors), 40)
        runner = conf / "run_conformance.py"
        text = runner.read_text(encoding="utf-8")
        self.assertIn("from snowfall.", text)  # C-078: grades shipped modules
        r = subprocess.run([sys.executable, str(runner), "--cross-check"],
                           capture_output=True, text=True, cwd=str(ROOT), timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("vectors pass", r.stdout)
        self.assertIn("check_table: OK", r.stdout)
        self.assertIn("check_default: OK", r.stdout)


class Release(unittest.TestCase):
    def test_contents_manifest_exact_and_no_user_data(self):
        with tempfile.TemporaryDirectory() as d:
            built = release.build_bundle(ROOT, Path(d) / "bundle")
            self.assertGreater(built["file_count"], 100)
            v = release.verify_bundle(Path(d) / "bundle")
            self.assertTrue(v["ok"], v)
            paths = {f["path"] for f in built["manifest"]["files"]}
            self.assertIn("snowfall/release.py", paths)
            self.assertIn("tests/conformance/transitions.json", paths)
            self.assertFalse(any(p.endswith((".jsonl", ".key", ".pyc")) for p in paths))
            stray = Path(d) / "bundle" / "snowfall" / "stray_journal.jsonl"
            stray.write_text("{}", encoding="utf-8")
            v2 = release.verify_bundle(Path(d) / "bundle")
            self.assertFalse(v2["ok"]); self.assertIn("snowfall/stray_journal.jsonl", v2["extra"])
    def test_cleanroom_check_real_tree_and_planted_copy_fails(self):
        rep = release.cleanroom_check(ROOT)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["build_path_refs"], [])
        with tempfile.TemporaryDirectory() as d:
            fake_study = Path(d) / "study"; fake_study.mkdir()
            (fake_study / "copied.py").write_bytes((ROOT / "snowfall" / "release.py").read_bytes())
            rep2 = release.cleanroom_check(ROOT, study_root=fake_study)
            self.assertFalse(rep2["ok"]); self.assertIn("snowfall/release.py", rep2["copied_files"])
    def test_prepare_release_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            report = release.prepare_release(ROOT, Path(d) / "out", Path(d) / "home")
            self.assertTrue(report["ok"], json.dumps(report, default=str)[:2000])
            self.assertEqual(report["tag"], "v1.0.0")
            self.assertTrue(report["tag_prepared_not_pushed"])
            self.assertEqual(report["outward_steps_performed"], [])
            self.assertFalse(report["live_proven"])
            smoke = report["final_smoke"]
            for leg in ("voice", "background", "drive", "stop"):
                self.assertTrue(smoke["legs"][leg]["ok"], (leg, smoke["legs"][leg]))
            self.assertEqual(smoke["release_gate"]["verdict"], "pass")
            self.assertTrue((Path(d) / "out" / "release-report.md").is_file())


if __name__ == "__main__":
    unittest.main()
