"""SF-085 battery: path understanding (C-216).
Real code paths: paths as first-class things with MEASURED shape
and cost; named branches carrying their own shape/cost; following
with progress and deviation measured against the real polyline;
divergence and rejoin named as events (no rejoin without a prior
divergence); blockages named with reasons and re-planning done by
Dijkstra over the path graph, producing a NEW path while the
original stays byte-identical; no-route named honestly; Atlas
recording proven by read-back and refused honestly with no Atlas;
config via TOML/env only, bounds fail closed. Fixture waypoints;
live_proven=False throughout."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.atlas import Atlas
from snowfall.brain.paths import PathEngine, PathRefused, PathsConfig
from snowfall.config import load_config

def eng(**kw): return PathEngine(PathsConfig(**kw))
def straight(e, name="main"):
    return e.create_path(name, [(0, 0), (30, 0), (60, 0)])
def ell(e, name="ell"):
    return e.create_path(name, [(0, 0), (10, 0), (10, 10)], branches={"shortcut": {"from": 0, "to": 2, "waypoints": [(7, 7)]}})

class ShapeCostTests(unittest.TestCase):
    def test_straight_shape_measured(self):
        d = straight(eng())
        s = d["shape"]; self.assertTrue(s["is_measurement"]); self.assertFalse(d["live_proven"])
        self.assertEqual(s["length"], 60.0); self.assertEqual(s["displacement"], 60.0)
        self.assertEqual(s["straightness"], 1.0); self.assertEqual(s["turn_count"], 0)
        self.assertEqual(s["segment_lengths"], [30.0, 30.0]); self.assertEqual(s["bbox"], [0.0, 0.0, 60.0, 0.0])
        self.assertEqual(d["cost"], 60.0)
    def test_turning_shape_and_turn_penalty_cost(self):
        e = eng(turn_penalty=2.0); d = ell(e); s = d["shape"]
        self.assertEqual(s["length"], 20.0); self.assertEqual(s["turn_count"], 1)
        self.assertAlmostEqual(s["total_turn_rad"], 1.570796, places=5)
        self.assertAlmostEqual(d["cost"], 20.0 + 2.0 * 1.570796, places=4)
        self.assertLess(s["straightness"], 1.0)
    def test_branch_has_own_shape_and_cost(self):
        d = ell(eng()); b = d["branches"]["shortcut"]
        self.assertEqual((b["from"], b["to"]), (0, 2))
        self.assertAlmostEqual(b["shape"]["length"], 14.142136, places=4)  # via (7,7): sqrt(98)+sqrt(18)
        self.assertLess(b["cost"], d["cost"])  # the shortcut really is cheaper
    def test_creation_refusals(self):
        e = eng()
        with self.assertRaises(PathRefused): e.create_path("x", [(0, 0)])
        with self.assertRaises(PathRefused): e.create_path("x", [(0, 0), (1, 1)], branches={"b": {"from": 1, "to": 0, "waypoints": []}})
        e2 = eng(max_waypoints=2)
        with self.assertRaises(PathRefused): e2.create_path("x", [(0, 0), (1, 0), (2, 0)])
        e3 = eng(max_paths=1); straight(e3)
        with self.assertRaises(PathRefused): straight(e3, "second")

class FollowTests(unittest.TestCase):
    def test_follow_progress_and_deviation(self):
        e = eng(); d = straight(e)
        f = e.follow(d["path_id"], 30.0, 3.0)
        self.assertEqual(f["status"], "ON_PATH"); self.assertEqual(f["deviation"], 3.0)
        self.assertEqual(f["progress"], 30.0); self.assertEqual(f["progress_fraction"], 0.5)
        f = e.follow(d["path_id"], 45.0, 0.0); self.assertEqual(f["progress"], 45.0); self.assertEqual(f["segment"], 1)
    def test_divergence_and_rejoin_named(self):
        e = eng(); d = straight(e); pid = d["path_id"]
        f = e.follow(pid, 30.0, 50.0)
        self.assertEqual(f["status"], "DIVERGED"); self.assertEqual(f["events"][0]["type"], "divergence"); self.assertEqual(f["divergences"], 1)
        f = e.follow(pid, 30.0, 40.0)  # still diverged: no second event
        self.assertEqual(f["events"], []); self.assertEqual(f["divergences"], 1)
        f = e.follow(pid, 30.0, 1.0)
        self.assertEqual(f["status"], "ON_PATH"); self.assertEqual(f["events"][0]["type"], "rejoin"); self.assertEqual(f["rejoins"], 1)
        self.assertEqual(e.state()["divergences"], 1); self.assertEqual(e.state()["rejoins"], 1)
    def test_no_rejoin_without_divergence(self):
        e = eng(); d = straight(e)
        f = e.follow(d["path_id"], 10.0, 1.0)
        self.assertEqual(f["events"], []); self.assertEqual(f["rejoins"], 0)
    def test_follow_unknown_path_refused(self):
        with self.assertRaises(PathRefused): eng().follow(99, 0.0, 0.0)

class BlockageReplanTests(unittest.TestCase):
    def test_blockage_named_and_requires_reason(self):
        e = eng(); d = ell(e); pid = d["path_id"]
        with self.assertRaises(PathRefused): e.mark_blocked(pid, 0, "")
        with self.assertRaises(PathRefused): e.mark_blocked(pid, 9, "x")
        out = e.mark_blocked(pid, 0, "fallen tree")
        self.assertEqual(out["blocked"], {"0": "fallen tree"})
        self.assertEqual(e.state()["blocked_edges"], {str(pid): [0]})
    def test_replan_via_branch_is_new_path_original_untouched(self):
        e = eng(); d = ell(e); pid = d["path_id"]; before = [list(q) for q in e.paths[pid].waypoints]
        e.mark_blocked(pid, 0, "fallen tree")
        r = e.replan(pid)
        self.assertEqual(r["status"], "REPLANNED"); self.assertNotEqual(r["new_path_id"], pid)
        self.assertEqual(r["blocked"], {"0": "fallen tree"})
        self.assertEqual([list(q) for q in e.paths[pid].waypoints], before)  # never silently edited
        self.assertEqual(e.paths[r["new_path_id"]].derived_from, pid)
        self.assertEqual(r["waypoints"][0], [0.0, 0.0]); self.assertEqual(r["waypoints"][-1], [10.0, 10.0])
        self.assertIn([7.0, 7.0], r["waypoints"])  # route really goes via the branch
    def test_replan_no_route_named_honestly(self):
        e = eng(); d = straight(e); pid = d["path_id"]
        e.mark_blocked(pid, 0, "bridge out"); e.mark_blocked(pid, 1, "flooded")
        r = e.replan(pid)
        self.assertEqual(r["status"], "NO_ROUTE"); self.assertIsNone(r["new_path_id"])
        self.assertEqual(r["blocked"], {"0": "bridge out", "1": "flooded"}); self.assertEqual(len(e.paths), 1)
    def test_replan_unchanged_when_unblocked(self):
        e = eng(); d = straight(e)
        r = e.replan(d["path_id"])
        self.assertEqual(r["status"], "UNCHANGED"); self.assertEqual(r["new_path_id"], d["path_id"])
    def test_replan_via_extra_edge(self):
        e = eng(); d = e.create_path("grid", [(0, 0), (10, 0), (20, 0), (20, 10)], extra_edges=[(0, 3)])
        pid = d["path_id"]; e.mark_blocked(pid, 1, "closed")
        r = e.replan(pid); self.assertEqual(r["status"], "REPLANNED")
        self.assertEqual(r["waypoints"], [[0.0, 0.0], [20.0, 10.0]])
    def test_clear_blockage_restores_original_route(self):
        e = eng(); d = ell(e); pid = d["path_id"]
        e.mark_blocked(pid, 0, "works"); e.clear_blockage(pid, 0)
        with self.assertRaises(PathRefused): e.clear_blockage(pid, 0)
        # branch is still cheaper than the main chain, so replan uses it openly as a new path
        r = e.replan(pid); self.assertEqual(r["status"], "REPLANNED"); self.assertEqual(r["blocked"], {})

class AtlasTests(unittest.TestCase):
    def test_record_to_atlas_read_back(self):
        e = eng(); d = straight(e); atlas = Atlas()
        r = e.record_to_atlas(atlas, "prog:demo", d["path_id"], "fixture walk")
        self.assertEqual(r["status"], "PASS"); self.assertTrue(r["proven"]); self.assertFalse(r["live_proven"])
        entry = atlas.get("prog:demo")
        self.assertIn(r["summary"], entry.patterns); self.assertIn("path:1:main", entry.workflows)
    def test_record_refused_without_atlas_or_evidence(self):
        e = eng(); d = straight(e)
        with self.assertRaises(PathRefused): e.record_to_atlas(None, "prog:x", d["path_id"], "ev")
        with self.assertRaises(PathRefused): e.record_to_atlas(Atlas(), "prog:x", d["path_id"], "")
        with self.assertRaises(PathRefused): e.record_to_atlas(Atlas(), "", d["path_id"], "ev")
    def test_record_refused_when_atlas_write_fails(self):
        class BrokenAtlas:
            def learn(self, *a, **k): raise RuntimeError("store on fire")
            def get(self, *a, **k): raise RuntimeError("store on fire")
        e = eng(); d = straight(e)
        with self.assertRaises(PathRefused): e.record_to_atlas(BrokenAtlas(), "prog:x", d["path_id"], "ev")

class ProofAndConfigTests(unittest.TestCase):
    def test_prove_paths_passes_and_state_honest(self):
        e = eng(); out = e.prove_paths()
        self.assertEqual(out["status"], "PASS"); self.assertEqual(out["gaps"], [])
        st = e.state(); self.assertFalse(st["live_proven"]); self.assertEqual(st["mechanism"], "paths")
    def test_disabled_refused(self):
        e = PathEngine(PathsConfig(enabled=False))
        with self.assertRaises(PathRefused): e.create_path("x", [(0, 0), (1, 1)])
    def test_config_toml_env_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd) / "c.toml"; p.write_text("[paths]\ndivergence_distance = 20.0\nrejoin_distance = 8.0\n")
            cfg = load_config(p); self.assertEqual(cfg.paths_divergence_distance, 20.0); self.assertEqual(cfg.paths_rejoin_distance, 8.0)
            os.environ["SNOWFALL_PATHS_DIVERGENCE_DISTANCE"] = "25.0"
            try: self.assertEqual(load_config(p).paths_divergence_distance, 25.0)
            finally: del os.environ["SNOWFALL_PATHS_DIVERGENCE_DISTANCE"]
            p.write_text("[paths]\nturn_penalty = -1.0\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[paths]\nrejoin_distance = 99.0\n")  # rejoin beyond divergence is incoherent: fail closed
            with self.assertRaises(ValueError): load_config(p)
    def test_engine_from_full_config(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd) / "c.toml"; p.write_text("[paths]\ndivergence_distance = 42.0\nrejoin_distance = 9.0\n")
            e = PathEngine(load_config(p)); self.assertEqual(e.config.divergence_distance, 42.0)

if __name__ == "__main__": unittest.main()
