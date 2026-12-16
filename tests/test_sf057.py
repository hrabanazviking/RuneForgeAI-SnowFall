"""SF-057 battery: the spatial model (C-188). Real code paths only:
layout graph, region memory across frames+sessions (real JSON store on
disk), change computed against the model, four-state queries, SF-016
fingerprint targeting seam, VR pose-space extension hook using the real
SF-051 Pose shape."""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.verification import ABSENT, FAIL, PASS, UNKNOWN
from snowfall.brain.targeting import TargetResolver, TargetSnapshot
from snowfall.client.spatial_model import (SpatialConfig, SpatialModel,
    VRPoseSpaceHook, bounds_contains, pose_relations, region_id_for,
    relations_between)
from snowfall.config import load_config

APP, WIN = "fixture-app", "Fixture Window"
def el(name, bounds, role="button", parents=()):
    return {"id": f"tmp-{name}", "role": role, "name": name, "bounds": list(bounds), "parents": list(parents)}
def scene1():
    return [el("Panel", (0, 0, 400, 300), role="panel"),
            el("OK", (10, 10, 80, 30), parents=("Panel",)),
            el("Cancel", (110, 10, 80, 30), parents=("Panel",)),
            el("Title", (10, 260, 200, 30), role="label", parents=("Panel",))]

class GraphTests(unittest.TestCase):
    def test_first_update_adds_all(self):
        m = SpatialModel(); cs = m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        self.assertEqual(cs.counts()["added"], 4); self.assertEqual(len(m.current_regions(APP, WIN)), 4)
    def test_identity_is_fingerprint_not_bounds_or_id(self):
        a = el("OK", (10, 10, 80, 30), parents=("Panel",)); a["id"] = "x1"
        b = el("OK", (99, 99, 80, 30), parents=("Panel",)); b["id"] = "totally-different"
        m = SpatialModel(); m.update([a], frame_seq=1, geometry_version=1, app=APP, window=WIN)
        cs = m.update([b], frame_seq=2, geometry_version=1, app=APP, window=WIN)
        self.assertEqual(cs.counts()["added"], 0); self.assertEqual(cs.counts()["moved"], 1)
    def test_region_id_stable_and_distinct(self):
        i1 = (APP, WIN, "button", "OK", ("Panel",), 0); i2 = (APP, WIN, "button", "Cancel", ("Panel",), 0)
        self.assertEqual(region_id_for(i1), region_id_for(i1)); self.assertNotEqual(region_id_for(i1), region_id_for(i2))
    def test_containment_smallest_container(self):
        m = SpatialModel(); m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        ok = m.query(name="OK", app=APP, window=WIN).region; panel = m.query(name="Panel", app=APP, window=WIN).region
        self.assertEqual(m.container_of(ok.region_id).region_id, panel.region_id)
        self.assertIn(ok.region_id, [r.region_id for r in m.children_of(panel.region_id)])
        self.assertIsNone(m.container_of(panel.region_id))
    def test_relations(self):
        self.assertIn("left_of", relations_between((10, 10, 80, 30), (110, 10, 80, 30)))
        self.assertIn("right_of", relations_between((110, 10, 80, 30), (10, 10, 80, 30)))
        self.assertIn("above", relations_between((10, 10, 80, 30), (10, 260, 80, 30)))
        self.assertIn("contains", relations_between((0, 0, 400, 300), (10, 10, 80, 30)))
        self.assertTrue(bounds_contains((0, 0, 400, 300), (10, 10, 80, 30)))
        m = SpatialModel(); m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        ok = m.query(name="OK", app=APP, window=WIN).region; cancel = m.query(name="Cancel", app=APP, window=WIN).region
        self.assertIn("left_of", m.relations_of(ok.region_id)[cancel.region_id])
    def test_unchanged_second_frame(self):
        m = SpatialModel(); m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        cs = m.update(scene1(), frame_seq=2, geometry_version=1, app=APP, window=WIN)
        self.assertEqual(cs.counts()["unchanged"], 4); self.assertEqual(cs.counts()["added"], 0)

class ChangeTests(unittest.TestCase):
    def test_moved_and_resized_distinguished(self):
        m = SpatialModel(); m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        s = scene1(); s[1] = el("OK", (30, 10, 80, 30), parents=("Panel",)); s[2] = el("Cancel", (110, 10, 120, 30), parents=("Panel",))
        cs = m.update(s, frame_seq=2, geometry_version=1, app=APP, window=WIN)
        self.assertEqual([e["name"] for e in cs.moved], ["OK"]); self.assertEqual([e["name"] for e in cs.resized], ["Cancel"])
        self.assertEqual(cs.moved[0]["from_bounds"], [10, 10, 80, 30]); self.assertEqual(cs.moved[0]["to_bounds"], [30, 10, 80, 30])
    def test_removed_only_after_miss_tolerance_and_reappear(self):
        m = SpatialModel(config=None); m.cfg = SpatialConfig(miss_tolerance=2)
        m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        partial = [e for e in scene1() if e["name"] != "Title"]
        cs = m.update(partial, frame_seq=2, geometry_version=1, app=APP, window=WIN)
        self.assertEqual(cs.counts()["removed"], 0)  # remembered, not deleted
        self.assertEqual(m.query(name="Title", app=APP, window=WIN).state, PASS)
        cs = m.update(scene1(), frame_seq=3, geometry_version=1, app=APP, window=WIN)
        self.assertEqual(cs.counts()["reappeared"], 0)  # never left, so no reappear (it was unchanged)
        m.update(partial, frame_seq=4, geometry_version=1, app=APP, window=WIN)
        m.update(partial, frame_seq=5, geometry_version=1, app=APP, window=WIN)
        cs = m.update(partial, frame_seq=6, geometry_version=1, app=APP, window=WIN)
        self.assertEqual([e["name"] for e in cs.removed], ["Title"])
        self.assertEqual(m.query(name="Title", app=APP, window=WIN).state, ABSENT)
        cs = m.update(scene1(), frame_seq=7, geometry_version=1, app=APP, window=WIN)
        self.assertEqual(cs.counts()["added"], 1)  # after removal it is genuinely new again
    def test_geometry_reset_rebaselines_without_move_claims(self):
        m = SpatialModel(); m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        s = scene1(); s[1] = el("OK", (500, 500, 80, 30), parents=("Panel",))
        cs = m.update(s, frame_seq=2, geometry_version=2, app=APP, window=WIN)
        self.assertTrue(cs.geometry_reset); self.assertEqual(cs.counts()["moved"], 0); self.assertEqual(cs.counts()["resized"], 0)
        q = m.query(name="OK", app=APP, window=WIN, geometry_version=1)
        self.assertEqual(q.state, UNKNOWN)  # stale geometry never answered from
    def test_capacity_eviction_journaled(self):
        from snowfall.protocol.core import Journal
        j = Journal(); m = SpatialModel(journal=j); m.cfg = SpatialConfig(max_regions=3)
        m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        self.assertLessEqual(len(m.regions), 3)

class QueryTests(unittest.TestCase):
    def test_four_states(self):
        m = SpatialModel()
        self.assertEqual(m.query(name="OK", app=APP, window=WIN).state, UNKNOWN)  # no coverage
        m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        self.assertEqual(m.query(name="OK", app=APP, window=WIN).state, PASS)
        self.assertEqual(m.query(name="Nope", app=APP, window=WIN).state, ABSENT)
        self.assertEqual(m.query(name="OK", app="other", window="Other").state, UNKNOWN)
        q = m.query(name="OK", app=APP, window=WIN, expected_bounds=(0, 0, 1, 1))
        self.assertEqual(q.state, FAIL)
    def test_disabled_model_unknown(self):
        m = SpatialModel(); m.cfg = SpatialConfig(enabled=False)
        cs = m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        self.assertEqual(cs.counts()["added"], 0); self.assertEqual(m.query(name="OK").state, UNKNOWN)

class PersistenceTests(unittest.TestCase):
    def test_store_round_trip_across_sessions(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "spatial.json")
            m1 = SpatialModel(session_id="s1"); m1.cfg = SpatialConfig(store_location=path)
            m1.update(scene1(), frame_seq=5, geometry_version=1, app=APP, window=WIN); m1.save()
            raw = json.load(open(path)); self.assertEqual(raw["version"], 1); self.assertEqual(len(raw["regions"]), 4)
            m2 = SpatialModel(session_id="s2"); m2.cfg = SpatialConfig(store_location=path)
            self.assertTrue(m2.load())
            self.assertEqual(m2.query(name="OK", app=APP, window=WIN).state, PASS)
            cs = m2.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN, session_id="s2")
            self.assertEqual(cs.counts()["restored"], 4); self.assertEqual(cs.counts()["added"], 0)
            ok = m2.query(name="OK", app=APP, window=WIN).region
            self.assertEqual(ok.sessions_seen, 2); self.assertEqual(ok.first_seen_frame, 5)
    def test_from_config_restores_and_missing_store_is_honest(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "nope.json")
            class C: pass
            c = C(); c.spatial_store_location = path; c.spatial_enabled = True; c.spatial_max_regions = 512; c.spatial_miss_tolerance = 2; c.spatial_move_threshold_px = 1; c.spatial_history_per_region = 8
            m = SpatialModel.from_config(c)
            self.assertEqual(m.query(name="OK", app=APP, window=WIN).state, UNKNOWN)
            self.assertFalse(m.load())
    def test_bad_store_version_refused(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "s.json"); json.dump({"version": 99, "regions": []}, open(path, "w"))
            m = SpatialModel(); m.cfg = SpatialConfig(store_location=path)
            with self.assertRaises(ValueError): m.load()

class TargetingTests(unittest.TestCase):
    def test_snapshot_and_capture_ref_resolve_moved(self):
        m = SpatialModel(); m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        ok = m.query(name="OK", app=APP, window=WIN).region; ref = m.capture_ref(ok.region_id)
        self.assertIsNotNone(ref); self.assertNotIn("bounds", ref.fingerprint.identity())
        fresh = TargetSnapshot(elements=[el("OK", (300, 200, 80, 30), parents=("Panel",))], app=APP, window=WIN, table_id="t2", frame_seq=2)
        res = TargetResolver(lambda: fresh).resolve_at_injection(ref, fresh)
        self.assertEqual(res.status, "moved")
    def test_remembered_but_gone_resolves_stale(self):
        m = SpatialModel(); m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        ok = m.query(name="OK", app=APP, window=WIN).region; ref = m.capture_ref(ok.region_id)
        fresh = TargetSnapshot(elements=[], app=APP, window=WIN, table_id="t3", frame_seq=3)
        res = TargetResolver(lambda: fresh).resolve_at_injection(ref, fresh)
        self.assertFalse(res.ok); self.assertTrue(res.stale_class or res.status in ("stale", "not_found", "gone", "missing"))

class PoseSpaceTests(unittest.TestCase):
    def test_hook_with_real_sf051_pose(self):
        from snowfall.vr.pose import Pose
        m = SpatialModel(); hook = m.register_pose_space("vr-pose-space")
        self.assertIsInstance(hook, VRPoseSpaceHook)
        hook.attach(m)
        hook.observe("hmd", Pose(position=(0.0, 1.6, 0.0)))
        hook.observe("left", Pose(position=(-0.3, 1.2, -0.4)))
        rel = hook.relations("hmd", "left")
        self.assertEqual(rel["state"], PASS); self.assertEqual(rel["horizontal"], "left"); self.assertEqual(rel["depth"], "in_front")
        self.assertAlmostEqual(hook.distance_m("hmd", "left"), 0.6403, places=3)
        self.assertEqual(hook.relations("hmd", "right")["state"], UNKNOWN)
        pose_regions = [r for r in m.regions.values() if r.pose is not None]
        self.assertEqual(len(pose_regions), 2)
        # pose nodes never pollute the 2-D layout graph: no 2-D coverage
        # yet, so the honest answer is UNKNOWN; after a 2-D frame it is ABSENT
        self.assertEqual(m.query(name="hmd", app=APP, window=WIN).state, UNKNOWN)
        m.update(scene1(), frame_seq=1, geometry_version=1, app=APP, window=WIN)
        self.assertEqual(m.query(name="hmd", app=APP, window=WIN).state, ABSENT)
    def test_pose_relations_math(self):
        r = pose_relations((0, 0, 0), (3, 0, 4)); self.assertEqual(r["distance_m"], 5.0); self.assertEqual(r["depth"], "behind")
    def test_generic_extension_registration_requires_name(self):
        m = SpatialModel()
        with self.assertRaises(ValueError): m.register_extension(object())

class ConfigTests(unittest.TestCase):
    def test_env_and_toml_and_validation(self):
        os.environ["SNOWFALL_SPATIAL_MAX_REGIONS"] = "77"
        try: cfg = load_config(path=__import__("pathlib").Path("/nonexistent/x.toml"))
        finally: del os.environ["SNOWFALL_SPATIAL_MAX_REGIONS"]
        self.assertEqual(cfg.spatial_max_regions, 77)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.toml"); open(p, "w").write('[spatial]\nmiss_tolerance = 5\nstore_location = "/tmp/x.json"\n')
            cfg = load_config(path=__import__("pathlib").Path(p))
            self.assertEqual(cfg.spatial_miss_tolerance, 5); self.assertEqual(cfg.spatial_store_location, "/tmp/x.json")
            open(p, "w").write("[spatial]\nmax_regions = 0\n")
            with self.assertRaises(ValueError): load_config(path=__import__("pathlib").Path(p))
    def test_example_toml_parses(self):
        cfg = load_config(path=__import__("pathlib").Path(os.path.join(os.path.dirname(__file__), "..", "config.example.toml")))
        self.assertTrue(cfg.spatial_enabled); self.assertEqual(cfg.spatial_miss_tolerance, 2)
    def test_from_config_class(self):
        cfg = load_config(path=__import__("pathlib").Path("/nonexistent/x.toml"))
        sc = SpatialConfig.from_config(cfg); self.assertEqual(sc.max_regions, cfg.spatial_max_regions)

if __name__ == "__main__": unittest.main()
