"""SF-076 battery: the human grain (C-207). Real code paths:
SF-068 plan_trajectory under a seeded, bounded variation
engine - same seed + same request reproduces byte-identical
variation, a different seed varies differently; every draw
stays inside its configured bound; a grained trajectory
starts exactly at the start and ends exactly on the target
(overshoot is always corrected); dwell, typing rhythm,
workflow timing and scroll settle vary within bounds and a
grained scroll sums EXACTLY to the ticks asked for; every
varied act is journaled with the seed; grain off is an exact
passthrough; identity honesty is structural (claims_human
and defeats_attestation False, no human claim anywhere);
config via TOML/env only with bounds failing closed at load.
Fixture space; live_proven=False."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.human_grain import GrainConfig, GrainEngine, GrainRefused
from snowfall.client.mouse import plan_trajectory
from snowfall.config import load_config

def eng(seed=7, **kw): return GrainEngine(GrainConfig(seed=seed, **kw))

class ReproducibilityTests(unittest.TestCase):
    def test_same_seed_same_trajectory(self):
        a = eng().vary_trajectory((0, 0), (300, 200), 400, 16)
        b = eng().vary_trajectory((0, 0), (300, 200), 400, 16)
        self.assertEqual(a.points, b.points); self.assertEqual(a.duration_ms, b.duration_ms)
        self.assertEqual(a.overshoot_px, b.overshoot_px)
    def test_different_seed_differs(self):
        a = eng(7).vary_trajectory((0, 0), (300, 200), 400, 16)
        b = eng(8).vary_trajectory((0, 0), (300, 200), 400, 16)
        self.assertNotEqual(a.points, b.points)
    def test_reseed_reproduces(self):
        e = eng(7); first = e.vary_trajectory((0, 0), (300, 200), 400, 16).points
        e.vary_trajectory((0, 0), (100, 50), 200, 16); e.reseed(7)
        self.assertEqual(e.vary_trajectory((0, 0), (300, 200), 400, 16).points, first)
        self.assertIn("grain_reseed", [x["kind"] for x in e.log])
    def test_same_seed_same_timing(self):
        self.assertEqual(eng().typing_intervals("hello world", 90), eng().typing_intervals("hello world", 90))
        self.assertEqual(eng().scroll_settle(12), eng().scroll_settle(12))

class BoundsTests(unittest.TestCase):
    def test_endpoints_exact_despite_grain(self):
        for seed in range(10):
            t = eng(seed).vary_trajectory((10, 20), (310, 220), 400, 16)
            self.assertEqual(t.points[0], (10.0, 20.0)); self.assertEqual(t.points[-1], (310.0, 220.0))
    def test_curvature_and_duration_within_jitter(self):
        for seed in range(10):
            t = eng(seed).vary_trajectory((0, 0), (300, 200), 400, 16)
            self.assertTrue(0.08 * 0.65 - 1e-9 <= t.curvature <= 0.08 * 1.35 + 1e-9)
            self.assertTrue(400 * 0.85 - 1e-9 <= t.duration_ms <= 400 * 1.15 + 1e-9)
    def test_micro_corrections_bounded(self):
        import math
        for seed in range(5):
            e = eng(seed); t = e.vary_trajectory((0, 0), (300, 0), 400, 16)
            base, _ = plan_trajectory((0, 0), (300, 0), t.duration_ms, 16, curvature=t.curvature)
            # interior deviation from the ungrained plan (same duration/curvature) is bounded by micro + overshoot geometry
            self.assertLessEqual(max(abs(p[1] - q[1]) for p, q in zip(t.points, base) if p != t.points[-1]), 2.5 + 3.0 + 1e-6)
    def test_overshoot_bounded_and_corrected(self):
        for seed in range(10):
            t = eng(seed).vary_trajectory((0, 0), (300, 0), 400, 16)
            self.assertTrue(0.0 <= t.overshoot_px <= 3.0)
            self.assertEqual(t.points[-1], (300.0, 0.0))
            if t.overshoot_px >= 0.5:
                self.assertGreater(t.points[-2][0], 300.0)  # the overshoot point, then correction home
    def test_dwell_within_jitter(self):
        e = eng()
        for _ in range(20):
            v = e.dwell_ms(200.0); self.assertTrue(200 * 0.6 - 1e-9 <= v <= 200 * 1.4 + 1e-9)
    def test_typing_intervals_bounded(self):
        iv = eng().typing_intervals("the quick brown fox", 90.0)
        self.assertEqual(len(iv), 19)
        for v in iv: self.assertTrue(90 * 0.55 - 1e-9 <= v <= 90 * 3.0 + 1e-9)
    def test_scroll_settle_sums_exactly(self):
        e = eng()
        for total in (1, 3, 10, 12, 25):
            seq = e.scroll_settle(total); self.assertAlmostEqual(sum(seq), float(total), places=6)
            self.assertGreaterEqual(len(seq), 1)
    def test_workflow_timing_varies_each_step(self):
        out = eng().workflow_timing([100.0, 200.0, 300.0])
        self.assertEqual(len(out), 3)
        for v, b in zip(out, (100.0, 200.0, 300.0)): self.assertTrue(b * 0.6 - 1e-9 <= v <= b * 1.4 + 1e-9)

class JournalAndHonestyTests(unittest.TestCase):
    def test_every_varied_act_journaled_with_seed(self):
        e = eng(42); e.vary_trajectory((0, 0), (100, 50), 200, 16); e.dwell_ms(100); e.scroll_settle(5)
        kinds = [x["kind"] for x in e.log]
        self.assertIn("grain_trajectory", kinds); self.assertIn("grain_dwell", kinds); self.assertIn("grain_scroll", kinds)
        self.assertTrue(all(x["seed"] == 42 and x["mechanism"] == "human_grain" for x in e.log))
    def test_external_journal_receives_entries(self):
        class J:
            def __init__(self): self.rows = []
            def log(self, kind, detail): self.rows.append((kind, detail))
        j = J(); GrainEngine(GrainConfig(seed=1), journal=j).dwell_ms(50)
        self.assertTrue(any(k == "grain_dwell" for k, _ in j.rows))
    def test_identity_honesty_structural(self):
        e = eng(); ident = e.identity(); st = e.state()
        self.assertFalse(ident["claims_human"]); self.assertFalse(ident["defeats_attestation"])
        self.assertFalse(st["live_proven"]); self.assertEqual(st["seed"], 7)
        self.assertFalse(hasattr(e, "claim_human")); self.assertFalse(hasattr(e, "fake_attestation"))
    def test_disabled_is_exact_passthrough(self):
        e = GrainEngine(GrainConfig(enabled=False, seed=3))
        t = e.vary_trajectory((0, 0), (300, 200), 400, 16)
        base, _ = plan_trajectory((0, 0), (300, 200), 400, 16, curvature=0.08)
        self.assertEqual(t.points, base); self.assertFalse(t.grained)
        self.assertEqual(e.dwell_ms(200.0), 200.0); self.assertEqual(e.typing_intervals("ab", 90.0), (90.0, 90.0))
        self.assertEqual(e.scroll_settle(10), (10.0,))
        self.assertIn("grain_passthrough", [x["kind"] for x in e.log])

class ConfigTests(unittest.TestCase):
    def _load(self, toml="", env=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"; p.write_text(toml)
            old = dict(os.environ); os.environ.pop("SNOWFALL_GRAIN_SEED", None)
            try:
                if env: os.environ.update(env)
                return load_config(p)
            finally: os.environ.clear(); os.environ.update(old)
    def test_toml_and_env(self):
        cfg = self._load("[grain]\nseed = 99\ndwell_jitter = 0.2\n")
        self.assertEqual(cfg.grain_seed, 99); self.assertAlmostEqual(cfg.grain_dwell_jitter, 0.2)
        cfg2 = self._load("", {"SNOWFALL_GRAIN_SEED": "5"}); self.assertEqual(cfg2.grain_seed, 5)
        e = GrainEngine(cfg); self.assertEqual(e.seed, 99)
    def test_bounds_fail_closed(self):
        with self.assertRaises(ValueError): self._load("[grain]\ncurvature_jitter = 1.5\n")
        with self.assertRaises(ValueError): self._load("[grain]\novershoot_px = 99\n")
        with self.assertRaises(ValueError): self._load("[grain]\nmicro_correction_px = -1\n")

if __name__ == "__main__": unittest.main()
