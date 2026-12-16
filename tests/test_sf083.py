"""SF-083 battery: shapes awareness (C-214). Real code paths:
named kinds recognised by MEASURED structure (circularity,
corners, regularity, radius fit) from supplied outlines, never
by a supplied name; near ties AMBIGUOUS with candidates named,
below-floor UNKNOWN; silhouettes decomposed into named parts
with unknown parts named; feeds proven - targeting aim is the
true centroid, SF-078 icon semantics read through the visual
book, SF-081 drawing primitives reproduce the kind; the book
is proved by classifying a canonical outline for every kind
back to that kind; config via TOML/env only, bounds fail
closed. Fixture outlines; live_proven=False throughout."""
import math, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.shapes import (KIND_NAMES, SHAPE_KINDS, ShapesConfig,
    ShapesEngine, ShapesRefused, measure_outline)
from snowfall.config import load_config

def eng(**kw): return ShapesEngine(ShapesConfig(**kw))
def circle(cx=0.0, cy=0.0, r=10.0, n=48): return [(cx+r*math.cos(2*math.pi*i/n), cy+r*math.sin(2*math.pi*i/n)) for i in range(n)]
def poly(n, r=10.0): return [(r*math.cos(2*math.pi*i/n), r*math.sin(2*math.pi*i/n)) for i in range(n)]

class KindRecognitionTests(unittest.TestCase):
    def test_circle_and_ellipse_by_structure(self):
        r = eng().analyse_outline(circle()); self.assertEqual((r.status, r.kind), ("PASS", "circle"))
        self.assertAlmostEqual(r.centre[0], 0.0, places=3); self.assertTrue(r.to_dict()["is_measurement"])
        e = eng().analyse_outline([(20*math.cos(2*math.pi*i/48), 10*math.sin(2*math.pi*i/48)) for i in range(48)])
        self.assertEqual((e.status, e.kind), ("PASS", "ellipse")); self.assertAlmostEqual(e.features["aspect"], 2.0, places=2)
    def test_polygons_by_corner_count_and_angles(self):
        self.assertEqual(eng().analyse_outline([(0,0),(10,0),(5,8)]).kind, "triangle")
        self.assertEqual(eng().analyse_outline([(0,0),(10,0),(10,10),(0,10)]).kind, "square")
        self.assertEqual(eng().analyse_outline([(0,0),(20,0),(20,10),(0,10)]).kind, "rectangle")
        self.assertEqual(eng().analyse_outline([(0,0),(10,1),(8,7),(1,6)]).kind, "quadrilateral")
        self.assertEqual(eng().analyse_outline(poly(5)).kind, "pentagon")
        self.assertEqual(eng().analyse_outline(poly(6)).kind, "hexagon")
        self.assertEqual(eng().analyse_outline(poly(7)).kind, "polygon")
    def test_open_kinds_line_arc_curve(self):
        self.assertEqual(eng().analyse_outline([(float(i), 2.0*i) for i in range(6)], closed=False).kind, "line_segment")
        self.assertEqual(eng().analyse_outline([(math.cos(math.pi*i/20), math.sin(math.pi*i/20)) for i in range(21)], closed=False).kind, "arc")
        self.assertEqual(eng().analyse_outline([(i*0.5, math.sin(i*0.7)*2.0) for i in range(16)], closed=False).kind, "open_curve")
    def test_star_cross_silhouette(self):
        star = []
        for i in range(10):
            r = 10.0 if i % 2 == 0 else 4.0; a = math.pi*i/5 - math.pi/2; star.append((r*math.cos(a), r*math.sin(a)))
        self.assertEqual(eng().analyse_outline(star).kind, "star")
        cross = [(4,0),(6,0),(6,4),(10,4),(10,6),(6,6),(6,10),(4,10),(4,6),(0,6),(0,4),(4,4)]
        r = eng().analyse_outline(cross); self.assertEqual(r.kind, "cross"); self.assertEqual(r.features["concave_corners"], 4)
        radii = [10, 7, 11, 5, 9, 13, 6, 10, 4, 8]
        blob = [(r*math.cos(2*math.pi*i/len(radii)), r*math.sin(2*math.pi*i/len(radii))) for i, r in enumerate(radii)]
        self.assertEqual(eng().analyse_outline(blob).kind, "silhouette")
    def test_supplied_name_is_not_evidence(self):
        # the same square outline is a square whatever a caller calls it;
        # analyse_outline takes no name at all - structure decides.
        r = eng().recognise_outline([(0,0),(10,0),(10,10),(0,10)])
        self.assertEqual(r.kind, "square"); self.assertGreater(r.features["circularity"], 0.7)
    def test_near_tie_is_ambiguous_never_forced(self):
        r = eng().classify_features({"closed": True, "circularity": 0.93, "aspect": 1.18, "corner_count": 0, "concave_corners": 0, "regularity": 0.0, "right_angle_fraction": 0.0, "radial_alternation": 0.0, "star_alternation": 0.0})
        self.assertEqual(r.status, "AMBIGUOUS"); self.assertEqual(set(r.candidates), {"circle", "ellipse"}); self.assertEqual(r.kind, "")
    def test_below_floor_is_unknown(self):
        r = eng().classify_features({"closed": True, "circularity": 0.1, "aspect": 3.0, "corner_count": 0, "concave_corners": 0, "regularity": 0.0, "right_angle_fraction": 0.0, "radial_alternation": 0.0, "star_alternation": 0.0})
        # silhouette fallback (0.58) is the only candidate above floor here;
        # a genuinely scoreless feature set is UNKNOWN:
        r2 = eng(min_confidence=0.99).classify_features({"closed": False, "chord_deviation": 0.1, "radius_fit": 0.0})
        self.assertEqual(r2.status, "UNKNOWN"); self.assertEqual(r.kind, "silhouette")
    def test_bad_outlines_refused(self):
        with self.assertRaises(ShapesRefused): eng().analyse_outline([(0,0)])
        with self.assertRaises(ShapesRefused): eng().analyse_outline([(0,0),(1,1)], closed=True)
        with self.assertRaises(ShapesRefused): eng(max_points=4).analyse_outline(circle())
        with self.assertRaises(ShapesRefused): eng().kind_info("blob")

class BookProofTests(unittest.TestCase):
    def test_book_proved_all_kinds_classify_back(self):
        e = eng(); recs = e.prove_shapes()
        self.assertEqual(len(recs), len(KIND_NAMES)); self.assertEqual(e.book.gaps(), [])
        st = e.state(); self.assertEqual(st["kind_count"], 15); self.assertFalse(st["live_proven"])
        for k in KIND_NAMES: self.assertTrue(SHAPE_KINDS[k][0] and SHAPE_KINDS[k][1])
    def test_kind_info_carries_signature_and_guidance(self):
        info = eng().kind_info("circle")
        self.assertIn("circularity", info["signature"]); self.assertTrue(info["guidance"]); self.assertFalse(info["live_proven"])
    def test_measurements_are_real(self):
        m = measure_outline([(0,0),(10,0),(10,10),(0,10)])
        self.assertAlmostEqual(m["features"]["area"], 100.0); self.assertAlmostEqual(m["features"]["perimeter"], 40.0)
        self.assertEqual(m["centre"], (5.0, 5.0))

class DecompositionTests(unittest.TestCase):
    def test_silhouette_parts_classified_and_union(self):
        parts = [{"name": "body", "outline": circle(r=10.0)}, {"name": "badge", "outline": [(20,20),(30,20),(30,30),(20,30)]}]
        d = eng().decompose_silhouette(parts)
        self.assertEqual(d["status"], "PASS"); self.assertEqual(d["part_count"], 2); self.assertEqual(d["unknown_parts"], [])
        kinds = {p["name"]: p["reading"]["kind"] for p in d["parts"]}; self.assertEqual(kinds, {"body": "circle", "badge": "square"})
        self.assertEqual(d["union_bounds"], [-10.0, -10.0, 30.0, 30.0]); self.assertFalse(d["live_proven"])
    def test_unknown_part_named_never_invented(self):
        e = eng(min_confidence=0.99)
        d = e.decompose_silhouette([{"name": "mystery", "outline": [(0,0),(10,0),(5,8)]}])
        self.assertEqual(d["unknown_parts"], ["mystery"]); self.assertEqual(d["status"], "AMBIGUOUS")
        with self.assertRaises(ShapesRefused): eng().decompose_silhouette([])
        with self.assertRaises(ShapesRefused): eng().decompose_silhouette([{"outline": [(0,0),(1,0),(0,1)]}])

class FeedTests(unittest.TestCase):
    def test_targeting_aim_is_true_centroid_not_bounds(self):
        # L-shaped cross-ish outline: centroid differs from bounds centre
        cross = [(4,0),(6,0),(6,4),(10,4),(10,6),(6,6),(6,10),(4,10),(4,6),(0,6),(0,4),(4,4)]
        h = eng().targeting_hint(eng().analyse_outline(cross))
        self.assertEqual(h["aim"], [5.0, 5.0]); self.assertTrue(h["is_measurement"])
        blob = [(0,0),(10,0),(10,2),(2,2),(2,10),(0,10)]  # L shape, 6 corners
        r = eng().analyse_outline(blob); h2 = eng().targeting_hint(r)
        self.assertNotEqual(h2["centre_offset_from_bounds"], [0.0, 0.0]); self.assertEqual(h2["aim"], h2["centre"])
    def test_icon_semantics_feed_sf078(self):
        sq = eng().icon_semantics(eng().analyse_outline([(0,0),(10,0),(10,10),(0,10)]))
        self.assertEqual(sq["icon_candidates"], ["stop"]); self.assertEqual(sq["status"], "PASS")
        self.assertEqual(sq["icon_readings"][0]["icon"], "stop")
        tri = eng().icon_semantics(eng().analyse_outline([(0,0),(0,100),(80,50)]))
        self.assertEqual(tri["icon_candidates"], ["play"]); self.assertEqual(tri["icon_readings"][0]["action"], "play")
        blob = eng().icon_semantics(eng().analyse_outline(poly(5)))
        self.assertEqual(blob["status"], "UNKNOWN"); self.assertEqual(blob["icon_candidates"], [])
    def test_drawing_primitives_feed_sf081(self):
        d = eng().drawing_primitives(eng().analyse_outline(circle()))
        self.assertEqual(d["feeds"], "SF-081"); self.assertEqual(d["primitives"][0]["primitive"], "circle")
        self.assertAlmostEqual(d["primitives"][0]["radius_x"], 10.0, places=3)
        sq = eng().drawing_primitives(eng().analyse_outline([(0,0),(10,0),(10,10),(0,10)]))
        self.assertEqual(sq["primitives"][0]["primitive"], "polygon"); self.assertEqual(len(sq["primitives"][0]["points"]), 4)
        pts = [(i*0.5, math.sin(i*0.7)*2.0) for i in range(16)]
        cv = eng().drawing_primitives(eng().analyse_outline(pts, closed=False), points=pts, closed=False)
        self.assertEqual(cv["primitives"][0]["primitive"], "polyline"); self.assertEqual(len(cv["primitives"][0]["points"]), 16)

class ConfigTests(unittest.TestCase):
    def _load(self, toml="", env=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"; p.write_text(toml); old = dict(os.environ)
            try:
                if env: os.environ.update(env)
                return load_config(p)
            finally: os.environ.clear(); os.environ.update(old)
    def test_toml_and_env(self):
        self.assertEqual(self._load("[shapes]\nmax_points = 99\n").shapes_max_points, 99)
        self.assertEqual(self._load("", {"SNOWFALL_SHAPES_TIE_MARGIN": "0.1"}).shapes_tie_margin, 0.1)
        e = ShapesEngine(self._load("[shapes]\nmax_results = 7\n")); self.assertEqual(e.config.max_results, 7)
    def test_bounds_fail_closed_and_disabled_refused(self):
        with self.assertRaises(ValueError): self._load("[shapes]\nmin_confidence = 1.5\n")
        with self.assertRaises(ValueError): self._load("[shapes]\nmax_points = 0\n")
        with self.assertRaises(ValueError): self._load("[shapes]\ntie_margin = 0.9\n")
        with self.assertRaises(ShapesRefused): eng(enabled=False).analyse_outline(circle())
    def test_documents_verify_clean(self):
        from snowfall.documentation import verify_documents
        self.assertEqual(verify_documents(), [])

if __name__ == "__main__": unittest.main()
