"""SF-058 battery: workflow learning (C-189). Real code paths only:
trace capture with SF-016 fingerprint targets, generalisation to
parameterised candidate workflows, the library with provenance, living
summaries, run history, similarity retrieval, revision and demotion by
evidence, credential redaction, and the real JSON store on disk."""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.workflow_learning import (CANDIDATE, DEMOTED, REDACTED,
    Trace, TraceRecorder, WorkflowConfig, WorkflowLibrary, generalise,
    sanitise_arguments, similarity)
from snowfall.config import load_config

APP, WIN = "fixture-editor", "Editor Window"
def el(name, role="button", parents=()):
    return {"role": role, "name": name, "parents": list(parents)}
def demo(text="hello.txt", typed="Dear diary", when=1000.0, demonstrator="volmarr"):
    r = TraceRecorder(task="open file and type greeting", demonstrator=demonstrator,
                      app_versions={"fixture-editor": "1.2"})
    r.record("open", element=el("File Menu", role="menu"), app=APP, window=WIN,
             preconditions=[{"predicate": "window_focused", "expect": "PASS"}], outcome="success")
    r.record("select", element=el("Open", parents=("File Menu",)), app=APP, window=WIN,
             arguments={"path": text}, outcome="success")
    r.record("type", element=el("Body", role="textbox"), app=APP, window=WIN,
             arguments={"text": typed, "shortcut": "ctrl+a"}, outcome="success")
    r.record("confirm", element=el("Save"), app=APP, window=WIN, outcome="success")
    return r.finish(outcome="success", when=when)

class TraceTests(unittest.TestCase):
    def test_targets_are_fingerprints(self):
        t = demo(); step = t.steps[1]
        self.assertEqual(step.target[0], APP); self.assertEqual(step.target[3], "Open")
        self.assertEqual(step.preconditions if False else t.steps[0].preconditions[0]["predicate"], "window_focused")
    def test_credential_value_never_stored(self):
        r = TraceRecorder(task="log in", demonstrator="d")
        r.record("type", element=el("Password", role="textbox"), arguments={"password": "hunter2"}, outcome="success")
        t = r.finish(); self.assertEqual(t.steps[0].arguments["password"], REDACTED)
        self.assertNotIn("hunter2", json.dumps(t.to_dict()))
        w = generalise(t); self.assertNotIn("hunter2", json.dumps(w.to_dict()))
        cred = [p for p in w.parameters if p.kind == "credential"]
        self.assertEqual(len(cred), 1); self.assertIsNone(cred[0].example)
    def test_sanitise_only_touches_credential_keys(self):
        out = sanitise_arguments({"text": "keep", "api_token": "x"})
        self.assertEqual(out["text"], "keep"); self.assertEqual(out["api_token"], REDACTED)

class GeneraliseTests(unittest.TestCase):
    def test_one_demo_is_candidate_hypothesis(self):
        w = generalise(demo())
        self.assertEqual(w.standing, CANDIDATE); self.assertTrue(w.hypothesis)
        self.assertEqual(w.demonstrations, 1); self.assertIn("HYPOTHESIS", w.summary)
    def test_variable_parts_parameterised_spine_invariant(self):
        w = generalise(demo())
        names = {p.name for p in w.parameters}
        self.assertIn("step1_path", names); self.assertIn("step2_text", names)
        self.assertEqual(w.steps[1].arguments["path"], {"param": "step1_path"})
        self.assertEqual(w.steps[2].arguments["shortcut"], "ctrl+a")  # literal stays literal
        spine = w.spine(); self.assertEqual([a for a, _ in spine], ["open", "select", "type", "confirm"])
        self.assertEqual(spine[1][1][3], "Open")
    def test_provenance_recorded(self):
        w = generalise(demo())
        self.assertEqual(w.provenance["demonstrator"], "volmarr")
        self.assertEqual(w.provenance["app_versions"], {"fixture-editor": "1.2"})
        self.assertEqual(len(w.provenance["trace_ids"]), 1)
    def test_explicit_variable_keys(self):
        r = TraceRecorder(task="press", demonstrator="d")
        r.record("press", arguments={"count": 3}, variable_keys=["count"], outcome="success")
        w = generalise(r.finish()); self.assertEqual(w.steps[0].arguments["count"], {"param": "step0_count"})

class LibraryTests(unittest.TestCase):
    def test_second_demo_merges_and_clears_hypothesis(self):
        lib = WorkflowLibrary(); w1 = lib.learn(demo())
        w2 = lib.learn(demo(text="other.txt", typed="Hello", when=2000.0))
        self.assertEqual(w1.workflow_id, w2.workflow_id); self.assertEqual(len(lib), 1)
        self.assertEqual(w2.demonstrations, 2); self.assertFalse(w2.hypothesis)
        self.assertEqual(len(w2.provenance["trace_ids"]), 2)
    def test_differing_literal_becomes_parameter_on_merge(self):
        r1 = TraceRecorder(task="press twice", demonstrator="d")
        r1.record("press", arguments={"count": 2}, outcome="success")
        r2 = TraceRecorder(task="press twice", demonstrator="d")
        r2.record("press", arguments={"count": 5}, outcome="success")
        lib = WorkflowLibrary(); lib.learn(r1.finish(when=1.0)); w = lib.learn(r2.finish(when=2.0))
        self.assertEqual(w.steps[0].arguments["count"], {"param": "step0_count"})
    def test_retrieval_by_similarity_ranked_and_honest(self):
        lib = WorkflowLibrary(); w = lib.learn(demo())
        lib.learn(TraceRecorder(task="bake bread in oven", demonstrator="d").finish(when=1.0))
        hits = lib.retrieve("open file and type a greeting")
        self.assertTrue(hits); self.assertEqual(hits[0]["workflow_id"], w.workflow_id)
        self.assertGreater(hits[0]["score"], 0.0)
        self.assertEqual(lib.retrieve("zzzqqq nonexistent words"), [])
        self.assertGreater(similarity("open file", w), similarity("bake bread", w))
    def test_record_run_history_and_demotion(self):
        lib = WorkflowLibrary(); w = lib.learn(demo())
        lib.record_run(w.workflow_id, True, when=1.0); lib.record_run(w.workflow_id, False, when=2.0, note="target moved")
        self.assertEqual(w.standing, CANDIDATE); self.assertEqual(w.success_count, 1); self.assertEqual(w.failure_count, 1)
        lib.record_run(w.workflow_id, False, when=3.0); lib.record_run(w.workflow_id, False, when=4.0)
        self.assertEqual(w.standing, DEMOTED); self.assertEqual(len(w.history), 4)
        lib.record_run(w.workflow_id, True, when=5.0)  # success resets the streak, not the standing
        self.assertEqual(w.consecutive_failures, 0); self.assertEqual(w.standing, DEMOTED)
        self.assertIsNone(lib.record_run("wf_missing", True))
    def test_revise_restores_candidate_and_records_event(self):
        lib = WorkflowLibrary(); w = lib.learn(demo())
        for i in range(3): lib.record_run(w.workflow_id, False, when=float(i))
        self.assertEqual(w.standing, DEMOTED)
        fixed = demo(typed="Fixed text")
        out = lib.revise(w.workflow_id, fixed, note="demonstrator corrected the typing step", when=9.0)
        self.assertEqual(out.standing, CANDIDATE); self.assertEqual(len(out.revisions), 1)
        self.assertEqual(out.revisions[0]["note"], "demonstrator corrected the typing step")
        self.assertEqual(out.failure_count, 3)  # history preserved, not laundered
        self.assertIsNone(lib.revise("wf_missing", fixed))
    def test_capacity_eviction_journaled(self):
        class J:
            def __init__(self): self.events = []
            def log(self, kind, detail): self.events.append((kind, detail))
        j = J(); lib = WorkflowLibrary(config=WorkflowConfig(max_workflows=1), journal=j)
        lib.learn(demo(when=1.0))
        other = TraceRecorder(task="totally different chore", demonstrator="d")
        other.record("wait", outcome="success"); lib.learn(other.finish(when=2.0))
        self.assertEqual(len(lib), 1); self.assertIn("workflow_evicted", [k for k, _ in j.events])

class StoreTests(unittest.TestCase):
    def test_store_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            loc = os.path.join(d, "workflows.json")
            lib = WorkflowLibrary(config=WorkflowConfig(store_location=loc))
            w = lib.learn(demo()); lib.record_run(w.workflow_id, True, when=1.0)
            self.assertTrue(lib.save())
            lib2 = WorkflowLibrary.from_config(WorkflowConfig(store_location=loc))
            got = lib2.get(w.workflow_id)
            self.assertIsNotNone(got); self.assertEqual(got.success_count, 1)
            self.assertEqual(got.spine(), w.spine()); self.assertEqual(got.summary, w.summary)
    def test_bad_store_version_refused_and_missing_store_honest(self):
        with tempfile.TemporaryDirectory() as d:
            loc = os.path.join(d, "bad.json")
            with open(loc, "w") as fh: json.dump({"version": 99, "workflows": []}, fh)
            lib = WorkflowLibrary(config=WorkflowConfig(store_location=loc))
            with self.assertRaises(ValueError): lib.load()
            self.assertFalse(WorkflowLibrary(config=WorkflowConfig(store_location=os.path.join(d, "nope.json"))).load())
            self.assertFalse(WorkflowLibrary().save())  # no location configured

class ConfigTests(unittest.TestCase):
    def test_config_env_toml_validation(self):
        import tempfile as tf
        from pathlib import Path
        os.environ["SNOWFALL_WORKFLOW_DEMOTE_AFTER_FAILURES"] = "5"
        try: self.assertEqual(load_config().workflow_demote_after_failures, 5)
        finally: del os.environ["SNOWFALL_WORKFLOW_DEMOTE_AFTER_FAILURES"]
        with tf.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"; p.write_text('[workflow]\nmax_workflows = 7\nmin_similarity = 0.5\n')
            cfg = load_config(p); self.assertEqual(cfg.workflow_max_workflows, 7); self.assertEqual(cfg.workflow_min_similarity, 0.5)
            p.write_text('[workflow]\ndemote_after_failures = 0\n')
            with self.assertRaises(ValueError): load_config(p)
    def test_from_config_uses_library_knobs(self):
        cfg = WorkflowConfig.from_config(load_config())
        self.assertEqual(cfg.max_workflows, 256); self.assertEqual(cfg.demote_after_failures, 3)
        self.assertTrue(cfg.enabled)

if __name__ == "__main__": unittest.main()
