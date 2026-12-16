"""SF-082 battery: creative production flows (C-213). Real code
paths: the pack carries three flows (video edit end to end,
animation sequence, stop-motion capture session) whose steps
practise named SF-081 knowledge; each flow EXPORTS a real
artefact with ffmpeg and the artefact is PROVEN with ffprobe
(exists, parses/plays, carries the intended duration and the
intended streams); flows are practised under SF-059 (learned
as workflows, rehearsed in Dry-run containment on the fixture
rig, scored) and reviewed by the SF-079 aesthetic faculty
(assessment stays an assessment); a flickering stop-motion
session is refused, never graded around; config via TOML/env
only, bounds fail closed. Fixture/synthetic sources;
live_proven=False throughout."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.creative_production import (FLOW_COUNT, FLOW_NAMES, FLOWS,
    CreativeConfig, CreativeProductionEngine, CreativeRefused)
from snowfall.config import load_config

def eng(**kw): return CreativeProductionEngine(CreativeConfig(**kw))
FEATURES = {"focal_points": 1, "hierarchy_levels": 3, "aligned_to_grid": True, "whitespace_ratio": 0.3, "colour_scheme": "analogous", "accent_count": 1}

class PackTests(unittest.TestCase):
    def test_pack_carries_three_flows_with_sf081_refs(self):
        self.assertEqual(FLOW_COUNT, 3); self.assertEqual(tuple(FLOWS), FLOW_NAMES)
        for name in FLOW_NAMES:
            f = eng().flow(name); self.assertGreaterEqual(f["step_count"], 4)
            for st in f["steps"]: self.assertTrue(st["practises"]); self.assertTrue(st["guidance"])
        self.assertIn("match_on_action", [r for s in eng().flow("video_edit")["steps"] for r in s["practises"]])
        with self.assertRaises(CreativeRefused): eng().flow("hollywood_feature")
    def test_pack_proved_no_gaps(self):
        e = eng(); recs = e.prove_pack()
        self.assertEqual(len(recs), 3); self.assertEqual(e.book.gaps(), [])
        st = e.state(); self.assertEqual(st["flow_count"], 3); self.assertFalse(st["live_proven"])

class ArtefactProofTests(unittest.TestCase):
    def test_missing_artefact_is_a_named_gap_never_proven(self):
        with tempfile.TemporaryDirectory() as d:
            v = eng().verify_artefact(Path(d) / "nope.mp4", intended_duration_s=2.0)
            self.assertFalse(v["proved"]); self.assertFalse(v["exists"]); self.assertTrue(v["gaps"])
    def test_unparseable_file_does_not_play(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "fake.mp4"; p.write_bytes(b"not a video at all" * 16)
            v = eng().verify_artefact(p, intended_duration_s=1.0)
            self.assertFalse(v["proved"]); self.assertFalse(v["plays"])

class VideoEditTests(unittest.TestCase):
    def test_edit_end_to_end_proven_with_audio_and_video(self):
        with tempfile.TemporaryDirectory() as d:
            r = eng().edit_video(Path(d) / "edit.mp4", clip_seconds=(1.0, 1.0))
            self.assertTrue(r["proved"], r["proof"])
            self.assertTrue(Path(r["artefact"]).is_file())
            self.assertAlmostEqual(r["proof"]["duration_s"], 2.0, delta=0.6)
            self.assertIn("video", r["proof"]["streams"]); self.assertIn("audio", r["proof"]["streams"])
            self.assertTrue(r["proof"]["is_measurement"]); self.assertFalse(r["live_proven"])
    def test_edit_without_audio_carries_video_only(self):
        with tempfile.TemporaryDirectory() as d:
            r = eng().edit_video(Path(d) / "silent.mp4", clip_seconds=(0.5, 0.5), with_audio=False)
            self.assertTrue(r["proved"], r["proof"]); self.assertNotIn("audio", r["proof"]["streams"])
    def test_single_clip_is_not_an_edit(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(CreativeRefused): eng().edit_video(Path(d) / "x.mp4", clip_seconds=(1.0,))
    def test_wrong_duration_claim_fails_proof(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "edit.mp4"; eng().edit_video(out, clip_seconds=(1.0, 1.0))
            v = eng().verify_artefact(out, intended_duration_s=9.0, require_streams=("video", "audio"))
            self.assertFalse(v["proved"]); self.assertTrue(any("duration" in g for g in v["gaps"]))
            v2 = eng().verify_artefact(out, intended_duration_s=2.0, require_streams=("video", "subtitle"))
            self.assertFalse(v2["proved"]); self.assertTrue(any("subtitle" in g for g in v2["gaps"]))

class AnimationTests(unittest.TestCase):
    def test_animation_sequence_proven_at_intended_duration(self):
        with tempfile.TemporaryDirectory() as d:
            r = eng().animate_sequence(Path(d) / "anim.mp4", frames=24, fps=12)
            self.assertTrue(r["proved"], r["proof"])
            self.assertAlmostEqual(r["proof"]["duration_s"], 2.0, delta=0.6)
            self.assertEqual(len(r["keyframe_values"]), 24)
            self.assertEqual(r["keyframe_values"][0], 30.0); self.assertEqual(r["keyframe_values"][-1], 290.0)
    def test_frame_and_duration_bounds_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(CreativeRefused): eng(max_frames=8).animate_sequence(Path(d) / "a.mp4", frames=24, fps=12)
            with self.assertRaises(CreativeRefused): eng(max_duration_s=1.0).animate_sequence(Path(d) / "a.mp4", frames=24, fps=12)
            with self.assertRaises(CreativeRefused): eng().animate_sequence(Path(d) / "a.mp4", frames=0, fps=12)

class StopMotionTests(unittest.TestCase):
    def test_session_proven_with_computed_increment_and_steady_light(self):
        with tempfile.TemporaryDirectory() as d:
            r = eng().stop_motion_session(Path(d) / "sm.mp4", frames=12, fps=6, total_distance=110.0)
            self.assertTrue(r["proved"], r["proof"])
            self.assertEqual(r["increment_per_frame"], round(110.0 / 12, 4))
            self.assertEqual(r["light_consistency"]["grade"], "consistent")
            self.assertAlmostEqual(r["proof"]["duration_s"], 2.0, delta=0.6)
    def test_flickering_session_refused_never_graded_around(self):
        with tempfile.TemporaryDirectory() as d:
            samples = [100.0, 55.0] * 6
            with self.assertRaises(CreativeRefused): eng().stop_motion_session(Path(d) / "sm.mp4", frames=12, fps=6, luminance_samples=samples)
            r = eng(require_proof=False).stop_motion_session(Path(d) / "sm2.mp4", frames=12, fps=6, luminance_samples=samples)
            self.assertFalse(r["proved"]); self.assertEqual(r["light_consistency"]["grade"], "flicker")

class PracticeReviewTests(unittest.TestCase):
    def test_each_flow_practised_under_sf059_containment(self):
        for name in FLOW_NAMES:
            p = eng().practise_flow(name)
            self.assertTrue(p["practice_success"], p); self.assertEqual(p["completion"], 1.0)
            self.assertEqual(p["containment"], "dry-run"); self.assertFalse(p["live_proven"])
    def test_changed_conditions_practice(self):
        p = eng().practise_flow("video_edit", changed_conditions=True)
        self.assertTrue(p["practice_success"], p); self.assertTrue(p["changed_conditions"])
    def test_faculty_review_is_an_assessment_with_revisions(self):
        r = eng().review_flow("animation_sequence", FEATURES)
        self.assertEqual(r["assessment"]["record_type"], "assessment"); self.assertFalse(r["assessment"]["is_measurement"])
        self.assertTrue(r["assessment"]["findings"]); self.assertIn("revisions", r)
        with self.assertRaises(CreativeRefused): eng().review_flow("animation_sequence", {})
    def test_run_flow_bundles_proof_practice_and_review(self):
        with tempfile.TemporaryDirectory() as d:
            r = eng().run_flow("stop_motion_capture", d, features=FEATURES, frames=12, fps=6)
            self.assertTrue(r["proved"], r); self.assertTrue(r["practice"]["practice_success"])
            self.assertIsNotNone(r["review"]); self.assertTrue(Path(r["run"]["artefact"]).is_file())

class ConfigTests(unittest.TestCase):
    def _load(self, toml="", env=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"; p.write_text(toml); old = dict(os.environ)
            try:
                if env: os.environ.update(env)
                return load_config(p)
            finally: os.environ.clear(); os.environ.update(old)
    def test_toml_and_env(self):
        self.assertEqual(self._load("[creative]\nmax_frames = 99\n").creative_max_frames, 99)
        self.assertEqual(self._load("", {"SNOWFALL_CREATIVE_MAX_DURATION_S": "30"}).creative_max_duration_s, 30.0)
        e = CreativeProductionEngine(self._load("[creative]\nmax_results = 7\n")); self.assertEqual(e.config.max_results, 7)
    def test_bounds_fail_closed_and_disabled_refused(self):
        with self.assertRaises(ValueError): self._load("[creative]\nmin_confidence = 1.5\n")
        with self.assertRaises(ValueError): self._load("[creative]\nmax_frames = 0\n")
        with self.assertRaises(ValueError): self._load("[creative]\nduration_tolerance_s = 99\n")
        with self.assertRaises(CreativeRefused): eng(enabled=False).flow("video_edit")
    def test_documents_verify_clean(self):
        from snowfall.documentation import verify_documents
        self.assertEqual(verify_documents(), [])

if __name__ == "__main__": unittest.main()
