"""SF-066 battery: WASD and directional mastery (C-197). Real code
paths only: sustained holds as ONE press with proven releases
(stuck key = named StuckKeyError defect), diagonal composition as
one normalised intention, tap-versus-hold discipline enforced by
name, genre shapes as data, per-game bindings discovered only from
exposed maps, and every play graded by the path travelled.
Fixture world backend; live_proven=False throughout."""
import math, os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.client.keyboard import StuckKeyError
from snowfall.client.movement import (GENRE_SHAPES, BindingCatalog,
    MemoryMovementBackend, MoveStep, MovementConfig, MovementProfile,
    MovementRefused, MovementService, classify_press, default_profile,
    shape_names, vector_for)
from snowfall.config import load_config

class FakeClock:
    def __init__(self): self.now = 1000.0; self.sleeps = []
    def __call__(self): return self.now
    def sleep(self, ms): self.sleeps.append(ms); self.now += ms / 1000.0

def make_service(speed=4.0, **cfgkw):
    clock = FakeClock(); backend = MemoryMovementBackend(speed_units_per_s=speed)
    svc = MovementService(backend, config=MovementConfig(**cfgkw),
                          clock=clock, sleeper=clock.sleep)
    return svc, backend, clock

class VectorTests(unittest.TestCase):
    def test_cardinal_vectors(self):
        self.assertEqual(vector_for(("forward",)), (0.0, -1.0))
        self.assertEqual(vector_for(("right",)), (1.0, 0.0))
    def test_diagonal_is_normalised(self):
        vx, vy = vector_for(("forward", "right"))
        self.assertAlmostEqual(math.hypot(vx, vy), 1.0)
        self.assertAlmostEqual(vx, math.sqrt(0.5)); self.assertAlmostEqual(vy, -math.sqrt(0.5))
    def test_opposing_directions_cancel_and_refuse(self):
        with self.assertRaises(MovementRefused): vector_for(("forward", "back"))
    def test_unknown_and_empty_refused(self):
        with self.assertRaises(MovementRefused): vector_for(("north",))
        with self.assertRaises(MovementRefused): vector_for(())
    def test_press_classification(self):
        self.assertEqual(classify_press(200.0, 200.0), "tap")
        self.assertEqual(classify_press(201.0, 200.0), "hold")

class HoldTests(unittest.TestCase):
    def test_hold_is_one_press_and_moves_by_speed(self):
        svc, backend, _ = make_service()
        r = svc.hold("forward", 1000.0)  # 4 u/s * 1 s north
        self.assertTrue(r.proven, r.reasons); self.assertEqual(r.kind, "hold")
        self.assertAlmostEqual(r.end[0], 0.0); self.assertAlmostEqual(r.end[1], -4.0)
        self.assertAlmostEqual(r.distance, 4.0); self.assertAlmostEqual(r.efficiency, 1.0)
        presses = [e for e in backend.events if e["key"] == "W" and e["pressed"]]
        self.assertEqual(len(presses), 1)  # sustained: one press, never a tap train
        self.assertEqual(backend.read_back()["held"], []); self.assertFalse(r.live_proven)
    def test_hold_target_proven_and_unproven(self):
        svc, _, _ = make_service()
        r = svc.hold("right", 500.0, target=(2.0, 0.0), tolerance=0.1)
        self.assertTrue(r.proven, r.reasons); self.assertAlmostEqual(r.target_error, 0.0)
        svc2, _, _ = make_service()
        r2 = svc2.hold("right", 500.0, target=(9.0, 0.0), tolerance=0.1)
        self.assertFalse(r2.proven); self.assertTrue(any("endpoint" in x for x in r2.reasons))
    def test_diagonal_travels_at_cardinal_speed(self):
        svc, _, _ = make_service()
        r = svc.hold(("forward", "right"), 1000.0)
        self.assertAlmostEqual(r.distance, 4.0)  # normalised: no diagonal speed exploit
        self.assertAlmostEqual(r.end[0], -r.end[1])
    def test_diagonal_presses_both_keys_before_any_release(self):
        svc, backend, _ = make_service()
        svc.hold(("forward", "right"), 300.0)
        first_release = next(i for i, e in enumerate(backend.events) if not e["pressed"])
        pressed_keys = {e["key"] for e in backend.events[:first_release] if e["pressed"]}
        self.assertEqual(pressed_keys, {"W", "D"})  # one intention
    def test_stuck_key_is_named_defect(self):
        svc, backend, _ = make_service(); backend.drop_releases = True
        with self.assertRaises(StuckKeyError) as cm: svc.hold("forward", 300.0)
        self.assertIn("W", str(cm.exception))
    def test_max_hold_and_disabled_refused(self):
        svc, _, _ = make_service(max_hold_ms=1000.0)
        with self.assertRaises(MovementRefused): svc.hold("forward", 2000.0)
        svc2, _, _ = make_service(enabled=False)
        with self.assertRaises(MovementRefused): svc2.hold("forward", 300.0)

class TapHoldDisciplineTests(unittest.TestCase):
    def test_tap_moves_a_short_step(self):
        svc, backend, _ = make_service()
        r = svc.tap("left", 100.0)
        self.assertEqual(r.kind, "tap"); self.assertAlmostEqual(r.distance, 0.4)
        self.assertEqual(backend.read_back()["held"], [])
    def test_tap_over_threshold_refused(self):
        svc, _, _ = make_service()
        with self.assertRaises(MovementRefused): svc.tap("left", 500.0)
    def test_hold_at_tap_duration_refused(self):
        svc, _, _ = make_service()
        with self.assertRaises(MovementRefused): svc.hold("left", 100.0)

class BindingTests(unittest.TestCase):
    def test_discovery_only_from_exposed_map(self):
        cat = BindingCatalog()
        self.assertIsNone(cat.profile_for("game-x"))  # nothing exposed, nothing guessed
        added = cat.discover("game-x", {"forward": "I", "back": "K", "left": "J", "right": "L"}, source="game settings")
        self.assertEqual(len(added), 4)
        prof = cat.profile_for("game-x"); self.assertEqual(prof.source, "discovered")
        self.assertEqual(prof.key_for("forward"), "I")
    def test_discovered_profile_drives_movement(self):
        cat = BindingCatalog(); cat.discover("g", {"forward": "Up"})
        svc, backend, _ = make_service()
        svc.set_profile(cat.profile_for("g"))
        svc.hold("forward", 300.0)
        self.assertIn("Up", [e["key"] for e in backend.events])
    def test_conflicting_key_flagged(self):
        cat = BindingCatalog()
        cat.discover("g", {"forward": "W", "back": "W"})
        self.assertTrue(all(e.conflict for e in cat.entries("g")))
    def test_default_profile_is_named_house_default(self):
        p = default_profile(); self.assertEqual(p.source, "house-default")
        self.assertEqual(p.bindings, {"forward": "W", "back": "S", "left": "A", "right": "D"})
    def test_profile_missing_direction_refused(self):
        p = MovementProfile("partial", {"forward": "W"}, "discovered")
        with self.assertRaises(MovementRefused): p.key_for("left")

class ShapeAndSequenceTests(unittest.TestCase):
    def test_circle_strafe_returns_near_origin(self):
        svc, _, _ = make_service()
        r = svc.play_shape("circle_strafe", target=(0.0, 0.0), tolerance=0.35)
        self.assertTrue(r.proven, r.reasons); self.assertEqual(len(r.steps), 8)
        self.assertGreater(r.distance, 7.0); self.assertLess(r.displacement, 0.35)
    def test_shapes_are_named_data(self):
        self.assertEqual(set(shape_names()), {"circle_strafe", "peek", "grid_step", "vehicle_steer"})
        for name, (genre, steps) in GENRE_SHAPES.items(): self.assertTrue(steps)
    def test_unknown_shape_refused(self):
        svc, _, _ = make_service()
        with self.assertRaises(MovementRefused): svc.play_shape("moonwalk")
    def test_sequence_graded_by_path(self):
        svc, _, _ = make_service()
        r = svc.play([MoveStep.of("forward", 500.0, "hold"), MoveStep.of("right", 500.0, "hold")],
                     target=(2.0, -2.0), tolerance=0.1)
        self.assertTrue(r.proven, r.reasons); self.assertAlmostEqual(r.distance, 4.0)
        self.assertAlmostEqual(r.end[0], 2.0); self.assertAlmostEqual(r.end[1], -2.0)
    def test_release_all_clears_held_keys(self):
        svc, backend, clock = make_service()
        backend.bind("W", "forward"); backend.send("W", True, clock())
        self.assertEqual(svc.release_all(), ()); self.assertEqual(backend.read_back()["held"], [])

class ConfigTests(unittest.TestCase):
    def test_example_toml_carries_movement_section(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        self.assertTrue(c.movement_enabled); self.assertEqual(c.movement_tap_max_ms, 200.0)
        self.assertEqual(c.movement_max_hold_ms, 10000.0); self.assertTrue(c.movement_require_release_proof)
    def test_env_override(self):
        os.environ["SNOWFALL_MOVEMENT_TAP_MAX_MS"] = "150"
        try: c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        finally: del os.environ["SNOWFALL_MOVEMENT_TAP_MAX_MS"]
        self.assertEqual(c.movement_tap_max_ms, 150.0)
    def test_service_from_global_config(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        clock = FakeClock(); svc = MovementService(MemoryMovementBackend(), config=c, clock=clock, sleeper=clock.sleep)
        self.assertEqual(svc.config.tap_max_ms, 200.0)

if __name__ == "__main__": unittest.main()
