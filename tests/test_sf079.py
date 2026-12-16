"""SF-079 battery: design knowledge and the aesthetic faculty
(C-210). Real code paths: composition/colour/typography/
spacing principles as working knowledge in craft vocabulary;
aesthetic assessment of screens/layouts/images with reasons
tied to observed evidence; assessments recorded AS
assessments, never measurements; revisions applied in
creative work; founder taste LEARNED from labelled examples
into a governing profile (shipped empty, never hardcoded),
governing order but never verdicts; knowledge proved entry
by entry; config via TOML/env only, bounds fail closed.
Fixture assessments; live_proven=False."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.aesthetic_faculty import (DOMAINS, PRINCIPLES, PRINCIPLE_COUNT,
    AestheticConfig, AestheticEngine, AestheticRefused, TasteProfile)
from snowfall.config import load_config

def eng(**kw): return AestheticEngine(AestheticConfig(**kw))
GOOD = {"focal_points": 1, "hierarchy_levels": 3, "aligned_to_grid": True, "whitespace_ratio": 0.35,
        "colour_scheme": "analogous", "min_text_contrast": 7.0, "accent_count": 1,
        "measure_chars": 60, "leading_ratio": 1.4, "type_levels": 3,
        "spacing_values": [8, 16, 32, 16], "within_gap": 8, "between_gap": 24}
BAD = {"focal_points": 0, "aligned_to_grid": False, "whitespace_ratio": 0.05,
       "colour_scheme": "random", "min_text_contrast": 2.0, "accent_count": 9,
       "measure_chars": 110, "leading_ratio": 1.0, "within_gap": 24, "between_gap": 8}

class KnowledgeTests(unittest.TestCase):
    def test_all_four_domains_carried(self):
        self.assertEqual(set(PRINCIPLES), set(DOMAINS)); self.assertGreaterEqual(PRINCIPLE_COUNT, 16)
        for d in DOMAINS: self.assertTrue(eng().vocabulary(d)[d])
    def test_principle_carries_vocabulary_guidance_failures(self):
        p = eng().principle("typography", "measure")
        self.assertIn("measure", p["vocabulary"]); self.assertTrue(p["guidance"]); self.assertTrue(p["failure_signs"])
        with self.assertRaises(AestheticRefused): eng().principle("colour", "sparkle")
    def test_knowledge_proved_no_gaps(self):
        e = eng(); recs = e.prove_knowledge()
        self.assertEqual(len(recs), PRINCIPLE_COUNT); self.assertEqual(e.book.gaps(), [])
        self.assertFalse(e.state()["live_proven"])

class AssessmentTests(unittest.TestCase):
    def test_good_subject_assessed_strong_with_reasons(self):
        a = eng().assess("home.screen", kind="screen", features=GOOD)
        self.assertTrue(a["findings"]); self.assertEqual(a["leading_concerns"], [])
        for fd in a["findings"]:
            self.assertEqual(fd["verdict"], "strong", fd); self.assertTrue(fd["reason"]); self.assertTrue(fd["evidence"]); self.assertTrue(fd["vocabulary"])
    def test_bad_subject_leads_with_weak_findings(self):
        a = eng().assess("messy.layout", kind="layout", features=BAD)
        self.assertTrue(a["leading_concerns"]); self.assertEqual(a["findings"][0]["verdict"], "weak")
        self.assertIn("contrast", a["leading_concerns"]); self.assertIn("measure", a["leading_concerns"])
    def test_assessment_recorded_as_assessment_never_measurement(self):
        a = eng().assess("img.one", kind="image", features=GOOD)
        self.assertEqual(a["record_type"], "assessment"); self.assertFalse(a["is_measurement"])
        self.assertEqual(a["presented_as"], "assessment"); self.assertFalse(a["live_proven"])
        for fd in a["findings"]: self.assertEqual(fd["record_type"], "assessment"); self.assertFalse(fd["is_measurement"])
        with self.assertRaises(AestheticRefused): eng().relabel_as_measurement(a)
    def test_no_features_or_unknown_kind_refused(self):
        with self.assertRaises(AestheticRefused): eng().assess("x", features={})
        with self.assertRaises(AestheticRefused): eng().assess("x", kind="smell", features=GOOD)
        with self.assertRaises(AestheticRefused): eng().assess("x", features={"unrelated": 1})
    def test_partial_features_assess_only_what_was_observed(self):
        a = eng().assess("partial", features={"min_text_contrast": 2.0})
        self.assertEqual([f["principle"] for f in a["findings"]], ["contrast"])

class RevisionTests(unittest.TestCase):
    def test_revisions_follow_weak_findings_in_craft_terms(self):
        e = eng(); a = e.assess("draft", kind="layout", features=BAD)
        r = e.suggest_revisions(a)
        self.assertTrue(r["revisions"]); self.assertEqual(r["record_type"], "suggestion")
        self.assertFalse(r["is_measurement"])
        self.assertTrue(all(x["direction"] and x["because"] for x in r["revisions"]))
    def test_revisions_refuse_non_assessment(self):
        with self.assertRaises(AestheticRefused): eng().suggest_revisions({"record_type": "measurement", "findings": []})
    def test_good_work_needs_no_revisions(self):
        e = eng(); self.assertEqual(e.suggest_revisions(e.assess("ok", features=GOOD))["revisions"], [])

class TasteTests(unittest.TestCase):
    def test_shipped_profile_is_empty_no_hardcoded_taste(self):
        e = eng(); self.assertEqual(e.taste.weights, {}); self.assertEqual(e.taste.examples, 0)
        a = e.assess("s", features=BAD); self.assertFalse(a["taste_governed"]); self.assertEqual(a["taste_evidence"], "thin")
    def test_taste_learned_from_founder_examples(self):
        e = eng()
        for i in range(3): e.learn_taste_example(f"ex{i}", liked=True, traits=["negative_space"])
        self.assertAlmostEqual(e.taste.weights["negative_space"], 0.75)
        self.assertEqual(e.taste_preference("negative_space"), 0.75)
        r = e.learn_taste_example("ex3", liked=False, traits=["negative_space"])
        self.assertAlmostEqual(e.taste.weights["negative_space"], 0.5)
    def test_thin_evidence_named_and_does_not_govern(self):
        e = eng(); e.learn_taste_example("only", liked=True, traits=["harmony"])
        self.assertIsNone(e.taste_preference("harmony"))
        self.assertFalse(e.assess("s", features=BAD)["taste_governed"])
    def test_learned_profile_governs_order_not_verdicts(self):
        e = eng()
        for i in range(4): e.learn_taste_example(f"c{i}", liked=True, traits=["contrast"])
        a = e.assess("s", features=BAD)
        self.assertTrue(a["taste_governed"]); self.assertGreaterEqual(a["taste_profile_version"], 4)
        weak = {f["principle"] for f in a["findings"] if f["verdict"] == "weak"}
        base = eng().assess("s", features=BAD)
        self.assertEqual(weak, {f["principle"] for f in base["findings"] if f["verdict"] == "weak"})
        r = e.suggest_revisions(a); self.assertTrue(r["taste_governed"])
        self.assertEqual(r["revisions"][0]["principle"], "contrast")
    def test_profile_round_trips_as_data(self):
        e = eng()
        for i in range(3): e.learn_taste_example(f"x{i}", liked=False, traits=["harmony"])
        p2 = TasteProfile.from_dict(e.taste.to_dict()); self.assertEqual(p2.weights, e.taste.weights); self.assertEqual(p2.examples, 3)
    def test_taste_example_validation(self):
        with self.assertRaises(AestheticRefused): eng().learn_taste_example("e", liked="yes", traits=["harmony"])
        with self.assertRaises(AestheticRefused): eng().learn_taste_example("e", liked=True, traits=[])

class ConfigTests(unittest.TestCase):
    def _load(self, toml="", env=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"; p.write_text(toml); old = dict(os.environ)
            try:
                if env: os.environ.update(env)
                return load_config(p)
            finally: os.environ.clear(); os.environ.update(old)
    def test_toml_and_env(self):
        self.assertEqual(self._load("[aesthetic]\nmax_findings = 12\n").aesthetic_max_findings, 12)
        self.assertEqual(self._load("", {"SNOWFALL_AESTHETIC_MIN_CONFIDENCE": "0.25"}).aesthetic_min_confidence, 0.25)
        e = AestheticEngine(self._load("[aesthetic]\nmax_findings = 12\n")); self.assertEqual(e.config.max_findings, 12)
    def test_bounds_fail_closed_and_disabled_refused(self):
        with self.assertRaises(ValueError): self._load("[aesthetic]\nmin_confidence = 1.5\n")
        with self.assertRaises(ValueError): self._load("[aesthetic]\nmax_findings = 0\n")
        with self.assertRaises(ValueError): self._load("[aesthetic]\nmin_taste_examples = 0\n")
        with self.assertRaises(AestheticRefused): eng(enabled=False).assess("s", features=GOOD)
    def test_documents_verify_clean(self):
        from snowfall.documentation import verify_documents
        self.assertEqual(verify_documents(), [])

if __name__ == "__main__": unittest.main()
