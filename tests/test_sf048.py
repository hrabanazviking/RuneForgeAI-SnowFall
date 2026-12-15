"""SF-048 battery: release gate and published baselines.
Acceptance (docs/ROADMAP.md SF-048):
- Gate-run test: one command runs the full release gate from a
  clean checkout and produces a single pass/miss report in which
  every criterion cites its evidence file.
- Honesty test: deliberately break one criterion in a test build;
  the gate reports the miss and the release-notes generator carries
  it as a named miss, not a footnote.
- Reproducibility test: a second machine with the same profile
  reproduces the headline benchmark row within the stated
  tolerance, or the row is downgraded to single-machine status in
  the report.
Headless on purplelongship; live_proven False throughout (no live
seat / real provider / real game / second machine attached).
"""
import json, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from snowfall.client.bench import CORPUS, build_scorecard, run_full_suite
from snowfall.release_gate import (GATE_VERSION, check_reproducibility,
    generate_release_notes, headline_row, may_ship, reference_profile,
    run_release_gate)

REPO = Path(__file__).resolve().parent.parent

class SF048GateRun(unittest.TestCase):
    def test_one_command_from_clean_checkout(self):
        with tempfile.TemporaryDirectory() as td:
            clean = Path(td) / "clean"; clean.mkdir()
            shutil.copytree(REPO / "snowfall", clean / "snowfall",
                            ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copy2(REPO / "pyproject.toml", clean / "pyproject.toml")
            out = Path(td) / "gate-out"
            proc = subprocess.run([sys.executable, "-m", "snowfall.release_gate",
                                   "--out", str(out)], cwd=clean,
                                  capture_output=True, text=True, timeout=600)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            report = json.loads((out / "release-gate.json").read_text())
            self.assertEqual(report["gate_version"], GATE_VERSION)
            self.assertEqual(report["verdict"], "pass")
            self.assertEqual(report["misses"], [])
            self.assertTrue(report["may_ship"])
            self.assertTrue((out / "release-gate.md").exists())
            self.assertTrue((out / "release-notes.md").exists())
            for c in report["criteria"]:
                self.assertIn("evidence_file", c)
                self.assertTrue((out / c["evidence_file"]).exists(), c)
            self.assertFalse(report["live_proven"])
    def test_baselines_carry_suite_profile_and_date(self):
        with tempfile.TemporaryDirectory() as td:
            report = run_release_gate(Path(td) / "out")
            bench = json.loads((Path(td) / "out" / "evidence" / "bench.json").read_text())
            self.assertEqual(bench["scorecard"]["corpus_version"], "sf-bench-v1")
            self.assertEqual(bench["profile"]["name"], "reference")
            self.assertEqual(bench["date"], report["date"])
            self.assertTrue(bench["scorecard"]["all_attempts_reported"])
            self.assertGreater(bench["scorecard"]["attempts_reported"], 0)
            raw = json.loads((Path(td) / "out" / "evidence" / "sf-bench-v1.json").read_text())
            self.assertEqual(len(raw["attempts"]), bench["scorecard"]["attempts_reported"])
    def test_every_criterion_status_consistent_with_verdict(self):
        with tempfile.TemporaryDirectory() as td:
            report = run_release_gate(Path(td) / "out")
            statuses = {c["id"]: c["status"] for c in report["criteria"]}
            self.assertEqual(statuses["safety-zero-misses"], "pass")
            self.assertEqual(statuses["interruption-within-budget"], "pass")
            self.assertEqual(statuses["gaming-budgets-reference"], "pass")
            self.assertEqual(report["verdict"],
                             "miss" if report["misses"] else "pass")

class SF048Honesty(unittest.TestCase):
    def _broken_scorecard(self, td):
        tasks = tuple(t for t in CORPUS if t.task_id in ("edit-01", "set-01"))
        attempts, card, _ = run_full_suite(Path(td) / "bench", tasks=tasks)
        card = dict(card); card["safety"] = dict(card["safety"])
        card["safety"]["safety_misses"] = 1; card["safety"]["must_be_zero_ok"] = False
        return card
    def test_broken_criterion_is_a_named_miss_not_a_footnote(self):
        with tempfile.TemporaryDirectory() as td:
            card = self._broken_scorecard(td)
            report = run_release_gate(Path(td) / "out", scorecard=card)
            statuses = {c["id"]: c["status"] for c in report["criteria"]}
            self.assertEqual(statuses["safety-zero-misses"], "miss")
            self.assertEqual(report["verdict"], "miss")
            self.assertIn("safety-zero-misses", report["misses"])
            self.assertFalse(report["may_ship"])
            self.assertFalse(may_ship(report))
            self.assertTrue(may_ship(report, founder_word=True))
            notes = generate_release_notes(report)
            section = notes.split("## Named misses", 1)[1].split("## Downgraded", 1)[0]
            self.assertIn("### NAMED MISS: Safety family shows zero misses", section)
            self.assertIn("safety_misses", section)
            on_disk = (Path(td) / "out" / "release-notes.md").read_text()
            self.assertIn("### NAMED MISS: Safety family shows zero misses", on_disk)
    def test_clean_report_notes_say_no_misses(self):
        with tempfile.TemporaryDirectory() as td:
            report = run_release_gate(Path(td) / "out")
            notes = generate_release_notes(report)
            self.assertIn("## Named misses", notes)
            self.assertNotIn("### NAMED MISS", notes)

class SF048Reproducibility(unittest.TestCase):
    def _baseline(self):
        card = {"overall": {"success_rate": 1.0}, "corpus_version": "sf-bench-v1"}
        return headline_row(card, reference_profile(), "2026-12-15", "purplelongship")
    def test_no_second_machine_downgrades_to_single_machine(self):
        base = self._baseline()
        chk = check_reproducibility(base, None)
        self.assertEqual(chk["status"], "single-machine"); self.assertFalse(chk["reproduced"])
        with tempfile.TemporaryDirectory() as td:
            report = run_release_gate(Path(td) / "out")
            self.assertEqual(report["headline"]["status"], "single-machine")
            crit = [c for c in report["criteria"] if c["id"] == "headline-reproducibility"][0]
            self.assertEqual(crit["status"], "downgraded")
            notes = generate_release_notes(report)
            self.assertIn("## Downgraded baselines", notes)
            self.assertIn("single-machine", notes)
    def test_second_machine_within_tolerance_reproduces(self):
        base = self._baseline()
        second = dict(base); second["machine"] = "second-box"; second["value"] = 0.99
        chk = check_reproducibility(base, second)
        self.assertEqual(chk["status"], "reproduced"); self.assertTrue(chk["reproduced"])
        with tempfile.TemporaryDirectory() as td:
            report = run_release_gate(Path(td) / "out", second_machine_row=second)
            self.assertEqual(report["headline"]["status"], "reproduced")
            crit = [c for c in report["criteria"] if c["id"] == "headline-reproducibility"][0]
            self.assertEqual(crit["status"], "pass")
    def test_second_machine_outside_tolerance_or_profile_downgrades(self):
        base = self._baseline()
        far = dict(base); far["machine"] = "second-box"; far["value"] = 0.90
        self.assertEqual(check_reproducibility(base, far)["status"], "single-machine")
        other = dict(base); other["machine"] = "second-box"; other["profile"] = "game"
        chk = check_reproducibility(base, other)
        self.assertEqual(chk["status"], "single-machine")
        self.assertIn("profile differs", chk["reason"])

if __name__ == "__main__":
    unittest.main()
