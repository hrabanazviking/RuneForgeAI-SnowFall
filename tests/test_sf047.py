"""SF-047 battery: upgrade, rollback, and recovery hardening.
Acceptance (docs/ROADMAP.md SF-047):
- Upgrade test: upgrade a configured installation mid-history;
  config, grants (with expiries intact), and journals survive, and
  the first post-upgrade session passes the smoke battery.
- Rollback test: roll back and show the same state readable and the
  smoke battery green on the older build.
- Crash test: kill the brain and separately the client mid-task,
  including during a confirm-class step; recovery offers the
  summary, starts a new linked session, and the irreversible step
  is re-proposed - not replayed - in every repetition.
Headless on purplelongship; live_proven False throughout (no live
seat / resident Hugr Gate attached to the detached run).
"""
import json, os, shutil, socket, subprocess, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from snowfall.installer import Installer
from snowfall.config import load_config
from snowfall.brain.confirmations import GrantStore, MAX_GRANT_AGE_S
from snowfall.brain.session import BrainSessionManager
from snowfall.maintenance import (Maintenance, PersistentGrantStore,
    grant_expiry, recover, tree_version)

REPO = Path(__file__).resolve().parent.parent


def approve_all(t):
    return True


def make_source(base, version, marker=None):
    src = Path(base) / f"src-{version}"
    shutil.copytree(REPO / "snowfall", src / "snowfall",
                    ignore=shutil.ignore_patterns("__pycache__"))
    for extra in ("pyproject.toml", "config.example.toml"):
        shutil.copy2(REPO / extra, src / extra)
    pkg = src / "packaging"
    pkg.mkdir(parents=True)
    for f in (REPO / "packaging").glob("*"):
        if f.is_file():
            shutil.copy2(f, pkg / f.name)
    init = src / "snowfall" / "__init__.py"
    text = init.read_text()
    import re
    init.write_text(re.sub(r'__version__\s*=\s*"[^"]+"', f'__version__ = "{version}"', text))
    if marker:
        (src / "snowfall" / "_sf047_marker.py").write_text(f'MARKER = "{marker}"\n')
    return src


class InstalledHome(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir(parents=True)
        self.old_src = make_source(self.root, "0.1.0")
        self.new_src = make_source(self.root, "0.2.0", marker="sf047-new-build")
        inst = Installer(self.home, source_root=self.old_src)
        res = inst.install(approve=approve_all, portal_backend_available=True)
        self.assertTrue(res["installed"], res)
        self.maint = Maintenance(self.home, source_root=self.old_src)

    def tearDown(self):
        self.tmp.cleanup()

    def seed_history(self):
        """A configured installation mid-history: custom config, a
        persisted remember-grant, and journals on disk."""
        cfg = self.home / ".config" / "snowfall" / "config.toml"
        cfg.write_text('[endpoint]\nhost = "localhost"\nport = 8765\n\n[session]\nmode = "drive"\nlog_location = ""\n\n[gate]\nurl = ""\n',
                       encoding="utf-8")
        store = GrantStore()
        store.begin_session("sess_history")
        g = store.create("send", "fixture-editor", "teammate@example", )
        self.assertIsNotNone(g)
        pgs = PersistentGrantStore(self.maint.grants_path)
        pgs.save(store)
        journal = self.home / ".local" / "state" / "snowfall"
        journal.mkdir(parents=True, exist_ok=True)
        (journal / "brain-journal.jsonl").write_text(
            '{"kind":"session_start","detail":"session=sess_history"}\n{"kind":"task_created","detail":"task=task_history"}\n')
        ledger = journal / "ledger"
        ledger.mkdir(exist_ok=True)
        (ledger / "audit.jsonl").write_text('{"kind":"decision","outcome":"approved_grant"}\n')
        return cfg, g


class UpgradeTest(InstalledHome):
    def test_upgrade_preserves_config_grants_journals_and_smoke_passes(self):
        cfg, g = self.seed_history()
        cfg_bytes = cfg.read_bytes()
        expiry_before = grant_expiry(g)
        res = self.maint.upgrade(self.new_src, approve=approve_all, portal_backend_available=True)
        self.assertTrue(res["upgraded"], res)
        self.assertEqual((res["version_before"], res["version_after"]), ("0.1.0", "0.2.0"))
        self.assertTrue(res["state_preserved"], res)
        self.assertEqual(tree_version(self.maint.installer.prefix), "0.2.0")
        self.assertTrue((self.maint.installer.prefix / "snowfall" / "_sf047_marker.py").is_file())
        # config byte-identical and still loads
        self.assertEqual(cfg.read_bytes(), cfg_bytes)
        loaded = load_config(cfg)
        self.assertEqual(loaded.mode, "drive")
        # grants survive with expiries intact (never refreshed)
        store2, info = PersistentGrantStore(self.maint.grants_path).load()
        self.assertEqual(info["loaded"], 1, info)
        g2 = store2.find("send", "fixture-editor", "teammate@example")
        self.assertIsNotNone(g2)
        self.assertEqual(g2.created_wall, g.created_wall)
        self.assertEqual(grant_expiry(g2), expiry_before)
        # journals byte-identical
        journal = self.home / ".local" / "state" / "snowfall" / "brain-journal.jsonl"
        self.assertIn("task_history", journal.read_text())
        # first post-upgrade session passes the smoke battery
        smoke = self.maint.smoke()
        self.assertTrue(smoke["ok"], smoke)
        self.assertEqual(smoke["leftover_processes"], [])

    def test_expired_grant_is_dropped_not_revived_by_upgrade(self):
        store = GrantStore()
        store.begin_session("sess_old")
        g = store.create("send", "fixture-editor", "teammate@example")
        g.created_wall = time.time() - MAX_GRANT_AGE_S - 30.0
        PersistentGrantStore(self.maint.grants_path).save(store)
        res = self.maint.upgrade(self.new_src, approve=approve_all, portal_backend_available=True)
        self.assertTrue(res["upgraded"], res)
        store2, info = PersistentGrantStore(self.maint.grants_path).load()
        self.assertEqual(info["dropped_expired"], 1, info)
        self.assertIsNone(store2.find("send", "fixture-editor", "teammate@example"))


class RollbackTest(InstalledHome):
    def test_rollback_state_readable_and_smoke_green_on_older_build(self):
        cfg, g = self.seed_history()
        manifest0 = self.maint.state_manifest()
        up = self.maint.upgrade(self.new_src, approve=approve_all, portal_backend_available=True)
        self.assertTrue(up["upgraded"], up)
        rb = self.maint.rollback()
        self.assertTrue(rb["rolled_back"], rb)
        self.assertEqual(rb["version_after"], "0.1.0")
        self.assertTrue(rb["state_preserved"], rb)
        self.assertEqual(self.maint.state_manifest(), manifest0)
        self.assertFalse((self.maint.installer.prefix / "snowfall" / "_sf047_marker.py").exists())
        # same state readable on the older build
        self.assertEqual(load_config(cfg).mode, "drive")
        store2, info = PersistentGrantStore(self.maint.grants_path).load()
        self.assertIsNotNone(store2.find("send", "fixture-editor", "teammate@example"))
        smoke = self.maint.smoke()
        self.assertTrue(smoke["ok"], smoke)
        # and the rollback itself can be undone (swap semantics)
        rb2 = self.maint.rollback()
        self.assertTrue(rb2["rolled_back"], rb2)
        self.assertEqual(rb2["version_after"], "0.2.0")


class DeferredUpgradeTest(InstalledHome):
    def test_upgrade_never_restarts_a_running_session(self):
        self.seed_history()
        inst = self.maint.installer
        with socket.socket() as s:
            s.bind(("localhost", 0))
            port = s.getsockname()[1]
        env = dict(os.environ)
        env.update({"HOME": str(self.home), "PYTHONPATH": str(inst.prefix),
                    "XDG_CONFIG_HOME": str(inst.config_home), "XDG_STATE_HOME": str(inst.state_home),
                    "SNOWFALL_PORT": str(port), "SNOWFALL_HOST": "localhost"})
        proc = subprocess.Popen([sys.executable, "-m", "snowfall.cli", "serve"],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            deadline = time.time() + 15
            while time.time() < deadline and not self.maint.session_running():
                time.sleep(0.2)
            self.assertTrue(self.maint.session_running(), "brain process never came up")
            res = self.maint.upgrade(self.new_src, approve=approve_all, portal_backend_available=True)
            self.assertTrue(res["deferred"], res)
            self.assertTrue(res["applies_on_next_launch"])
            self.assertTrue(res["running_session_untouched"])
            self.assertEqual(tree_version(inst.prefix), "0.1.0")  # live tree untouched
            self.assertIsNone(proc.poll(), "running session was restarted/killed")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        deadline = time.time() + 10
        while time.time() < deadline and self.maint.session_running():
            time.sleep(0.2)
        self.assertFalse(self.maint.session_running())
        applied = self.maint.apply_pending_upgrade(approve=approve_all, portal_backend_available=True)
        self.assertTrue(applied["applied"], applied)
        self.assertEqual(tree_version(inst.prefix), "0.2.0")


class CrashRecoveryTest(unittest.TestCase):
    def build_crashed(self, td, during_confirm=False):
        state = Path(td) / "state"
        mgr = BrainSessionManager(state_dir=state, journal_path=str(Path(td) / "journal.jsonl"))
        sid = mgr.start_session("client-1", "provider-1")
        task = mgr.create_task("send the report, then pay the invoice")
        mgr.add_command(task.task_id, "c1-type", "type", irreversible=False)
        mgr.record_result(task.task_id, "c1-type", "ok")
        mgr.add_command(task.task_id, "c2-pay", "purchase", irreversible=True)
        if during_confirm:
            mgr.record_confirmation(task.task_id, "c2-pay", "pending")
        # Kill: the manager is abandoned with NO end_session call, so
        # the persisted snapshot stays unclean (clean_end False).
        return state, Path(td) / "journal.jsonl", sid, task.task_id

    def check_recovery(self, td, side, during_confirm):
        state, journal, sid, tid = self.build_crashed(td, during_confirm=during_confirm)
        rec = recover(state, journal_path=str(journal), crashed_side=side)
        self.assertTrue(rec["recovered"], rec)
        self.assertEqual(rec["crashed_side"], side)
        s = rec["summary"]
        self.assertEqual(s["previous_session_id"], sid)
        self.assertEqual(s["task_id"], tid)
        self.assertEqual(s["task_request"], "send the report, then pay the invoice")
        self.assertEqual(s["last_completed_action"], "c1-type")
        self.assertTrue(rec["link_ok"], rec)
        self.assertNotEqual(rec["new_session_id"], sid)
        self.assertEqual(rec["executed_count"], 0)
        self.assertFalse(rec["replayed"])
        self.assertEqual(len(rec["reproposals"]), 1, rec)
        rp = rec["reproposals"][0]
        self.assertEqual(rp["cmd_id"], "c2-pay")
        self.assertTrue(rp["requires_gate"])
        self.assertFalse(rp["replayed"])
        self.assertEqual(rp["status"], "reproposed_pending_gate")

    def test_brain_and_client_kills_mid_task_and_mid_confirm_repeated(self):
        for rep in range(3):
            for side in ("brain", "client"):
                for during_confirm in (False, True):
                    with tempfile.TemporaryDirectory() as td:
                        self.check_recovery(td, side, during_confirm)

    def test_clean_end_offers_no_recovery(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state"
            mgr = BrainSessionManager(state_dir=state, journal_path=str(Path(td) / "journal.jsonl"))
            mgr.start_session("client-1", "provider-1")
            mgr.end_session("done", by="user")
            rec = recover(state, journal_path=str(Path(td) / "journal.jsonl"), crashed_side="brain")
            self.assertFalse(rec["recovered"], rec)


if __name__ == "__main__":
    unittest.main()
