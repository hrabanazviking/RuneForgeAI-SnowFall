"""SF-059 battery: practice mode (C-190). Real code paths only:
rehearsal of SF-058 workflows in Dry-run containment (fixture rig +
contained real-app rig), per-run scoring (completion, step accuracy,
targeting accuracy, time), practice records attached to the workflow
and persisted in the library store, and the promotion gate to
trusted standing on named rehearsal evidence including one
changed-conditions run."""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.practice import (ContainedAppRig, FixtureRig,
    PracticeConfig, PracticeRefused, PracticeRunner, evaluate_promotion,
    gate_proposal_mode)
from snowfall.brain.workflow_learning import (CANDIDATE, DEMOTED, TRUSTED,
    TraceRecorder, WorkflowConfig, WorkflowLibrary)
from pathlib import Path
from snowfall.config import load_config

APP, WIN = "fixture-editor", "Editor Window"
def el(name, role="button", parents=()):
    return {"role": role, "name": name, "parents": list(parents)}
def demo(text="hello.txt", typed="Dear diary", when=1000.0):
    r = TraceRecorder(task="open file and type greeting", demonstrator="volmarr",
                      app_versions={"fixture-editor": "1.2"})
    r.record("open", element=el("File Menu", role="menu"), app=APP, window=WIN, outcome="success")
    r.record("select", element=el("Open", parents=("File Menu",)), app=APP, window=WIN,
             arguments={"path": text}, outcome="success")
    r.record("type", element=el("Body", role="textbox"), app=APP, window=WIN,
             arguments={"text": typed}, outcome="success")
    r.record("confirm", element=el("Save"), app=APP, window=WIN, outcome="success")
    return r.finish(outcome="success", when=when)
def library(tmp=None):
    cfg = WorkflowConfig(store_location=os.path.join(tmp, "wf.json") if tmp else "")
    lib = WorkflowLibrary(config=cfg); w = lib.learn(demo()); return lib, w
def runner(lib, **kw):
    return PracticeRunner(lib, config=PracticeConfig(**kw))
def rehearse_ok(rn, w, rig=None, **kw):
    return rn.rehearse(w.workflow_id, rig or FixtureRig.from_workflow(w), **kw)

class RehearsalTests(unittest.TestCase):
    def test_successful_run_scores_full(self):
        lib, w = library(); rn = runner(lib)
        run = rehearse_ok(rn, w, when=2000.0)
        self.assertTrue(run.success, run.reasons)
        self.assertEqual((run.completion, run.step_accuracy, run.targeting_accuracy), (1.0, 1.0, 1.0))
        self.assertEqual(run.containment, "dry-run"); self.assertEqual(run.rig_name, "fixture")
    def test_run_attaches_to_record_and_history(self):
        lib, w = library(); rn = runner(lib)
        run = rehearse_ok(rn, w)
        self.assertEqual(len(w.practice_runs), 1); self.assertEqual(w.practice_runs[0]["run_id"], run.run_id)
        self.assertEqual(w.success_count, 1)
        self.assertEqual(w.history[-1]["note"], f"practice {run.run_id}")
        self.assertIn("practice run", w.summary)
    def test_target_miss_scores_and_fails(self):
        lib, w = library(); rn = runner(lib)
        rig = FixtureRig.from_workflow(w); rig.elements.pop()
        run = rn.rehearse(w.workflow_id, rig)
        self.assertFalse(run.success); self.assertLess(run.targeting_accuracy, 1.0)
        self.assertTrue(any("target not resolved" in s["detail"] for s in run.steps))
        self.assertEqual(w.failure_count, 1)  # failed safely, and the failure is data
    def test_step_failure_lowers_step_accuracy(self):
        lib, w = library(); rn = runner(lib)
        run = rn.rehearse(w.workflow_id, FixtureRig.from_workflow(w, fail_at=2))
        self.assertFalse(run.success); self.assertEqual(run.step_accuracy, 0.75)
        self.assertEqual(run.completion, 1.0)  # every step was attempted
    def test_missing_parameter_fails_named(self):
        lib, w = library(); rn = runner(lib)
        w.parameters[0].example = None
        # step1_path keeps its example; clear all examples instead
        for p in w.parameters: p.example = None
        run = rehearse_ok(rn, w)
        self.assertFalse(run.success)
        self.assertTrue(any("missing parameter" in s["detail"] for s in run.steps))
    def test_changed_conditions_with_new_data(self):
        lib, w = library(); rn = runner(lib)
        run = rn.rehearse(w.workflow_id, FixtureRig.from_workflow(w),
            parameters={"step1_path": "renamed.txt", "step2_text": "Other words"},
            changed_conditions=True)
        self.assertTrue(run.success, run.reasons); self.assertTrue(run.changed_conditions)
        self.assertTrue(w.history[-1]["changed_conditions"])
    def test_time_over_budget_fails(self):
        lib, w = library()
        ticks = iter([0.0, 100000.0])
        rn = PracticeRunner(lib, config=PracticeConfig(max_step_ms=1000.0), clock=lambda: next(ticks))
        run = rehearse_ok(rn, w)
        self.assertFalse(run.success); self.assertTrue(any("duration" in r for r in run.reasons))
    def test_uncontained_rig_refused(self):
        lib, w = library(); rn = runner(lib)
        class Loose: contained = False; dry_run = False
        with self.assertRaises(PracticeRefused): rn.rehearse(w.workflow_id, Loose())
    def test_practice_disabled_refused(self):
        lib, w = library(); rn = runner(lib, enabled=False)
        with self.assertRaises(PracticeRefused): rehearse_ok(rn, w)
    def test_unknown_workflow_honest_none(self):
        lib, w = library(); rn = runner(lib)
        self.assertIsNone(rn.rehearse("wf_nope", FixtureRig()))
        d = rn.evaluate("wf_nope"); self.assertFalse(d.eligible); self.assertIn("no such workflow", d.reasons[0])

class ContainedAppTests(unittest.TestCase):
    def test_executor_must_declare_dry_run(self):
        def live(i, a, t, args): return "success"
        with self.assertRaises(PracticeRefused): ContainedAppRig(live)
    def test_dry_run_executor_rehearses(self):
        lib, w = library(); rn = runner(lib)
        def dry(i, a, t, args): return "success"
        dry.dry_run = True
        run = rn.rehearse(w.workflow_id, ContainedAppRig(dry))
        self.assertTrue(run.success, run.reasons); self.assertEqual(run.rig_name, "contained-app")

class PromotionGateTests(unittest.TestCase):
    def _practised(self, changed_at=3):
        lib, w = library(); rn = runner(lib)
        for i in range(1, 4):
            run = rehearse_ok(rn, w, changed_conditions=(i == changed_at))
            self.assertTrue(run.success, run.reasons)
        return lib, w, rn
    def test_gate_names_missing_evidence(self):
        lib, w = library(); rn = runner(lib)
        rehearse_ok(rn, w)
        d = rn.evaluate(w.workflow_id)
        self.assertFalse(d.eligible)
        self.assertTrue(any("successful rehearsals" in r for r in d.reasons))
        self.assertTrue(any("changed-conditions" in r for r in d.reasons))
        self.assertEqual(gate_proposal_mode(w), "step-by-step")
    def test_no_changed_run_no_promotion(self):
        lib, w, rn = self._practised(changed_at=99)
        d = rn.promote(w.workflow_id)
        self.assertFalse(d.eligible); self.assertEqual(w.standing, CANDIDATE)
    def test_full_evidence_promotes_to_trusted(self):
        lib, w, rn = self._practised()
        d = rn.promote(w.workflow_id)
        self.assertTrue(d.eligible, d.reasons); self.assertEqual(d.qualifying_runs, 3)
        self.assertEqual(d.changed_runs, 1); self.assertEqual(len(d.evidence_run_ids), 3)
        self.assertEqual(w.standing, TRUSTED); self.assertEqual(gate_proposal_mode(w), "ordinary")
        d2 = rn.evaluate(w.workflow_id); self.assertIn("already trusted", d2.reasons)
    def test_latest_failure_blocks_promotion(self):
        lib, w, rn = self._practised()
        rn.rehearse(w.workflow_id, FixtureRig.from_workflow(w, fail_at=0))
        d = rn.promote(w.workflow_id)
        self.assertFalse(d.eligible); self.assertTrue(any("latest rehearsal failed" in r for r in d.reasons))
    def test_demoted_cannot_promote(self):
        lib, w, rn = self._practised()
        for _ in range(3): lib.record_run(w.workflow_id, False)
        self.assertEqual(w.standing, DEMOTED)
        d = rn.promote(w.workflow_id)
        self.assertFalse(d.eligible); self.assertTrue(any("demoted" in r for r in d.reasons))
    def test_trusted_survives_store_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib, w = library(tmp); rn = runner(lib)
            for i in range(1, 4): rehearse_ok(rn, w, changed_conditions=(i == 3))
            rn.promote(w.workflow_id); self.assertTrue(lib.save())
            lib2 = WorkflowLibrary(config=WorkflowConfig(store_location=os.path.join(tmp, "wf.json")))
            self.assertTrue(lib2.load()); w2 = lib2.get(w.workflow_id)
            self.assertEqual(w2.standing, TRUSTED); self.assertEqual(len(w2.practice_runs), 3)

class CredentialAndConfigTests(unittest.TestCase):
    def test_credential_value_never_in_practice_record(self):
        r = TraceRecorder(task="log in", demonstrator="d")
        r.record("type", element=el("Password", role="textbox"), app=APP, window=WIN,
                 arguments={"password": "hunter2"}, outcome="success")
        lib = WorkflowLibrary(config=WorkflowConfig()); w = lib.learn(r.finish())
        rn = runner(lib)
        pname = [p.name for p in w.parameters if p.kind == "credential"][0]
        run = rn.rehearse(w.workflow_id, FixtureRig.from_workflow(w), parameters={pname: "hunter2"})
        self.assertTrue(run.success, run.reasons)
        self.assertNotIn("hunter2", json.dumps(run.to_dict()))
        self.assertNotIn("hunter2", json.dumps(w.to_dict()))
    def test_config_carries_gate_but_grants_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "c.toml")
            open(p, "w").write('[practice]\nrequired_rehearsals = 2\n')
            cfg = load_config(Path(p))
        self.assertEqual(cfg.practice_required_rehearsals, 2)
        lib, w = library()
        self.assertEqual(w.standing, CANDIDATE)  # configuration alone never trusts
        os.environ["SNOWFALL_PRACTICE_REQUIRED_REHEARSALS"] = "5"
        try: cfg2 = load_config(Path("/nonexistent.toml"))
        finally: del os.environ["SNOWFALL_PRACTICE_REQUIRED_REHEARSALS"]
        self.assertEqual(cfg2.practice_required_rehearsals, 5)
    def test_config_validation_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "c.toml")
            open(p, "w").write('[practice]\nrequired_rehearsals = 0\n')
            with self.assertRaises(ValueError): load_config(Path(p))

if __name__ == "__main__": unittest.main()
