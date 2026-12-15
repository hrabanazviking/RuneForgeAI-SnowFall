"""SF-025 acceptance battery: compositor/display matrix, X11 parity,
packaging. Real machinery: SF-005 AxSnapshotter (latency measured),
SF-003-style degradation in the matrix, real filesystem install/
uninstall over a fixture clean-account root. Live compositor proof is
honestly recorded not_run_live - never fabricated."""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import load_config
from snowfall.protocol.ax import AXNode, AxSnapshotter
from snowfall.client.matrix import (APP_ID, COMPOSITORS, CAPABILITIES, DESKTOP_FILENAME, DiscrepancyRecord,
    FamilyAudit, Monitor, MonitorLayout, PackageInstaller, TestMatrix, X11Session, X11_WARNING,
    assess_guesses, background_session_start_report, desktop_file_content, seed_headless_matrix,
    unknown_regression, validate_desktop_file, measure_ax_latency)

def audits(unknown_qt=3):
    return [FamilyAudit("gtk", 100, 98, 1, ()), FamilyAudit("qt", 100, 80, unknown_qt, ("set slider value",)),
            FamilyAudit("chromium", 100, 70, 9, ("activate canvas control",)), FamilyAudit("firefox", 100, 85, 4, ("set selection in editor",)),
            FamilyAudit("electron", 100, 60, 12, ("activate custom widget",))]

def tree(i=0):
    kids = tuple(AXNode(role="button", name=f"b{j}", actions=("activate",)) for j in range(30))
    return AXNode(role="window", name="root", children=kids)

class SF025Matrix(unittest.TestCase):
    def test_every_wave4_capability_recorded_per_compositor(self):
        m = seed_headless_matrix(); self.assertEqual(m.missing(), [])
        for comp in COMPOSITORS:
            for cap in CAPABILITIES:
                st = m.capability_status(comp, cap)
                self.assertTrue(st["fixture_proven"], st); self.assertFalse(st["live_proven"], st)
    def test_failed_capability_unavailable_and_degrades_sf003_not_claimed(self):
        m = TestMatrix(); m.record("sway", "capture", "SF-020.capture", "fail", evidence="headless: fixture failure injected")
        st = m.capability_status("sway", "capture")
        self.assertEqual(st["status"], "unavailable"); self.assertFalse(st["claimed"]); self.assertIn("sf003_degrade", st["degradation"]); self.assertEqual(st["allowed_modes"], ["guide", "dry-run"])
        self.assertEqual(m.capability_status("gnome", "capture")["status"], "unavailable")  # unrecorded = unavailable, not claimed
    def test_pass_requires_live_or_headless_tagged_evidence(self):
        m = TestMatrix()
        with self.assertRaises(ValueError): m.record("gnome", "capture", "t", "pass", evidence="it worked")
    def test_disappearing_monitor_and_mixed_scaling(self):
        lay = MonitorLayout([Monitor("main", 0, 0, 1920, 1080, 1.0, True), Monitor("side", 1920, 0, 1280, 1024, 1.5)])
        self.assertTrue(lay.to_record()["mixed_scaling"])
        lay.overlay_monitor = "side"; r = lay.remove_monitor("side")
        self.assertTrue(r["ok"]); self.assertEqual(r["overlay_relocated_to"], "main")
        r2 = lay.remove_monitor("main"); self.assertEqual(r2["degraded"], "no_displays_capture_unavailable")

class SF025Audit(unittest.TestCase):
    def test_audit_published_and_background_report_matches(self):
        a = audits(); published = [x.to_record() for x in a]; report = background_session_start_report(a)
        self.assertEqual(report["families"], published)
        self.assertIn("qt", report["partial_families"]); self.assertEqual(report["affected_steps"]["qt"], ["set slider value"])
        self.assertEqual(report["total_unknown"], 1 + 3 + 9 + 4 + 12)
        for row in published: self.assertIn("enablement", row); self.assertIn("unknown_count", row)
    def test_growing_unknown_is_coverage_regression(self):
        self.assertFalse(unknown_regression(audits(), audits())["any_regression"])
        reg = unknown_regression(audits(), audits(unknown_qt=8))
        self.assertTrue(reg["any_regression"]); self.assertTrue(reg["families"]["qt"]["coverage_regression"]); self.assertEqual(reg["families"]["qt"]["grew_by"], 5)
    def test_discrepancy_taxonomy_and_unknown_diagnosis(self):
        d = DiscrepancyRecord("save", "file saved", "dialog still open", "execution", 0.9)
        self.assertEqual(d.to_record()["failure_class"], "EXECUTION"); self.assertFalse(d.diagnosis_uncertain)
        low = DiscrepancyRecord("save", "x", "y", "execution", 0.2)
        self.assertEqual(low.failure_class, "UNKNOWN"); self.assertTrue(low.diagnosis_uncertain)
        bogus = DiscrepancyRecord("save", "x", "y", "vibes", 0.99)
        self.assertEqual(bogus.failure_class, "UNKNOWN")

class SF025Measurement(unittest.TestCase):
    def test_ax_latency_measured_headlessly_guesses_labelled(self):
        meas = measure_ax_latency(AxSnapshotter(), lambda i: tree(i), iterations=15)
        self.assertEqual(meas["samples"], 15); self.assertFalse(meas["live"]); self.assertGreater(meas["max_ms"], 0)
        a = assess_guesses(meas); self.assertEqual(a["snapshot_age_bound_ms"], 2000.0); self.assertEqual(a["element_cap"], 150)
        self.assertFalse(a["live_validated"]); self.assertIn("guess", a["snapshot_age_bound_status"])
    def test_config_matrix_section(self):
        cfg = load_config(); self.assertEqual(cfg.matrix_snapshot_age_guess_ms, 2000.0); self.assertFalse(cfg.matrix_privileged_input_reader)

class SF025X11(unittest.TestCase):
    def test_warning_before_first_acting_session(self):
        s = X11Session(); r = s.begin_acting(); self.assertFalse(r["ok"]); self.assertIn("warning_not_shown", r["reason"])
        w = s.show_warning(); self.assertTrue(w["all_or_nothing"]); self.assertIn("ALL-OR-NOTHING", w["text"])
        self.assertTrue(s.begin_acting()["ok"])
    def test_x11_acceptance_with_fallbacks(self):
        s = X11Session(); out = s.run_acceptance({"capture": True, "input": True, "overlay_placement": True, "kill_switch": True})
        self.assertTrue(out["warning_shown_before_acting"])
        for cap, row in out["results"].items(): self.assertEqual(row["status"], "pass", row); self.assertTrue(row["fallback"])
        self.assertEqual(out["fallbacks"]["input"], "x11_xtest")

class SF025Packaging(unittest.TestCase):
    def test_desktop_file_reverse_dns_and_no_startup(self):
        v = validate_desktop_file(desktop_file_content()); self.assertTrue(v["ok"], v); self.assertEqual(v["filename"], DESKTOP_FILENAME); self.assertEqual(APP_ID, "ai.runeforge.SnowFall")
        import pathlib; on_disk = pathlib.Path(__file__).resolve().parent.parent / "packaging" / DESKTOP_FILENAME
        self.assertEqual(on_disk.read_text(), desktop_file_content())
    def test_clean_install_no_service_no_autostart_consents_explicit(self):
        with tempfile.TemporaryDirectory() as td:
            inst = PackageInstaller(td); r = inst.install(consents={})
            self.assertEqual(r["startup_mode"], "on_demand_only")
            self.assertFalse(r["consents"]["privileged_input_reader"]["consented"]); self.assertFalse(r["consents"]["privileged_input_reader"]["explicit"])
            audit = inst.audit_clean_install(); self.assertTrue(audit["clean"], audit)
            r2 = PackageInstaller(td).install(consents={"privileged_input_reader": True})
            self.assertTrue(r2["consents"]["privileged_input_reader"]["consented"]); self.assertTrue(r2["consents"]["privileged_input_reader"]["explicit"])
    def test_uninstall_removes_app_desktop_keeps_user_data(self):
        with tempfile.TemporaryDirectory() as td:
            inst = PackageInstaller(td); inst.install()
            from pathlib import Path
            cfg = Path(td)/".config/snowfall/config.toml"; cfg.write_text("mode='dry-run'")
            st = Path(td)/".local/state/snowfall"; st.mkdir(parents=True); (st/"journal.log").write_text("j"); (st/"audit.log").write_text("a")
            out = inst.uninstall(); self.assertEqual(len(out["kept_user_data"]), 3); self.assertFalse(out["purged"])
            self.assertFalse((Path(td)/".local/share/applications"/DESKTOP_FILENAME).exists())
            self.assertTrue(cfg.exists()); self.assertTrue((st/"audit.log").exists())
            out2 = inst.uninstall(purge_user_data=True); self.assertTrue(out2["purged"]); self.assertFalse(cfg.exists())

if __name__ == "__main__": unittest.main()
