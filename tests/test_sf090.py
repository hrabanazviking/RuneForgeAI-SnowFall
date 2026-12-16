"""SF-090 battery: theory of mind (C-221).
Real code paths: persons of every ROADMAP kind (founder,
collaborators, players, dialogs) are modelled for what they likely
believe, intend and expect - false beliefs included, computed
against evidenced world facts; prediction follows the modelled
belief, never world truth; every model is journaled as inference
(is_knowledge=False everywhere), revised on evidence with history
preserved, and never reported as knowledge of an inner state; an
attribution without evidence is refused (no projection) and a
query with no model answers UNKNOWN; hearsay-only support is
confidence-capped; merely discussed propositions drive no
prediction; SnowFall's own beliefs live in a separate own ledger
(self/other never conflated); config via TOML/env only, bounds
fail closed. Fixture evidence; live_proven=False throughout."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.theory_of_mind import TheoryOfMindEngine, MindRefused, MindConfig, PERSON_KINDS, STATE_KINDS
from snowfall.config import load_config

def eng(**kw): return TheoryOfMindEngine(MindConfig(**kw))
def ev(kind="observed_action", detail="saw it happen", source="holder"): return [{"kind": kind, "detail": detail, "source": source}]
def people(e):
    e.register_person("founder", "founder"); e.register_person("ally", "collaborator")
    e.register_person("player1", "player"); e.register_person("dlg", "dialog"); e.register_person("snowfall", "self")
    return e
def marble(e):
    e.record_world_fact("F1", "where is the marble", "marble in the box", ev("observed_outcome", "mover placed it in the box unseen", "ally"))
    return e.attribute("player1", "belief", "marble in the basket", 0.9, ev(detail="player put it in the basket before leaving"), question="where is the marble", fact_id="F1")

class KnowledgeAndPersonsTests(unittest.TestCase):
    def test_all_nine_topics_with_assumptions(self):
        e = eng(); topics = e.topics()["topics"]
        self.assertEqual(topics, ["belief", "evidence", "expectation", "false_belief", "inference_vs_knowledge", "intention", "perspective", "revision", "temporality"])
        for t in topics:
            k = e.knowledge(t); self.assertTrue(k["formula"]); self.assertTrue(k["assumptions"]); self.assertFalse(k["live_proven"])
    def test_unknown_topic_refused(self):
        with self.assertRaises(MindRefused): eng().knowledge("telepathy")
    def test_every_roadmap_person_kind_registers(self):
        e = eng()
        for i, kind in enumerate(PERSON_KINDS): e.register_person(f"p{i}", kind)
        self.assertEqual(e.state()["person_count"], len(PERSON_KINDS))
    def test_unknown_kind_and_duplicate_and_second_self_refused(self):
        e = people(eng())
        with self.assertRaises(MindRefused): e.register_person("x", "mindreader")
        with self.assertRaises(MindRefused): e.register_person("founder", "player")
        with self.assertRaises(MindRefused): e.register_person("other-self", "self")
    def test_unregistered_person_refused_everywhere(self):
        e = eng()
        with self.assertRaises(MindRefused): e.attribute("ghost", "belief", "x", 0.5, ev())
        with self.assertRaises(MindRefused): e.query("ghost")
        with self.assertRaises(MindRefused): e.predict("ghost")

class AttributionDisciplineTests(unittest.TestCase):
    def test_attribution_is_inference_never_knowledge(self):
        e = people(eng()); a = marble(e)
        self.assertTrue(a["is_inference"]); self.assertFalse(a["is_knowledge"]); self.assertEqual(a["reported_as"], "inference"); self.assertFalse(a["live_proven"])
    def test_no_evidence_is_projection_and_refused(self):
        e = people(eng())
        with self.assertRaises(MindRefused): e.attribute("founder", "belief", "founder is tired", 0.9, [])
        with self.assertRaises(MindRefused): e.attribute("founder", "belief", "founder is tired", 0.9, None)
    def test_evidence_must_name_kind_detail_and_source(self):
        e = people(eng())
        with self.assertRaises(MindRefused): e.attribute("founder", "belief", "x", 0.5, [{"kind": "vibes", "detail": "d", "source": "s"}])
        with self.assertRaises(MindRefused): e.attribute("founder", "belief", "x", 0.5, [{"kind": "observed_action", "detail": "", "source": "s"}])
        with self.assertRaises(MindRefused): e.attribute("founder", "belief", "x", 0.5, [{"kind": "observed_action", "detail": "d", "source": ""}])
    def test_bad_kind_confidence_temporal_modality_refused(self):
        e = people(eng())
        with self.assertRaises(MindRefused): e.attribute("founder", "mood", "x", 0.5, ev())
        with self.assertRaises(MindRefused): e.attribute("founder", "belief", "x", 1.5, ev())
        with self.assertRaises(MindRefused): e.attribute("founder", "belief", "x", 0.5, ev(), temporal="someday")
        with self.assertRaises(MindRefused): e.attribute("founder", "belief", "x", 0.5, ev(), modality="certain")
    def test_every_state_kind_attributable(self):
        e = people(eng())
        for kind in STATE_KINDS:
            a = e.attribute("ally", kind, f"modelled {kind}", 0.7, ev("stated_by_holder", "ally said so", "ally"))
            self.assertEqual(a["kind"], kind)
    def test_hearsay_only_support_capped_and_named(self):
        e = people(eng())
        a = e.attribute("player1", "belief", "player trusts the bridge", 0.95, ev("stated_by_other", "a third party said so", "dlg"))
        self.assertEqual(a["confidence"], 0.6); self.assertTrue(any("hearsay" in n for n in a["notes"]))
        b = e.attribute("player1", "belief", "player trusts the bridge", 0.95, ev("stated_by_other", "hearsay", "dlg") + ev("observed_action", "player crossed it twice", "player1"))
        self.assertEqual(b["confidence"], 0.95)
    def test_query_unknown_is_legitimate_not_a_guess(self):
        e = people(eng()); q = e.query("founder")
        self.assertEqual(q["status"], "unknown"); self.assertEqual(q["models"], []); self.assertFalse(q["is_knowledge"])
    def test_bounds_fail_closed(self):
        e = eng(max_persons=1); e.register_person("a", "player")
        with self.assertRaises(MindRefused): e.register_person("b", "player")
        e2 = people(eng(max_evidence=1))
        with self.assertRaises(MindRefused): e2.attribute("founder", "belief", "x", 0.5, ev() + ev())

class FalseBeliefAndPredictionTests(unittest.TestCase):
    def test_false_belief_computed_not_asserted(self):
        e = people(eng()); a = marble(e)
        self.assertTrue(a["false_belief"]); d = e.divergence("player1", "F1")
        self.assertTrue(d["diverges"]); self.assertEqual(d["world_proposition"], "marble in the box"); self.assertFalse(d["is_knowledge"])
    def test_true_belief_control_no_divergence(self):
        e = people(eng())
        e.record_world_fact("F2", "where is the key", "key on the hook", ev("observed_outcome", "seen there", "ally"))
        a = e.attribute("player1", "belief", "key on the hook", 0.9, ev("stated_by_holder", "player said so", "player1"), fact_id="F2")
        self.assertFalse(a["false_belief"]); self.assertFalse(e.divergence("player1", "F2")["diverges"])
    def test_unlinked_belief_has_no_false_belief_verdict(self):
        e = people(eng()); a = e.attribute("ally", "belief", "rain tomorrow", 0.4, ev())
        self.assertIsNone(a["false_belief"]); self.assertEqual(e.divergence("ally", "F1")["status"], "unknown") if "F1" in e.facts else None
    def test_prediction_follows_belief_not_world(self):
        e = people(eng()); marble(e); p = e.predict("player1")
        bel = [x for x in p["predictions"] if x["basis"] == "belief"][0]
        self.assertEqual(bel["predicted"], "marble in the basket"); self.assertEqual(bel["world_proposition"], "marble in the box"); self.assertTrue(bel["false_belief"])
    def test_prediction_from_intention_and_expectation(self):
        e = people(eng())
        e.attribute("ally", "intention", "ally will open the gate", 0.8, ev("stated_by_holder", "ally said so", "ally"))
        e.attribute("dlg", "expectation", "dlg expects a reply in verse", 0.7, ev("stated_by_holder", "dlg asked for verse", "dlg"))
        self.assertEqual(e.predict("ally")["predictions"][0]["basis"], "intention")
        self.assertEqual(e.predict("dlg")["predictions"][0]["basis"], "expectation")
    def test_prediction_unknown_without_model(self):
        e = people(eng()); p = e.predict("founder")
        self.assertEqual(p["status"], "unknown"); self.assertEqual(p["predictions"], [])
    def test_world_fact_needs_evidence_and_is_not_a_belief(self):
        e = people(eng())
        with self.assertRaises(MindRefused): e.record_world_fact("F9", "q", "p", [])
        f = e.record_world_fact("F9", "q", "p", ev())
        self.assertFalse(f["is_inference"]); self.assertFalse(f["is_knowledge"])

class RevisionAndJournalTests(unittest.TestCase):
    def test_revision_moves_confidence_by_stated_steps(self):
        e = people(eng()); a = e.attribute("ally", "belief", "door is locked", 0.8, ev())
        r1 = e.revise(a["attribution_id"], ev("observed_outcome", "handle rattled locked", "ally"), "supports")
        self.assertAlmostEqual(r1["confidence_to"], 0.9)
        r2 = e.revise(a["attribution_id"], ev("observed_outcome", "door seen open", "ally"), "contradicts")
        self.assertAlmostEqual(r2["confidence_to"], 0.7)
    def test_supersede_keeps_history_and_updates_current_model(self):
        e = people(eng()); a = e.attribute("ally", "belief", "door is locked", 0.8, ev())
        r = e.revise(a["attribution_id"], ev("observed_outcome", "door seen open", "ally"), "contradicts", new_proposition="door is open")
        old = e.describe_attribution(a["attribution_id"])
        self.assertEqual(old["status"], "superseded"); self.assertEqual(old["superseded_by"], r["superseded_by"])
        cur = e.query("ally", kind="belief")["models"]
        self.assertEqual(len(cur), 1); self.assertEqual(cur[0]["proposition"], "door is open")
        hist = e.query("ally", kind="belief", include_past=True)["models"]
        self.assertEqual(len(hist), 2)
    def test_supersede_on_supports_refused_and_history_immutable(self):
        e = people(eng()); a = e.attribute("ally", "belief", "door is locked", 0.8, ev())
        with self.assertRaises(MindRefused): e.revise(a["attribution_id"], ev(), "supports", new_proposition="door is open")
        e.revise(a["attribution_id"], ev(), "contradicts", new_proposition="door is open")
        with self.assertRaises(MindRefused): e.revise(a["attribution_id"], ev(), "supports")
    def test_journal_is_append_only_and_sequenced(self):
        e = people(eng()); marble(e)
        j = e.journal_entries(); seqs = [x["seq"] for x in j["entries"]]
        self.assertEqual(seqs, sorted(seqs)); self.assertTrue(j["append_only"]); self.assertGreaterEqual(j["count"], 2)
        kinds = {x["entry"] for x in j["entries"]}; self.assertIn("attribution", kinds); self.assertIn("world_fact", kinds)
    def test_discussed_and_hypothetical_drive_no_prediction(self):
        e = people(eng())
        for mod in ("discussed", "hypothetical"):
            e.attribute("dlg", "intention", "dlg will delete the archive", 0.7, ev("stated_by_holder", "raised in dialog", "dlg"), modality=mod)
        self.assertEqual(e.predict("dlg")["status"], "unknown")
        self.assertEqual(e.query("dlg")["status"], "unknown")
        self.assertEqual(e.query("dlg", include_discussed=True)["count"], 2)

class SelfOtherTests(unittest.TestCase):
    def test_own_beliefs_live_in_their_own_ledger(self):
        e = people(eng())
        b = e.record_own_belief("the gate is reachable", 0.7, ev("own_record", "own probe", "snowfall"))
        self.assertEqual(b["ledger"], "own"); self.assertEqual(e.own_beliefs_list()["count"], 1)
        self.assertEqual(e.query("founder")["status"], "unknown")
    def test_self_via_other_path_and_predict_self_refused(self):
        e = people(eng())
        with self.assertRaises(MindRefused): e.attribute("snowfall", "belief", "x", 0.5, ev("own_record", "d", "snowfall"))
        with self.assertRaises(MindRefused): e.predict("snowfall")
    def test_own_belief_needs_a_registered_self(self):
        e = eng(); e.register_person("founder", "founder")
        with self.assertRaises(MindRefused): e.record_own_belief("x", 0.5, ev("own_record", "d", "snowfall"))

class ProofAndStateTests(unittest.TestCase):
    def test_prove_theory_of_mind_all_scenarios(self):
        r = eng().prove_theory_of_mind()
        self.assertEqual(r["status"], "PASS"); self.assertEqual(r["passed"], r["total"]); self.assertEqual(r["total"], 8); self.assertFalse(r["live_proven"]); self.assertTrue(r["gaps"])
        names = {s["scenario"] for s in r["scenarios"]}
        self.assertEqual(names, {"false_belief", "true_belief_control", "intention_prediction", "revision_on_evidence", "no_projection_unknown", "discussed_not_actual", "hearsay_cap", "self_other_separation"})
    def test_state_honest(self):
        e = people(eng()); marble(e); s = e.state()
        self.assertFalse(s["live_proven"]); self.assertEqual(s["person_count"], 5); self.assertEqual(s["attribution_count"], 1); self.assertEqual(s["fact_count"], 1); self.assertGreaterEqual(s["journal_count"], 2)
    def test_disabled_engine_refuses(self):
        with self.assertRaises(MindRefused): eng(enabled=False).register_person("a", "player")

class ConfigTests(unittest.TestCase):
    def test_config_toml_env_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd) / "c.toml"; p.write_text("[mind]\nhearsay_cap = 0.4\n")
            cfg = load_config(p); self.assertEqual(cfg.mind_hearsay_cap, 0.4)
            e = TheoryOfMindEngine(cfg); self.assertEqual(e.config.hearsay_cap, 0.4)
            os.environ["SNOWFALL_MIND_HEARSAY_CAP"] = "0.3"
            try: self.assertEqual(load_config(p).mind_hearsay_cap, 0.3)
            finally: del os.environ["SNOWFALL_MIND_HEARSAY_CAP"]
            p.write_text("[mind]\nhearsay_cap = 0\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[mind]\nmax_persons = 0\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[mind]\nrevision_step = 0.9\n")
            with self.assertRaises(ValueError): load_config(p)
    def test_engine_from_full_config(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd) / "c.toml"; p.write_text("[mind]\nrevision_step = 0.05\n")
            e = TheoryOfMindEngine(load_config(p)); self.assertEqual(e.config.revision_step, 0.05)
    def test_documents_verify_clean(self):
        from snowfall.documentation import verify_documents
        self.assertEqual(verify_documents(), [])

if __name__ == "__main__": unittest.main()
