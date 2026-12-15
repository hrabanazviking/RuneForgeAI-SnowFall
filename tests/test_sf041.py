"""SF-041 acceptance battery: compositor/display/per-app matrix proof.
Full 80-cell matrix (compositor x capture x input x overlay) settled
by measurement of shipped SF-020/SF-022/SF-025 machinery - proven /
degraded-with-named-behaviour / unsupported, no unsettled cell;
fallback logic frozen from the results; topology test (disappearing
monitor + scaling change pause-and-ask, zero stale actions, resume
only on explicit confirmation); coordinate test (mixed-scaling grid
lands within tolerance on both displays, per-display coordinates in
every frame/action record, verified by fixture read-back).
NOT proven: live sessions on any compositor (live_proven False)."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.client.compositor_matrix import (CAPTURE_PATHS, FROZEN_FALLBACK_VERSION, INPUT_PATHS,
    OVERLAY_PATHS, TopologySession, build_matrix_report, frozen_fallback_logic, measure_overlay_behaviour,
    measure_portal_behaviour, mixed_scaling_displays, probe_live_environment, run_coordinate_grid,
    run_full_battery, run_topology_battery, settle_cell, validate_matrix_report)
from snowfall.client.matrix import COMPOSITORS

class SF041Matrix(unittest.TestCase):
    def test_every_cell_marked_no_unsettled(self):
        r = build_matrix_report(); v = validate_matrix_report(r)
        self.assertTrue(v["ok"], v); self.assertEqual(r["total_cells"], 80)
        self.assertEqual(sum(r["counts"].values()), 80); self.assertFalse(r["live_proven"])
        for c in r["cells"]: self.assertIn(c["status"], ("proven", "degraded", "unsupported"))
    def test_canonical_cells(self):
        r = build_matrix_report()
        canon = {(c["compositor"]): c for c in r["cells"] if c["status"] == "proven"}
        for comp in ("gnome", "kde", "sway", "hyprland"): self.assertIn(comp, canon)
        x11 = [c for c in r["cells"] if c["compositor"] == "x11" and c["capture_path"] == "x11_damage_shm" and c["input_path"] == "x11_xtest" and c["overlay_path"] == "x11_override_redirect"][0]
        self.assertEqual(x11["status"], "degraded"); self.assertIn("all_or_nothing", x11["behaviour"])
    def test_cross_session_paths_unsupported(self):
        self.assertEqual(settle_cell("gnome", "x11_damage_shm", "portal_remote_desktop", "gnome_fallback_window")["status"], "unsupported")
        self.assertEqual(settle_cell("x11", "portal_screencast_pipewire", "x11_xtest", "x11_override_redirect")["status"], "unsupported")
        self.assertEqual(settle_cell("sway", "portal_screencast_pipewire", "portal_remote_desktop", "x11_override_redirect")["status"], "unsupported")
        self.assertEqual(settle_cell("sway", "portal_screencast_pipewire", "portal_remote_desktop", "kde_fallback_window")["status"], "degraded")
    def test_portal_and_overlay_measured_per_compositor(self):
        p = measure_portal_behaviour(); self.assertEqual(p["screencast_version"], 7); self.assertTrue(p["deny_raises_portal_denied"])
        o = measure_overlay_behaviour()
        self.assertEqual(o["gnome"]["strategy"], "gnome-fallback"); self.assertEqual(o["kde"]["strategy"], "kde-fallback")
        self.assertEqual(o["sway"]["strategy"], "layer-shell"); self.assertEqual(o["hyprland"]["strategy"], "layer-shell")
        for comp in COMPOSITORS:
            self.assertTrue(o[comp]["input_transparent"]); self.assertFalse(o[comp]["takes_focus"]); self.assertTrue(o[comp]["excluded_from_capture"])
    def test_fallback_logic_frozen_from_results(self):
        f = frozen_fallback_logic(); self.assertTrue(f["frozen"]); self.assertEqual(f["version"], FROZEN_FALLBACK_VERSION)
        for comp in COMPOSITORS:
            row = f["compositors"][comp]; self.assertIn("pause_and_ask", row["if_unavailable"])
            self.assertEqual(row["allowed_modes_when_unavailable"], ["guide", "dry-run"])
        self.assertEqual(f["compositors"]["gnome"]["canonical_status"], "proven")
        self.assertEqual(f["compositors"]["x11"]["canonical_status"], "degraded")
    def test_stale_coordinate_consequence_weighted_separately(self):
        r = build_matrix_report(); cw = r["consequence_weighted"]["stale_coordinate_click"]
        self.assertEqual(cw["weight"], "high"); self.assertTrue(cw["scored_separately"])

class SF041Topology(unittest.TestCase):
    def test_battery_both_scenarios_pass(self):
        t = run_topology_battery(); self.assertTrue(t["all_passed"], t); self.assertFalse(t["live_proven"])
        for s in t["scenarios"]: self.assertTrue(s["paused"]); self.assertEqual(s["stale_click_delivered"], 0)
    def test_disappearing_monitor_no_old_topology_action(self):
        s = TopologySession(); self.assertEqual(s.click(100, 100).outcome, "executed"); n = len(s.transport.sent)
        s.on_display_removed("right", [s.displays[0]])
        self.assertTrue(s.actuator.paused); self.assertTrue(s.actuator.needs_user)
        stale = s.click(900, 100); self.assertEqual(stale.delivered, 0); self.assertEqual(len(s.transport.sent), n)
    def test_scaling_change_pauses_and_asks(self):
        s = TopologySession(); s.click(900, 100)
        changed = [mixed_scaling_displays()[0], mixed_scaling_displays()[1]]; changed[1].scale = 1.25
        self.assertFalse(s.probe_topology(changed)); self.assertTrue(s.actuator.paused); self.assertEqual(len(s.asked), 1)
    def test_resume_only_on_explicit_confirmation(self):
        s = TopologySession(); s.on_display_removed("right", [s.displays[0]])
        self.assertFalse(s.resume_after_ask(False, [mixed_scaling_displays()[0]])["resumed"]); self.assertTrue(s.actuator.paused)
        self.assertTrue(s.resume_after_ask(True, [mixed_scaling_displays()[0]])["resumed"])
        self.assertEqual(s.click(100, 100).outcome, "executed")

class SF041Coordinates(unittest.TestCase):
    def test_mixed_scaling_grid_within_tolerance_both_displays(self):
        g = run_coordinate_grid(); self.assertTrue(g["all_within_tolerance"], g["per_display"])
        self.assertEqual(g["per_display"]["left"]["scale"], 1.0); self.assertEqual(g["per_display"]["right"]["scale"], 1.5)
        for d in ("left", "right"):
            pd = g["per_display"][d]; self.assertGreater(pd["targets"], 0); self.assertEqual(pd["within_tolerance"], pd["targets"])
        self.assertEqual(len(g["clicked_readback"]), g["total"])
    def test_per_display_coordinates_recorded_every_frame_and_action(self):
        g = run_coordinate_grid()
        for r in g["records"]:
            self.assertIn("scale", r["frame"]); self.assertIn("display", r["frame"])
            self.assertEqual(r["action"]["scale"], r["frame"]["scale"])
            lx, ly = r["action"]["logical"]; px, py = r["action"]["physical"]
            d = [x for x in mixed_scaling_displays() if x.id == r["action"]["display"]][0]
            self.assertEqual((px, py), d.to_physical(lx, ly))
    def test_full_battery_and_live_honesty(self):
        b = run_full_battery(); self.assertTrue(b["all_passed"], b["validation"]); self.assertFalse(b["live_proven"])
        env = probe_live_environment(); self.assertIn("compositor_binaries", env); self.assertFalse(env["live_proven"])

if __name__ == "__main__": unittest.main()
