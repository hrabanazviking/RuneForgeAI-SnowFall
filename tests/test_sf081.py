"""SF-081 battery: the moving image (C-212). Real code paths:
editing grammar carried as techniques; shot size COMPUTED from
subject fraction; coverage graded against a scene's required
shots with missing named; the 180-degree rule computed; the
classic twelve animation principles as keyframe knowledge with
easing and timing computed; cartooning workflows with the onion-
skin ghost stack computed; stop-motion discipline with per-frame
increments and light consistency computed from luminance samples;
knowledge proved entry by entry; config via TOML/env only,
bounds fail closed. Fixture work; live_proven=False."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.moving_image import (ANIMATION_COUNT, ANIMATION_PRINCIPLES, AREAS,
    CARTOONING_WORKFLOWS, COVERAGE, EDITING_GRAMMAR, SHOT_TYPES, SPECIAL_SHOTS, STOP_MOTION,
    MovingImageConfig, MovingImageEngine, MovingImageRefused, duration_for_frames,
    ease_value, frames_for_duration)
from snowfall.config import load_config

def eng(**kw): return MovingImageEngine(MovingImageConfig(**kw))

class EditingTests(unittest.TestCase):
    def test_grammar_carried_with_guidance_and_failures(self):
        self.assertGreaterEqual(len(EDITING_GRAMMAR), 12)
        t = eng().editing_technique("match_on_action")
        self.assertIn("match on action", t["vocabulary"]); self.assertTrue(t["guidance"]); self.assertTrue(t["failure_signs"])
        self.assertTrue(eng().editing_technique("j_cut")); self.assertTrue(eng().editing_technique("l_cut"))
        self.assertTrue(eng().editing_technique("montage")); self.assertTrue(eng().editing_technique("cutaway"))
        with self.assertRaises(MovingImageRefused): eng().editing_technique("swipe")
    def test_axis_rule_computed(self):
        a = eng().axis_check(10, 80)
        self.assertTrue(a["same_side"]); self.assertAlmostEqual(a["separation_deg"], 70.0); self.assertTrue(a["is_measurement"])
        b = eng().axis_check(0, 180)
        self.assertFalse(b["same_side"])
        c = eng().axis_check(350, 10)
        self.assertAlmostEqual(c["separation_deg"], 20.0); self.assertTrue(c["same_side"])

class ShotCoverageTests(unittest.TestCase):
    def test_shot_sizes_classified_from_subject_fraction(self):
        self.assertEqual(eng().classify_shot(0.1)["shot"], "extreme_wide")
        self.assertEqual(eng().classify_shot(0.25)["shot"], "wide")
        self.assertEqual(eng().classify_shot(0.45)["shot"], "full")
        self.assertEqual(eng().classify_shot(0.78)["shot"], "medium")
        self.assertEqual(eng().classify_shot(1.2)["shot"], "close_up")
        self.assertEqual(eng().classify_shot(2.5)["shot"], "extreme_close")
        self.assertTrue(eng().classify_shot(0.78)["is_measurement"])
        with self.assertRaises(MovingImageRefused): eng().classify_shot(0)
    def test_shot_types_and_specials_carried(self):
        self.assertEqual(len(SHOT_TYPES), 8); self.assertGreaterEqual(len(SPECIAL_SHOTS), 5)
        s = eng().shot_type("medium_close"); self.assertEqual(s["kind"], "size"); self.assertTrue(s["guidance"])
        self.assertEqual(eng().shot_type("over_shoulder")["kind"], "special")
        self.assertTrue(eng().shot_type("pov")); self.assertTrue(eng().shot_type("dutch_angle"))
        with self.assertRaises(MovingImageRefused): eng().shot_type("crane_epic")
    def test_coverage_complete_and_missing_named(self):
        plan = eng().coverage_plan("dialogue_scene")
        self.assertIn("master_wide", plan["required_shots"])
        full = eng().check_coverage("dialogue_scene", plan["required_shots"])
        self.assertTrue(full["complete"]); self.assertEqual(full["missing"], [])
        part = eng().check_coverage("dialogue_scene", ["master_wide", "close_a"])
        self.assertFalse(part["complete"]); self.assertIn("close_b", part["missing"]); self.assertIn("over_shoulder_a", part["missing"])
        self.assertFalse(part["is_measurement"]); self.assertFalse(part["live_proven"])
        with self.assertRaises(MovingImageRefused): eng().check_coverage("dialogue_scene", [])
        with self.assertRaises(MovingImageRefused): eng().coverage_plan("wedding")
    def test_every_coverage_pattern_requires_a_master_or_wide(self):
        for scene, (shots, _g) in COVERAGE.items():
            self.assertTrue(any("wide" in s for s in shots), scene)

class AnimationTests(unittest.TestCase):
    def test_all_twelve_principles_carried(self):
        self.assertEqual(ANIMATION_COUNT, 12); self.assertEqual(len(ANIMATION_PRINCIPLES), 12)
        for name in ("squash_and_stretch", "anticipation", "staging", "arc", "timing", "appeal"):
            p = eng().animation_principle(name); self.assertTrue(p["keyframe_guidance"]); self.assertTrue(p["failure_signs"])
        with self.assertRaises(MovingImageRefused): eng().animation_principle("pixie_dust")
    def test_easing_computed_slow_in_slow_out(self):
        self.assertEqual(ease_value("linear", 0.5), 0.5)
        self.assertEqual(ease_value("slow_in_slow_out", 0.0), 0.0); self.assertEqual(ease_value("slow_in_slow_out", 1.0), 1.0)
        self.assertEqual(ease_value("slow_in_slow_out", 0.5), 0.5)
        self.assertLess(ease_value("slow_in_slow_out", 0.25), 0.25)  # clusters near the key
        self.assertGreater(ease_value("slow_out", 0.5), 0.5); self.assertLess(ease_value("slow_in", 0.5), 0.5)
        with self.assertRaises(MovingImageRefused): ease_value("bounce", 0.5)
        with self.assertRaises(MovingImageRefused): ease_value("linear", 1.5)
    def test_keyframe_sampling_clusters_at_keys(self):
        lin = eng().sample_keyframes(0, 100, 5, "linear")["values"]
        self.assertEqual(lin, [0.0, 25.0, 50.0, 75.0, 100.0])
        eased = eng().sample_keyframes(0, 100, 5, "slow_in_slow_out")["values"]
        self.assertEqual(eased[0], 0.0); self.assertEqual(eased[-1], 100.0)
        self.assertLess(eased[1], 25.0); self.assertGreater(eased[3], 75.0)
        with self.assertRaises(MovingImageRefused): eng().sample_keyframes(0, 1, 1)
    def test_timing_computed_against_frame_rate(self):
        self.assertEqual(frames_for_duration(1.0, 24), 24); self.assertEqual(frames_for_duration(2.5, 24), 60)
        self.assertEqual(duration_for_frames(48, 24), 2.0)
        t = eng().timing(seconds=1.0, fps=24, on="twos")
        self.assertEqual(t["frames"], 24); self.assertEqual(t["drawings"], 12)
        t2 = eng().timing(frames=48, fps=24, on="ones")
        self.assertEqual(t2["seconds"], 2.0); self.assertEqual(t2["drawings"], 48)
        with self.assertRaises(MovingImageRefused): eng().timing()
        with self.assertRaises(MovingImageRefused): eng().timing(seconds=1.0, on="threes")
        with self.assertRaises(MovingImageRefused): frames_for_duration(1.0, 0)

class CartooningTests(unittest.TestCase):
    def test_workflows_carried(self):
        self.assertGreaterEqual(len(CARTOONING_WORKFLOWS), 7)
        for name in ("frame_by_frame", "onion_skinning", "cycles", "inbetweening", "exposure_sheet", "smear_frames"):
            w = eng().cartooning_workflow(name); self.assertTrue(w["guidance"]); self.assertTrue(w["failure_signs"])
        with self.assertRaises(MovingImageRefused): eng().cartooning_workflow("rotoscope_magic")
    def test_onion_skin_ghosts_decay_by_half(self):
        o = eng().onion_skin(neighbours=3, base_opacity=0.5)
        self.assertEqual(o["ghost_opacities"], [0.5, 0.25, 0.125]); self.assertTrue(o["is_measurement"])
        with self.assertRaises(MovingImageRefused): eng().onion_skin(neighbours=0)
        with self.assertRaises(MovingImageRefused): eng().onion_skin(base_opacity=0)

class StopMotionTests(unittest.TestCase):
    def test_disciplines_carried(self):
        self.assertGreaterEqual(len(STOP_MOTION), 6)
        for name in ("incremental_movement", "capture_hygiene", "light_consistency", "rigging_and_tie_downs"):
            r = eng().stop_motion_rule(name); self.assertTrue(r["guidance"]); self.assertTrue(r["failure_signs"])
        with self.assertRaises(MovingImageRefused): eng().stop_motion_rule("wing_it")
    def test_frame_increment_computed_evenly(self):
        r = eng().frame_increment(120.0, 24)
        self.assertEqual(r["increment_per_frame"], 5.0); self.assertTrue(r["is_measurement"])
        self.assertEqual(eng().frame_increment(10.0, 4)["increment_per_frame"], 2.5)
        with self.assertRaises(MovingImageRefused): eng().frame_increment(10.0, 0)
    def test_light_consistency_computed_from_samples(self):
        good = eng().light_consistency([100.0, 100.5, 99.8, 100.2])
        self.assertEqual(good["grade"], "consistent"); self.assertTrue(good["is_measurement"])
        drift = eng().light_consistency([100.0, 102.0, 104.0, 106.0])
        self.assertEqual(drift["grade"], "drift")
        flick = eng().light_consistency([100.0, 60.0, 100.0, 60.0])
        self.assertEqual(flick["grade"], "flicker"); self.assertEqual(flick["max_step"], 40.0)
        with self.assertRaises(MovingImageRefused): eng().light_consistency([100.0])

class ProofConfigTests(unittest.TestCase):
    def test_knowledge_proved_no_gaps(self):
        e = eng(); recs = e.prove_knowledge()
        expected = len(EDITING_GRAMMAR) + len(SHOT_TYPES) + len(SPECIAL_SHOTS) + len(COVERAGE) + len(ANIMATION_PRINCIPLES) + len(CARTOONING_WORKFLOWS) + len(STOP_MOTION)
        self.assertEqual(len(recs), expected); self.assertEqual(e.book.gaps(), [])
        st = e.state(); self.assertEqual(st["book_entries"], expected); self.assertEqual(st["areas"], list(AREAS)); self.assertFalse(st["live_proven"])
    def test_vocabulary_by_area(self):
        v = eng().vocabulary("animation"); self.assertIn("easing", v["animation"])
        self.assertIn("close_up", eng().vocabulary()["shots"])
    def _load(self, toml="", env=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"; p.write_text(toml); old = dict(os.environ)
            try:
                if env: os.environ.update(env)
                return load_config(p)
            finally: os.environ.clear(); os.environ.update(old)
    def test_toml_and_env(self):
        self.assertEqual(self._load("[moving_image]\nmax_results = 9\n").moving_image_max_results, 9)
        self.assertEqual(self._load("", {"SNOWFALL_MOVING_IMAGE_MIN_CONFIDENCE": "0.3"}).moving_image_min_confidence, 0.3)
        e = MovingImageEngine(self._load("[moving_image]\nmax_results = 9\n")); self.assertEqual(e.config.max_results, 9)
    def test_bounds_fail_closed_and_disabled_refused(self):
        with self.assertRaises(ValueError): self._load("[moving_image]\nmin_confidence = 1.5\n")
        with self.assertRaises(ValueError): self._load("[moving_image]\nmax_results = 0\n")
        with self.assertRaises(MovingImageRefused): eng(enabled=False).editing_technique("montage")
    def test_documents_verify_clean(self):
        from snowfall.documentation import verify_documents
        self.assertEqual(verify_documents(), [])

if __name__ == "__main__": unittest.main()
