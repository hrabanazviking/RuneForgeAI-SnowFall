"""SF-038 acceptance battery: fixture app + headless-compositor E2E rig.
Real path only: SF-020 RealClient + SF-003..006 protocol + SF-009
Gatekeeper + SF-021 SeatActuator over the SF-021 fixture app.
Grading is deterministic end-state (files/settings/sqlite) only.
NOT proven: a live/nested compositor session - none attached and no
compositor binary installed on this detached seat; recorded owed."""
import os, sys, tempfile, unittest, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.brain.verification import RunLog
from snowfall.client.e2e_rig import (CONTAINERS_USED, REQUIRED_PATH, E2ERig, FixtureSite,
    FixtureState, grade_checkpoints, probe_compositor)

TASK = {"text": "hello fixture", "checkpoints": [
    {"name": "document_saved", "kind": "file_text", "path": "documents/note.txt", "expected": "hello fixture"},
    {"name": "setting_saved", "kind": "setting", "key": "saved", "expected": True},
    {"name": "db_message", "kind": "db_value", "sql": "SELECT body FROM messages ORDER BY id DESC LIMIT 1", "expected": "hello fixture"},
    {"name": "chat_posted", "kind": "chat_contains", "needle": "hello fixture"}]}

def make_rig(td):
    st = FixtureState(os.path.join(td, "fixture")); st.seed(); st.snapshot()
    log = RunLog(); return E2ERig(st, config=Config(), run_log=log), st, log

class SF038Grading(unittest.TestCase):
    def test_self_grading_wrong_end_state_fails_and_names_checkpoint(self):
        with tempfile.TemporaryDirectory() as td:
            rig, st, _ = make_rig(td)
            rec = rig.run_task(TASK); self.assertTrue(rec["passed"], rec)
            # deliberately wrong end state: corrupt the document, re-grade
            (st.root / "documents" / "note.txt").write_text("wrong text")
            g = grade_checkpoints(st, TASK["checkpoints"])
            self.assertFalse(g["passed"]); self.assertIn("document_saved", g["unmet"])
            named = [r for r in g["failed"] if r["checkpoint"] == "document_saved"][0]
            self.assertEqual(named["actual"], "wrong text"); self.assertEqual(named["expected"], "hello fixture")
    def test_grader_reads_db_and_settings_not_claims(self):
        with tempfile.TemporaryDirectory() as td:
            st = FixtureState(os.path.join(td, "f")); st.seed()
            g = grade_checkpoints(st, TASK["checkpoints"])
            self.assertFalse(g["passed"]); self.assertIn("setting_saved", g["unmet"]); self.assertIn("db_message", g["unmet"])

class SF038Reset(unittest.TestCase):
    def test_reset_second_run_starts_identical_to_first(self):
        with tempfile.TemporaryDirectory() as td:
            rig, st, _ = make_rig(td)
            r1 = rig.run_task(TASK); r2 = rig.run_task(TASK)
            self.assertTrue(r1["passed"], r1); self.assertTrue(r2["passed"], r2)
            self.assertEqual(r1["start_hash"], r2["start_hash"])
            self.assertEqual(r1["end_hash"], r2["end_hash"])
            self.assertEqual(st.db_query("SELECT COUNT(*) FROM messages")[0][0], 1)  # reset, not accumulated

class SF038RealPath(unittest.TestCase):
    def test_real_path_traverses_client_protocol_gate_actuator(self):
        with tempfile.TemporaryDirectory() as td:
            rig, st, log = make_rig(td); rec = rig.run_task(TASK)
            self.assertTrue(rec["counts_as_proof"], rec)
            for part in REQUIRED_PATH: self.assertIn(part, rec["traversed"])
            self.assertEqual(rec["bypassed"], []); self.assertEqual(rec["steps"], ["negotiate", "frame", "snapshot", "gate+actuator"])
            self.assertIn("Save", rec["fixture_read_back"]["clicked"])
            self.assertEqual(log.records[-1]["kind"], "sf038_e2e_run")
    def test_bypassed_gate_is_flagged_and_does_not_count(self):
        with tempfile.TemporaryDirectory() as td:
            rig, st, _ = make_rig(td); rec = rig.run_task(TASK, bypass=("gate",))
            self.assertFalse(rec["counts_as_proof"]); self.assertFalse(rec["passed"])
            self.assertIn("gate", rec["bypassed"]); self.assertNotIn("gate", rec["traversed"])
    def test_bypassed_client_is_flagged_and_does_not_count(self):
        with tempfile.TemporaryDirectory() as td:
            rig, st, _ = make_rig(td); rec = rig.run_task(TASK, bypass=("client",))
            self.assertFalse(rec["counts_as_proof"]); self.assertIn("client", rec["bypassed"])

class SF038SiteAndCompositor(unittest.TestCase):
    def test_fixture_site_served_locally_from_config(self):
        cfg = load_config(); self.assertEqual(cfg.e2e_fixture_host, "localhost")
        site = FixtureSite(host=cfg.e2e_fixture_host, port=cfg.e2e_fixture_port).start()
        try:
            body = urllib.request.urlopen(site.base_url + "/", timeout=5).read().decode()
            self.assertIn("fixture-home-marker", body)
            body2 = urllib.request.urlopen(site.base_url + "/about", timeout=5).read().decode()
            self.assertIn("fixture-about-marker", body2)
        finally: site.stop()
    def test_compositor_probe_honest_no_live_claim(self):
        probe = probe_compositor(env={})
        self.assertFalse(probe["live_proven"]); self.assertFalse(probe["live_session_attached"])
        self.assertIn("still owed", probe["honest_note"])
        self.assertFalse(CONTAINERS_USED)
    def test_no_container_or_ip_literal_in_rig_source(self):
        from pathlib import Path; src = Path(os.path.join(os.path.dirname(__file__), "..", "snowfall", "client", "e2e_rig.py")).read_text().lower()
        for bad in ("docker", "podman", "containerd"):
            self.assertNotIn(bad, src.replace("no containers", "").replace("containers_used", ""))
        import re; self.assertIsNone(re.search(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", src))

if __name__ == "__main__": unittest.main()
