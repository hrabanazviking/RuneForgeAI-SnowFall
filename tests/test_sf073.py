"""SF-073 battery: The learning Atlas (C-204). Real code paths:
session write-back of confirmed/corrected bindings, menus,
patterns, overlays, quirks with evidence; corrections replace
openly; new flows generalised (SF-058), practised in containment
(SF-059) and shelved beside their program; cross-program transfer
only as an explicit accepted proposal; secrets refused; config
via TOML/env only. Fixture world; live_proven=False."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.atlas import Atlas, AtlasConfig, AtlasMiss, AtlasRefused
from snowfall.brain.learning_atlas import (ExperientialLearner, LearningConfig,
    LearningRefused, SessionExperience)
from snowfall.brain.workflow_learning import TraceRecorder
from snowfall.config import load_config

def el(name, role="button", parents=()):
    return {"role": role, "name": name, "parents": list(parents)}
def trace(task="save the document"):
    r = TraceRecorder(task=task, demonstrator="session", app_versions={"editor": "1"})
    r.record("open", element=el("File Menu", role="menu"), app="editor", window="W", outcome="success")
    r.record("confirm", element=el("Save"), app="editor", window="W", outcome="success")
    return r.finish(outcome="success", when=1000.0)
def stocked():
    a = Atlas(config=AtlasConfig()); a.seed_library([{"app_id": "editor", "title": "Editor"}])
    a.learn("editor", "earlier session", bindings={"save": "Control+s", "quit": "Control+q"})
    return a

class ConfirmCorrectTests(unittest.TestCase):
    def test_confirm_existing_binding(self):
        a = stocked(); before = a.get("editor").confidence
        e = ExperientialLearner(a).confirm_binding("editor", "save", "Control+s", "session 9 held")
        self.assertGreater(e.confidence, before); self.assertEqual(e.events[-1]["event"], "binding_confirmed")
    def test_confirm_conflicting_value_refused_as_correction(self):
        with self.assertRaises(LearningRefused): ExperientialLearner(stocked()).confirm_binding("editor", "save", "F2", "ev")
    def test_confirm_missing_binding_refused(self):
        with self.assertRaises(LearningRefused): ExperientialLearner(stocked()).confirm_binding("editor", "nope", "F1", "ev")
        with self.assertRaises(AtlasMiss): ExperientialLearner(stocked()).confirm_binding("ghost", "save", "x", "ev")
    def test_correct_replaces_openly_with_old_and_new(self):
        a = stocked(); e = ExperientialLearner(a).correct_binding("editor", "save", "F2", "menu showed F2")
        self.assertEqual(e.bindings["save"], "F2")
        ev = [x for x in e.events if x.get("event") == "binding_corrected"][-1]
        self.assertEqual(ev["old"], "Control+s"); self.assertEqual(ev["new"], "F2"); self.assertEqual(ev["evidence"], "menu showed F2")
    def test_correct_no_change_refused_and_evidence_required(self):
        L = ExperientialLearner(stocked())
        with self.assertRaises(LearningRefused): L.correct_binding("editor", "save", "Control+s", "ev")
        with self.assertRaises(LearningRefused): L.correct_binding("editor", "save", "F2", "  ")

class WriteBackTests(unittest.TestCase):
    def test_full_session_write_back_proven_by_readback(self):
        a = stocked(); L = ExperientialLearner(a)
        rep = L.write_back_session(SessionExperience(session_id="s1", app_id="editor", evidence="session s1 observation",
            bindings_confirmed={"quit": "Control+q"}, bindings_corrected={"save": "F2"},
            menus={"file": ["Save", "Quit"]}, patterns=["ctrl-chords"], overlays={"help": "F1"}, quirks=["slow start"], traces=[trace()]))
        self.assertTrue(rep.proven, rep.reasons); self.assertFalse(rep.live_proven)
        self.assertEqual(rep.confirmed, ("quit",)); self.assertEqual(rep.corrected, ("save",))
        self.assertEqual(len(rep.flows_generalised), 1); self.assertEqual(len(rep.flows_practised), 1); self.assertEqual(len(rep.flows_shelved), 1)
        e = a.get("editor"); self.assertEqual(e.bindings["save"], "F2"); self.assertEqual(e.menus["file"], ["Save", "Quit"])
        self.assertIn(rep.flows_shelved[0], e.workflows); self.assertIn("session s1 observation", e.evidence)
        w = L.library.get(rep.flows_generalised[0]); self.assertIsNotNone(w); self.assertTrue(w.practice_runs[-1]["success"] if isinstance(w.practice_runs[-1], dict) else w.practice_runs[-1].success)
    def test_write_back_new_program_creates_learned_entry(self):
        a = Atlas(config=AtlasConfig()); L = ExperientialLearner(a)
        rep = L.write_back_session(SessionExperience(session_id="s2", app_id="newapp", evidence="first use", bindings_corrected={"open": "Control+o"}, patterns=["p"]))
        self.assertTrue(rep.proven, rep.reasons); e = a.get("newapp")
        self.assertEqual(e.provenance, "learned"); self.assertEqual(e.bindings["open"], "Control+o")
    def test_write_back_is_per_program_only(self):
        a = stocked(); a.seed_library([{"app_id": "other", "title": "Other"}]); L = ExperientialLearner(a)
        L.write_back_session(SessionExperience(session_id="s3", app_id="editor", evidence="ev", bindings_corrected={"save": "F2"}))
        self.assertEqual(a.get("other").bindings, {})
    def test_write_back_requires_evidence_and_app(self):
        L = ExperientialLearner(stocked())
        with self.assertRaises(LearningRefused): L.write_back_session(SessionExperience(session_id="s", app_id="editor", evidence=""))
        with self.assertRaises(LearningRefused): L.write_back_session(SessionExperience(session_id="s", app_id="", evidence="ev"))
    def test_secrets_refused_in_write_back(self):
        L = ExperientialLearner(stocked())
        with self.assertRaises((LearningRefused, AtlasRefused)): L.write_back_session(SessionExperience(session_id="s", app_id="editor", evidence="ev", bindings_corrected={"password": "hunter2"}))
    def test_failed_practice_flow_not_shelved(self):
        # a trace whose step outcome is failure generalises to a flow
        # whose rehearsal cannot succeed: reported, not shelved
        r = TraceRecorder(task="doomed chore", demonstrator="s")
        r.record("open", element=el("Nope"), app="editor", window="W", outcome="failure")
        a = stocked(); L = ExperientialLearner(a)
        rep = L.write_back_session(SessionExperience(session_id="s4", app_id="editor", evidence="ev", traces=[r.finish(outcome="failure", when=1.0)]))
        self.assertEqual(rep.flows_shelved, ()); self.assertEqual(len(rep.flows_generalised), 1)

class CrossProgramTests(unittest.TestCase):
    def test_proposal_changes_nothing_until_accepted(self):
        a = stocked(); a.seed_library([{"app_id": "other", "title": "Other"}]); L = ExperientialLearner(a)
        p = L.propose_cross_program("editor", "other", "bindings", "save", "Control+s", "looks similar")
        self.assertEqual(a.get("other").bindings, {}); self.assertFalse(p["accepted"])
        L.accept_cross_program(p["proposal_id"], "founder confirmed in session")
        self.assertEqual(a.lookup_binding("other", "save"), "Control+s")
        self.assertIn("explicit cross-program acceptance", a.get("other").evidence[-1])
    def test_double_accept_and_unknown_proposal_refused(self):
        a = stocked(); a.seed_library([{"app_id": "other", "title": "O"}]); L = ExperientialLearner(a)
        p = L.propose_cross_program("editor", "other", "bindings", "save", "Control+s", "ev")
        L.accept_cross_program(p["proposal_id"], "ok")
        with self.assertRaises(LearningRefused): L.accept_cross_program(p["proposal_id"], "again")
        with self.assertRaises(LearningRefused): L.accept_cross_program("xprog:nope", "ok")
    def test_same_program_proposal_refused(self):
        with self.assertRaises(LearningRefused): ExperientialLearner(stocked()).propose_cross_program("editor", "editor", "bindings", "save", "x", "ev")

class ConfigTests(unittest.TestCase):
    def test_defaults_and_env_and_toml(self):
        c = load_config(); self.assertTrue(c.learning_enabled); self.assertEqual(c.learning_cross_program_policy, "explicit_only")
        os.environ["SNOWFALL_LEARNING_PRACTICE_REHEARSALS"] = "3"
        try: self.assertEqual(load_config().learning_practice_rehearsals, 3)
        finally: del os.environ["SNOWFALL_LEARNING_PRACTICE_REHEARSALS"]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "c.toml"); p.write_text('[learning]\npractice_rehearsals = 2\n')
            self.assertEqual(load_config(p).learning_practice_rehearsals, 2)
    def test_disabled_learner_refused(self):
        L = ExperientialLearner(stocked(), config=LearningConfig(enabled=False))
        with self.assertRaises(LearningRefused): L.confirm_binding("editor", "save", "Control+s", "ev")
    def test_state_honest(self):
        s = ExperientialLearner(stocked()).state(); self.assertFalse(s["live_proven"]); self.assertEqual(s["proposals"], 0)

if __name__ == "__main__": unittest.main()
