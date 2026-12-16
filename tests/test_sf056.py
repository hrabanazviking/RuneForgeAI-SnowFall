"""SF-056 battery: icon and visual element awareness (C-187).

Real paths throughout: the local leg runs its real pixel detection
(contrast segmentation + connected components + geometry) over scenes
rendered in-test with PIL; the vision leg is exercised over a real
local HTTP server (the SF-012 provider shape) and, for pure
cross-check units, an injected transport callable labelled as such.
Where this machine cannot support a claim (no live vision provider is
configured), the battery asserts the honest UNKNOWN instead.
"""
import json, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from snowfall.brain.verification import ABSENT, FAIL, PASS, UNKNOWN
from snowfall.brain.targeting import RUNG_CONFIDENCE, TargetResolver, TargetSnapshot, fingerprint_of
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal
from snowfall.protocol.frames import RawCapture
from snowfall.client.visual_awareness import (KNOWN_CLASSES, VISUAL_CLASSES, LocalVisualEngine,
    VisionVisualEngine, VisualCandidate, VisualCoverageLedger, VisualPerception,
    KnownVisualFixture, class_state_for, classify_geometry, cross_check_visual)

ROOT = Path(__file__).resolve().parent.parent
BG = (230, 230, 230)

def render_scene(shapes, size=(420, 320)):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", size, BG); d = ImageDraw.Draw(img)
    for kind, (x, y, w, h) in shapes:
        if kind == "button": d.rectangle([x, y, x + w - 1, y + h - 1], fill=(110, 110, 160))
        elif kind == "icon": d.rectangle([x, y, x + w - 1, y + h - 1], fill=(40, 40, 40))
        elif kind == "field": d.rectangle([x, y, x + w - 1, y + h - 1], fill=(255, 255, 255), outline=(30, 30, 30), width=3)
        elif kind == "menu": d.rectangle([x, y, x + w - 1, y + h - 1], fill=(160, 160, 160))
        elif kind == "blob": d.polygon([(x, y + h), (x + w // 3, y), (x + w, y + h // 2), (x + w // 2, y + h)], fill=(90, 90, 90))
    return RawCapture(pixels=img.tobytes(), width=img.width, height=img.height, channels=3, display="main")

SCENE = [("menu", (0, 0, 420, 24)), ("icon", (20, 50, 32, 32)),
         ("button", (80, 50, 120, 36)), ("field", (20, 120, 260, 34)),
         ("button", (80, 200, 120, 36))]
SCENE_EXPECTED = tuple((k, b) for k, b in SCENE)

class GeometryClassification(unittest.TestCase):
    def test_known_shapes(self):
        self.assertEqual(classify_geometry(32, 32, 1.0)[0], "icon")
        self.assertEqual(classify_geometry(120, 36, 1.0)[0], "button")
        self.assertEqual(classify_geometry(420, 24, 1.0)[0], "menu")
        self.assertEqual(classify_geometry(260, 34, 0.2)[0], "field")
    def test_unclassifiable_is_unknown_widget(self):
        cls, conf = classify_geometry(200, 150, 0.5)
        self.assertEqual(cls, "unknown-widget"); self.assertLess(conf, 0.5)
    def test_class_states(self):
        self.assertEqual(class_state_for("button", 0.9), PASS)
        self.assertEqual(class_state_for("button", 0.2), UNKNOWN)
        self.assertEqual(class_state_for("unknown-widget", 0.9), UNKNOWN)
        self.assertEqual(class_state_for("menu", 0.5), PASS)

class LocalLegRealDetection(unittest.TestCase):
    def setUp(self): self.engine = LocalVisualEngine()
    def test_detects_the_rendered_scene(self):
        res = self.engine.detect(render_scene(SCENE))
        self.assertTrue(res.available, res.detail)
        by_cls = {}
        for c in res.candidates: by_cls.setdefault(c.cls, []).append(c)
        for cls in ("menu", "icon", "button", "field"):
            self.assertIn(cls, by_cls, res.detail)
        self.assertEqual(len(by_cls["button"]), 2)
        for cls, bounds in SCENE_EXPECTED:
            hit = [c for c in res.candidates if c.cls == cls and
                   abs(c.bounds[0] - bounds[0]) <= 2 and abs(c.bounds[1] - bounds[1]) <= 2]
            self.assertTrue(hit, f"{cls} at {bounds}: {[(c.cls, c.bounds) for c in res.candidates]}")
    def test_blank_frame_detects_nothing(self):
        res = self.engine.detect(render_scene([]))
        self.assertTrue(res.available); self.assertEqual(res.candidates, [])
    def test_blob_is_unknown_widget_not_dressed_up(self):
        res = self.engine.detect(render_scene([("blob", (40, 40, 180, 140))]))
        self.assertTrue(any(c.cls == "unknown-widget" for c in res.candidates))
        self.assertFalse(any(c.cls in KNOWN_CLASSES and c.bounds[2] > 100 for c in res.candidates))
    def test_encoded_bytes_are_an_honest_unavailable(self):
        res = self.engine.detect(b"\x89PNG not raw pixels")
        self.assertFalse(res.available); self.assertEqual(res.state, UNKNOWN)

class VisionLeg(unittest.TestCase):
    def test_no_endpoint_is_unavailable(self):
        eng = VisionVisualEngine()
        self.assertFalse(eng.available())
        res = eng.detect(render_scene(SCENE))
        self.assertFalse(res.available); self.assertEqual(res.state, UNKNOWN)
    def test_transport_detections_parsed_and_clamped(self):
        def transport(payload):
            self.assertIn("image_b64", payload)
            return {"detections": [
                {"cls": "button", "label": "Launch", "bounds": [80, 50, 120, 36], "confidence": 0.9},
                {"cls": "giraffe", "label": "?", "bounds": [0, 0, 10, 10], "confidence": 0.4},
                {"cls": "icon", "label": "gear", "bounds": [0, 0, 0, 0], "confidence": 0.9}]}
        res = VisionVisualEngine(transport=transport).detect(render_scene(SCENE))
        self.assertTrue(res.available)
        self.assertEqual(len(res.candidates), 2)
        self.assertEqual(res.candidates[1].cls, "unknown-widget")
    def _serve(self, detections):
        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.dumps({"detections": detections}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            def log_message(self, *a): pass
        srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv, f"http://127.0.0.1:{srv.server_address[1]}/detect"
    def test_vision_leg_over_real_http(self):
        srv, url = self._serve([{"cls": "button", "label": "Launch", "bounds": [80, 50, 120, 36], "confidence": 0.88}])
        try:
            res = VisionVisualEngine(endpoint=url, timeout_s=5.0).detect(render_scene(SCENE))
            self.assertTrue(res.available, res.detail)
            self.assertEqual(res.candidates[0].label, "Launch")
        finally: srv.shutdown()
    def test_dead_endpoint_is_unavailable_not_a_hang(self):
        res = VisionVisualEngine(endpoint="http://127.0.0.1:1/detect", timeout_s=1.0).detect(render_scene(SCENE))
        self.assertFalse(res.available)

class CrossCheck(unittest.TestCase):
    def test_agreement_and_conflict(self):
        local = [VisualCandidate("button", (80, 50, 120, 36), 0.8, source="local"),
                 VisualCandidate("icon", (20, 50, 32, 32), 0.8, source="local")]
        vision = [VisualCandidate("button", (80, 50, 120, 36), 0.9, label="Launch", source="vision"),
                  VisualCandidate("field", (20, 50, 32, 32), 0.7, source="vision")]
        cc = cross_check_visual(local, vision)
        self.assertEqual(len(cc.agreements), 1); self.assertEqual(len(cc.conflicts), 1)

class PerceptionFusion(unittest.TestCase):
    def test_elements_carry_class_confidence_and_rung(self):
        vp = VisualPerception(local_engine=LocalVisualEngine(), vision_engine=VisionVisualEngine())
        result = vp.perceive(render_scene(SCENE), frame_seq=7, geometry_version=3)
        self.assertEqual(result.state, PASS)
        self.assertTrue(result.elements)
        for el in result.elements:
            d = el.to_dict()
            self.assertIn(d["cls"], VISUAL_CLASSES); self.assertTrue(d["visual"])
            self.assertEqual(d["rung"], "vision"); self.assertEqual(d["rung_confidence"], RUNG_CONFIDENCE["vision"])
            self.assertEqual(d["frame_seq"], 7); self.assertTrue(d["id"].startswith("vis_7:"))
            self.assertIn(d["class_state"], (PASS, UNKNOWN))
        known = [e for e in result.elements if e.cls in KNOWN_CLASSES]
        self.assertTrue(known and all(e.class_state == PASS for e in known))
    def test_both_legs_agreement_compounds_conflict_keeps_both(self):
        def transport(payload):
            return {"detections": [
                {"cls": "button", "label": "Launch", "bounds": [80, 50, 120, 36], "confidence": 0.9},
                {"cls": "menu", "label": "wrong", "bounds": [20, 50, 32, 32], "confidence": 0.7}]}
        journal = Journal()
        vp = VisualPerception(local_engine=LocalVisualEngine(),
                              vision_engine=VisionVisualEngine(transport=transport), journal=journal)
        result = vp.perceive(render_scene(SCENE), frame_seq=1)
        agreed = [e for e in result.elements if e.cross_state == "agree"]
        self.assertTrue(agreed); self.assertEqual(set(agreed[0].witnesses), {"visual-local", "visual-vision"})
        self.assertEqual(agreed[0].label, "Launch")
        self.assertGreater(agreed[0].confidence, 0.85)
        icon_place = [e for e in result.elements if e.bounds == (20, 50, 32, 32)]
        self.assertEqual(len(icon_place), 2)
        self.assertEqual(len(result.cross.conflicts), 1)
        self.assertTrue(any(e["kind"] == "visual_cross_conflict" for e in journal.entries))
    def test_no_leg_available_is_unknown(self):
        vp = VisualPerception(local_engine=None, vision_engine=VisionVisualEngine())
        result = vp.perceive(render_scene(SCENE), frame_seq=1)
        self.assertEqual(result.state, UNKNOWN); self.assertEqual(result.elements, [])
    def test_min_confidence_filter(self):
        vp = VisualPerception(local_engine=LocalVisualEngine(), vision_engine=None, min_confidence=0.95)
        result = vp.perceive(render_scene(SCENE), frame_seq=1)
        self.assertEqual(result.elements, [])

class TreeFusion(unittest.TestCase):
    def _vp(self, journal=None):
        return VisualPerception(local_engine=LocalVisualEngine(), vision_engine=VisionVisualEngine(), journal=journal)
    def test_tree_agreement_compounds(self):
        vp = self._vp()
        ax = [{"id": "t:0", "role": "button", "name": "Launch", "bounds": [80, 50, 120, 36]}]
        result = vp.perceive(render_scene(SCENE), frame_seq=2, ax_elements=ax)
        fused = [e for e in result.elements if e.tree_state == "agree"]
        self.assertTrue(fused); self.assertIn("tree", fused[0].witnesses)
        self.assertEqual(len(result.fusion["agreements"]), 1)
    def test_tree_disagreement_journaled_both_survive(self):
        journal = Journal()
        vp = self._vp(journal=journal)
        ax = [{"id": "t:0", "role": "menu", "name": "File", "bounds": [80, 50, 120, 36]}]
        result = vp.perceive(render_scene(SCENE), frame_seq=2, ax_elements=ax)
        self.assertEqual(len(result.fusion["disagreements"]), 1)
        self.assertTrue(any(e.tree_state == "disagree" for e in result.elements))
        self.assertTrue(any(e["kind"] == "visual_tree_disagreement" for e in journal.entries))

class TargetingDiscipline(unittest.TestCase):
    def _perceived(self):
        def transport(payload):
            return {"detections": [{"cls": "button", "label": "Launch", "bounds": [80, 50, 120, 36], "confidence": 0.9}]}
        vp = VisualPerception(local_engine=LocalVisualEngine(),
                              vision_engine=VisionVisualEngine(transport=transport))
        vp.perceive(render_scene(SCENE), frame_seq=5)
        return vp
    def test_visual_search_four_states(self):
        vp = VisualPerception(local_engine=LocalVisualEngine(), vision_engine=VisionVisualEngine())
        state, hit = vp.visual_search("Launch")
        self.assertEqual((state, hit), (UNKNOWN, None))
        vp = self._perceived()
        state, hit = vp.visual_search("Launch")
        self.assertEqual(state, PASS); self.assertEqual(hit["bounds"], [80, 50, 120, 36])
        self.assertEqual(hit["rung_confidence"], 0.5)
        state, hit = vp.visual_search("no such control anywhere")
        self.assertEqual((state, hit), (ABSENT, None))
        self.assertIsNotNone(vp.vision_ground("Launch"))
        self.assertIsNone(vp.vision_ground("no such control anywhere"))
    def test_fingerprint_excludes_bounds_and_id(self):
        vp = self._perceived()
        el = [e for e in vp.last_result.elements if e.label == "Launch"][0]
        ref = vp.capture_ref(el, app="fixture", window="main")
        moved = dict(el.to_dict()); moved["bounds"] = [300, 260, 120, 36]; moved["id"] = "vis_99:0"
        fp_b = fingerprint_of(moved, app="fixture", window="main", ordinal=0)
        self.assertEqual(ref.fingerprint.identity(), fp_b.identity())
    def test_moved_visual_element_resolves_semantically(self):
        vp = self._perceived()
        el = [e for e in vp.last_result.elements if e.label == "Launch"][0]
        ref = vp.capture_ref(el, app="fixture", window="main")
        fresh_dict = dict(el.to_dict()); fresh_dict["bounds"] = [300, 260, 120, 36]
        fresh = TargetSnapshot(elements=[fresh_dict], app="fixture", window="main", table_id="vis_6", frame_seq=6)
        resolver = TargetResolver(snapshot_provider=lambda: fresh)
        res = resolver.resolve_at_injection(ref, fresh=fresh)
        self.assertEqual(res.status, "moved"); self.assertEqual(res.rung, "semantic")
        self.assertEqual(res.confidence, 1.0)
        gone = TargetResolver(snapshot_provider=lambda: TargetSnapshot(elements=[], app="fixture", window="main"))
        res2 = gone.resolve_at_injection(ref)
        self.assertEqual(res2.status, "stale"); self.assertTrue(res2.stale_class)

class CoverageLedgerTests(unittest.TestCase):
    def test_measured_pass_and_verified_absent(self):
        ledger = VisualCoverageLedger(threshold=0.8)
        scene2 = [("icon", (20, 50, 32, 32)), ("button", (80, 50, 120, 36))]
        fixtures = [KnownVisualFixture(image=render_scene(SCENE), expected=SCENE_EXPECTED),
                    KnownVisualFixture(image=render_scene(scene2), expected=tuple(scene2))]
        ledger.measure(LocalVisualEngine(), fixtures)
        for cls in ("button", "icon", "field", "menu"):
            self.assertEqual(ledger.coverage_for(cls).state, PASS, ledger.coverage_for(cls).detail)
        self.assertEqual(ledger.coverage_for("unknown-widget").state, ABSENT)
    def test_unmeasured_is_unknown(self):
        ledger = VisualCoverageLedger()
        self.assertEqual(ledger.coverage_for("button").state, UNKNOWN)
        self.assertIn("unmeasured", ledger.coverage_for("button").detail)
    def test_wrong_expectation_measures_fail(self):
        ledger = VisualCoverageLedger(threshold=0.8)
        fx = [KnownVisualFixture(image=render_scene([]), expected=(("button", (10, 10, 100, 30)),))]
        ledger.measure(LocalVisualEngine(), fx)
        self.assertEqual(ledger.coverage_for("button").state, FAIL)
    def test_unavailable_engine_is_unknown(self):
        class Dead:
            name = "dead"
            def available(self): return False
            def detect(self, image): raise AssertionError("must not be called")
        ledger = VisualCoverageLedger(); ledger.measure(Dead(), [])
        self.assertEqual(ledger.coverage_for("icon").state, UNKNOWN)

class ConfigWiring(unittest.TestCase):
    def test_env_and_toml_and_validation(self):
        import os, tempfile
        old = os.environ.get("SNOWFALL_VISUAL_MIN_CONFIDENCE")
        os.environ["SNOWFALL_VISUAL_MIN_CONFIDENCE"] = "0.25"
        try: self.assertEqual(load_config().visual_min_confidence, 0.25)
        finally:
            if old is None: os.environ.pop("SNOWFALL_VISUAL_MIN_CONFIDENCE", None)
            else: os.environ["SNOWFALL_VISUAL_MIN_CONFIDENCE"] = old
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "c.toml"; p.write_text('[visual]\nprovider = "acme"\ncontrast = 55\n')
            cfg = load_config(p); self.assertEqual(cfg.visual_provider, "acme"); self.assertEqual(cfg.visual_contrast, 55)
            p.write_text('[visual]\ncoverage_threshold = 1.5\n')
            with self.assertRaises(ValueError): load_config(p)
            p.write_text('[visual]\ncontrast = 3\n')
            with self.assertRaises(ValueError): load_config(p)
        cfg = load_config(ROOT / "config.example.toml")
        self.assertTrue(cfg.visual_enabled)
    def test_from_config_builds_legs(self):
        cfg = Config()
        vp = VisualPerception.from_config(cfg)
        self.assertIsNotNone(vp.local_engine); self.assertFalse(vp.vision_engine.available())
        ledger = VisualCoverageLedger.from_config(cfg)
        self.assertEqual(ledger.threshold, cfg.visual_coverage_threshold)

if __name__ == "__main__":
    unittest.main()
