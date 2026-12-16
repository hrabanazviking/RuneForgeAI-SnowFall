"""SF-078 battery: visual and UI knowledge (C-209). Real code
paths: iconography semantics with ambiguity named, never
asserted; design languages identified from observed traits
with an unfamiliar app read through its language FIRST;
layout archetypes matched from observed regions; elements
interpreted in the governing language's context; per-app
learned readings never generalised; the knowledge book is
proved entry by entry with named gaps; config via TOML/env
only with bounds failing closed at load.
Fixture readings; live_proven=False."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.visual_knowledge import (DESIGN_LANGUAGES, ICONS, LAYOUT_ARCHETYPES,
    VisualKnowledgeConfig, VisualKnowledgeEngine, VisualKnowledgeRefused)
from snowfall.config import load_config

def eng(**kw): return VisualKnowledgeEngine(VisualKnowledgeConfig(**kw))

class IconTests(unittest.TestCase):
    def test_core_icons_read_as_meaning_and_action(self):
        e = eng()
        for name, frag in (("gear", "settings"), ("magnifier", "search"), ("trash", "delete"), ("floppy", "save")):
            r = e.identify_icon(name); self.assertEqual(r.status, "PASS", name)
            self.assertIn(frag, r.meaning + " " + r.action)
    def test_aliases_resolve(self):
        e = eng(); self.assertEqual(e.identify_icon("cog").icon, "gear")
        self.assertEqual(e.identify_icon("three lines").icon, "hamburger")
        self.assertEqual(e.identify_icon("looking glass").icon, "magnifier")
    def test_ambiguous_icon_names_all_candidates(self):
        r = eng().identify_icon("x")
        self.assertEqual(r.status, "AMBIGUOUS"); self.assertTrue(r.ambiguous)
        self.assertEqual(set(r.candidates), {"x", "clear_text"}); self.assertEqual(eng().icon_meaning("x"), "")
    def test_unknown_glyph_is_unknown_never_invented(self):
        r = eng().identify_icon("purple_squid_glyph")
        self.assertEqual(r.status, "UNKNOWN"); self.assertEqual(r.meaning, "")
    def test_empty_query_refused(self):
        with self.assertRaises(VisualKnowledgeRefused): eng().identify_icon("  ")

class LanguageTests(unittest.TestCase):
    def test_each_language_identified_from_its_traits(self):
        e = eng()
        cases = {"material": ["floating_action_button", "bottom_navigation", "snackbar"],
                 "fluent": ["command_bar", "acrylic", "navigation_view_left_pane"],
                 "apple": ["tab_bar_bottom", "large_title", "sf_symbols"],
                 "kde": ["breeze_icons", "kirigami_cards", "kirigami_global_drawer"],
                 "gnome": ["header_bar", "hamburger_top_right", "toast_undo"],
                 "web": ["top_nav_bar", "cookie_banner", "breadcrumbs"]}
        for lang, traits in cases.items():
            r = e.identify_design_language(traits); self.assertEqual(r.status, "PASS", lang)
            self.assertEqual(r.language, lang, lang); self.assertTrue(r.matched)
    def test_mixed_or_absent_evidence_is_unknown(self):
        e = eng()
        self.assertEqual(e.identify_design_language(["floating_action_button", "acrylic"]).status, "UNKNOWN")
        self.assertEqual(e.identify_design_language(["totally_made_up_trait"]).status, "UNKNOWN")
        with self.assertRaises(VisualKnowledgeRefused): e.identify_design_language([])
    def test_language_vocabulary_carries_navigation(self):
        v = eng().language_vocabulary("gnome")
        self.assertIn("Preferences", v["settings_home"]); self.assertTrue(v["primary_action"]); self.assertTrue(v["back"])
        with self.assertRaises(VisualKnowledgeRefused): eng().language_vocabulary("amiga")

class LayoutTests(unittest.TestCase):
    def test_archetypes_matched_from_regions(self):
        e = eng()
        self.assertEqual(e.identify_layout(["list_pane", "detail_pane"])["archetype"], "list_detail")
        self.assertEqual(e.identify_layout(["transport_controls", "progress_bar", "playlist_or_library"])["archetype"], "media_player")
        self.assertEqual(e.identify_layout(["message_list", "composer"])["archetype"], "chat")
        lay = e.identify_layout(["list_pane", "detail_pane"])
        self.assertTrue(lay["hints"]); self.assertFalse(lay["live_proven"])
    def test_unmatched_regions_unknown(self):
        self.assertEqual(eng().identify_layout(["hologram_swirl"])["status"], "UNKNOWN")

class UnfamiliarAppTests(unittest.TestCase):
    def test_read_through_design_language_first(self):
        e = eng()
        r = e.read_unfamiliar_app("mystery.app", traits=["header_bar", "hamburger_top_right", "toast_undo"],
            regions=["list_pane", "detail_pane"], elements=[{"icon": "gear"}, {"icon": "magnifier"}])
        self.assertEqual(r["design_language"]["language"], "gnome"); self.assertTrue(r["read_through_language_first"])
        self.assertEqual(r["layout"]["archetype"], "list_detail")
        self.assertIn("Preferences", r["navigation_plan"]["settings"])
        self.assertEqual([x["semantic_role"] for x in r["elements"]], ["open_settings", "search"])
        self.assertFalse(r["unknowns"]); self.assertFalse(r["live_proven"])
    def test_unknown_elements_named_not_guessed(self):
        r = eng().read_unfamiliar_app("odd.app", traits=["top_nav_bar", "cookie_banner", "breadcrumbs"],
            elements=[{"icon": "purple_squid_glyph"}])
        self.assertEqual(len(r["unknowns"]), 1); self.assertEqual(r["elements"][0]["semantic_role"], "")
    def test_learned_reading_is_per_app_only(self):
        e = eng(); e.read_unfamiliar_app("a.app", traits=["header_bar", "hamburger_top_right", "toast_undo"])
        self.assertIsNotNone(e.learned_reading("a.app")); self.assertIsNone(e.learned_reading("b.app"))
    def test_element_cap_fails_closed(self):
        with self.assertRaises(VisualKnowledgeRefused):
            eng(max_elements=1).read_unfamiliar_app("big.app", elements=[{"icon": "gear"}, {"icon": "gear"}])

class BookProofTests(unittest.TestCase):
    def test_knowledge_book_proved_no_gaps(self):
        e = eng(); recs = e.prove_knowledge()
        self.assertEqual(len(recs), len(ICONS) + len(DESIGN_LANGUAGES) + len(LAYOUT_ARCHETYPES))
        self.assertEqual(e.book.gaps(), []); st = e.state()
        self.assertEqual(st["icons"], len(ICONS)); self.assertFalse(st["live_proven"])
        self.assertTrue(any(x["kind"] == "knowledge_proved" for x in e.log))
    def test_documents_verify_clean(self):
        from snowfall.documentation import verify_documents
        self.assertEqual(verify_documents(), [])

class ConfigTests(unittest.TestCase):
    def _load(self, toml="", env=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"; p.write_text(toml)
            old = dict(os.environ)
            try:
                if env: os.environ.update(env)
                return load_config(p)
            finally: os.environ.clear(); os.environ.update(old)
    def test_toml_and_env(self):
        cfg = self._load("[visual_knowledge]\nmax_elements = 64\n")
        self.assertEqual(cfg.visual_knowledge_max_elements, 64)
        cfg2 = self._load("", {"SNOWFALL_VISUAL_KNOWLEDGE_MIN_CONFIDENCE": "0.25"})
        self.assertEqual(cfg2.visual_knowledge_min_confidence, 0.25)
        e = VisualKnowledgeEngine(cfg); self.assertEqual(e.config.max_elements, 64)
    def test_bounds_fail_closed_and_disabled_refused(self):
        with self.assertRaises(ValueError): self._load("[visual_knowledge]\nmin_confidence = 1.5\n")
        with self.assertRaises(ValueError): self._load("[visual_knowledge]\nmax_elements = 0\n")
        with self.assertRaises(VisualKnowledgeRefused): eng(enabled=False).identify_icon("gear")

if __name__ == "__main__": unittest.main()
