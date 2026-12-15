"""SF-046 battery: documentation set.
Acceptance (docs/ROADMAP.md SF-046):
- Stranger test: a tester with no prior exposure installs, completes
  onboarding, and finishes a guided fixture task using only the
  shipped documents; every stall is logged as a documentation defect.
  Here the stranger is scripted and headless (live_proven False) -
  a human stranger on a live seat is still owed, stated plainly.
- Accuracy sweep: every command, config key, and mode name in the
  documents is looked up against the shipped build; a single stale
  reference fails. Proven both ways: tampered copies fail the sweep.
- Rulebook parity: documented gate defaults diffed against the
  gate's own policy table as loaded by the build; exact match, and
  a tampered copy fails parity.
"""
import os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.documentation import (DOC_FILES, generated_blocks,
    rulebook_parity, stranger_walkthrough, verify_documents)
REPO = os.path.join(os.path.dirname(__file__), "..")
DOCS = os.path.join(REPO, "docs")

class CompletenessTest(unittest.TestCase):
    def test_all_six_documents_ship(self):
        for name in DOC_FILES:
            p = os.path.join(DOCS, name)
            self.assertTrue(os.path.exists(p), name)
            self.assertGreater(os.path.getsize(p), 800, name)
    def test_required_topics_present(self):
        install = open(os.path.join(DOCS, "INSTALL.md")).read()
        for topic in ("install", "dry-run", "onboarding", "portal"):
            self.assertIn(topic, install.lower())
        modes = open(os.path.join(DOCS, "MODES.md")).read()
        self.assertIn("Promise:", modes)  # capability promises stated as promises
        proto = open(os.path.join(DOCS, "PROTOCOL.md")).read()
        self.assertIn("cleanup", proto.lower())
        bench = open(os.path.join(DOCS, "BENCHMARKS.md")).read()
        self.assertIn("scorecard", bench.lower())
        trouble = open(os.path.join(DOCS, "TROUBLESHOOTING.md")).read()
        self.assertIn("UNKNOWN", trouble)

class AccuracySweepTest(unittest.TestCase):
    def test_shipped_documents_pass_the_sweep(self):
        self.assertEqual(verify_documents(), [])
    def test_tampered_command_fails_the_sweep(self):
        tmp = tempfile.mkdtemp(); dst = os.path.join(tmp, "docs"); shutil.copytree(DOCS, dst)
        p = os.path.join(dst, "INSTALL.md"); t = open(p).read()
        open(p, "w").write(t + "\nTry `snowfall frobnicate` to begin.\n")
        defects = verify_documents(dst)
        self.assertTrue(any("frobnicate" in d for d in defects), defects)
    def test_tampered_config_block_fails_the_sweep(self):
        tmp = tempfile.mkdtemp(); dst = os.path.join(tmp, "docs"); shutil.copytree(DOCS, dst)
        p = os.path.join(dst, "INSTALL.md"); t = open(p).read()
        open(p, "w").write(t.replace("- `pause_order`", "- `pause_ordr`"))
        defects = verify_documents(dst)
        self.assertTrue(any("config-keys" in d for d in defects), defects)
    def test_tampered_env_name_fails_the_sweep(self):
        tmp = tempfile.mkdtemp(); dst = os.path.join(tmp, "docs"); shutil.copytree(DOCS, dst)
        p = os.path.join(dst, "TROUBLESHOOTING.md"); t = open(p).read()
        open(p, "w").write(t + "\nSet SNOWFALL_NOPE=1 to fix it.\n")
        defects = verify_documents(dst)
        self.assertTrue(any("SNOWFALL_NOPE" in d for d in defects), defects)

class RulebookParityTest(unittest.TestCase):
    def test_documented_defaults_match_the_loaded_table(self):
        self.assertEqual(rulebook_parity(), [])
    def test_tampered_table_fails_parity(self):
        tmp = tempfile.mkdtemp(); dst = os.path.join(tmp, "docs"); shutil.copytree(DOCS, dst)
        p = os.path.join(dst, "RULEBOOK.md"); t = open(p).read()
        open(p, "w").write(t.replace("| send | confirm | 8 |", "| send | confirm | 3 |"))
        self.assertTrue(rulebook_parity(dst))

class StrangerTest(unittest.TestCase):
    def test_scripted_stranger_completes_with_no_stalls(self):
        stalls, record = stranger_walkthrough(tempfile.mkdtemp())
        self.assertEqual(stalls, [], record)
        self.assertEqual(record["steps"], ["install", "doctor", "first-run config", "first run starts in dry-run", "onboarding grants", "guided fixture task"])
        self.assertTrue(record["fixture_report"]["ok"])
        self.assertFalse(record["live_proven"])  # honest: scripted, headless

if __name__ == "__main__": unittest.main()
