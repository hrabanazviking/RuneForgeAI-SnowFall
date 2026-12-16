"""SF-084 battery: movement awareness and prediction (C-215).
Real code paths: identity held by geometric assignment inside a
configured gate (a far observation starts a NEW track, never a
silent merge); a conflicting supplied tag is a named identity
switch, never absorbed; unseen tracks are named LOST; velocity
and acceleration estimated by least squares against known-motion
fixtures; predictions carry stated confidence AND measured error
(measured when the predicted moment actually arrives);
interception planned against the prediction and graded by hit
rate; config via TOML/env only, bounds fail closed. Fixture
observations; live_proven=False throughout."""
import math, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.motion import MotionConfig, MotionEngine, MotionRefused
from snowfall.config import load_config

def eng(**kw):
    kw.setdefault("gate_distance", 1000.0); kw.setdefault("lost_after_s", 10000.0)
    return MotionEngine(MotionConfig(**kw))
def feed_const(e, tag="ball", n=6, step=0.5):
    for i in range(n):
        t = i * step; e.observe(t, 10.0 * t, 5.0 * t, tag=tag)
    return e

class TrackingTests(unittest.TestCase):
    def test_identity_held_across_observations(self):
        e = feed_const(eng())
        self.assertEqual(len(e.tracks), 1); self.assertEqual(e.state()["active_tracks"], [1])
        r = e.observe(3.0, 30.0, 15.0, tag="ball")
        self.assertEqual((r["track_id"], r["assignment"]), (1, "matched")); self.assertFalse(r["live_proven"])
    def test_two_objects_two_tracks(self):
        e = eng(gate_distance=100.0)
        for i in range(4):
            t = i * 0.5; e.observe(t, 10.0 * t, 0.0, tag="a"); e.observe(t, 500.0 - 10.0 * t, 300.0, tag="b")
        self.assertEqual(len(e.tracks), 2)
        self.assertEqual({tr.tag for tr in e.tracks.values()}, {"a", "b"})
    def test_far_observation_is_new_track_never_merged(self):
        e = feed_const(eng(gate_distance=20.0))
        r = e.observe(3.0, 900.0, 900.0, tag="ball")
        self.assertEqual(r["assignment"], "new"); self.assertEqual(r["track_id"], 2)
    def test_conflicting_tag_is_named_identity_switch(self):
        e = feed_const(eng())
        r = e.observe(3.0, 30.0, 15.0, tag="impostor")
        self.assertEqual(r["assignment"], "matched")
        self.assertEqual(len(r["identity_switches"]), 1)
        self.assertEqual(r["identity_switches"][0]["established_tag"], "ball")
        self.assertEqual(r["tag"], "ball")  # identity kept, conflict named
        self.assertEqual(e.state()["identity_switch_events"], 1)
    def test_lost_track_named_never_silent(self):
        e = eng(lost_after_s=1.0)
        e.observe(0.0, 0.0, 0.0, tag="ghost"); e.observe(0.5, 1.0, 0.0, tag="ghost")
        r = e.observe(5.0, 100.0, 100.0, tag="other")
        self.assertEqual([l["track_id"] for l in r["lost_tracks"]], [1])
        self.assertEqual(e.state()["lost_tracks"], [1])
        out = e.expire(9.0)  # track 2 (last seen t=5) is now named lost too
        self.assertEqual([l["track_id"] for l in out["lost_tracks"]], [2])
        self.assertEqual(e.expire(9.5)["lost_tracks"], [])  # losses are named once, never repeated
    def test_max_tracks_refused(self):
        e = eng(gate_distance=5.0, max_tracks=1)
        e.observe(0.0, 0.0, 0.0)
        with self.assertRaises(MotionRefused): e.observe(0.1, 500.0, 500.0)

class EstimationTests(unittest.TestCase):
    def test_constant_velocity_estimated(self):
        e = feed_const(eng()); est = e.estimate(e.tracks[1])
        self.assertEqual(est["status"], "PASS"); self.assertTrue(est["is_measurement"])
        self.assertAlmostEqual(est["velocity"][0], 10.0, places=3); self.assertAlmostEqual(est["velocity"][1], 5.0, places=3)
        self.assertAlmostEqual(est["acceleration"][0], 0.0, places=3); self.assertLess(est["residual_rms"], 0.01)
    def test_acceleration_estimated(self):
        e = eng()
        for i in range(6):
            t = i * 0.5; e.observe(t, 2.0 * t * t, 3.0 * t, tag="acc")
        est = e.estimate(e.tracks[1])
        self.assertAlmostEqual(est["acceleration"][0], 4.0, places=2)
        self.assertAlmostEqual(est["velocity"][1], 3.0, places=3)
    def test_too_few_samples_insufficient_named(self):
        e = eng(); e.observe(0.0, 0.0, 0.0)
        self.assertEqual(e.estimate(e.tracks[1])["status"], "INSUFFICIENT")
        e.observe(0.5, 1.0, 1.0)
        self.assertEqual(e.estimate(e.tracks[1])["status"], "INSUFFICIENT")  # below min_samples=3, named not hidden

class PredictionTests(unittest.TestCase):
    def test_prediction_carries_confidence_and_lands(self):
        e = feed_const(eng()); p = e.predict(1, 1.0)
        self.assertEqual(p["status"], "PASS"); self.assertGreaterEqual(p["confidence"], 0.5)
        self.assertAlmostEqual(p["position"][0], 35.0, places=3); self.assertAlmostEqual(p["position"][1], 17.5, places=3)
        self.assertIsNone(p["measured_error_mean"])  # nothing measured yet - said so
    def test_measured_error_recorded_when_moment_arrives(self):
        e = feed_const(eng()); e.predict(1, 1.0)
        r = e.observe(3.5, 36.0, 17.5, tag="ball")  # actual is 1.0 off in x
        self.assertEqual(len(r["measured_prediction_errors"]), 1)
        self.assertAlmostEqual(r["measured_prediction_errors"][0], 1.0, places=3)
        p2 = e.predict(1, 1.0)
        self.assertAlmostEqual(p2["measured_error_mean"], 1.0, places=3); self.assertEqual(p2["measured_error_count"], 1)
    def test_accelerating_prediction_uses_acceleration(self):
        e = eng()
        for i in range(6):
            t = i * 0.5; e.observe(t, 2.0 * t * t, 0.0, tag="acc")
        p = e.predict(1, 1.0)  # at t=3.5: x = 2*12.25 = 24.5
        self.assertAlmostEqual(p["position"][0], 24.5, places=2)
    def test_prediction_refusals(self):
        e = feed_const(eng())
        with self.assertRaises(MotionRefused): e.predict(99, 1.0)
        with self.assertRaises(MotionRefused): e.predict(1, 99.0)  # beyond configured horizon
        e2 = eng(); e2.observe(0.0, 0.0, 0.0)
        self.assertEqual(e2.predict(1, 1.0)["status"], "INSUFFICIENT")
    def test_confidence_decays_with_horizon(self):
        e = feed_const(eng())
        near = e.predict(1, 0.5)["confidence"]; far = e.predict(1, 5.0)["confidence"]
        self.assertGreater(near, far)

class InterceptionTests(unittest.TestCase):
    def test_plan_finds_reachable_intercept(self):
        e = feed_const(eng()); plan = e.plan_interception(1, (0.0, 0.0), speed=50.0, hit_radius=5.0)
        self.assertEqual(plan["status"], "PASS"); self.assertGreater(plan["eta_s"], 0)
        # aim is where the target WILL be: ahead of its last position (25, 12.5)
        self.assertGreater(plan["aim"][0], 25.0)
    def test_plan_names_no_intercept(self):
        e = feed_const(eng())
        plan = e.plan_interception(1, (10000.0, 10000.0), speed=1.0, hit_radius=1.0)
        self.assertEqual(plan["status"], "NO_INTERCEPT"); self.assertTrue(plan["reason"])
        with self.assertRaises(MotionRefused): e.plan_interception(1, (0, 0), speed=0.0)
    def test_grading_by_hit_rate(self):
        e = eng()
        g = e.grade_interceptions([
            {"aim": [10.0, 10.0], "actual": [11.0, 10.0], "hit_radius": 5.0},
            {"aim": [0.0, 0.0], "actual": [30.0, 0.0], "hit_radius": 5.0},
            {"aim": [5.0, 5.0], "actual": [5.0, 5.0], "hit_radius": 5.0}])
        self.assertEqual(g["hits"], 2); self.assertAlmostEqual(g["hit_rate"], 2 / 3, places=5)
        self.assertEqual([a["hit"] for a in g["attempts"]], [True, False, True])
        with self.assertRaises(MotionRefused): e.grade_interceptions([])
    def test_end_to_end_intercept_grades_hit(self):
        e = feed_const(eng()); plan = e.plan_interception(1, (0.0, 0.0), speed=50.0, hit_radius=5.0)
        eta = plan["eta_s"]; t = 2.5 + eta  # last observation was t=2.5
        actual = [10.0 * t, 5.0 * t]
        g = e.grade_interceptions([{"aim": plan["aim"], "actual": actual, "hit_radius": 5.0}])
        self.assertEqual(g["hit_rate"], 1.0)

class ProofAndConfigTests(unittest.TestCase):
    def test_prove_motion_passes_and_state_honest(self):
        e = eng(); out = e.prove_motion()
        self.assertEqual(out["status"], "PASS"); self.assertEqual(out["gaps"], [])
        st = e.state(); self.assertFalse(st["live_proven"]); self.assertEqual(st["mechanism"], "motion")
    def test_disabled_refused(self):
        e = MotionEngine(MotionConfig(enabled=False))
        with self.assertRaises(MotionRefused): e.observe(0.0, 0.0, 0.0)
    def test_config_toml_env_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"; p.write_text("[motion]\ngate_distance = 25.0\nmin_samples = 4\n")
            cfg = load_config(p); self.assertEqual(cfg.motion_gate_distance, 25.0); self.assertEqual(cfg.motion_min_samples, 4)
            os.environ["SNOWFALL_MOTION_GATE_DISTANCE"] = "30.0"
            try: self.assertEqual(load_config(p).motion_gate_distance, 30.0)
            finally: del os.environ["SNOWFALL_MOTION_GATE_DISTANCE"]
            p.write_text("[motion]\nmax_horizon_s = -1.0\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[motion]\nmin_confidence = 1.5\n")
            with self.assertRaises(ValueError): load_config(p)
    def test_engine_from_full_config(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"; p.write_text("[motion]\ngate_distance = 42.0\n")
            e = MotionEngine(load_config(p)); self.assertEqual(e.config.gate_distance, 42.0)

if __name__ == "__main__": unittest.main()
