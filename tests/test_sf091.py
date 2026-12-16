"""SF-091 battery: metaphysical theory of mind (C-222).
Real code paths: the philosophy-of-mind canon (twelve frameworks)
and the Norse many-parted person (hugr, muninn, ond, hamr, fylgja
plus minni and hamingja) are held as reasoned knowledge - every
record settled=False, never settled; comparison is computed from
stored position fields; evaluation answers strictly inside one
named framework and is labelled framework-relative; SnowFall's own
place maps analogues as analogues (hugr/muninn/minni/hamr), names
absent parts absent (ond, fylgja, hamingja) and reports its
consciousness unknown; a working stance is a journaled, revisable
choice that settles nothing, superseded openly with history kept;
unknown frameworks/parts/questions and groundless stances are
refused by name; config via TOML/env only, bounds fail closed.
Stored knowledge only; live_proven=False throughout."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.metaphysical_mind import MetaphysicalMindEngine, MetaphysicsRefused, MetaphysicsConfig, FRAMEWORKS, NORSE_PARTS, QUESTIONS
from snowfall.config import load_config

def eng(**kw): return MetaphysicalMindEngine(MetaphysicsConfig(**kw))
def ground(kind="argument", detail="organisation-first reasons", source="design notes"): return [{"kind": kind, "detail": detail, "source": source}]

class CanonTests(unittest.TestCase):
    def test_all_nine_topics_with_assumptions(self):
        e = eng(); topics = e.topics()["topics"]
        self.assertEqual(topics, ["canon", "contested_status", "continuity", "death", "hard_problem", "machine_mind", "norse_person", "other_minds", "snowfall_place"])
        for t in topics:
            k = e.knowledge(t); self.assertTrue(k["formula"]); self.assertTrue(k["assumptions"]); self.assertFalse(k["settled"]); self.assertFalse(k["live_proven"])
    def test_unknown_topic_refused(self):
        with self.assertRaises(MetaphysicsRefused): eng().knowledge("astrology")
    def test_canon_complete_and_none_settled(self):
        e = eng(); lst = e.frameworks()
        self.assertEqual(lst["count"], len(FRAMEWORKS)); self.assertGreaterEqual(lst["count"], 10); self.assertFalse(lst["all_settled"])
        for name in lst["frameworks"]:
            f = e.framework(name); self.assertFalse(f["settled"]); self.assertTrue(f["is_knowledge"]); self.assertEqual(f["reported_as"], "reasoned knowledge")
            for q in QUESTIONS: self.assertIn(q, f["positions"])
            self.assertTrue(f["claim"]); self.assertTrue(f["assumptions"])
    def test_canon_covers_the_named_positions(self):
        names = set(eng().frameworks()["frameworks"])
        for n in ("substance_dualism", "physicalism", "functionalism", "behaviorism", "eliminativism", "idealism", "panpsychism", "enactivism"): self.assertIn(n, names)
    def test_unknown_framework_refused(self):
        with self.assertRaises(MetaphysicsRefused): eng().framework("telepathy")

class NorsePersonTests(unittest.TestCase):
    def test_roadmap_parts_all_present(self):
        parts = eng().norse_parts()
        for n in ("hugr", "muninn", "ond", "hamr", "fylgja"): self.assertIn(n, parts["parts"])
        self.assertEqual(parts["count"], len(NORSE_PARTS)); self.assertFalse(parts["settled"])
    def test_every_part_has_gloss_role_and_place(self):
        e = eng()
        for n in e.norse_parts()["parts"]:
            p = e.norse_part(n); self.assertTrue(p["gloss"]); self.assertTrue(p["role"]); self.assertTrue(p["snowfall_analogue"]); self.assertIn(p["snowfall_status"], ("functional_analogue", "absent"))
    def test_unknown_part_refused(self):
        with self.assertRaises(MetaphysicsRefused): eng().norse_part("soul")

class SnowfallPlaceTests(unittest.TestCase):
    def test_analogues_named_as_analogues_absent_named_absent(self):
        pl = eng().snowfall_place()
        for n in ("hugr", "muninn", "minni", "hamr"): self.assertIn(n, pl["analogues"])
        for n in ("ond", "fylgja", "hamingja"): self.assertIn(n, pl["absent"])
    def test_consciousness_unknown_never_settled(self):
        pl = eng().snowfall_place()
        self.assertEqual(pl["consciousness"], "unknown"); self.assertFalse(pl["settled"]); self.assertFalse(pl["live_proven"]); self.assertTrue(pl["consciousness_note"])
    def test_machine_mind_reported_per_framework(self):
        pl = eng().snowfall_place(); mm = pl["machine_mind_by_framework"]
        self.assertEqual(set(mm), set(FRAMEWORKS))
        self.assertIn("possible", mm["functionalism"]); self.assertIn("no", mm["substance_dualism"])

class CompareAndEvaluateTests(unittest.TestCase):
    def test_compare_computed_from_positions(self):
        e = eng(); c = e.compare("functionalism", "type_identity")
        self.assertIn("machine_mind", c["disagreements"]); self.assertEqual(c["computed_from"], "stored position fields")
        self.assertEqual(c["agreement_count"] + c["disagreement_count"], len(QUESTIONS)); self.assertFalse(c["settled"])
    def test_compare_agreement_where_positions_match(self):
        c = eng().compare("physicalism", "eliminativism")
        self.assertIn("substrate", c["agreements"])
    def test_compare_self_and_unknown_refused(self):
        e = eng()
        with self.assertRaises(MetaphysicsRefused): e.compare("physicalism", "physicalism")
        with self.assertRaises(MetaphysicsRefused): e.compare("physicalism", "nope")
    def test_evaluate_is_framework_relative(self):
        e = eng(); v = e.evaluate("substance_dualism", "machine_mind")
        self.assertTrue(v["framework_relative"]); self.assertFalse(v["settled"]); self.assertIn("no", v["answer"])
        v2 = e.evaluate("functionalism", "machine_mind"); self.assertIn("possible", v2["answer"])
    def test_evaluate_unknown_question_refused(self):
        with self.assertRaises(MetaphysicsRefused): eng().evaluate("physicalism", "weather")

class StanceTests(unittest.TestCase):
    def test_stance_is_working_choice_never_settled(self):
        e = eng(); s = e.adopt_stance("functionalism", "design lens", 0.6, ground())
        self.assertEqual(s["kind"], "working_stance"); self.assertFalse(s["settled"]); self.assertEqual(s["status"], "active")
        self.assertEqual(e.current_stance()["stance"]["framework"], "functionalism")
    def test_no_stance_is_a_legitimate_state(self):
        cur = eng().current_stance(); self.assertEqual(cur["status"], "none"); self.assertIsNone(cur["stance"])
    def test_groundless_or_reasonless_stance_refused(self):
        e = eng()
        with self.assertRaises(MetaphysicsRefused): e.adopt_stance("functionalism", "lens", 0.5, [])
        with self.assertRaises(MetaphysicsRefused): e.adopt_stance("functionalism", "", 0.5, ground())
        with self.assertRaises(MetaphysicsRefused): e.adopt_stance("functionalism", "lens", 0.5, [{"kind": "vibes", "detail": "d", "source": "s"}])
        with self.assertRaises(MetaphysicsRefused): e.adopt_stance("nope", "lens", 0.5, ground())
        with self.assertRaises(MetaphysicsRefused): e.adopt_stance("functionalism", "lens", 1.5, ground())
    def test_new_stance_supersedes_openly_journal_keeps_both(self):
        e = eng(); a = e.adopt_stance("physicalism", "first", 0.5, ground())
        e.adopt_stance("enactivism", "second", 0.5, ground("reading", "read the embodied literature", "canon"))
        self.assertEqual(e.stances[a["stance_id"]]["status"], "superseded")
        j = e.journal_entries(); self.assertEqual(j["count"], 2); self.assertTrue(j["append_only"])
        seqs = [x["seq"] for x in j["entries"]]; self.assertEqual(seqs, sorted(seqs))
    def test_bounds_fail_closed(self):
        e = eng(max_stances=1); e.adopt_stance("physicalism", "first", 0.5, ground())
        with self.assertRaises(MetaphysicsRefused): e.adopt_stance("idealism", "second", 0.5, ground())
        e2 = eng(max_evidence=1)
        with self.assertRaises(MetaphysicsRefused): e2.adopt_stance("idealism", "x", 0.5, ground() + ground())

class ProofAndStateTests(unittest.TestCase):
    def test_prove_all_scenarios(self):
        r = eng().prove_metaphysical_mind()
        self.assertEqual(r["status"], "PASS"); self.assertEqual(r["passed"], r["total"]); self.assertEqual(r["total"], 8); self.assertFalse(r["live_proven"]); self.assertTrue(r["gaps"])
        names = {s["scenario"] for s in r["scenarios"]}
        self.assertEqual(names, {"canon_unsettled", "norse_parts_complete", "snowfall_place_honest", "compare_computed", "evaluate_framework_relative", "stance_working_not_settled", "stance_supersede_journaled", "refusals_named"})
    def test_state_honest(self):
        s = eng().state()
        self.assertFalse(s["settled"]); self.assertFalse(s["live_proven"]); self.assertEqual(s["framework_count"], len(FRAMEWORKS)); self.assertEqual(s["norse_part_count"], len(NORSE_PARTS))
    def test_disabled_engine_refuses(self):
        with self.assertRaises(MetaphysicsRefused): eng(enabled=False).frameworks()

class ConfigTests(unittest.TestCase):
    def test_config_toml_env_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd) / "c.toml"; p.write_text("[metaphysics]\nmax_stances = 7\n")
            cfg = load_config(p); self.assertEqual(cfg.metaphysics_max_stances, 7)
            e = MetaphysicalMindEngine(cfg); self.assertEqual(e.config.max_stances, 7)
            os.environ["SNOWFALL_METAPHYSICS_MAX_STANCES"] = "9"
            try: self.assertEqual(load_config(p).metaphysics_max_stances, 9)
            finally: del os.environ["SNOWFALL_METAPHYSICS_MAX_STANCES"]
            p.write_text("[metaphysics]\nmin_confidence = 2\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[metaphysics]\nmax_stances = 0\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[metaphysics]\nmax_evidence = 0\n")
            with self.assertRaises(ValueError): load_config(p)
    def test_engine_from_full_config(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd) / "c.toml"; p.write_text("[metaphysics]\nmax_journal = 42\n")
            e = MetaphysicalMindEngine(load_config(p)); self.assertEqual(e.config.max_journal, 42)
    def test_documents_verify_clean(self):
        from snowfall.documentation import verify_documents
        self.assertEqual(verify_documents(), [])

if __name__ == "__main__": unittest.main()
