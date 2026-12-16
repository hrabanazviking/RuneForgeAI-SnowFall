"""SF-088 battery: vector graphics (C-219).
Real code paths: DUAL awareness - an SVG read STRUCTURALLY as the
exact geometry it describes (path grammar incl. relative/H/V/S/T/arc
commands, primitives, groups, baked transforms, strokes, fills,
gradients) and VISUALLY as a picture (Beziers evaluated, paths
measured, documents rasterised and compared); structural edits
verified structurally by serialise -> re-parse -> exact geometry
comparison, visual results verified visually by raster agreement /
IoU; node editing (move, true Bezier split insert, delete, convert);
path operations (union/intersection/difference/exclusion) with the
area identity checked; tracing a bitmap to a contour; type on a
path by arc length; SF-083 shapes read and written through the same
geometry; config via TOML/env only, bounds fail closed.
Fixture numbers; live_proven=False throughout."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.vector import VectorEngine, VectorRefused, VectorConfig, parse_path, cubic_point, quad_point
from snowfall.config import load_config

def eng(**kw): return VectorEngine(VectorConfig(**kw))
def doc(e, w=100, h=100): return e.create_document("t", w, h)["doc_id"]

class KnowledgeTests(unittest.TestCase):
    def test_all_ten_topics_with_assumptions_stated(self):
        e = eng(); topics = e.topics()["topics"]
        self.assertEqual(topics, ["beziers", "fills", "gradients", "nodes", "path_operations", "paths", "strokes", "svg_structure", "tracing", "type_on_path"])
        for t in topics:
            k = e.knowledge(t); self.assertTrue(k["formula"]); self.assertTrue(k["assumptions"]); self.assertFalse(k["live_proven"])
    def test_unknown_topic_refused_never_invented(self):
        with self.assertRaises(VectorRefused): eng().knowledge("teleportation")

class StructuralReadingTests(unittest.TestCase):
    def test_path_grammar_absolute_relative_hv(self):
        segs = parse_path("M 10 10 h 20 v 20 l -20 0 z")
        self.assertEqual(segs[0], ("M", (10.0, 10.0))); self.assertEqual(segs[1], ("L", (30.0, 10.0)))
        self.assertEqual(segs[2], ("L", (30.0, 30.0))); self.assertEqual(segs[3], ("L", (10.0, 30.0))); self.assertEqual(segs[4], ("Z",))
    def test_smooth_commands_reflect_control_points(self):
        segs = parse_path("M 0 0 C 10 0 20 10 30 10 S 50 20 60 10")
        self.assertEqual(segs[2][0], "C"); self.assertEqual(segs[2][1], (40.0, 10.0))  # reflection of (20,10) about (30,10)
        q = parse_path("M 0 0 Q 10 10 20 0 T 40 0")
        self.assertEqual(q[2][1], (30.0, -10.0))
    def test_malformed_path_refused_by_name(self):
        for bad in ("", "L 10 10", "M 0 0 C 1 2", "M 0 0 X 5 5", "M 0"):
            with self.assertRaises(VectorRefused, msg=bad): parse_path(bad)
    def test_svg_parse_exact_geometry_and_paint(self):
        e = eng(); out = e.parse_svg('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80" viewBox="0 0 100 80"><rect x="5" y="6" width="10" height="20" fill="#ff0000" stroke="#000000" stroke-width="2"/></svg>')
        self.assertEqual(out["view_box"], [0.0, 0.0, 100.0, 80.0]); self.assertEqual(out["unsupported_elements"], [])
        el = e.describe_element(out["doc_id"], out["element_ids"][0])
        self.assertEqual(el["bounds"], [5.0, 6.0, 15.0, 26.0]); self.assertEqual(el["area"], 200.0)
        self.assertEqual(el["paint"]["fill"]["hex"], "#ff0000"); self.assertEqual(el["paint"]["stroke_width"], 2.0)
    def test_group_transform_baked_into_geometry(self):
        e = eng(); out = e.parse_svg('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><g transform="translate(10 5) scale(2)"><rect x="0" y="0" width="10" height="10"/></g></svg>')
        el = e.describe_element(out["doc_id"], out["element_ids"][0])
        self.assertEqual(el["bounds"], [10.0, 5.0, 30.0, 25.0]); self.assertEqual(el["area"], 400.0)
    def test_unsupported_element_named_not_dropped_silently(self):
        e = eng(); out = e.parse_svg('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><image href="x.png"/><rect x="0" y="0" width="5" height="5"/></svg>')
        self.assertEqual(out["unsupported_elements"], ["image"]); self.assertEqual(out["element_count"], 1)
    def test_non_svg_and_broken_xml_refused(self):
        with self.assertRaises(VectorRefused): eng().parse_svg("<html></html>")
        with self.assertRaises(VectorRefused): eng().parse_svg("<svg><rect")

class BezierAndMeasureTests(unittest.TestCase):
    def test_cubic_and_quadratic_exact_points(self):
        self.assertEqual(cubic_point((0, 0), (0, 10), (20, 10), (20, 0), 0.5), (10.0, 7.5))
        self.assertEqual(quad_point((0, 0), (10, 10), (20, 0), 0.5), (10.0, 5.0))
        self.assertEqual(cubic_point((1, 2), (3, 4), (5, 6), (7, 8), 0.0), (1.0, 2.0))
        self.assertEqual(cubic_point((1, 2), (3, 4), (5, 6), (7, 8), 1.0), (7.0, 8.0))
    def test_arc_flattens_to_semicircle(self):
        e = eng(); d = doc(e); el = e.add_path(d, "M 0 0 A 10 10 0 0 1 20 0")
        m = e.measure_path(d, el["element_id"])
        self.assertAlmostEqual(m["length"], 31.4159, delta=1.0); self.assertEqual(m["bounds"][0], 0.0); self.assertEqual(m["bounds"][2], 20.0)
        self.assertAlmostEqual(max(abs(m["bounds"][1]), abs(m["bounds"][3])), 10.0, delta=0.6)
    def test_length_bounds_area_and_point_at(self):
        e = eng(); d = doc(e); el = e.add_path(d, "M 0 0 L 30 0 L 30 40")
        m = e.measure_path(d, el["element_id"]); self.assertEqual(m["length"], 70.0); self.assertEqual(m["bounds"], [0.0, 0.0, 30.0, 40.0]); self.assertFalse(m["closed"])
        p = e.point_at(d, el["element_id"], 0.5); self.assertEqual(p["point"], [30.0, 5.0]); self.assertEqual(p["angle_deg"], 90.0)
        sq = e.add_shape(d, "rect", x=0, y=0, width=10, height=10)
        msq = e.measure_path(d, sq["element_id"]); self.assertTrue(msq["closed"]); self.assertEqual(msq["area"], 100.0); self.assertEqual(msq["length"], 40.0)

class PaintAndGradientTests(unittest.TestCase):
    def test_gradient_interpolation_exact(self):
        e = eng(); d = doc(e); e.define_gradient(d, "g", [(0.0, "#000000", 1.0), (1.0, "#ffffff", 0.5)])
        self.assertEqual(e.gradient_color(d, "g", 0.5)["hex"], "#808080"); self.assertEqual(e.gradient_color(d, "g", 0.5)["opacity"], 0.75)
        self.assertEqual(e.gradient_color(d, "g", 0.0)["hex"], "#000000"); self.assertEqual(e.gradient_color(d, "g", 1.0)["hex"], "#ffffff")
        with self.assertRaises(VectorRefused): e.gradient_color(d, "nope", 0.5)
        with self.assertRaises(VectorRefused): e.define_gradient(d, "bad", [(1.5, "#000000", 1.0)])
    def test_gradient_parsed_from_svg_defs(self):
        e = eng(); out = e.parse_svg('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><defs><linearGradient id="sky"><stop offset="0" stop-color="#000000"/><stop offset="1" stop-color="#ffffff"/></linearGradient></defs><rect x="0" y="0" width="10" height="10" fill="url(#sky)"/></svg>')
        el = e.describe_element(out["doc_id"], out["element_ids"][0])
        self.assertEqual(el["paint"]["fill"], {"kind": "gradient", "ref": "sky"})
        self.assertEqual(e.gradient_color(out["doc_id"], "sky", 0.5)["hex"], "#808080")
    def test_set_paint_and_stroke_discipline(self):
        e = eng(); d = doc(e); el = e.add_shape(d, "circle", cx=50, cy=50, r=10)
        out = e.set_paint(d, el["element_id"], fill="#00ff00", stroke="blue", stroke_width=3.0)
        self.assertEqual(out["paint"]["fill"]["hex"], "#00ff00"); self.assertEqual(out["paint"]["stroke"]["hex"], "#0000ff"); self.assertEqual(out["paint"]["stroke_width"], 3.0)
        with self.assertRaises(VectorRefused): e.set_paint(d, el["element_id"], stroke_width=-1.0)
        with self.assertRaises(VectorRefused): e.set_paint(d, el["element_id"], fill="chartreuse-ish")

class NodeEditingTests(unittest.TestCase):
    def test_move_node_changes_geometry_and_is_named(self):
        e = eng(); d = doc(e); el = e.add_shape(d, "rect", x=0, y=0, width=10, height=10)
        out = e.move_node(d, el["element_id"], 2, (20, 10))
        self.assertEqual(out["bounds"], [0.0, 0.0, 20.0, 10.0]); self.assertIn("node_moved", out["actions"][0])
        with self.assertRaises(VectorRefused): e.move_node(d, el["element_id"], 4, (0, 0))  # Z has no node
    def test_insert_node_on_cubic_preserves_the_curve(self):
        e = eng(); d = doc(e); el = e.add_path(d, "M 0 0 C 10 10 20 10 30 0")
        before = e.measure_path(d, el["element_id"]); n0 = e.nodes(d, el["element_id"])["node_count"]
        out = e.insert_node(d, el["element_id"], 1, t=0.5)
        self.assertEqual(e.nodes(d, el["element_id"])["node_count"], n0 + 1)
        self.assertAlmostEqual(out["length"], before["length"], delta=0.5); self.assertEqual(out["bounds"], before["bounds"])
        mid = e.nodes(d, el["element_id"])["nodes"][1]; self.assertEqual(mid["point"], [15.0, 7.5])  # the true Bezier midpoint
    def test_insert_node_on_line_and_refusals(self):
        e = eng(); d = doc(e); el = e.add_path(d, "M 0 0 L 10 0")
        e.insert_node(d, el["element_id"], 1, t=0.5)
        pts = e.describe_element(d, el["element_id"])["subpaths"][0]
        self.assertEqual(pts, [[0.0, 0.0], [5.0, 0.0], [10.0, 0.0]])
        with self.assertRaises(VectorRefused): e.insert_node(d, el["element_id"], 1, t=1.0)
        arc = e.add_path(d, "M 0 0 A 5 5 0 0 1 10 0")
        with self.assertRaises(VectorRefused): e.insert_node(d, arc["element_id"], 1)
    def test_delete_and_convert(self):
        e = eng(); d = doc(e); el = e.add_path(d, "M 0 0 L 10 0 L 10 10")
        out = e.delete_node(d, el["element_id"], 1)
        self.assertEqual(out["subpaths"][0], [[0.0, 0.0], [10.0, 10.0]])
        with self.assertRaises(VectorRefused): e.delete_node(d, el["element_id"], 0)
        el2 = e.add_path(d, "M 0 0 L 30 0")
        conv = e.convert_segment(d, el2["element_id"], 1, "cubic")
        self.assertAlmostEqual(conv["length"], 30.0, delta=0.01)  # collinear controls: same geometry
        back = e.convert_segment(d, el2["element_id"], 1, "line")
        self.assertEqual(back["d"], "M 0.0 0.0 L 30.0 0.0")
        with self.assertRaises(VectorRefused): e.convert_segment(d, el2["element_id"], 1, "arc")

class PathOperationTests(unittest.TestCase):
    def _two_squares(self, e, d):
        a = e.add_shape(d, "rect", x=0, y=0, width=10, height=10)
        b = e.add_shape(d, "rect", x=5, y=5, width=10, height=10)
        return a["element_id"], b["element_id"]
    def test_four_operations_and_the_area_identity(self):
        e = eng(); d = doc(e); a, b = self._two_squares(e, d)
        inter = e.path_operation(d, a, b, "intersection"); self.assertAlmostEqual(inter["result_area"], 25.0, places=4)
        union = e.path_operation(d, a, b, "union"); self.assertAlmostEqual(union["result_area"], 175.0, places=4)
        diff = e.path_operation(d, a, b, "difference"); self.assertAlmostEqual(diff["result_area"], 75.0, places=4)
        excl = e.path_operation(d, a, b, "exclusion"); self.assertAlmostEqual(excl["result_area"], 150.0, places=4)
        self.assertAlmostEqual(union["result_area"], inter["subject_area"] + inter["clip_area"] - inter["result_area"], places=4)
    def test_disjoint_union_and_containment_difference_hole(self):
        e = eng(); d = doc(e)
        a = e.add_shape(d, "rect", x=0, y=0, width=4, height=4); b = e.add_shape(d, "rect", x=10, y=10, width=4, height=4)
        u = e.path_operation(d, a["element_id"], b["element_id"], "union")
        self.assertEqual(u["polygons"], 2); self.assertAlmostEqual(u["result_area"], 32.0, places=4)
        big = e.add_shape(d, "rect", x=0, y=0, width=20, height=20); small = e.add_shape(d, "rect", x=5, y=5, width=10, height=10)
        diff = e.path_operation(d, big["element_id"], small["element_id"], "difference")
        self.assertEqual(diff["holes"], 1); self.assertAlmostEqual(diff["result_area"], 300.0, places=4)
        self.assertEqual(diff["paint"]["fill_rule"], "evenodd")  # the hole renders as a hole
    def test_degenerate_collinear_overlap_refused_by_name(self):
        e = eng(); d = doc(e)
        a = e.add_shape(d, "rect", x=0, y=0, width=10, height=10); b = e.add_shape(d, "rect", x=10, y=0, width=10, height=10)
        with self.assertRaises(VectorRefused): e.path_operation(d, a["element_id"], b["element_id"], "union")
        line = e.add_path(d, "M 0 0 L 5 5")
        with self.assertRaises(VectorRefused): e.path_operation(d, line["element_id"], a["element_id"], "union")
        with self.assertRaises(VectorRefused): e.path_operation(d, a["element_id"], b["element_id"], "xor-ish")

class TraceAndTypeTests(unittest.TestCase):
    def test_trace_block_contour_exact_bounds(self):
        e = eng(); d = doc(e)
        out = e.trace_bitmap(d, ["####", "####", "####", "####"], tolerance=0.1)
        self.assertEqual(out["bounds"], [0.0, 0.0, 4.0, 4.0]); self.assertEqual(out["area"], 16.0); self.assertEqual(out["contours_found"], 1)
    def test_trace_ring_reports_the_hole_contour(self):
        e = eng(); d = doc(e)
        out = e.trace_bitmap(d, ["###", "#.#", "###"], tolerance=0.1)
        self.assertEqual(out["contours_found"], 2); self.assertEqual(out["bounds"], [0.0, 0.0, 3.0, 3.0])
        with self.assertRaises(VectorRefused): e.trace_bitmap(d, ["...", "..."])
        with self.assertRaises(VectorRefused): e.trace_bitmap(d, ["##", "#"])
    def test_type_on_a_straight_path(self):
        e = eng(); d = doc(e); line = e.add_path(d, "M 0 0 L 100 0")
        lay = e.text_on_path(d, line["element_id"], "AB", advance=10.0)
        self.assertEqual([p["position"] for p in lay["placed"]], [[5.0, 0.0], [15.0, 0.0]])
        self.assertEqual([p["angle_deg"] for p in lay["placed"]], [0.0, 0.0]); self.assertEqual(lay["overflow"], [])
    def test_type_overflow_named_and_curve_angles_turn(self):
        e = eng(); d = doc(e); line = e.add_path(d, "M 0 0 L 24 0")
        lay = e.text_on_path(d, line["element_id"], "ABCD", advance=10.0)
        self.assertEqual(len(lay["placed"]), 2); self.assertEqual(lay["overflow"], ["C", "D"])
        corner = e.add_path(d, "M 0 0 L 50 0 L 50 50")
        lay2 = e.text_on_path(d, corner["element_id"], "ABCDEFGH", advance=10.0)
        angles = [p["angle_deg"] for p in lay2["placed"]]
        self.assertEqual(angles[:5], [0.0]*5); self.assertEqual(angles[5:], [90.0]*3)

class VerificationTests(unittest.TestCase):
    def test_structural_round_trip_passes_and_tamper_is_a_gap(self):
        e = eng(); d = doc(e)
        e.define_gradient(d, "g1", [(0.0, "#000000", 1.0), (1.0, "#ffffff", 1.0)])
        r = e.add_shape(d, "rect", x=1, y=2, width=10, height=10); e.set_paint(d, r["element_id"], fill="url(#g1)")
        e.add_path(d, "M 0 0 C 10 10 20 10 30 0 L 40 5 Z")
        v = e.verify_structural(d); self.assertEqual(v["status"], "PASS"); self.assertEqual(v["max_deviation"], 0.0)
        svg = e.serialize_svg(d)["svg"].replace("width=\"10.0\"", "width=\"12.0\"")
        v2 = e.verify_structural(d, svg_text=svg); self.assertEqual(v2["status"], "GAP"); self.assertTrue(v2["gaps"])
    def test_visual_same_picture_different_structure_agrees(self):
        e = eng(); d1 = doc(e); e.add_shape(d1, "rect", x=10, y=10, width=20, height=20)
        d2 = doc(e); e.add_path(d2, "M 10 10 L 30 10 L 30 30 L 10 30 Z")
        v = e.verify_visual(d1, d2, cols=20, rows=20)
        self.assertEqual(v["status"], "PASS"); self.assertEqual(v["iou"], 1.0); self.assertEqual(v["agreement"], 1.0)
        d3 = doc(e); e.add_shape(d3, "rect", x=10, y=10, width=40, height=20)
        v2 = e.verify_visual(d1, d3, cols=20, rows=20)
        self.assertEqual(v2["status"], "GAP"); self.assertLess(v2["iou"], 1.0)
        ras = e.rasterize(d1, cols=20, rows=20); self.assertEqual(ras["filled_cells"], 16)  # 4x4 cells of 5 units
    def test_edited_document_still_verifies_both_ways(self):
        e = eng(); d = doc(e); el = e.add_path(d, "M 0 0 C 10 10 20 10 30 0")
        e.insert_node(d, el["element_id"], 1, t=0.5)  # structural edit
        self.assertEqual(e.verify_structural(d)["status"], "PASS")
        self.assertEqual(e.verify_visual(d, d)["status"], "PASS")

class ShapesBridgeTests(unittest.TestCase):
    def test_outline_becomes_path_and_path_classifies_back(self):
        e = eng(); d = doc(e)
        out = e.from_shape_outline(d, [(0, 0), (10, 0), (10, 10), (0, 10)], closed=True)
        self.assertEqual(out["via"], "SF-083 shapes"); self.assertTrue(out["shape_kind"]); self.assertIn(out["shape_status"], ("PASS", "AMBIGUOUS"))
        back = e.classify_path(d, out["element_id"])
        self.assertEqual(back["reading"]["kind"], out["shape_kind"])
        rect = e.add_shape(d, "rect", x=0, y=0, width=10, height=10)
        self.assertEqual(e.classify_path(d, rect["element_id"])["reading"]["kind"], out["shape_kind"])

class ProofAndConfigTests(unittest.TestCase):
    def test_prove_vector_passes_and_state_honest(self):
        e = eng(); out = e.prove_vector(); self.assertEqual(out["status"], "PASS"); self.assertEqual(out["gaps"], [])
        st = e.state(); self.assertFalse(st["live_proven"]); self.assertEqual(st["mechanism"], "vector")
    def test_disabled_and_bounds_refused(self):
        with self.assertRaises(VectorRefused): VectorEngine(VectorConfig(enabled=False)).create_document("x")
        e = eng(max_documents=1); e.create_document("one")
        with self.assertRaises(VectorRefused): e.create_document("two")
        with self.assertRaises(VectorRefused): eng().create_document("flat", width=0)
    def test_config_toml_env_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd)/"c.toml"; p.write_text("[vector]\ncurve_samples = 32\n")
            cfg = load_config(p); self.assertEqual(cfg.vector_curve_samples, 32)
            e = VectorEngine(cfg); self.assertEqual(e.config.curve_samples, 32)
            os.environ["SNOWFALL_VECTOR_CURVE_SAMPLES"] = "8"
            try: self.assertEqual(load_config(p).vector_curve_samples, 8)
            finally: del os.environ["SNOWFALL_VECTOR_CURVE_SAMPLES"]
            p.write_text("[vector]\ncurve_samples = 1\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[vector]\nverify_tolerance = 0.0\n")
            with self.assertRaises(ValueError): load_config(p)
    def test_engine_from_full_config(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd)/"c.toml"; p.write_text("[vector]\ndefault_advance = 12.5\n")
            e = VectorEngine(load_config(p)); self.assertEqual(e.config.default_advance, 12.5)
            d = doc(e); line = e.add_path(d, "M 0 0 L 100 0")
            lay = e.text_on_path(d, line["element_id"], "A")
            self.assertEqual(lay["placed"][0]["position"], [6.25, 0.0])
    def test_documents_verify_clean(self):
        from snowfall.documentation import verify_documents
        self.assertEqual(verify_documents(), [])

if __name__ == "__main__": unittest.main()
