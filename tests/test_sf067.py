"""SF-067 battery: Virtual game controllers (C-198). Real code paths
only: software-only virtual pads presented as real devices, graded
sticks and analogue triggers, D-pad hats, profiled layouts as data
(Xbox-style / PlayStation-style / generic), physical controllers
triggered virtually through the same lane, Game fast lane, and a
kill switch that centres/releases proven by readback (stuck pad =
named StuckControlError defect). Fixture device backend;
live_proven=False throughout."""
import math, os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.client.gamepad import (LAYOUTS, GamepadConfig, GamepadProfile,
    GamepadRefused, MemoryGamepadBackend, GamepadService, StuckControlError,
    dpad_hat, grade_stick, grade_trigger, layout_names, profile_named)
from snowfall.config import load_config

class FakeClock:
    def __init__(self): self.now = 1000.0
    def __call__(self): return self.now

def make_service(profile="xbox-style", **cfgkw):
    clock = FakeClock(); prof = profile_named(profile)
    backend = MemoryGamepadBackend(prof)
    svc = GamepadService(backend, config=GamepadConfig(**cfgkw), profile=prof, clock=clock)
    return svc, backend, clock

class PresentationTests(unittest.TestCase):
    def test_presented_as_real_device_with_descriptor(self):
        svc, backend, _ = make_service()
        d = svc.present()
        self.assertTrue(backend.presented); self.assertIn("Xbox-style", d["name"])
        self.assertEqual(d["vendor_id"], 0x045E); self.assertIn("A", d["buttons"])
        self.assertEqual(d["hat"], "dpad"); self.assertFalse(svc.state()["live_proven"])
    def test_input_before_present_refused(self):
        svc, _, _ = make_service()
        with self.assertRaises(GamepadRefused): svc.set_stick("left_stick", 0.5, 0.0)
    def test_disabled_by_config_refused(self):
        svc, _, _ = make_service(enabled=False)
        with self.assertRaises(GamepadRefused): svc.present()
    def test_remove_centres_first(self):
        svc, backend, _ = make_service(); svc.present()
        svc.set_stick("left_stick", 1.0, 0.0); svc.press_button("south")
        svc.remove(); self.assertFalse(backend.presented)
        self.assertEqual(backend.state["buttons"], [])

class LayoutTests(unittest.TestCase):
    def test_layouts_are_data_with_three_families(self):
        self.assertEqual(set(layout_names()), {"xbox-style", "playstation-style", "generic"})
        for name, lay in LAYOUTS.items(): self.assertEqual(len(lay["buttons"]), 10)
    def test_same_logical_control_family_labels(self):
        self.assertEqual(profile_named("xbox-style").label_for("south"), "A")
        self.assertEqual(profile_named("playstation-style").label_for("south"), "Cross")
        self.assertEqual(profile_named("playstation-style").label_for("north"), "Triangle")
        self.assertEqual(profile_named("generic").label_for("south"), "B0")
    def test_label_round_trip_and_unknown_refused(self):
        p = profile_named("xbox-style")
        self.assertEqual(p.logical_for("Y"), "north")
        with self.assertRaises(GamepadRefused): p.logical_for("Nope")
        with self.assertRaises(GamepadRefused): profile_named("atari-style")
        with self.assertRaises(GamepadRefused): p.label_for("pinky")
    def test_playstation_profile_press_uses_its_labels(self):
        svc, backend, _ = make_service("playstation-style"); svc.present()
        svc.press_button("east"); self.assertEqual(backend.read_back()["buttons"], ("Circle",))

class StickAndTriggerTests(unittest.TestCase):
    def test_deadzone_swallows_small_deflection(self):
        self.assertEqual(grade_stick(0.05, 0.05), (0.0, 0.0))
        svc, backend, _ = make_service(); svc.present()
        r = svc.set_stick("left_stick", 0.05, 0.0)
        self.assertTrue(r.proven); self.assertEqual(r.actual, (0.0, 0.0))
    def test_full_deflection_and_diagonal_clamped_to_unit_circle(self):
        svc, _, _ = make_service(); svc.present()
        r = svc.set_stick("right_stick", 1.0, 0.0); self.assertAlmostEqual(r.actual[0], 1.0)
        r = svc.set_stick("right_stick", math.sqrt(0.5), math.sqrt(0.5))
        self.assertAlmostEqual(math.hypot(*r.actual), 1.0)  # diagonal = full speed, never sqrt(2)
    def test_over_unit_circle_refused_not_clipped(self):
        svc, _, _ = make_service(); svc.present()
        with self.assertRaises(GamepadRefused): svc.set_stick("left_stick", 1.0, 1.0)
    def test_partial_deflection_is_graded(self):
        svc, _, _ = make_service(); svc.present()
        r = svc.set_stick("left_stick", 0.56, 0.0)  # (0.56-0.12)/(0.88) = 0.5
        self.assertTrue(r.proven, r.reasons); self.assertAlmostEqual(r.actual[0], 0.5, places=6)
        self.assertEqual(r.lane, "game_fast"); self.assertFalse(r.live_proven)
    def test_trigger_analogue_and_range_refused(self):
        svc, backend, _ = make_service(); svc.present()
        r = svc.set_trigger("lt", 0.37); self.assertTrue(r.proven); self.assertAlmostEqual(backend.read_back()["lt"], 0.37)
        with self.assertRaises(GamepadRefused): svc.set_trigger("rt", 1.5)
        with self.assertRaises(GamepadRefused): grade_trigger(-0.1)
    def test_unknown_stick_and_trigger_refused(self):
        svc, _, _ = make_service(); svc.present()
        with self.assertRaises(GamepadRefused): svc.set_stick("middle_stick", 0.0, 0.0)
        with self.assertRaises(GamepadRefused): svc.set_trigger("lz", 0.5)

class ButtonAndDpadTests(unittest.TestCase):
    def test_press_and_release_proven_by_readback(self):
        svc, backend, _ = make_service(); svc.present()
        r = svc.press_button("south"); self.assertTrue(r.proven)
        self.assertEqual(backend.read_back()["buttons"], ("A",))
        r = svc.release_button("south"); self.assertTrue(r.proven)
        self.assertEqual(backend.read_back()["buttons"], ())
    def test_stuck_button_is_named_defect(self):
        svc, backend, _ = make_service(); svc.present(); backend.drop_releases = True
        svc.press_button("north")
        with self.assertRaises(StuckControlError): svc.release_button("north")
    def test_dpad_hat_diagonals_and_neutral(self):
        self.assertEqual(dpad_hat(("up", "right")), (1, -1)); self.assertEqual(dpad_hat(()), (0, 0))
        svc, backend, _ = make_service(); svc.present()
        r = svc.set_dpad(("down", "left")); self.assertTrue(r.proven); self.assertEqual(r.actual, (-1, 1))
        r = svc.set_dpad(()); self.assertEqual(r.actual, (0, 0))
    def test_dpad_cancelling_directions_refused(self):
        with self.assertRaises(GamepadRefused): dpad_hat(("up", "down"))
        svc, _, _ = make_service(); svc.present()
        with self.assertRaises(GamepadRefused): svc.set_dpad(("left", "right"))

class FastLaneAndPhysicalTests(unittest.TestCase):
    def test_events_ride_game_fast_lane(self):
        svc, backend, _ = make_service(); svc.present()
        svc.set_stick("left_stick", 0.8, 0.0); svc.press_button("east")
        lanes = {e["lane"] for e in backend.events if e["kind"] in ("stick", "button")}
        self.assertEqual(lanes, {"game_fast"})
    def test_fast_lane_off_is_standard_lane(self):
        svc, backend, _ = make_service(fast_lane=False); svc.present()
        r = svc.set_trigger("rt", 0.5); self.assertEqual(r.lane, "standard")
    def test_physical_controller_triggered_through_same_lane(self):
        svc, backend, _ = make_service(); svc.present()
        results = svc.trigger_physical(logical_button="west", stick="left_stick",
                                        stick_xy=(0.0, -1.0), trigger="rt", trigger_value=0.9)
        self.assertEqual(len(results), 3); self.assertTrue(all(r.proven for r in results))
        self.assertEqual(backend.read_back()["buttons"], ("X",))
        self.assertAlmostEqual(backend.read_back()["rt"], 0.9)
        with self.assertRaises(GamepadRefused): svc.trigger_physical()

class KillSwitchTests(unittest.TestCase):
    def test_kill_switch_centres_and_releases_proven(self):
        svc, backend, _ = make_service(); svc.present()
        svc.set_stick("left_stick", 1.0, 0.0); svc.set_stick("right_stick", 0.0, 1.0)
        svc.set_trigger("lt", 1.0); svc.press_button("rb"); svc.set_dpad(("up",))
        state = svc.kill_switch()
        self.assertEqual(state["left_stick"], (0.0, 0.0)); self.assertEqual(state["right_stick"], (0.0, 0.0))
        self.assertEqual(state["lt"], 0.0); self.assertEqual(state["buttons"], ()); self.assertEqual(state["dpad"], (0, 0))
    def test_kill_switch_stuck_pad_is_named_defect(self):
        svc, backend, _ = make_service(); svc.present(); backend.drop_centring = True
        svc.set_stick("left_stick", 1.0, 0.0)
        with self.assertRaises(StuckControlError): svc.kill_switch()
    def test_kill_switch_on_unpresented_pad_is_neutral(self):
        svc, _, _ = make_service()
        self.assertEqual(svc.kill_switch()["buttons"], ())

class ConfigTests(unittest.TestCase):
    def test_example_toml_carries_gamepad_section(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        self.assertTrue(c.gamepad_enabled); self.assertEqual(c.gamepad_deadzone, 0.12)
        self.assertEqual(c.gamepad_default_profile, "xbox-style"); self.assertTrue(c.gamepad_fast_lane)
    def test_env_override(self):
        os.environ["SNOWFALL_GAMEPAD_DEADZONE"] = "0.2"
        try: c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        finally: del os.environ["SNOWFALL_GAMEPAD_DEADZONE"]
        self.assertEqual(c.gamepad_deadzone, 0.2)
    def test_service_from_global_config(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        svc = GamepadService(MemoryGamepadBackend(), config=c, clock=FakeClock())
        self.assertEqual(svc.config.deadzone, 0.12); self.assertEqual(svc.profile.name, "xbox-style")

if __name__ == "__main__": unittest.main()
