"""SF-060 battery: motor patterns (C-191).
Named, parameterised, timing-shaped patterns; locomotion distinct
from articulation; graded by outcome against Game-profile budgets;
practiced under SF-059 containment discipline. The world is the
named ModelWorld kinematic model - no live game is claimed."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from snowfall.brain.motor_patterns import (ARTICULATION, LOCOMOTION, PRACTICED,
    ModelWorld, MotorConfig, MotorLibrary, MotorPattern, MotorRefused,
    MotorRunner, Segment, expand_pattern)
from snowfall.config import load_config

class LibraryTests(unittest.TestCase):
    def test_builtin_library_complete_and_split_by_faculty(self):
        lib = MotorLibrary()
        loco = set(lib.names(LOCOMOTION)); artic = set(lib.names(ARTICULATION))
        self.assertEqual(loco, {"turn-to-heading", "strafe-and-track", "camera-sweep", "path-follow"})
        self.assertEqual(artic, {"menu-flick", "drag-with-overshoot-correction", "pointer-settle", "scroll-settle"})
        for n in lib.names(): lib.get(n).validate()
    def test_mixed_faculty_pattern_refused(self):
        bad = MotorPattern(name="bad", faculty=LOCOMOTION, segments=[Segment(kind="drag", duration_ms=100.0)])
        with self.assertRaises(MotorRefused): bad.validate()
        bad2 = MotorPattern(name="bad2", faculty=ARTICULATION, segments=[Segment(kind="turn", duration_ms=100.0)])
        with self.assertRaises(MotorRefused): bad2.validate()
    def test_unknown_pattern_and_duplicate_refused(self):
        lib = MotorLibrary()
        with self.assertRaises(MotorRefused): lib.get("nope")
        with self.assertRaises(MotorRefused): lib.add(lib.get("menu-flick"))
    def test_param_out_of_range_refused_never_clamped(self):
        lib = MotorLibrary(); p = lib.get("turn-to-heading")
        with self.assertRaises(MotorRefused): p.resolve_params({"peak_rate_deg_s": 99999.0})
        with self.assertRaises(MotorRefused): p.resolve_params({"bogus": 1.0})
    def test_store_round_trip_and_version_refusal(self):
        lib = MotorLibrary()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "motor.json"); lib.save(path)
            lib2 = MotorLibrary.load(path)
            self.assertEqual(lib2.names(), lib.names())
            import json; data = json.load(open(path)); data["version"] = 99
            json.dump(data, open(path, "w"))
            with self.assertRaises(MotorRefused): MotorLibrary.load(path)

class TimingShapeTests(unittest.TestCase):
    def test_expansion_is_deterministic(self):
        p = MotorLibrary().get("drag-with-overshoot-correction")
        a = expand_pattern(p); b = expand_pattern(p)
        self.assertEqual(a, b)
    def test_easing_shapes_the_schedule(self):
        p = MotorLibrary().get("menu-flick")
        sched = expand_pattern(p, {"target_x": 100.0, "target_y": 0.0})
        xs = [e["x"] for e in sched["events"]]
        self.assertEqual(xs[-1], 100.0)
        # snap easing: more than half the distance covered in the first third
        self.assertGreater(xs[len(xs) // 3], 50.0)
    def test_overshoot_then_settle_back(self):
        p = MotorLibrary().get("drag-with-overshoot-correction")
        sched = expand_pattern(p); xs = [e["x"] for e in sched["events"]]
        self.assertEqual(max(xs), 220.0); self.assertEqual(xs[-1], 200.0)
    def test_schedule_cadence_within_game_frame(self):
        lib = MotorLibrary(); r = MotorRunner()
        for name in lib.names():
            run = r.run(lib.get(name), ModelWorld())
            self.assertLessEqual(run.max_gap_ms, r.cfg.game_frame_ms * 1.5, name)

class OutcomeGradingTests(unittest.TestCase):
    def test_turn_arrives_and_grades_by_outcome(self):
        lib = MotorLibrary(); r = MotorRunner(); w = ModelWorld()
        run = r.run(lib.get("turn-to-heading"), w, expect={"heading": 90.0})
        self.assertTrue(run.success, run.reasons); self.assertAlmostEqual(w.heading, 90.0, delta=4.0)
        self.assertFalse(run.live_proven)
    def test_all_events_sent_but_world_wrong_fails(self):
        # drag_gain 0.5: every event is applied, the pointer lands at
        # half distance - graded by outcome, the run FAILS.
        lib = MotorLibrary(); r = MotorRunner(); w = ModelWorld(drag_gain=0.5)
        run = r.run(lib.get("drag-with-overshoot-correction"), w, expect={"pointer": (200.0, 0.0)})
        self.assertEqual(w.outcome()["events_applied"], len(expand_pattern(lib.get("drag-with-overshoot-correction"))["events"]))
        self.assertFalse(run.success); self.assertTrue(any("arrival_error" in x for x in run.reasons))
    def test_tracking_graded_on_moving_target(self):
        lib = MotorLibrary(); r = MotorRunner()
        calm = r.run(lib.get("strafe-and-track"), ModelWorld(target_speed=2.0))
        self.assertTrue(calm.success, calm.reasons)
        wild = r.run(lib.get("strafe-and-track"), ModelWorld(target_speed=40.0))
        self.assertFalse(wild.success); self.assertTrue(any("tracking_error" in x for x in wild.reasons))
    def test_path_follow_locomotion_end_state(self):
        lib = MotorLibrary(); w = ModelWorld()
        run = MotorRunner().run(lib.get("path-follow"), w)
        self.assertTrue(run.success, run.reasons)
        self.assertAlmostEqual(w.heading, 30.0, delta=0.5)
        self.assertGreater(w.x, 5.0); self.assertGreater(w.y, 1.0)
    def test_overlong_schedule_refused_by_budget(self):
        p = MotorPattern(name="slow", faculty=LOCOMOTION, segments=[Segment(kind="move", duration_ms=20000.0, params={"speed": 1.0, "side": 0.0})])
        with self.assertRaises(MotorRefused): MotorRunner().run(p, ModelWorld())

class UncontainedRig:
    contained = False; dry_run = False; name = "live-seat"
    def apply(self, ev): pass
    def outcome(self): return {}

class PracticeTests(unittest.TestCase):
    def _rehearse(self, lib, r, changed=False):
        return r.rehearse(lib, "pointer-settle", lambda: ModelWorld(), changed_conditions=changed, expect={"pointer": (80.0, 80.0)})
    def test_rehearsal_refused_without_containment_declaration(self):
        lib = MotorLibrary(); r = MotorRunner()
        with self.assertRaises(MotorRefused):
            r.rehearse(lib, "pointer-settle", lambda: UncontainedRig())
    def test_practiced_standing_earned_only_by_evidence(self):
        lib = MotorLibrary(); r = MotorRunner(); p = lib.get("pointer-settle")
        self._rehearse(lib, r); self._rehearse(lib, r)
        self.assertNotEqual(p.standing, PRACTICED)  # 2 < 3 and no changed-conditions run
        self._rehearse(lib, r, changed=True)
        self.assertEqual(p.standing, PRACTICED)
        self.assertTrue(any(e["event"] == "pattern_practiced" for e in p.events))
    def test_failed_rehearsal_is_data_not_standing(self):
        lib = MotorLibrary(); r = MotorRunner(); p = lib.get("drag-with-overshoot-correction")
        run = r.rehearse(lib, "drag-with-overshoot-correction", lambda: ModelWorld(drag_gain=0.5), expect={"pointer": (200.0, 0.0)})
        self.assertFalse(run.success); self.assertEqual(len(p.runs), 1); self.assertNotEqual(p.standing, PRACTICED)

class RefinementTests(unittest.TestCase):
    def test_refine_folds_error_back_recorded(self):
        lib = MotorLibrary(); r = MotorRunner()
        run = r.run(lib.get("drag-with-overshoot-correction"), ModelWorld(drag_gain=0.5), expect={"pointer": (200.0, 0.0)})
        before = lib.get("drag-with-overshoot-correction").parameters["overshoot"]["default"]
        ev = lib.refine("drag-with-overshoot-correction", run, "overshoot")
        self.assertEqual(ev["before"], before); self.assertNotEqual(ev["after"], before)
        self.assertTrue(any(e["event"] == "pattern_refined" for e in lib.get("drag-with-overshoot-correction").events))
    def test_refine_refused_on_successful_run(self):
        lib = MotorLibrary(); r = MotorRunner()
        run = r.run(lib.get("pointer-settle"), ModelWorld(), expect={"pointer": (80.0, 80.0)})
        self.assertTrue(run.success)
        with self.assertRaises(MotorRefused): lib.refine("pointer-settle", run, "target_x")

class ConfigTests(unittest.TestCase):
    def test_motor_config_from_toml_and_env(self):
        root = Path(__file__).resolve().parents[1]
        cfg = load_config(root / "config.example.toml")
        self.assertEqual(cfg.motor_game_frame_ms, 16.67); self.assertEqual(cfg.motor_practice_rehearsals, 3)
        mc = MotorConfig.from_config(cfg); self.assertEqual(mc.game_frame_ms, 16.67)
    def test_motor_config_bounds_validated(self):
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as f:
            f.write("[motor]\ngame_frame_ms = 0.5\n"); path = f.name
        try:
            with self.assertRaises(ValueError): load_config(Path(path))
        finally: os.unlink(path)

if __name__ == "__main__": unittest.main()
