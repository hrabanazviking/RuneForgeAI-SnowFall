"""SF-068 battery: Mouse mastery (C-199). Real code paths only:
plausible minimum-jerk trajectories with acceleration and settling,
precision landing graded by first-touch hit rate, deliberate hover,
drag paths that hold their object (a lost object is the named
DroppedDragError defect), honesty across DPI / acceleration /
mixed scaling, and speed judged only against SF-061 baselines -
fast and landed, or merely fast. Fixture display backend;
live_proven=False throughout."""
import math, os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.client.mouse import (ACCEL_PROFILES, DisplaySpec, DroppedDragError,
    MemoryMouseBackend, MouseConfig, MouseRefused, MouseService, accel_gain,
    accel_profile_names, fitts_duration_ms, judge_speed, minimum_jerk,
    plan_trajectory, step_lengths)
from snowfall.config import load_config

class FakeClock:
    def __init__(self): self.now = 1000.0; self.sleeps = []
    def __call__(self): return self.now
    def sleep(self, ms): self.sleeps.append(ms); self.now += ms / 1000.0

def make_service(displays=None, elements=None, start=(0.0, 0.0), **cfgkw):
    clock = FakeClock()
    backend = MemoryMouseBackend(displays=displays, elements=elements, start=start)
    svc = MouseService(backend, config=MouseConfig(**cfgkw), clock=clock, sleeper=clock.sleep)
    return svc, backend, clock

class TrajectoryTests(unittest.TestCase):
    def test_minimum_jerk_endpoints_and_symmetry(self):
        self.assertEqual(minimum_jerk(0.0), 0.0); self.assertEqual(minimum_jerk(1.0), 1.0)
        self.assertAlmostEqual(minimum_jerk(0.5), 0.5)
        self.assertAlmostEqual(minimum_jerk(0.25) + minimum_jerk(0.75), 1.0)
    def test_plan_starts_and_ends_exactly(self):
        pts, step = plan_trajectory((10.0, 20.0), (410.0, 320.0), 400.0, 8.0)
        self.assertEqual(pts[0], (10.0, 20.0)); self.assertEqual(pts[-1], (410.0, 320.0))
        self.assertAlmostEqual(step * (len(pts) - 1), 400.0, delta=step)
    def test_velocity_profile_accelerates_and_settles(self):
        pts, _ = plan_trajectory((0.0, 0.0), (800.0, 0.0), 800.0, 8.0, curvature=0.0)
        steps = step_lengths(pts); peak = max(steps)
        self.assertLess(steps[0], 0.25 * peak)   # accelerates out of rest
        self.assertLess(steps[-1], 0.25 * peak)  # settles into the target
        self.assertLessEqual(abs(steps.index(peak) - len(steps) // 2), 1)  # peak at the centre
    def test_settling_steps_shrink_monotonically_at_the_end(self):
        pts, _ = plan_trajectory((0.0, 0.0), (600.0, 300.0), 600.0, 8.0, curvature=0.0)
        steps = step_lengths(pts)
        tail = steps[-5:]
        self.assertTrue(all(a > b for a, b in zip(tail, tail[1:])))
    def test_fitts_law_distance_width_and_zero(self):
        near = fitts_duration_ms(100.0, 20.0, 50.0, 120.0)
        far = fitts_duration_ms(800.0, 20.0, 50.0, 120.0)
        wide = fitts_duration_ms(800.0, 80.0, 50.0, 120.0)
        self.assertLess(near, far); self.assertLess(wide, far)
        self.assertEqual(fitts_duration_ms(0.0, 20.0, 50.0, 120.0), 50.0)

class LandingTests(unittest.TestCase):
    def test_move_lands_exactly_on_flat_display(self):
        svc, backend, _ = make_service()
        r = svc.move_to((400.0, 300.0), target_rect=(390.0, 290.0, 20.0, 20.0))
        self.assertTrue(r.hit, r.reasons); self.assertTrue(r.proven)
        self.assertLessEqual(r.error, svc.config.tolerance_px)
        self.assertEqual(backend.read_back()["pointer"], r.end)
        self.assertFalse(r.live_proven)
    def test_first_touch_is_inside_the_target(self):
        svc, _, _ = make_service()
        r = svc.move_to((400.0, 300.0), target_rect=(380.0, 280.0, 40.0, 40.0))
        self.assertTrue(r.first_touch_hit)
        self.assertTrue(380.0 <= r.first_touch[0] < 420.0 and 280.0 <= r.first_touch[1] < 320.0)
    def test_landing_battery_grades_hit_rates(self):
        svc, _, _ = make_service()
        targets = [((200.0 + 150.0 * i, 200.0 + 100.0 * i), (185.0 + 150.0 * i, 185.0 + 100.0 * i, 30.0, 30.0)) for i in range(4)]
        rep = svc.grade_landings(targets)
        self.assertEqual(rep.hits, 4); self.assertEqual(rep.hit_rate, 1.0)
        self.assertEqual(rep.first_touch_hits, 4); self.assertEqual(rep.first_touch_rate, 1.0)
        self.assertTrue(rep.proven); self.assertFalse(rep.live_proven)
    def test_point_on_no_display_refused(self):
        svc, _, _ = make_service()
        with self.assertRaises(MouseRefused): svc.move_to((5000.0, 300.0))
    def test_non_finite_target_refused(self):
        svc, _, _ = make_service()
        with self.assertRaises(MouseRefused): svc.move_to((float("inf"), 0.0))
    def test_disabled_by_config_refused(self):
        svc, _, _ = make_service(enabled=False)
        with self.assertRaises(MouseRefused): svc.move_to((100.0, 100.0))

class ScalingAndAccelTests(unittest.TestCase):
    def test_display_conversions_round_trip(self):
        d = DisplaySpec(id="hidpi", origin_x=100.0, origin_y=50.0, scale=2.0, dpi=192.0)
        dev = d.to_device(300.0, 250.0); self.assertEqual(dev, (400.0, 400.0))
        self.assertEqual(d.to_logical(*dev), (300.0, 250.0)); self.assertEqual(d.dpi, 192.0)
    def test_scaled_display_device_distance_is_reported_honestly(self):
        svc, _, _ = make_service(displays=(DisplaySpec(scale=2.0, width_pt=960.0, height_pt=540.0),),
                                 start=(10.0, 10.0), curvature=0.0)
        r = svc.move_to((500.0, 300.0))
        self.assertTrue(r.hit, r.reasons)
        self.assertAlmostEqual(r.device_distance, 2.0 * r.logical_distance, places=1)
    def test_mixed_scaling_cross_display_move_lands(self):
        displays = (DisplaySpec(id="main"), DisplaySpec(id="side", origin_x=1920.0, scale=2.0, dpi=192.0))
        svc, backend, _ = make_service(displays=displays, start=(100.0, 100.0))
        r = svc.move_to((2500.0, 500.0))
        self.assertTrue(r.hit, r.reasons); self.assertEqual(r.display_id, "side")
        self.assertEqual(backend.read_back()["display_id"], "side")
        self.assertAlmostEqual(r.end[0], 2500.0, places=6)
    def test_accel_gain_profiles(self):
        self.assertEqual(set(accel_profile_names()), {"flat", "adaptive", "precision"})
        self.assertEqual(accel_gain(5000.0, "flat"), 1.0)
        self.assertEqual(accel_gain(100.0, "adaptive"), 1.0)  # below threshold
        self.assertGreater(accel_gain(2000.0, "adaptive"), 1.5)
        self.assertEqual(accel_gain(100000.0, "adaptive"), ACCEL_PROFILES["adaptive"]["max_gain"])
        with self.assertRaises(MouseRefused): accel_gain(100.0, "warp")
    def test_compensated_accel_move_lands(self):
        svc, _, _ = make_service(displays=(DisplaySpec(accel="adaptive"),), start=(100.0, 500.0))
        r = svc.move_to((1500.0, 500.0), duration_ms=300.0)
        self.assertGreater(r.peak_gain, 1.5)
        self.assertTrue(r.hit, r.reasons); self.assertLessEqual(r.error, svc.config.tolerance_px)
    def test_uncompensated_accel_move_misses_honestly(self):
        svc, _, _ = make_service(displays=(DisplaySpec(accel="adaptive"),), start=(100.0, 500.0),
                                 compensate_accel=False, curvature=0.0)
        r = svc.move_to((1500.0, 500.0), duration_ms=300.0)
        self.assertGreater(r.peak_gain, 1.5)
        self.assertFalse(r.hit); self.assertGreater(r.error, 100.0); self.assertTrue(r.reasons)

class HoverTests(unittest.TestCase):
    RECT = (380.0, 280.0, 40.0, 40.0)
    def test_hover_dwells_on_target_with_no_click(self):
        svc, backend, _ = make_service()
        r = svc.hover((400.0, 300.0), self.RECT, duration_ms=400.0)
        self.assertTrue(r.proven, r.reasons); self.assertTrue(r.stayed)
        self.assertGreater(r.samples, 10); self.assertEqual(r.clicks, 0)
        self.assertEqual(backend.read_back()["clicks"], [])
        self.assertNotIn("press", {e["kind"] for e in backend.events})
    def test_hover_fails_when_pointer_wanders(self):
        clock = FakeClock(); backend = MemoryMouseBackend()
        nudged = []
        def sleeper(ms):
            clock.sleep(ms)
            if not nudged: backend.nudge(500.0, 0.0); nudged.append(True)
        svc = MouseService(backend, config=MouseConfig(), clock=clock, sleeper=sleeper)
        r = svc.hover((400.0, 300.0), self.RECT, duration_ms=400.0)
        self.assertFalse(r.stayed); self.assertFalse(r.proven); self.assertTrue(r.reasons)
    def test_hover_non_positive_duration_refused(self):
        svc, _, _ = make_service()
        with self.assertRaises(MouseRefused): svc.hover((400.0, 300.0), self.RECT, duration_ms=0.0)

class DragTests(unittest.TestCase):
    ELEMENTS = {("main", "card"): (100.0, 100.0, 40.0, 30.0)}
    def test_drag_holds_object_and_lands_it(self):
        svc, backend, _ = make_service(elements=self.ELEMENTS)
        r = svc.drag("card", (600.0, 400.0))
        self.assertTrue(r.proven, r.reasons); self.assertTrue(r.held_throughout)
        self.assertLessEqual(r.error, svc.config.tolerance_px)
        self.assertEqual(backend.read_back()["centres"]["card"], r.end_centre)
        self.assertIsNone(backend.read_back()["held"])
        self.assertIn("press", {e["kind"] for e in backend.events})
        self.assertIn("release", {e["kind"] for e in backend.events})
    def test_dropped_drag_is_named_defect(self):
        svc, backend, _ = make_service(elements=self.ELEMENTS); backend.drop_drags = True
        with self.assertRaises(DroppedDragError): svc.drag("card", (600.0, 400.0))
    def test_drag_unknown_element_refused(self):
        svc, _, _ = make_service(elements=self.ELEMENTS)
        with self.assertRaises(MouseRefused): svc.drag("ghost", (600.0, 400.0))
    def test_drag_object_starts_at_its_centre(self):
        svc, _, _ = make_service(elements=self.ELEMENTS)
        r = svc.drag("card", (300.0, 215.0))
        self.assertEqual(r.start, (120.0, 115.0)); self.assertTrue(r.proven, r.reasons)

class SpeedVerdictTests(unittest.TestCase):
    def test_faster_and_landed_claims_speed(self):
        v = judge_speed(300.0, 400.0, landed=True)
        self.assertEqual(v.delta_pct, 25.0); self.assertIn("speed claimed", v.claim)
    def test_faster_but_missed_is_merely_fast(self):
        v = judge_speed(300.0, 400.0, landed=False)
        self.assertIn("merely fast", v.claim); self.assertNotIn("speed claimed", v.claim)
    def test_slower_claims_nothing_and_baseline_required(self):
        v = judge_speed(500.0, 400.0, landed=True)
        self.assertIn("no speed claim", v.claim)
        with self.assertRaises(MouseRefused): judge_speed(100.0, 0.0, landed=True)
    def test_move_to_carries_speed_verdict(self):
        svc, _, _ = make_service()
        r = svc.move_to((400.0, 300.0), target_rect=(390.0, 290.0, 20.0, 20.0), baseline_ms=100000.0)
        self.assertIsNotNone(r.speed); self.assertTrue(r.speed.landed)
        self.assertIn("speed claimed", r.speed.claim)

class ConfigTests(unittest.TestCase):
    def test_example_toml_carries_mouse_section(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        self.assertTrue(c.mouse_enabled); self.assertEqual(c.mouse_step_ms, 8.0)
        self.assertEqual(c.mouse_default_accel, "flat"); self.assertTrue(c.mouse_compensate_accel)
    def test_env_override(self):
        os.environ["SNOWFALL_MOUSE_STEP_MS"] = "4.0"
        try: c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        finally: del os.environ["SNOWFALL_MOUSE_STEP_MS"]
        self.assertEqual(c.mouse_step_ms, 4.0)
    def test_service_from_global_config(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        svc = MouseService(MemoryMouseBackend(), config=c, clock=FakeClock(), sleeper=FakeClock().sleep)
        self.assertEqual(svc.config.step_ms, 8.0); self.assertEqual(svc.config.fitts_b_ms, 120.0)

if __name__ == "__main__": unittest.main()
