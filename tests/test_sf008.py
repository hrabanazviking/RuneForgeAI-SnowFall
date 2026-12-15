"""SF-008 acceptance battery: brain skeleton lifecycle/tasks/journal/CLI."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from snowfall.brain.session import BrainSessionManager, TEARDOWN_ORDER
from snowfall.protocol.core import State
CAPS = {"capture": "portal", "input": "libei", "ax": True, "mic": True, "displays": 1}
class SF008(unittest.TestCase):
    def mgr(self, td): return BrainSessionManager(state_dir=Path(td)/"state", journal_path=str(Path(td)/"journal.jsonl"))
    def promoted(self, td, provider="local:test"):
        m = self.mgr(td); m.start_session("client1", provider, CAPS); assert m.complete_dry_run(); assert m.promote(); return m
    def test_first_pair_cannot_act_without_dry_run_and_promotion(self):
        with tempfile.TemporaryDirectory() as td:
            m = self.mgr(td); m.start_session("client1", "prov:new", CAPS)
            self.assertEqual(m.state, State.INTRO_DRY_RUN); self.assertFalse(m.can_act()); self.assertFalse(m.enter_live("drive"))
            self.assertFalse(m.promote())  # dry run not completed yet
            self.assertTrue(m.complete_dry_run()); self.assertFalse(m.can_act())
            self.assertTrue(m.promote()); self.assertEqual(m.state, State.READY); self.assertTrue(m.can_act()); self.assertTrue(m.enter_live("drive"))
    def test_repeat_unchanged_pair_skips_intro_changed_cannot(self):
        with tempfile.TemporaryDirectory() as td:
            self.promoted(td)
            m2 = self.mgr(td); m2.start_session("client1", "local:test", CAPS)
            self.assertEqual(m2.state, State.READY); self.assertTrue(m2.can_act())
            caps2 = dict(CAPS); caps2["displays"] = 2
            m3 = self.mgr(td); m3.start_session("client1", "local:test", caps2)
            self.assertEqual(m3.state, State.INTRO_DRY_RUN); self.assertFalse(m3.can_act())
            m4 = self.mgr(td); m4.start_session("client1", "other:prov", CAPS)
            self.assertEqual(m4.state, State.INTRO_DRY_RUN)
    def test_task_carries_commands_confirmations_results(self):
        with tempfile.TemporaryDirectory() as td:
            m = self.promoted(td); t = m.create_task("open the fixture")
            m.add_command(t.task_id, "c1", "click"); m.record_confirmation(t.task_id, "c1", "allow"); m.record_result(t.task_id, "c1", "ok")
            self.assertEqual(t.commands[0]["cmd_id"], "c1"); self.assertEqual(t.confirmations[0]["verdict"], "allow"); self.assertEqual(t.last_completed_action, "c1")
    def test_kill_recovery_summary_no_replay_irreversible_repropose_only(self):
        with tempfile.TemporaryDirectory() as td:
            m = self.promoted(td); t = m.create_task("send the message")
            m.add_command(t.task_id, "c1", "click"); m.record_result(t.task_id, "c1", "ok")
            m.add_command(t.task_id, "c2", "type", irreversible=True)  # send never completed
            prev = m.session_id; del m  # brain killed: no end_session
            m2 = self.mgr(td); s = m2.recovery_summary()
            self.assertIsNotNone(s); self.assertEqual(s.previous_session_id, prev); self.assertEqual(s.task_id, t.task_id); self.assertEqual(s.task_request, "send the message"); self.assertEqual(s.last_completed_action, "c1")
            self.assertEqual([c["cmd_id"] for c in s.uncompleted_irreversible], ["c2"])
            props = m2.repropose_uncompleted(s)
            self.assertEqual(props, [{"cmd_id": "c2", "verb": "type", "status": "reproposed_pending_gate", "requires_gate": True, "replayed": False}])
            m2.start_session("client1", "local:test", CAPS, previous_session_id=s.previous_session_id)
            self.assertEqual(m2.previous_session_id, prev); self.assertEqual(m2.tasks, {})  # nothing replayed
    def test_clean_end_offers_no_recovery(self):
        with tempfile.TemporaryDirectory() as td:
            m = self.promoted(td); m.end_session("done", by="user")
            self.assertIsNone(self.mgr(td).recovery_summary())
    def test_journal_transitions_modes_no_sensitive_material(self):
        with tempfile.TemporaryDirectory() as td:
            m = self.promoted(td); m.enter_live("drive"); m.set_mode("background"); m.create_task("fixture task")
            m.end_session("user finished", by="user")
            text = Path(td, "journal.jsonl").read_text()
            for needle in ("PROBING", "PERMISSION_CHECK", "INTRO_DRY_RUN", "READY", "LIVE", "TEARDOWN", "mode_change", "capabilities"):
                self.assertIn(needle, text)
            for bad in ("PNGDATA", "AUDIODATA", "sk-secret-fixture", "data:image", "data:audio"):
                self.assertNotIn(bad, text)
            # sanitiser: even a caller trying to log such material is redacted
            m.journal.log("note", "data:image/png;base64,PNGDATA")
            self.assertNotIn("PNGDATA", Path(td, "journal.jsonl").read_text())
    def test_teardown_order_and_either_side(self):
        for by in ("user", "client", "brain"):
            with tempfile.TemporaryDirectory() as td:
                m = self.promoted(td); steps = m.end_session(f"ended by {by}", by=by)
                self.assertEqual(steps, list(TEARDOWN_ORDER)); self.assertEqual(steps, ["input", "capture", "microphone", "socket"])
                entries = [json.loads(l) for l in Path(td, "journal.jsonl").read_text().splitlines()]
                got = [e["detail"] for e in entries if e["kind"] == "teardown_step"]
                self.assertEqual(got, ["input", "capture", "microphone", "socket"]); self.assertEqual(m.state, State.DISCONNECTED)
    def test_cli_surface_and_mcp_entry(self):
        root = Path(__file__).resolve().parents[1]
        out = subprocess.run([sys.executable, "-m", "snowfall.cli", "--help"], cwd=root, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0)
        inp = '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"snowfall_propose"}}\n'
        out = subprocess.run([sys.executable, "-m", "snowfall.mcp"], cwd=root, input=inp, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0); lines = [json.loads(l) for l in out.stdout.splitlines()]
        self.assertEqual([t["name"] for t in lines[0]["result"]["tools"]], ["snowfall_status", "snowfall_propose"])
        self.assertIn("Hugr Gate", lines[1]["error"]["message"])
    def test_cli_stop_with_no_brain(self):
        root = Path(__file__).resolve().parents[1]; env = dict(os.environ); env["SNOWFALL_PORT"] = "8799"
        out = subprocess.run([sys.executable, "-m", "snowfall.cli", "stop"], cwd=root, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0); self.assertIn("no brain", out.stdout)
if __name__ == "__main__": unittest.main()
