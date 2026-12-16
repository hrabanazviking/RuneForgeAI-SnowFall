"""SF-086 battery: 3D understanding (C-217).
Real code paths: objects as VOLUMES measured from their real faces
(volume, surface area, centroid, bbox, normals - never supplied on
trust); non-closed or degenerate face sets refused by name;
orientation as yaw/pitch/roll with a derived facing vector and
measured angles; occlusion CAST with real rays against real
triangles (VISIBLE / PARTIALLY_OCCLUDED / OCCLUDED, nearest
occluder named); scenes in three axes (3D distance with per-axis
parts, dominant-axis relations, ray-parity containment, named
bbox overlap); projection for flat screen AND VR stereo with
depth retained; placement graded in 3D terms - a z-only error
fails, proving the grade is never flattened; config via TOML/env
only, bounds fail closed. Fixture volumes; live_proven=False."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.threed import ThreeDEngine, ThreeDRefused, ThreeDConfig
from snowfall.config import load_config

def eng(**kw): return ThreeDEngine(ThreeDConfig(**kw))
def tetra(e, name="tet"):
    a, b, c, d = (0,0,0), (1,0,0), (0,1,0), (0,0,1)
    return e.create_volume(name, [[a,c,b],[a,b,d],[a,d,c],[b,c,d]])

class VolumeTests(unittest.TestCase):
    def test_box_measured_from_faces(self):
        d = eng().create_box("cube", (0,0,0), (2,2,2))
        self.assertTrue(d["measurement"]["is_measurement"]); self.assertFalse(d["live_proven"])
        self.assertEqual(d["volume"], 8.0); self.assertEqual(d["surface_area"], 24.0)
        self.assertEqual(d["centroid"], [0.0,0.0,0.0]); self.assertEqual(d["extents"], [2.0,2.0,2.0])
        self.assertEqual(d["face_count"], 6); self.assertEqual(d["bbox"], [[-1.0,1.0],[-1.0,1.0],[-1.0,1.0]])
        self.assertIn([0.0,0.0,-1.0], d["measurement"]["face_normals"]); self.assertEqual(d["axes"], 3)
    def test_box_off_centre_and_rectangular(self):
        d = eng().create_box("crate", (10,5,-2), (4,2,6))
        self.assertEqual(d["volume"], 48.0); self.assertEqual(d["centroid"], [10.0,5.0,-2.0]); self.assertEqual(d["extents"], [4.0,2.0,6.0])
    def test_custom_tetrahedron_volume_measured(self):
        d = tetra(eng())
        self.assertAlmostEqual(d["volume"], 1.0/6.0, places=5); self.assertEqual(d["face_count"], 4)
    def test_open_shell_refused(self):
        a, b, c, d = (0,0,0), (1,0,0), (0,1,0), (0,0,1)
        with self.assertRaises(ThreeDRefused): eng().create_volume("open", [[a,c,b],[a,b,d],[a,d,c]])
    def test_degenerate_and_bad_creation_refused(self):
        e = eng()
        with self.assertRaises(ThreeDRefused): e.create_box("flat", (0,0,0), (2,0,2))
        with self.assertRaises(ThreeDRefused): e.create_volume("line", [[(0,0,0),(1,0,0),(2,0,0)]]*4)
        e2 = eng(max_volumes=1); e2.create_box("one", (0,0,0), (1,1,1))
        with self.assertRaises(ThreeDRefused): e2.create_box("two", (5,0,0), (1,1,1))

class OrientationTests(unittest.TestCase):
    def test_default_facing_and_yaw_rotation(self):
        e = eng(); d = e.create_box("b", (0,0,0), (4,2,2))
        self.assertEqual(d["facing"], [0.0,0.0,-1.0])
        import math; r = e.rotate(d["obj_id"], yaw=math.pi/2)
        self.assertEqual(r["facing"], [-1.0,0.0,0.0]); self.assertEqual(r["orientation_deg"]["yaw"], 90.0)
        self.assertEqual(r["extents"], [2.0,2.0,4.0])  # the real vertices turned: x/z extents swap
        self.assertEqual(r["volume"], 16.0)  # rotation preserves measured volume
    def test_facing_angle_measured(self):
        import math; e = eng()
        a = e.create_box("a", (0,0,0), (1,1,1)); b = e.create_box("b", (9,0,0), (1,1,1), yaw=math.pi/2)
        self.assertEqual(e.facing_angle(a["obj_id"], b["obj_id"])["angle_deg"], 90.0)
        self.assertEqual(e.facing_angle(a["obj_id"], a["obj_id"])["angle_deg"], 0.0)
    def test_translate_moves_centroid_in_3d(self):
        e = eng(); d = e.create_box("b", (0,0,0), (2,2,2))
        self.assertEqual(e.translate(d["obj_id"], (1,2,3))["centroid"], [1.0,2.0,3.0])

class SceneTests(unittest.TestCase):
    def test_distance_is_3d_with_per_axis(self):
        e = eng(); a = e.create_box("a", (0,0,0), (2,2,2)); b = e.create_box("b", (3,4,12), (2,2,2))
        d = e.distance_between(a["obj_id"], b["obj_id"])
        self.assertEqual(d["distance_3d"], 13.0); self.assertEqual(d["per_axis"], [3.0,4.0,12.0]); self.assertEqual(d["axes"], 3)
    def test_relations_name_dominant_axis(self):
        e = eng(); a = e.create_box("a", (0,0,0), (1,1,1))
        up = e.create_box("up", (0,9,0), (1,1,1)); front = e.create_box("f", (0,0,-9), (1,1,1))
        self.assertEqual(e.relations(a["obj_id"], up["obj_id"])["relation"], "above")
        r = e.relations(a["obj_id"], front["obj_id"]); self.assertEqual(r["relation"], "in_front"); self.assertEqual(r["dominant_axis"], "z")
    def test_contains_point_by_ray_parity(self):
        e = eng(); d = e.create_box("b", (0,0,0), (2,2,2))
        self.assertTrue(e.contains_point(d["obj_id"], (0,0,0))["inside"])
        self.assertFalse(e.contains_point(d["obj_id"], (5,0,0))["inside"])
    def test_overlap_is_named_bbox_estimate(self):
        e = eng(); a = e.create_box("a", (0,0,0), (4,4,4)); b = e.create_box("b", (2,0,0), (4,4,4)); c = e.create_box("c", (20,0,0), (2,2,2))
        o = e.overlaps(a["obj_id"], b["obj_id"])
        self.assertTrue(o["overlaps"]); self.assertEqual(o["bbox_overlap_volume"], 32.0); self.assertIn("bounding-box", o["basis"])
        self.assertFalse(e.overlaps(a["obj_id"], c["obj_id"])["overlaps"])
    def test_ray_cast_hit_and_miss(self):
        e = eng(); d = e.create_box("b", (0,0,-10), (2,2,2))
        hit = e.ray_cast((0,0,0), (0,0,-1)); self.assertEqual(hit["status"], "HIT"); self.assertEqual(hit["obj_id"], d["obj_id"]); self.assertEqual(hit["distance"], 9.0)
        self.assertEqual(e.ray_cast((0,0,0), (0,1,0))["status"], "MISS")
        with self.assertRaises(ThreeDRefused): e.ray_cast((0,0,0), (0,0,0))

class OcclusionTests(unittest.TestCase):
    def test_occluded_visible_and_partial(self):
        e = eng(); front = e.create_box("front", (0,0,-5), (4,4,1)); back = e.create_box("back", (0,0,-10), (2,2,1))
        o = e.occlusion((0,0,5), back["obj_id"])
        self.assertEqual(o["status"], "OCCLUDED"); self.assertEqual(o["blocked_fraction"], 1.0); self.assertEqual(o["nearest_occluder"], front["obj_id"])
        side = e.create_box("side", (30,0,-10), (2,2,1))
        self.assertEqual(e.occlusion((0,0,5), side["obj_id"])["status"], "VISIBLE")
        e2 = eng(); e2.create_box("half", (1.5,0,-5), (2,4,1)); wide = e2.create_box("wide", (0,0,-10), (4,2,1))
        p = e2.occlusion((0,0,5), wide["obj_id"])
        self.assertEqual(p["status"], "PARTIALLY_OCCLUDED"); self.assertGreater(p["blocked_fraction"], 0.0); self.assertLess(p["blocked_fraction"], 0.8)

class ProjectionGradingTests(unittest.TestCase):
    def test_flat_projection_retains_depth(self):
        e = eng(); p = e.project((0,0,-10), {"position": (0,0,0)}, mode="flat")
        self.assertEqual(p["screen"], [0.0,0.0]); self.assertEqual(p["depth"], 10.0); self.assertTrue(p["depth_retained"])
        self.assertEqual(e.project((0,0,10), {"position": (0,0,0)})["status"], "BEHIND")
        with self.assertRaises(ThreeDRefused): e.project((0,0,-1), {}, mode="hologram")
    def test_vr_projection_is_a_stereo_pair(self):
        e = eng(); p = e.project((1,0,-10), {"position": (0,0,0)}, mode="vr")
        self.assertNotEqual(p["screen"]["left"], p["screen"]["right"]); self.assertEqual(p["depth"], 10.0); self.assertTrue(p["depth_retained"])
    def test_grade_pass_and_z_only_failure_not_flattened(self):
        e = eng(); d = e.create_box("b", (0,0,0), (2,2,2))
        g = e.grade_placement(d["obj_id"], (0,0,0)); self.assertEqual(g["status"], "PASS"); self.assertFalse(g["flattened"]); self.assertEqual(g["graded_in"], "3D")
        gz = e.grade_placement(d["obj_id"], (0,0,9))  # identical in x/y: a flattened grade would pass this
        self.assertEqual(gz["status"], "FAIL"); self.assertEqual(gz["per_axis_error"], [0.0,0.0,9.0]); self.assertEqual(gz["distance_3d_error"], 9.0)
    def test_grade_orientation_error(self):
        import math; e = eng(); d = e.create_box("b", (0,0,0), (2,2,2), yaw=math.radians(90))
        g = e.grade_placement(d["obj_id"], (0,0,0), expected_yaw_deg=0)
        self.assertEqual(g["orientation_error_deg"], 90.0); self.assertEqual(g["status"], "FAIL")

class ProofAndConfigTests(unittest.TestCase):
    def test_prove_threed_passes_and_state_honest(self):
        e = eng(); out = e.prove_threed()
        self.assertEqual(out["status"], "PASS"); self.assertEqual(out["gaps"], [])
        st = e.state(); self.assertFalse(st["live_proven"]); self.assertEqual(st["mechanism"], "threed"); self.assertEqual(st["axes"], 3)
    def test_disabled_refused(self):
        with self.assertRaises(ThreeDRefused): ThreeDEngine(ThreeDConfig(enabled=False)).create_box("x", (0,0,0), (1,1,1))
    def test_config_toml_env_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd)/"c.toml"; p.write_text("[threed]\nocclusion_threshold = 0.5\n")
            cfg = load_config(p); self.assertEqual(cfg.threed_occlusion_threshold, 0.5)
            os.environ["SNOWFALL_THREED_OCCLUSION_THRESHOLD"] = "0.25"
            try: self.assertEqual(load_config(p).threed_occlusion_threshold, 0.25)
            finally: del os.environ["SNOWFALL_THREED_OCCLUSION_THRESHOLD"]
            p.write_text("[threed]\nocclusion_threshold = 1.5\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[threed]\neye_separation = 0.0\n")
            with self.assertRaises(ValueError): load_config(p)
    def test_engine_from_full_config(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd)/"c.toml"; p.write_text("[threed]\nocclusion_threshold = 0.6\n")
            e = ThreeDEngine(load_config(p)); self.assertEqual(e.config.occlusion_threshold, 0.6)

if __name__ == "__main__": unittest.main()
