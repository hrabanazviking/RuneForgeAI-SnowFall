"""SF-036 acceptance battery: onboarding, permissions, indicator.
Headless OS-boundary doubles per SF-020/022; live first-run owed."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal, StateMachine, State
from snowfall.brain.interrupt import InterruptController
from snowfall.client.matrix import COMPOSITORS
from snowfall.client.onboarding import (CAPABILITIES, X11_WARNING, DoctorReport, DryRunIntroduction,
    FirstRunDoctor, HostProbeSnapshot, OnboardingFlow, PermissionWizard, PersistentIndicatorPill, detect_distro_family)

def probe(**kw):
    base = dict(session_type="wayland", portal_present=True, portal_version=2, portal_backend="gnome",
                pipewire_present=True, pipewire_running=True, restore_token_writable=True, secret_service_present=True, distro_family="debian")
    base.update(kw); return HostProbeSnapshot(**base)

def full_wizard(session="wayland"):
    w = PermissionWizard(session_type=session)
    if session == "x11": w.acknowledge_x11_warning()
    w.grant_all(); return w

class Doctor(unittest.TestCase):
    def test_all_good_no_gaps_no_privileged_fix(self):
        r = FirstRunDoctor(probe()).run(); self.assertTrue(r.ok, r.plain_text()); self.assertEqual(r.gaps, [])
        self.assertFalse(r.to_record()["attempted_privileged_fix"])
        for c in r.checks: self.assertFalse(c.attempted_privileged_fix)
    def test_each_gap_plain_language_with_exact_package(self):
        r = FirstRunDoctor(probe(portal_present=False, portal_version=0, portal_backend="", pipewire_present=False, pipewire_running=False, restore_token_writable=False, secret_service_present=False, distro_family="fedora")).run()
        self.assertFalse(r.ok); rec = {c.check_id: c for c in r.checks}
        self.assertEqual(rec["portal_core"].package, "xdg-desktop-portal")
        self.assertEqual(rec["pipewire"].package, "pipewire")
        self.assertEqual(rec["restore_token_storage"].package, "gnome-keyring")
        self.assertTrue(rec["portal_backend_gtk"].package.startswith("xdg-desktop-portal"))
        for c in r.gaps: self.assertTrue(c.plain); self.assertTrue(c.package)
        self.assertIn("will not install it for you", rec["portal_core"].plain)
    def test_distro_family_detection(self):
        self.assertEqual(detect_distro_family("ID=ubuntu"), "debian"); self.assertEqual(detect_distro_family("ID=fedora"), "fedora")
        self.assertEqual(detect_distro_family("ID=arch"), "arch"); self.assertEqual(detect_distro_family("ID=opensuse-tumbleweed"), "suse")
        self.assertEqual(detect_distro_family("ID=plan9"), "unknown")
    def test_unknown_session_type_is_gap(self):
        r = FirstRunDoctor(probe(session_type="unknown")).run(); self.assertFalse(r.ok)

class WizardMatrix(unittest.TestCase):
    def test_full_grants_allow_acting(self):
        d = full_wizard().degradation(); self.assertFalse(d["acting_blocked"]); self.assertIn("drive", d["allowed_modes"])
    def test_deny_capture_blocks_acting(self):
        w = full_wizard(); w.revoke("capture"); d = w.degradation(); self.assertTrue(d["acting_blocked"]); self.assertEqual(d["allowed_modes"], ["dry-run", "guide"])
    def test_deny_input_blocks_acting(self):
        w = full_wizard(); w.revoke("input"); d = w.degradation(); self.assertTrue(d["acting_blocked"])
    def test_deny_microphone_leaves_text(self):
        w = full_wizard(); w.revoke("microphone"); d = w.degradation(); self.assertFalse(d["acting_blocked"]); self.assertTrue(d["text_available"]); self.assertFalse(d["voice_available"])
    def test_deny_accessibility_leaves_vision_only(self):
        w = full_wizard(); w.revoke("accessibility"); d = w.degradation(); self.assertFalse(d["acting_blocked"]); self.assertTrue(d["vision_only"])
    def test_each_capability_separately_revocable(self):
        for cap in CAPABILITIES:
            w = full_wizard(); w.revoke(cap); self.assertFalse(w.grants[cap]); self.assertTrue(all(w.grants[c] for c in CAPABILITIES if c != cap))
    def test_stale_grant_never_continues(self):
        w = full_wizard(); avail = {"capture_path": False, "input_path": True, "mic": True, "ax": True}
        d = w.degradation(avail); self.assertIn("capture", d["stale_grants"]); self.assertFalse(d["effective_grants"]["capture"]); self.assertTrue(d["acting_blocked"])
    def test_x11_all_or_nothing_warning_gates_grant(self):
        w = PermissionWizard(session_type="x11"); self.assertEqual(w.warning_text(), X11_WARNING); self.assertIn("all-or-nothing", X11_WARNING)
        r = w.grant("capture"); self.assertFalse(r["granted"]); self.assertFalse(w.grants["capture"])
        w.acknowledge_x11_warning(); r = w.grant("capture"); self.assertTrue(r["granted"]); self.assertEqual(r["source"], "x11_all_or_nothing")
    def test_wayland_grants_are_portal_sourced(self):
        w = PermissionWizard(); r = w.grant("input"); self.assertEqual(r["source"], "portal")

class FirstRun(unittest.TestCase):
    def flow(self, tmp, pr=None):
        f = OnboardingFlow(tmp, probe=pr or probe()); f.wizard = full_wizard(f.probe.session_type); return f
    def test_fresh_profile_cannot_act_without_intro_and_promotion(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = self.flow(tmp); info = f.begin("client-a", "provider-x"); self.assertTrue(info["intro_required"])
            self.assertFalse(f.can_act()); self.assertFalse(f.enter_acting("drive")); self.assertFalse(f.promote())
            rec = f.run_introduction([{"label": "Editor", "bounds": (0, 0, 100, 50)}])
            self.assertTrue(rec["zero_input"]); self.assertEqual(rec["os_input_events"], 0)
            self.assertFalse(f.enter_acting("drive"))  # intro done, promotion still required
            self.assertTrue(f.promote()); self.assertTrue(f.can_act()); self.assertTrue(f.enter_acting("drive"))
    def test_introduction_zero_input_at_os_stream(self):
        intro = DryRunIntroduction(); rec = intro.run([{"label": "A", "bounds": (1, 2, 30, 40)}, {"label": "B", "bounds": (5, 6, 30, 40)}])
        self.assertEqual(len(intro.stream), 0); self.assertEqual(rec["targets_shown"], 2); self.assertTrue(rec["frames"][0]["stop_button"]["always_available"])
    def test_later_session_skips_only_when_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = self.flow(tmp); f.begin("client-a", "provider-x"); f.run_introduction([{"label": "E", "bounds": (0, 0, 9, 9)}]); self.assertTrue(f.promote())
            f2 = self.flow(tmp); info2 = f2.begin("client-a", "provider-x"); self.assertFalse(info2["intro_required"]); self.assertTrue(f2.can_act())
            f3 = self.flow(tmp); f3.wizard.revoke("microphone"); info3 = f3.begin("client-a", "provider-x"); self.assertTrue(info3["intro_required"])
            f4 = self.flow(tmp); info4 = f4.begin("client-a", "provider-y"); self.assertTrue(info4["intro_required"])
    def test_partial_permission_blocks_promotion_to_acting(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = self.flow(tmp); f.wizard.revoke("input"); f.begin("client-a", "provider-x"); f.run_introduction([{"label": "E", "bounds": (0, 0, 9, 9)}])
            self.assertFalse(f.promote()); self.assertFalse(f.can_act())

class Indicator(unittest.TestCase):
    def pill_with_controller(self):
        j = Journal(); m = StateMachine(j); m.walk_to_ready(); m.transition(State.LIVE, "t")
        ctl = InterruptController(config=Config(), machine=m, journal=j)
        pill = PersistentIndicatorPill(controller=ctl, config=Config()); pill.show("live", "drive", "editor-window"); return pill, ctl
    def test_pill_present_every_desktop_names_mode_target_stop(self):
        pill, ctl = self.pill_with_controller()
        rows = pill.present_on_desktops()
        self.assertEqual([r["desktop"] for r in rows], list(COMPOSITORS))
        for r in rows: self.assertTrue(r["present"]); self.assertEqual(r["mode"], "drive"); self.assertEqual(r["target"], "editor-window"); self.assertTrue(r["stop_present"]); self.assertIn("drive", r["text"])
    def test_pill_non_dismissable_until_teardown(self):
        pill, ctl = self.pill_with_controller(); self.assertFalse(pill.dismiss()); self.assertTrue(pill.visible)
        pill.teardown(); self.assertFalse(pill.visible)
    def test_stop_halts_actuation_within_budget(self):
        pill, ctl = self.pill_with_controller(); self.assertTrue(ctl.actuation_allowed())
        out = pill.stop(); self.assertTrue(out["stopped"]); self.assertTrue(out["within_budget"], out); self.assertTrue(out["actuation_halted"]); self.assertTrue(ctl.stopped); self.assertFalse(ctl.actuation_allowed())
        rep = pill.stop_report(); self.assertEqual(rep["n"], 1); self.assertFalse(rep["p95_reported"]); self.assertNotIn("p95_ms", rep)
    def test_stop_budget_from_config(self):
        cfg = Config(); self.assertEqual(cfg.onboarding_stop_budget_ms, 500.0)
        os.environ["SNOWFALL_ONBOARDING_STOP_BUDGET_MS"] = "250"
        try: self.assertEqual(load_config().onboarding_stop_budget_ms, 250.0)
        finally: os.environ.pop("SNOWFALL_ONBOARDING_STOP_BUDGET_MS", None)

if __name__ == "__main__": unittest.main()
