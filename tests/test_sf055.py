"""SF-055 battery: text awareness (C-186).

Real paths throughout: the local leg drives the machine's real
tesseract binary over fixture images rendered in-test from known text
(PIL + system fonts); the vision leg is exercised over a real local
HTTP server (the SF-012 provider shape) and, for pure cross-check
units, an injected transport callable labelled as such. Where the
machine cannot support a claim (tesseract carries English data only),
the battery asserts the honest UNKNOWN instead of a green claim.
"""
import json, os, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from snowfall.brain.verification import FAIL, PASS, UNKNOWN
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal
from snowfall.protocol.frames import RawCapture
from snowfall.client.text_awareness import (CoverageLedger, KnownTextFixture, OcrRun,
    TesseractOcrEngine, TextPerception, VisionOcrEngine, cross_check, detect_script,
    image_to_pgm, language_for_text, text_accuracy)

ROOT = Path(__file__).resolve().parent.parent

def font_for(lang):
    out = subprocess.run(["fc-match", "-f", "%{file}", f":lang={lang}"], capture_output=True, text=True)
    p = out.stdout.strip()
    return p if p and Path(p).exists() else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

def render_capture(text, lang="en", size=44):
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(font_for(lang), size)
    img = Image.new("RGB", (900, 160), "white"); d = ImageDraw.Draw(img)
    d.text((30, 50), text, fill="black", font=font)
    return RawCapture(pixels=img.tobytes(), width=img.width, height=img.height, channels=3, display="main")

class ScriptDetection(unittest.TestCase):
    def test_scripts(self):
        cases = {"Hello world": "Latin", "Привет мир": "Cyrillic", "Καλημέρα": "Greek",
                 "مرحبا بالعالم": "Arabic", "שלום עולם": "Hebrew", "你好世界": "Han",
                 "こんにちは": "Hiragana", "カタカナ": "Katakana", "안녕하세요": "Hangul",
                 "नमस्ते दुनिया": "Devanagari", "สวัสดี": "Thai", "բարև": "Armenian",
                 "გამარჯობა": "Georgian", "ሰላም": "Ethiopic"}
        for text, script in cases.items(): self.assertEqual(detect_script(text), script, text)
    def test_language_tags_follow_script(self):
        self.assertEqual(language_for_text("Привет"), "ru"); self.assertEqual(language_for_text("こんにちは"), "ja")
        self.assertEqual(language_for_text("你好"), "zh"); self.assertEqual(language_for_text("مرحبا"), "ar")
        self.assertEqual(language_for_text("Hello"), "en")
    def test_hint_wins_and_digits_are_und(self):
        self.assertEqual(language_for_text("Bonjour", hint="fr"), "fr")
        self.assertEqual(language_for_text("12345"), "und")
    def test_run_carries_script_and_language(self):
        r = OcrRun(text="Привет мир", bounds=(1, 2, 30, 10), confidence=0.9)
        self.assertEqual((r.script, r.language), ("Cyrillic", "ru"))

class AccuracyMath(unittest.TestCase):
    def test_accuracy(self):
        self.assertEqual(text_accuracy("hello world", "hello world"), 1.0)
        self.assertGreater(text_accuracy("hello world", "hello worlb"), 0.85)
        self.assertLess(text_accuracy("hello world", "zzzz zzzzz"), 0.3)
        self.assertEqual(text_accuracy("", ""), 1.0)
    def test_pgm_conversion(self):
        cap = RawCapture(pixels=bytes([255, 0, 0, 0, 255, 0]), width=2, height=1, channels=3)
        pgm = image_to_pgm(cap); self.assertTrue(pgm.startswith(b"P5\n2 1\n255\n")); self.assertEqual(len(pgm), len(b"P5\n2 1\n255\n") + 2)

class LocalLegRealTesseract(unittest.TestCase):
    def setUp(self): self.engine = TesseractOcrEngine()
    def test_engine_available_and_languages_honest(self):
        self.assertTrue(self.engine.available())
        langs = self.engine.languages(); self.assertIn("en", langs)
        self.assertNotIn("ru", langs)  # this machine carries eng data only - recorded, not hidden
    def test_recognises_rendered_english(self):
        cap = render_capture("SnowFall reads the screen")
        res = self.engine.recognize(cap, languages=("en",))
        self.assertTrue(res.available, res.detail)
        joined = " ".join(r.text for r in res.runs)
        self.assertGreaterEqual(text_accuracy("SnowFall reads the screen", joined), 0.8, joined)
        self.assertTrue(all(r.bounds[2] > 0 and r.bounds[3] > 0 for r in res.runs))
    def test_unsupported_language_is_named_not_faked(self):
        cap = render_capture("Привет мир", lang="ru")
        res = self.engine.recognize(cap, languages=("ru",))
        self.assertIn("ru", res.unsupported_languages)
    def test_missing_binary_is_unknown(self):
        eng = TesseractOcrEngine(binary="tesseract-that-does-not-exist-sf055")
        self.assertFalse(eng.available())
        res = eng.recognize(render_capture("hello"))
        self.assertFalse(res.available); self.assertEqual(res.state, UNKNOWN)

class PerceptionElements(unittest.TestCase):
    def test_elements_enter_perception_model(self):
        tp = TextPerception(local_engine=TesseractOcrEngine(), vision_engine=VisionOcrEngine())
        result = tp.perceive(render_capture("Open the settings panel"), frame_seq=7, geometry_version=3, languages=("en",))
        self.assertEqual(result.state, PASS)
        self.assertTrue(result.elements)
        el = result.elements[0].to_dict()
        self.assertEqual(el["role"], "text"); self.assertTrue(el["ocr"]); self.assertEqual(el["language"], "en")
        self.assertEqual(el["script"], "Latin"); self.assertEqual(el["frame_seq"], 7); self.assertEqual(el["geometry_version"], 3)
        self.assertEqual(el["rung_confidence"], 0.6)  # SF-016 OCR rung, never upgraded
        self.assertTrue(el["id"].startswith("txt_7:"))
        self.assertEqual(result.legs["vision"].state, UNKNOWN)  # no endpoint configured
    def test_no_legs_available_is_unknown_with_no_invented_text(self):
        tp = TextPerception(local_engine=TesseractOcrEngine(binary="nope-sf055"), vision_engine=VisionOcrEngine())
        result = tp.perceive(render_capture("hello"), frame_seq=1)
        self.assertEqual(result.state, UNKNOWN); self.assertEqual(result.elements, [])
    def test_ocr_search_seam_for_targeting(self):
        tp = TextPerception(local_engine=TesseractOcrEngine(), vision_engine=None)
        tp.perceive(render_capture("Press the launch button"), frame_seq=2, languages=("en",))
        hit = tp.ocr_search("launch")
        self.assertIsNotNone(hit); self.assertTrue(hit["bounds"][2] > 0)
        self.assertIsNone(tp.ocr_search("text that is not on this screen at all"))
    def test_min_confidence_filters(self):
        tp = TextPerception(local_engine=TesseractOcrEngine(), vision_engine=None, min_confidence=1.1)
        result = tp.perceive(render_capture("hello world"), frame_seq=1, languages=("en",))
        self.assertEqual(result.elements, [])

class VisionLegHttp(unittest.TestCase):
    """Real HTTP provider leg: an in-process HTTP server speaking the
    provider shape. The server is a test-side provider double at the
    transport boundary; the engine's HTTP code path is the real one."""
    def _serve(self, runs):
        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0)); self.rfile.read(n)
                body = json.dumps({"runs": runs}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            def log_message(self, *a): pass
        srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv, f"http://127.0.0.1:{srv.server_address[1]}/ocr"
    def test_vision_leg_over_real_http(self):
        srv, url = self._serve([{"text": "Vision says hello", "bounds": [10, 10, 200, 30], "confidence": 0.9, "language": "en"}])
        try:
            eng = VisionOcrEngine(endpoint=url)
            res = eng.recognize(render_capture("anything"))
            self.assertTrue(res.available, res.detail); self.assertEqual(res.runs[0].text, "Vision says hello"); self.assertEqual(res.runs[0].source, "vision")
        finally: srv.shutdown(); srv.server_close()
    def test_vision_unconfigured_and_unreachable_are_unknown(self):
        self.assertFalse(VisionOcrEngine().available())
        res = VisionOcrEngine(endpoint="http://127.0.0.1:1/ocr", timeout_s=1.0).recognize(render_capture("x"))
        self.assertFalse(res.available); self.assertEqual(res.state, UNKNOWN)

class CrossCheckAndFusion(unittest.TestCase):
    def _runs(self, text, bounds=(0, 0, 100, 20), source="local"):
        return [OcrRun(text=text, bounds=bounds, confidence=0.9, source=source)]
    def test_cross_check_outcomes(self):
        cc = cross_check(self._runs("Hello"), self._runs("Hello", source="vision"))
        self.assertEqual(len(cc.agreements), 1); self.assertEqual(cc.conflicts, [])
        cc = cross_check(self._runs("Hello"), self._runs("Goodbye", source="vision"))
        self.assertEqual(len(cc.conflicts), 1)
        cc = cross_check(self._runs("Hello"), self._runs("Far away", bounds=(500, 500, 50, 20), source="vision"))
        self.assertEqual(len(cc.local_only), 1); self.assertEqual(len(cc.vision_only), 1)
    def test_conflict_keeps_both_readings_and_journals(self):
        journal = Journal()
        def transport(payload): return {"runs": [{"text": "Completely different words here", "bounds": [30, 50, 400, 60], "confidence": 0.8, "language": "en"}]}
        tp = TextPerception(local_engine=TesseractOcrEngine(), vision_engine=VisionOcrEngine(transport=transport), journal=journal)
        result = tp.perceive(render_capture("SnowFall reads the screen"), frame_seq=4, languages=("en",))
        texts = [e.text for e in result.elements]
        self.assertIn("Completely different words here", texts)
        self.assertTrue(any("reads" in t for t in texts), texts)
        self.assertTrue(result.cross.conflicts)
    def test_agreement_compounds_witnesses(self):
        def transport(payload):
            return {"runs": []}
        # agreement path is covered by cross_check unit + tree fusion below; here the local leg alone must stay single-witness
        tp = TextPerception(local_engine=TesseractOcrEngine(), vision_engine=VisionOcrEngine(transport=transport))
        result = tp.perceive(render_capture("Single witness text"), frame_seq=5, languages=("en",))
        self.assertTrue(all(e.witnesses == ("ocr-local",) for e in result.elements))
    def test_tree_fusion_agreement_and_disagreement(self):
        tp = TextPerception(local_engine=TesseractOcrEngine(), vision_engine=None)
        cap = render_capture("Settings")
        base = tp.perceive(cap, frame_seq=6, languages=("en",))
        self.assertTrue(base.elements); b = base.elements[0].bounds
        agree = tp.perceive(cap, frame_seq=6, languages=("en",), ax_elements=[{"id": "axt_1:0", "name": base.elements[0].text, "bounds": list(b)}])
        self.assertIn("tree", agree.elements[0].witnesses); self.assertEqual(agree.fusion["disagreements"], [])
        disagree = tp.perceive(cap, frame_seq=6, languages=("en",), ax_elements=[{"id": "axt_1:0", "name": "Something else entirely", "bounds": list(b)}])
        self.assertEqual(len(disagree.fusion["disagreements"]), 1)
        self.assertTrue(disagree.elements)  # OCR reading survives the disagreement
    def test_both_legs_agreeing_compound_on_one_element(self):
        # First read with the local leg alone to learn the true bounds,
        # then a vision transport returning the same reading: the fused
        # element must carry both witnesses and cross_state agree.
        probe = TextPerception(local_engine=TesseractOcrEngine(), vision_engine=None)
        first = probe.perceive(render_capture("Agreement compounds"), frame_seq=8, languages=("en",))
        self.assertTrue(first.elements); src = first.elements[0]
        def transport(payload): return {"runs": [{"text": src.text, "bounds": list(src.bounds), "confidence": 0.9, "language": "en"}]}
        tp = TextPerception(local_engine=TesseractOcrEngine(), vision_engine=VisionOcrEngine(transport=transport))
        result = tp.perceive(render_capture("Agreement compounds"), frame_seq=8, languages=("en",))
        agreed = [e for e in result.elements if e.cross_state == "agree"]
        self.assertTrue(agreed, [e.to_dict() for e in result.elements])
        self.assertEqual(set(agreed[0].witnesses), {"ocr-local", "ocr-vision"})
        self.assertEqual(len(result.cross.agreements), 1)
    def test_foreign_script_element_via_vision_transport(self):
        def transport(payload): return {"runs": [{"text": "こんにちは世界", "bounds": [5, 5, 220, 40], "confidence": 0.77}]}
        tp = TextPerception(local_engine=None, vision_engine=VisionOcrEngine(transport=transport))
        result = tp.perceive(render_capture("x"), frame_seq=9)
        el = result.elements[0].to_dict()
        self.assertEqual(el["language"], "ja"); self.assertIn(el["script"], ("Hiragana", "Katakana", "Han"))

class CoverageLedgerTests(unittest.TestCase):
    def test_english_measured_pass_foreign_unknown_unmeasured_unknown(self):
        ledger = CoverageLedger(threshold=0.8); engine = TesseractOcrEngine()
        en = KnownTextFixture(language="en", expected_text="Coverage is measured", image=render_capture("Coverage is measured"))
        ru = KnownTextFixture(language="ru", expected_text="Привет мир", image=render_capture("Привет мир", lang="ru"))
        summary = ledger.measure(engine, [en, ru])
        self.assertEqual(summary["en"]["state"], PASS, summary["en"])
        self.assertGreaterEqual(summary["en"]["accuracy"], 0.8)
        self.assertEqual(summary["ru"]["state"], UNKNOWN)  # no rus data on this machine
        self.assertIn("no language data", summary["ru"]["detail"])
        self.assertEqual(ledger.coverage_for("fr").state, UNKNOWN)
        self.assertIn("unmeasured", ledger.coverage_for("fr").detail)
    def test_wrong_reading_measures_fail(self):
        ledger = CoverageLedger(threshold=0.8); engine = TesseractOcrEngine()
        fx = KnownTextFixture(language="en", expected_text="zzzz qqqq xxxx", image=render_capture("Coverage is measured"))
        summary = ledger.measure(engine, [fx])
        self.assertEqual(summary["en"]["state"], FAIL)
    def test_unavailable_engine_measures_unknown(self):
        ledger = CoverageLedger(); engine = TesseractOcrEngine(binary="nope-sf055")
        fx = KnownTextFixture(language="en", expected_text="hello", image=render_capture("hello"))
        self.assertEqual(ledger.measure(engine, [fx])["en"]["state"], UNKNOWN)

class ConfigTests(unittest.TestCase):
    def test_env_and_toml_and_validation(self):
        os.environ["SNOWFALL_OCR_COVERAGE_THRESHOLD"] = "0.5"
        try: self.assertEqual(load_config().ocr_coverage_threshold, 0.5)
        finally: del os.environ["SNOWFALL_OCR_COVERAGE_THRESHOLD"]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "c.toml"; p.write_text('[ocr]\nlanguages = "en,ru"\nmin_confidence = 0.25\n')
            cfg = load_config(p); self.assertEqual(cfg.ocr_languages, "en,ru"); self.assertEqual(cfg.ocr_min_confidence, 0.25)
            p.write_text('[ocr]\ncoverage_threshold = 1.5\n')
            with self.assertRaises(ValueError): load_config(p)
    def test_example_config_loads(self):
        cfg = load_config(ROOT / "config.example.toml"); self.assertTrue(cfg.ocr_enabled)
    def test_perception_from_config(self):
        tp = TextPerception.from_config(Config())
        result = tp.perceive(render_capture("From config wiring"), frame_seq=3, languages=("en",))
        self.assertEqual(result.state, PASS); self.assertTrue(result.elements)

if __name__ == "__main__": unittest.main()
