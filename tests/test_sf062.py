"""SF-062 battery: workflow packs + Wave 10 gate (C-193). Real code
paths only: the shipped pack data loaded and validated from disk,
practice records carried and re-verified by fresh SF-059 rehearsal,
material target change returning workflows to candidate standing,
install reports, config discipline, and the Wave 10 gate grading
C-186..C-193 from evidence collected on this tree."""
import copy, json, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.practice import FixtureRig, PracticeRunner
from snowfall.brain.workflow_learning import CANDIDATE, TRUSTED, WorkflowLibrary
from snowfall.brain.workflow_packs import (PACK_VERSION, PackInvalid,
    apply_target_versions, assess_material_change, bundled_packs_dir,
    collect_wave10_evidence, grade_wave10, install_pack, load_bundled_packs,
    load_pack, pack_from_dict)
from snowfall.config import load_config

ROOT = os.path.join(os.path.dirname(__file__), "..")

class ShippedPackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packs = load_bundled_packs()
        cls.by_id = {p.pack_id: p for p in cls.packs}
    def test_both_packs_ship_as_data(self):
        self.assertEqual(set(self.by_id), {"office", "gaming"})
        for p in self.packs:
            self.assertTrue(p.target_apps); self.assertTrue(p.version)
    def test_every_workflow_carries_practice_record(self):
        total = 0
        for p in self.packs:
            for w in p.workflows:
                total += 1
                self.assertGreaterEqual(len(w.practice_runs), 3, w.name)
                self.assertTrue(any(r["success"] for r in w.practice_runs))
                self.assertTrue(any(r["changed_conditions"] for r in w.practice_runs if r["success"]))
                self.assertEqual(w.standing, TRUSTED, w.name)
                self.assertFalse(w.hypothesis, w.name)
        self.assertEqual(total, 7)
    def test_pack_workflows_rehearse_green_afresh(self):
        # The shipped records are not just asserted: a fresh rehearsal
        # of a pack workflow on the fixture rig succeeds today.
        lib = WorkflowLibrary(); runner = PracticeRunner(lib)
        w = self.by_id["office"].workflows[0]
        lib.workflows[w.workflow_id] = copy.deepcopy(w)
        run = runner.rehearse(w.workflow_id, FixtureRig.from_workflow(w), note="sf062 re-verify")
        self.assertTrue(run.success, run.reasons)
    def test_no_credential_values_in_pack_data(self):
        for name in ("office.json", "gaming.json"):
            raw = open(os.path.join(bundled_packs_dir(), name)).read()
            self.assertNotIn("hunter2", raw)
            pack_from_dict(json.loads(raw))  # validator includes the leak check

class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.good = load_pack(os.path.join(bundled_packs_dir(), "gaming.json")).to_dict()
    def test_unknown_pack_version_refused(self):
        d = copy.deepcopy(self.good); d["pack_version"] = PACK_VERSION + 1
        with self.assertRaises(PackInvalid): pack_from_dict(d)
    def test_workflow_without_practice_record_refused(self):
        d = copy.deepcopy(self.good); d["workflows"][0]["practice_runs"] = []
        with self.assertRaises(PackInvalid): pack_from_dict(d)
    def test_workflow_with_only_failed_rehearsals_refused(self):
        d = copy.deepcopy(self.good)
        for r in d["workflows"][0]["practice_runs"]: r["success"] = False
        with self.assertRaises(PackInvalid): pack_from_dict(d)
    def test_credential_value_in_pack_refused(self):
        d = copy.deepcopy(self.good)
        d["workflows"][0]["steps"][0]["arguments"]["password"] = "hunter2"
        with self.assertRaises(PackInvalid): pack_from_dict(d)
    def test_duplicate_workflow_id_refused(self):
        d = copy.deepcopy(self.good); d["workflows"].append(copy.deepcopy(d["workflows"][0]))
        with self.assertRaises(PackInvalid): pack_from_dict(d)

class MaterialChangeTests(unittest.TestCase):
    def setUp(self):
        self.pack = load_pack(os.path.join(bundled_packs_dir(), "gaming.json"))
    def test_major_change_returns_trusted_to_candidate(self):
        w = copy.deepcopy(self.pack.workflows[0])
        self.assertEqual(w.standing, TRUSTED)
        runs_before = len(w.practice_runs)
        report = apply_target_versions([w], {"fixture-game": "4.0"}, when=99.0)
        self.assertTrue(report[0]["returned_to_candidate"])
        self.assertEqual(w.standing, CANDIDATE)
        self.assertEqual(len(w.practice_runs), runs_before)  # evidence retained
        self.assertEqual(w.revisions[-1]["kind"], "target_material_change")
        self.assertEqual(w.revisions[-1]["changes"][0]["from"], "3.1")
    def test_minor_change_keeps_standing(self):
        w = copy.deepcopy(self.pack.workflows[0])
        findings = assess_material_change(w, {"fixture-game": "3.2"})
        self.assertEqual(findings[0]["kind"], "minor")
        report = apply_target_versions([w], {"fixture-game": "3.2"})
        self.assertFalse(report[0]["returned_to_candidate"])
        self.assertEqual(w.standing, TRUSTED)
    def test_unobserved_app_is_unknown_not_unchanged(self):
        w = copy.deepcopy(self.pack.workflows[0])
        findings = assess_material_change(w, {})
        self.assertEqual(findings[0]["kind"], "unknown")
        report = apply_target_versions([w], {})
        self.assertFalse(report[0]["returned_to_candidate"])

class InstallTests(unittest.TestCase):
    def test_install_then_reinstall_then_conflict(self):
        lib = WorkflowLibrary()
        pack = load_pack(os.path.join(bundled_packs_dir(), "office.json"))
        r1 = install_pack(lib, pack)
        self.assertEqual(len(r1["installed"]), 4); self.assertEqual(len(lib), 4)
        r2 = install_pack(lib, load_pack(os.path.join(bundled_packs_dir(), "office.json")))
        self.assertEqual(len(r2["already_present"]), 4)
        other = copy.deepcopy(pack.workflows[0]); other.steps = other.steps[:1]
        conflict_pack = load_pack(os.path.join(bundled_packs_dir(), "office.json"))
        conflict_pack.workflows = [other]
        r3 = install_pack(lib, conflict_pack)
        self.assertEqual(r3["refused_conflict"], [other.workflow_id])
        self.assertNotEqual(len(lib.get(other.workflow_id).steps), 1)

class ConfigTests(unittest.TestCase):
    def test_packs_config_from_file_and_env(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "c.toml")
            open(path, "w").write('[packs]\nenabled = false\ndirectory = "/tmp/packs-x"\n')
            cfg = load_config(Path(path))
            self.assertFalse(cfg.packs_enabled); self.assertEqual(cfg.packs_directory, "/tmp/packs-x")
        os.environ["SNOWFALL_PACKS_DIRECTORY"] = "/tmp/packs-y"
        try: self.assertEqual(load_config().packs_directory, "/tmp/packs-y")
        finally: del os.environ["SNOWFALL_PACKS_DIRECTORY"]
    def test_no_ip_literals(self):
        import re
        src = open(os.path.join(ROOT, "snowfall", "brain", "workflow_packs.py")).read()
        self.assertIsNone(re.search(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", src))

class WaveGateTests(unittest.TestCase):
    def test_wave10_gate_grades_all_claims_built(self):
        ev = collect_wave10_evidence(os.path.abspath(ROOT))
        gate = grade_wave10(ev)
        for claim in ("C-186", "C-187", "C-188", "C-189", "C-190", "C-191", "C-192", "C-193"):
            self.assertEqual(gate["claims"][claim]["grade"], "built", claim)
        self.assertTrue(gate["passed"]); self.assertFalse(gate["live_proven"])
        c193 = gate["claims"]["C-193"]["evidence"]
        self.assertEqual({p["pack_id"] for p in c193["packs"]}, {"office", "gaming"})
    def test_gate_names_missing_artefacts_honestly(self):
        with tempfile.TemporaryDirectory() as td:
            gate = grade_wave10(collect_wave10_evidence(td))
            self.assertFalse(gate["passed"])
            self.assertTrue(all(g["grade"] == "missing" for g in gate["claims"].values()))

if __name__ == "__main__":
    unittest.main()
