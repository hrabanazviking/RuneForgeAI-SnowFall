"""SF-092 battery: the movement and action journal (C-225).
Real code paths: every movement and action is logged with spatial
context, temporal context and outcome; an intended act is held as
potential (status=intended, outcome=None) and only completion
makes it past; recall_before_act consults the recorded past and
computes counts, success rate and last outcome, answering unknown
when there is no history; a claimed memory is verified field by
field against the journal and on any difference the journal
governs and is never edited by the claim; the substrate views
(workflow_trace for SF-058, motor_history for SF-060,
continuity_summary for SF-091) are computed from the one journal;
secret-bearing fields, unknown kinds/outcomes and missing context
are refused by name; config via TOML/env only, bounds fail closed.
Supplied act records only; live_proven=False throughout."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.action_journal import ActionJournalEngine, ActionJournalRefused, ActionJournalConfig, KINDS, OUTCOMES, MOVEMENT_KINDS, ACTION_KINDS
from snowfall.config import load_config

def eng(**kw): return ActionJournalConfig(**kw) and ActionJournalEngine(ActionJournalConfig(**kw))
SP = {"surface": "desktop", "region": "main", "x": 10, "y": 20}
TE = {"at": 1000.0, "duration_ms": 12}
def rec(e, kind="click", target="ok-button", outcome="succeeded", session="s1"):
    return e.record(kind, target, dict(SP), dict(TE), outcome, session=session)

class KnowledgeTests(unittest.TestCase):
    def test_all_nine_topics_with_assumptions(self):
        e = eng(); topics = e.topics()["topics"]
        self.assertEqual(topics, ["claim_governance", "journal", "motor_and_self_substrate", "outcome", "past_vs_potential", "recall_before_acting", "spatial_context", "temporal_context", "workflow_substrate"])
        for t in topics:
            k = e.knowledge(t); self.assertTrue(k["formula"]); self.assertTrue(k["assumptions"]); self.assertFalse(k["live_proven"])
    def test_unknown_topic_refused(self):
        with self.assertRaises(ActionJournalRefused): eng().knowledge("telepathy")

class LoggingTests(unittest.TestCase):
    def test_every_kind_logs_with_context_and_outcome(self):
        e = eng()
        for kind in KINDS:
            r = rec(e, kind=kind, target=f"t-{kind}")
            self.assertEqual(r["status"], "past"); self.assertEqual(r["spatial"], SP); self.assertEqual(r["temporal"]["at"], 1000.0); self.assertIn(r["outcome"], OUTCOMES)
        self.assertEqual(e.state()["past_count"], len(KINDS))
        self.assertTrue(set(MOVEMENT_KINDS) <= set(KINDS)); self.assertTrue(set(ACTION_KINDS) <= set(KINDS))
    def test_sequence_is_append_only_order(self):
        e = eng(); a = rec(e); b = rec(e, target="other")
        self.assertLess(a["seq"], b["seq"]); self.assertNotEqual(a["entry_id"], b["entry_id"])
    def test_missing_context_and_bad_values_refused(self):
        e = eng()
        with self.assertRaises(ActionJournalRefused): e.record("teleport", "x", SP, TE, "succeeded")
        with self.assertRaises(ActionJournalRefused): e.record("click", "", SP, TE, "succeeded")
        with self.assertRaises(ActionJournalRefused): e.record("click", "x", {}, TE, "succeeded")
        with self.assertRaises(ActionJournalRefused): e.record("click", "x", {"orbit": "far"}, TE, "succeeded")
        with self.assertRaises(ActionJournalRefused): e.record("click", "x", SP, {}, "succeeded")
        with self.assertRaises(ActionJournalRefused): e.record("click", "x", SP, TE, "vanished")
        with self.assertRaises(ActionJournalRefused): e.record("click", "x", SP, TE, None)
    def test_secret_bearing_fields_refused(self):
        e = eng()
        with self.assertRaises(ActionJournalRefused): e.record("type", "field", {"surface": "s", "password": "p"}, TE, "succeeded")
        with self.assertRaises(ActionJournalRefused): e.record("type", "field", SP, {"at": 1, "token": "t"}, "succeeded")
    def test_full_journal_refuses_rather_than_overwriting(self):
        e = eng(max_entries=1); rec(e)
        with self.assertRaises(ActionJournalRefused): rec(e, target="second")

class PastVsPotentialTests(unittest.TestCase):
    def test_intent_is_potential_until_completed(self):
        e = eng(); i = e.record_intent("drag", "file", SP, TE, session="s1")
        self.assertEqual(i["status"], "intended"); self.assertIsNone(i["outcome"])
        self.assertEqual(e.recall_before_act("drag", "file")["status"], "unknown")
        done = e.complete_intent(i["entry_id"], "succeeded")
        self.assertEqual(done["status"], "past"); self.assertEqual(done["outcome"], "succeeded")
        self.assertEqual(e.recall_before_act("drag", "file")["count"], 1)
    def test_past_is_not_recompleted(self):
        e = eng(); i = e.record_intent("drag", "file", SP, TE); e.complete_intent(i["entry_id"], "failed")
        with self.assertRaises(ActionJournalRefused): e.complete_intent(i["entry_id"], "succeeded")
        with self.assertRaises(ActionJournalRefused): e.complete_intent("A-999999", "succeeded")
        with self.assertRaises(ActionJournalRefused): e.complete_intent(i["entry_id"], "vanished")
    def test_recall_separates_intended_from_past(self):
        e = eng(); rec(e); e.record_intent("click", "ok-button", SP, TE)
        self.assertEqual(e.recall(kind="click")["count"], 1)
        self.assertEqual(e.recall(kind="click", status="intended")["count"], 1)
        self.assertEqual(e.recall(kind="click", status="all")["count"], 2)

class RecallTests(unittest.TestCase):
    def test_recall_before_act_computed(self):
        e = eng(); rec(e); rec(e, outcome="failed"); rec(e, outcome="succeeded"); rec(e, target="other")
        r = e.recall_before_act("click", "ok-button")
        self.assertEqual(r["status"], "known"); self.assertEqual(r["count"], 3); self.assertEqual(r["succeeded"], 2); self.assertEqual(r["failed"], 1)
        self.assertAlmostEqual(r["success_rate"], 2/3); self.assertEqual(r["last_outcome"], "succeeded"); self.assertTrue(r["journal_governs"]); self.assertFalse(r["live_proven"])
    def test_no_history_is_unknown_not_invented(self):
        r = eng().recall_before_act("click", "never-touched")
        self.assertEqual(r["status"], "unknown"); self.assertEqual(r["count"], 0); self.assertTrue(r["note"])
    def test_recall_is_audit_journaled(self):
        e = eng(); rec(e); e.recall_before_act("click", "ok-button")
        kinds = [a["entry"] for a in e.audit_entries()["entries"]]
        self.assertIn("record", kinds); self.assertIn("recall_before_act", kinds)

class ClaimTests(unittest.TestCase):
    def test_matching_claim_verifies(self):
        e = eng(); r = rec(e, kind="move", target="panel")
        v = e.verify_claim({"entry_id": r["entry_id"], "kind": "move", "target": "panel", "outcome": "succeeded", "status": "past"})
        self.assertEqual(v["verdict"], "match"); self.assertIsNone(v["governing"])
    def test_mismatch_journal_governs_and_is_never_edited(self):
        e = eng(); r = rec(e, outcome="failed")
        v = e.verify_claim({"entry_id": r["entry_id"], "outcome": "succeeded"})
        self.assertEqual(v["verdict"], "mismatch"); self.assertEqual(v["governing"]["outcome"], "failed"); self.assertTrue(v["journal_governs"])
        self.assertEqual(e.get(r["entry_id"])["outcome"], "failed")
    def test_claim_of_intended_as_past_mismatches(self):
        e = eng(); i = e.record_intent("drag", "file", SP, TE)
        v = e.verify_claim({"entry_id": i["entry_id"], "status": "past"})
        self.assertEqual(v["verdict"], "mismatch"); self.assertEqual(v["governing"]["status"], "intended")
    def test_claim_refusals(self):
        e = eng()
        with self.assertRaises(ActionJournalRefused): e.verify_claim({"outcome": "succeeded"})
        with self.assertRaises(ActionJournalRefused): e.verify_claim({"entry_id": "A-999999", "outcome": "succeeded"})
        r = rec(e)
        with self.assertRaises(ActionJournalRefused): e.verify_claim({"entry_id": r["entry_id"]})

class SubstrateTests(unittest.TestCase):
    def test_workflow_trace_from_journaled_acts(self):
        e = eng(); rec(e, session="s1"); rec(e, kind="type", target="field", session="s1"); rec(e, session="s2"); e.record_intent("click", "ok-button", SP, TE, session="s1")
        t = e.workflow_trace("s1")
        self.assertEqual(t["step_count"], 2); self.assertEqual([s["kind"] for s in t["steps"]], ["click", "type"])
        with self.assertRaises(ActionJournalRefused): e.workflow_trace("")
    def test_motor_history_computed(self):
        e = eng(); rec(e); rec(e, outcome="failed")
        m = e.motor_history("ok-button")
        self.assertEqual(m["success_rate"], 0.5); self.assertEqual(m["outcomes"], ["succeeded", "failed"])
        self.assertEqual(e.motor_history("never")["status"], "unknown")
    def test_continuity_summary_computed(self):
        e = eng(); rec(e, session="s1"); rec(e, outcome="failed", session="s2"); e.record_intent("move", "p", SP, TE, session="s2")
        c = e.continuity_summary()
        self.assertEqual(c["past_count"], 2); self.assertEqual(c["intended_count"], 1); self.assertEqual(c["session_count"], 2); self.assertEqual(c["success_rate"], 0.5)

class ProofAndStateTests(unittest.TestCase):
    def test_prove_all_scenarios(self):
        r = eng().prove_action_journal()
        self.assertEqual(r["status"], "PASS"); self.assertEqual(r["passed"], r["total"]); self.assertEqual(r["total"], 8); self.assertFalse(r["live_proven"]); self.assertTrue(r["gaps"])
        names = {s["scenario"] for s in r["scenarios"]}
        self.assertEqual(names, {"complete_logging", "recall_before_act_computed", "no_history_unknown", "claim_match", "claim_mismatch_journal_governs", "past_vs_potential", "substrate_views", "refusals_named"})
    def test_state_honest(self):
        e = eng(); rec(e); s = e.state()
        self.assertFalse(s["live_proven"]); self.assertTrue(s["journal_governs"]); self.assertEqual(s["past_count"], 1); self.assertEqual(s["entry_count"], 1)
    def test_disabled_engine_refuses(self):
        with self.assertRaises(ActionJournalRefused): eng(enabled=False).record("click", "x", SP, TE, "succeeded")
    def test_audit_bounds_fail_closed(self):
        e = eng(max_audit=1); rec(e)
        with self.assertRaises(ActionJournalRefused): rec(e, target="second")

class ConfigTests(unittest.TestCase):
    def test_config_toml_env_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd) / "c.toml"; p.write_text("[actionjournal]\nmax_entries = 7\n")
            cfg = load_config(p); self.assertEqual(cfg.actionjournal_max_entries, 7)
            e = ActionJournalEngine(cfg); self.assertEqual(e.config.max_entries, 7)
            os.environ["SNOWFALL_ACTIONJOURNAL_MAX_ENTRIES"] = "9"
            try: self.assertEqual(load_config(p).actionjournal_max_entries, 9)
            finally: del os.environ["SNOWFALL_ACTIONJOURNAL_MAX_ENTRIES"]
            p.write_text("[actionjournal]\nmax_entries = 0\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[actionjournal]\nrecent_window = 0\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[actionjournal]\nmax_audit = 0\n")
            with self.assertRaises(ValueError): load_config(p)
    def test_engine_from_full_config(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd) / "c.toml"; p.write_text("[actionjournal]\nrecent_window = 42\n")
            e = ActionJournalEngine(load_config(p)); self.assertEqual(e.config.recent_window, 42)
    def test_documents_verify_clean(self):
        from snowfall.documentation import verify_documents
        self.assertEqual(verify_documents(), [])

if __name__ == "__main__": unittest.main()
