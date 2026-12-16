"""SF-061 acceptance battery: speed and accuracy (C-192).
Baseline ledger first; improvements aimed at measured bottlenecks;
every claimed gain a re-measured delta on the same battery.
Real shipped code throughout: SF-016 resolver + SnapshotIndex,
SF-004 diff_frames, SF-039 SF-Bench runner. Timing assertions use
generous margins (the measured deltas are ~25-100x on the headline
lines); synthetic-ledger tests prove the claim discipline exactly."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from snowfall.brain.speed_accuracy import (SpeedConfig, SpeedRefused, build_frame_cases,
    build_targeting_fixture, compare_ledgers, load_ledger, reference_diff_frames,
    reference_resolve, run_battery, save_ledger)
from snowfall.brain.targeting import SnapshotIndex, TargetResolver
from snowfall.protocol.frames import diff_frames
from snowfall.config import load_config
import os, random, tempfile

SMALL = SpeedConfig(battery_repeats=3, snapshot_elements=240)

class SF061Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = run_battery(SMALL)
    # ---- ledger completeness ----
    def test_ledger_records_all_three_baseline_families(self):
        led = self.ledger
        self.assertEqual(led["kind"], "speed_accuracy_ledger"); self.assertFalse(led["live_proven"])
        self.assertIn("perception", led); self.assertIn("targeting", led); self.assertIn("bench", led)
        self.assertEqual(set(led["perception"]["cases"]), {"identical", "localised", "scattered", "full"})
        self.assertTrue(led["battery_fingerprint"])
    def test_bench_line_is_real_sf039_numbers(self):
        b = self.ledger["bench"]
        self.assertEqual(b["attempts"], 232); self.assertEqual(b["success_rate"], 1.0)
        self.assertGreater(b["mean_actions"], 0); self.assertTrue(b["corpus_fingerprint"])
    def test_targeting_accuracy_and_hit_rate_perfect_on_battery(self):
        t = self.ledger["targeting"]
        self.assertEqual(t["failures"], []); self.assertEqual(t["accuracy"], 1.0); self.assertEqual(t["hit_rate"], 1.0)
        self.assertEqual(t["hits"], t["actable"])
    # ---- the measured bottlenecks, re-measured ----
    def test_targeting_delta_is_real_and_large(self):
        t = self.ledger["targeting"]
        self.assertLess(t["current_large_ms"], t["baseline_large_ms"] * 0.25)
        self.assertLess(t["current_trial_ms"], t["baseline_trial_ms"] * 0.25)
    def test_perception_identical_and_localised_deltas(self):
        c = self.ledger["perception"]["cases"]
        self.assertLess(c["identical"]["current_ms"], c["identical"]["baseline_ms"] * 0.1)
        self.assertLess(c["localised"]["current_ms"], c["localised"]["baseline_ms"] * 0.5)
    def test_comparison_claims_gain_with_no_accuracy_regression(self):
        comp = self.ledger["comparison"]
        self.assertEqual(comp["verdict"], "gain_claimed"); self.assertEqual(comp["accuracy_regressions"], [])
        claimed = {c["metric"] for c in comp["claims"]}
        self.assertIn("targeting_large_ms", claimed); self.assertIn("perception_identical_ms", claimed)
        for c in comp["claims"]: self.assertGreaterEqual(c["delta_pct"], SMALL.min_gain_pct)
    # ---- semantics preservation (the improvements change speed, not meaning) ----
    def test_index_matches_shipped_ordinal_semantics(self):
        orig, fresh, trials, _ = build_targeting_fixture(240)
        idx = SnapshotIndex(orig)
        for pos, e in enumerate(orig.elements):
            self.assertEqual(idx.ordinal_at(pos), orig.ordinal_for(e), f"pos {pos}")
            self.assertEqual(idx.fingerprint_at(pos).identity(),
                             __import__("snowfall.brain.targeting", fromlist=["fingerprint_of"]).fingerprint_of(e, app=orig.app, window=orig.window, ordinal=orig.ordinal_for(e)).identity())
    def test_shipped_resolver_matches_reference_on_every_trial(self):
        orig, fresh, trials, _ = build_targeting_fixture(240)
        r = TargetResolver(snapshot_provider=lambda: fresh)
        for t in trials:
            self.assertEqual(r.resolve_at_injection(t["ref"], fresh=fresh).status, reference_resolve(t["ref"], fresh), t["name"])
            self.assertEqual(reference_resolve(t["ref"], fresh), t["expected"], t["name"])
    def test_diff_frames_matches_reference_exactly(self):
        rng = random.Random(99)
        for trial in range(30):
            w, h, c = 37, 23, 3
            pv = bytes(rng.randrange(256) for _ in range(w * h * c))
            cu = bytearray(pv)
            for _ in range(rng.randrange(0, 60)):
                b = rng.randrange(w * h) * c; cu[b] = rng.randrange(256)
            self.assertEqual(diff_frames(pv, bytes(cu), w, h, c), reference_diff_frames(pv, bytes(cu), w, h, c))
        for name, (pv, cu) in build_frame_cases().items():
            self.assertEqual(diff_frames(pv, cu, 320, 240, 3), reference_diff_frames(pv, cu, 320, 240, 3), name)
    # ---- claim discipline (synthetic ledgers, exact) ----
    def _led(self, trial_cur, fp="fp1", hit=1.0):
        return {"battery_fingerprint": fp, "targeting": {"current_trial_ms": trial_cur, "current_large_ms": 10.0, "hit_rate": hit, "accuracy": hit}, "bench": {"success_rate": 1.0}, "perception": {"cases": {}}}
    def test_no_delta_no_claim(self):
        out = compare_ledgers(self._led(100.0), self._led(100.0), SMALL)
        self.assertEqual(out["verdict"], "no_claim"); self.assertEqual(out["claims"], [])
    def test_small_delta_below_threshold_no_claim(self):
        out = compare_ledgers(self._led(100.0), self._led(97.0), SMALL)
        self.assertEqual(out["verdict"], "no_claim")
    def test_regression_is_named_not_averaged(self):
        out = compare_ledgers(self._led(100.0), self._led(150.0), SMALL)
        self.assertEqual(out["verdict"], "regression"); self.assertTrue(out["regressions"])
    def test_different_battery_is_void(self):
        out = compare_ledgers(self._led(100.0, fp="a"), self._led(10.0, fp="b"), SMALL)
        self.assertEqual(out["verdict"], "void"); self.assertEqual(out["claims"], [])
    def test_accuracy_regression_voids_latency_claim(self):
        out = compare_ledgers(self._led(100.0), self._led(10.0, hit=0.5), SMALL)
        self.assertEqual(out["verdict"], "regression"); self.assertTrue(out["accuracy_regressions"])
    # ---- ledger store ----
    def test_ledger_store_round_trip_and_version_refusal(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "ledger.json"); save_ledger(self.ledger, p)
            self.assertEqual(load_ledger(p)["battery_fingerprint"], self.ledger["battery_fingerprint"])
            import json as _j
            data = _j.loads(open(p).read()); data["version"] = 99
            open(p, "w").write(_j.dumps(data))
            with self.assertRaises(SpeedRefused): load_ledger(p)
    # ---- config ----
    def test_config_speed_keys_file_and_env(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "c.toml")
            open(p, "w").write("[speed]\nmin_gain_pct = 7.5\nbattery_repeats = 3\n")
            cfg = load_config(Path(p))
            self.assertEqual(cfg.speed_min_gain_pct, 7.5); self.assertEqual(cfg.speed_battery_repeats, 3)
        os.environ["SNOWFALL_SPEED_MIN_GAIN_PCT"] = "9.5"
        try: self.assertEqual(load_config(Path("/nonexistent.toml")).speed_min_gain_pct, 9.5)
        finally: del os.environ["SNOWFALL_SPEED_MIN_GAIN_PCT"]
    def test_config_speed_bounds_refused(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "c.toml"); open(p, "w").write("[speed]\nmin_gain_pct = 101.0\n")
            with self.assertRaises(ValueError): load_config(Path(p))
    def test_disabled_battery_refused(self):
        with self.assertRaises(SpeedRefused): run_battery(SpeedConfig(enabled=False))

if __name__ == "__main__": unittest.main()
