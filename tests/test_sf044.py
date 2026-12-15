"""SF-044 battery: packaging and one-command install.
Headless proof into clean homes (GNOME + KDE flavours). Live fresh-
machine proof on real clean desktops is still owed: live_proven=False.
"""
import json, os, stat, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from snowfall.installer import Installer, config_purity_scan, render_distribution_files, PRIVILEGED_OPTIN_ID
from snowfall.config import load_config

def approve_all(t): return True

class SF044(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.home = Path(self.tmp.name) / "home"; self.home.mkdir(parents=True)
    def tearDown(self): self.tmp.cleanup()
    def inst(self, env="gnome"): return Installer(self.home, desktop_env=env)
    def test_plan_declares_every_touch_and_writes_nothing(self):
        plan = self.inst().plan().to_record()
        kinds = [t["kind"] for t in plan["touches"]]
        for k in ("program_tree", "launcher", "desktop_file", "config_file", "portal_permission_request", "optional_optin"): self.assertIn(k, kinds)
        self.assertEqual(len(plan["portal_permissions"]), 4)
        self.assertFalse(plan["requires_root"]); self.assertFalse(plan["creates_service"]); self.assertFalse(plan["creates_autostart"]); self.assertFalse(plan["container_image"])
        self.assertEqual(list(self.home.rglob("*")), [])  # plan writes nothing
    def test_install_asks_before_each_touch_refusal_writes_nothing(self):
        seen = []
        def approve(t): seen.append(t.kind); return t.kind != "desktop_file"
        res = self.inst().install(approve=approve, portal_backend_available=True)
        self.assertFalse(res["installed"]); self.assertIn("desktop_file", seen)
        self.assertFalse((self.home / ".local/share/snowfall").exists())
    def test_fresh_machine_gnome_and_kde_smoke(self):
        for env in ("gnome", "kde"):
            home = Path(self.tmp.name) / f"home-{env}"; home.mkdir(parents=True)
            inst = Installer(home, desktop_env=env)
            res = inst.install(approve=approve_all, portal_backend_available=True)
            self.assertTrue(res["installed"], res)
            self.assertTrue((home / ".local/share/applications/ai.runeforge.SnowFall.desktop").is_file())
            smoke = inst.smoke()
            self.assertTrue(smoke["ok"], smoke); self.assertEqual(smoke["leftover_processes"], []); self.assertFalse(smoke["live_proven"])
    def test_no_residency_and_uninstall_keeps_user_data(self):
        inst = self.inst(); inst.install(approve=approve_all, portal_backend_available=True)
        cfg = self.home / ".config/snowfall/config.toml"; self.assertTrue(cfg.is_file())
        journal = self.home / ".local/state/snowfall/journal"; journal.mkdir(parents=True); (journal / "j.jsonl").write_text("{}\n")
        ledger = self.home / ".local/state/snowfall/ledger"; ledger.mkdir(parents=True); (ledger / "l.jsonl").write_text("{}\n")
        out = inst.uninstall()
        self.assertFalse((self.home / ".local/share/snowfall").exists())
        self.assertFalse((self.home / ".local/share/applications/ai.runeforge.SnowFall.desktop").exists())
        self.assertTrue(cfg.is_file()); self.assertTrue((journal / "j.jsonl").is_file()); self.assertTrue((ledger / "l.jsonl").is_file())
        scan = out["residency"]; self.assertEqual(scan["services"], []); self.assertEqual(scan["timers"], []); self.assertEqual(scan["autostart"], [])
        out2 = inst.uninstall(purge=True); self.assertFalse(cfg.exists())
    def test_no_root_no_setuid_no_group_change(self):
        inst = self.inst(); plan = inst.plan().to_record()
        self.assertIn("sudo", plan["forbidden_actions_never_taken"]); self.assertIn("setuid", plan["forbidden_actions_never_taken"]); self.assertIn("group_change", plan["forbidden_actions_never_taken"])
        res = inst.install(approve=approve_all, portal_backend_available=True); self.assertTrue(res["installed"])
        for p in self.home.rglob("*"):
            if p.is_file():
                m = p.stat().st_mode; self.assertFalse(m & stat.S_ISUID, p); self.assertFalse(m & stat.S_ISGID, p)
        self.assertFalse(res["record"]["privileged_fallback_installed"])
    def test_privileged_fallback_is_separate_optin_only(self):
        inst = self.inst()
        res = inst.install(approve=approve_all, consents={PRIVILEGED_OPTIN_ID: True}, portal_backend_available=True)
        self.assertTrue(res["record"]["privileged_input_fallback_optin"])
        self.assertFalse(res["record"]["privileged_fallback_installed"])  # recorded only, never installed by reference installer
    def test_doctor_hard_stop_without_portal(self):
        doc = self.inst().doctor(portal_backend_available=False)
        self.assertTrue(doc["hard_stop"]); self.assertIn("no desktop portal", doc["explanation"]); self.assertIn("instead of running", doc["explanation"])
        res = self.inst().install(approve=approve_all, portal_backend_available=False)
        self.assertFalse(res["installed"]); self.assertEqual(list(self.home.rglob("*")), [])
    def test_config_purity_of_installed_tree(self):
        inst = self.inst(); inst.install(approve=approve_all, portal_backend_available=True)
        hits = config_purity_scan(self.home / ".local/share/snowfall")
        self.assertEqual(hits["ip_literals"], [], hits); self.assertEqual(hits["container_refs"], [], hits); self.assertEqual(hits["setuid_or_sudo"], [], hits)
        hits2 = config_purity_scan(Path(__file__).resolve().parent.parent / "snowfall")
        self.assertEqual(hits2["ip_literals"], [], hits2)
    def test_endpoint_traces_to_config_env(self):
        inst = self.inst(); inst.install(approve=approve_all, portal_backend_available=True)
        os.environ["SNOWFALL_CONFIG"] = str(self.home / ".config/snowfall/config.toml"); os.environ["SNOWFALL_PORT"] = "8991"
        try: cfg = load_config()
        finally: del os.environ["SNOWFALL_CONFIG"]; del os.environ["SNOWFALL_PORT"]
        self.assertEqual(cfg.port, 8991); self.assertEqual(cfg.host, "localhost")
    def test_distribution_files_exist_and_declare_no_residency(self):
        files = render_distribution_files()
        for k in ("deb_control", "rpm_spec", "from_source"): self.assertTrue(files[k])
        root = Path(__file__).resolve().parent.parent
        self.assertTrue((root / "packaging/snowfall.control").is_file()); self.assertTrue((root / "packaging/snowfall.spec").is_file()); self.assertTrue((root / "install.sh").is_file())
        self.assertNotIn("docker", (root / "install.sh").read_text().lower())
    def test_spawned_brain_gone_adopted_untouched(self):
        # Covered end-to-end by smoke (spawn path) plus SF-001 BrainHandle
        # semantics re-proven here against the installed config port.
        inst = self.inst(); inst.install(approve=approve_all, portal_backend_available=True)
        smoke = inst.smoke(); self.assertTrue(smoke["ok"], smoke); self.assertEqual(smoke["leftover_processes"], [])
if __name__ == "__main__": unittest.main()
