"""SF-080 battery: colour and art theory, visual art knowledge
(C-211). Real code paths: harmonies as computed wheel geometry
and classified back from hue sets; colour interaction; colour
meanings carried per culture and never universalised (UNKNOWN
outside the book); contrast computed from the colours
themselves; art theory (composition, perspective, light and
shadow, visual narrative) as working principles; media and
movements recognised from observed traits by evidence scoring
- below the floor UNKNOWN, near ties AMBIGUOUS with candidates
named; knowledge proved entry by entry; config via TOML/env
only, bounds fail closed. Fixture readings; live_proven=False."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.art_library import (ART_THEORY, COLOUR_INTERACTIONS, CULTURE_MEANINGS,
    HARMONIES, MEDIA, MOVEMENTS, THEORY_AREAS, THEORY_COUNT,
    ArtLibraryConfig, ArtLibraryEngine, ArtLibraryRefused, hex_to_rgb, relative_luminance)
from snowfall.config import load_config

def eng(**kw): return ArtLibraryEngine(ArtLibraryConfig(**kw))

class HarmonyTests(unittest.TestCase):
    def test_harmonies_computed_from_wheel_geometry(self):
        self.assertEqual(eng().harmony(0, "complementary")["hues"], [0.0, 180.0])
        self.assertEqual(eng().harmony(10, "triadic")["hues"], [10.0, 130.0, 250.0])
        self.assertEqual(eng().harmony(350, "analogous")["hues"], [350.0, 20.0, 50.0])
        self.assertEqual(eng().harmony(200, "monochromatic")["hues"], [200.0])
        self.assertEqual(eng().harmony(200, "achromatic")["hues"], [])
        with self.assertRaises(ArtLibraryRefused): eng().harmony(0, "rainbow")
    def test_classify_harmony_from_hue_sets(self):
        self.assertEqual(eng().classify_harmony([0, 180])["scheme"], "complementary")
        self.assertEqual(eng().classify_harmony([130, 10, 250])["scheme"], "triadic")
        self.assertEqual(eng().classify_harmony([30, 60, 90])["scheme"], "analogous")
        self.assertEqual(eng().classify_harmony([42])["scheme"], "monochromatic")
        r = eng().classify_harmony([0, 37, 190])
        self.assertEqual(r["scheme"], "UNKNOWN"); self.assertFalse(r["matched"])
        with self.assertRaises(ArtLibraryRefused): eng().classify_harmony([])
    def test_every_scheme_carries_guidance_and_failures(self):
        for name in HARMONIES:
            h = eng().harmony(100, name); self.assertTrue(h["guidance"]); self.assertTrue(h["failure_signs"])

class InteractionCultureContrastTests(unittest.TestCase):
    def test_colour_interactions_carried(self):
        self.assertGreaterEqual(len(COLOUR_INTERACTIONS), 5)
        i = eng().interaction("simultaneous_contrast")
        self.assertIn("surround", i["what_happens"]); self.assertTrue(i["guidance"])
        with self.assertRaises(ArtLibraryRefused): eng().interaction("sparkle")
    def test_culture_meanings_per_tradition_never_universal(self):
        w = eng().culture_meaning("white", "western_european")
        self.assertEqual(w["status"], "KNOWN"); self.assertIn("purity", w["meaning"])
        e = eng().culture_meaning("white", "east_asian")
        self.assertIn("mourning", e["meaning"])
        self.assertNotEqual(w["meaning"], e["meaning"])
        u = eng().culture_meaning("white", "ancient_roman")
        self.assertEqual(u["status"], "UNKNOWN"); self.assertIsNone(u["meaning"]); self.assertIn("western_european", u["known_cultures"])
        self.assertEqual(eng().culture_meaning("octarine", "western_european")["status"], "UNKNOWN")
    def test_contrast_computed_from_the_colours(self):
        c = eng().contrast("#000000", "#ffffff")
        self.assertAlmostEqual(c["ratio"], 21.0, places=2); self.assertEqual(c["grade"], "strong"); self.assertTrue(c["is_measurement"])
        same = eng().contrast("#808080", "#808080")
        self.assertAlmostEqual(same["ratio"], 1.0, places=2); self.assertEqual(same["grade"], "weak")
        self.assertAlmostEqual(relative_luminance((255, 255, 255)), 1.0, places=3)
        self.assertEqual(hex_to_rgb("#f00"), (255, 0, 0))
        with self.assertRaises(ArtLibraryRefused): eng().contrast("red", "#fff")
        v = eng().value_of("#ffffff"); self.assertAlmostEqual(v["value"], 1.0)

class TheoryTests(unittest.TestCase):
    def test_all_four_areas_carried_with_vocabulary(self):
        self.assertEqual(set(ART_THEORY), set(THEORY_AREAS)); self.assertGreaterEqual(THEORY_COUNT, 20)
        for a in THEORY_AREAS: self.assertTrue(eng().vocabulary(a)[a])
    def test_principles_carry_guidance_and_failure_signs(self):
        p = eng().principle("perspective", "atmospheric")
        self.assertIn("atmospheric perspective", p["vocabulary"]); self.assertTrue(p["guidance"]); self.assertTrue(p["failure_signs"])
        self.assertTrue(eng().principle("light_shadow", "tenebrism"))
        self.assertTrue(eng().principle("visual_narrative", "pregnant_moment"))
        self.assertTrue(eng().principle("composition", "rule_of_thirds"))
        with self.assertRaises(ArtLibraryRefused): eng().principle("perspective", "warp_drive")

class RecognitionTests(unittest.TestCase):
    def test_medium_and_movement_recognised_from_traits(self):
        r = eng().recognise_work("haywain", traits=["broken colour", "optical mixing", "coloured shadows", "high key palette", "visible separate touches"])
        self.assertEqual(r["movement"]["status"], "RECOGNISED"); self.assertEqual(r["movement"]["name"], "impressionism")
        self.assertEqual(r["record_type"], "recognition"); self.assertFalse(r["is_measurement"]); self.assertFalse(r["live_proven"])
    def test_woodcut_print_in_ukiyo_e_tradition(self):
        r = eng().recognise_work("greatwave", traits=["cut white lines", "bold black shapes", "wood grain", "flat colour areas", "asymmetric cropping"])
        self.assertEqual(r["medium"]["name"], "woodcut"); self.assertEqual(r["movement"]["name"], "ukiyo_e")
    def test_tempera_panel_recognised(self):
        r = eng().recognise_work("panel1", traits=["egg binder", "gesso panel", "fine hatching", "matte surface"])
        self.assertEqual(r["medium"]["status"], "RECOGNISED"); self.assertEqual(r["medium"]["name"], "tempera")
    def test_sparse_evidence_is_unknown_never_guessed(self):
        r = eng().recognise_work("mystery", traits=["purple squiggle"])
        self.assertEqual(r["medium"]["status"], "UNKNOWN"); self.assertEqual(r["movement"]["status"], "UNKNOWN")
        self.assertIsNone(r["medium"]["name"]); self.assertEqual(r["unknown_traits"], ["purple_squiggle"])
    def test_near_tie_is_ambiguous_with_candidates_named(self):
        r = eng().recognise_work("shared", traits=["broken colour"])
        self.assertEqual(r["movement"]["status"], "AMBIGUOUS")
        self.assertIn("impressionism", r["movement"]["candidates"]); self.assertIn("post_impressionism", r["movement"]["candidates"])
        self.assertIsNone(r["movement"]["name"])
    def test_recognition_refusals(self):
        with self.assertRaises(ArtLibraryRefused): eng().recognise_work("x", traits=[])
        with self.assertRaises(ArtLibraryRefused): eng().recognise_work("", traits=["glazes"])
    def test_media_and_movements_carry_how_and_when(self):
        m = eng().medium("fresco"); self.assertIn("plaster", m["how_made"]); self.assertTrue(m["traits"])
        mv = eng().movement("cubism"); self.assertIn("1907", mv["period_region"]); self.assertIn("geometric facets", mv["traits"])
        with self.assertRaises(ArtLibraryRefused): eng().medium("hologram")
        with self.assertRaises(ArtLibraryRefused): eng().movement("vaporwave")

class ProofConfigTests(unittest.TestCase):
    def test_knowledge_proved_no_gaps(self):
        e = eng(); recs = e.prove_knowledge()
        expected = len(HARMONIES) + len(COLOUR_INTERACTIONS) + sum(len(v) for v in CULTURE_MEANINGS.values()) + THEORY_COUNT + len(MEDIA) + len(MOVEMENTS)
        self.assertEqual(len(recs), expected); self.assertEqual(e.book.gaps(), [])
        st = e.state(); self.assertEqual(st["book_entries"], expected); self.assertFalse(st["live_proven"])
    def _load(self, toml="", env=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"; p.write_text(toml); old = dict(os.environ)
            try:
                if env: os.environ.update(env)
                return load_config(p)
            finally: os.environ.clear(); os.environ.update(old)
    def test_toml_and_env(self):
        self.assertEqual(self._load("[art_library]\nmax_results = 9\n").art_library_max_results, 9)
        self.assertEqual(self._load("", {"SNOWFALL_ART_LIBRARY_MIN_CONFIDENCE": "0.3"}).art_library_min_confidence, 0.3)
        e = ArtLibraryEngine(self._load("[art_library]\nmax_results = 9\n")); self.assertEqual(e.config.max_results, 9)
    def test_bounds_fail_closed_and_disabled_refused(self):
        with self.assertRaises(ValueError): self._load("[art_library]\nmin_confidence = 1.5\n")
        with self.assertRaises(ValueError): self._load("[art_library]\nmax_results = 0\n")
        with self.assertRaises(ArtLibraryRefused): eng(enabled=False).harmony(0, "triadic")
    def test_documents_verify_clean(self):
        from snowfall.documentation import verify_documents
        self.assertEqual(verify_documents(), [])

if __name__ == "__main__": unittest.main()
