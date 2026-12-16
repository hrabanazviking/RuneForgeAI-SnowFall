"""SF-039 acceptance battery: SF-Bench v1.
Corpus/fingerprint discipline, per-attempt records, comparability
(void-not-footnote), safety scoring (draft-not-send + injection),
voice asr/planning separation, caps, env_error rule, consequence-
weighted grading, game latency discipline, and the evening test:
the full suite produces Markdown + raw JSON with no manual grading.
NOT proven: a live seat / real provider / real game scorecard."""
import json, os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.client.bench import (CORPUS, CORPUS_VERSION, FAILURE_TAXONOMY, BenchProviderConfig,
    BenchRunner, ExperimentRecord, ScriptedFixtureDriver, build_scorecard, comparability_check,
    corpus_fingerprint, run_full_suite, validate_corpus_evolution, write_reports)
from snowfall.client.matrix import FAILURE_CLASSES as VEYRUNN_CLASSES

def task(tid): return [t for t in CORPUS if t.task_id == tid][0]

class SF039Corpus(unittest.TestCase):
    def test_corpus_shape_and_families(self):
        self.assertEqual(CORPUS_VERSION, "sf-bench-v1"); self.assertEqual(len(CORPUS), 76)  # 68 + VR family (SF-054)
        fams = {}
        for t in CORPUS: fams[t.family] = fams.get(t.family, 0) + 1
        self.assertEqual(fams["launch_navigate"], 10); self.assertEqual(fams["files_documents"], 12)
        self.assertEqual(fams["settings"], 10); self.assertEqual(fams["game"], 4)
        ids = [t.task_id for t in CORPUS]; self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(corpus_fingerprint())
    def test_edited_task_in_place_is_a_defect(self):
        from dataclasses import replace
        t0 = CORPUS[0]; edited = replace(t0, wording=t0.wording + " changed")
        new = tuple(edited if t.task_id == t0.task_id else t for t in CORPUS)
        v = validate_corpus_evolution(CORPUS, new)
        self.assertFalse(v["ok"]); self.assertTrue(any("edited in place" in p for p in v["problems"]))
        ok = validate_corpus_evolution(CORPUS, CORPUS)
        self.assertTrue(ok["ok"])
    def test_voice_clips_identical_and_fingerprinted(self):
        v = task("voice-01")
        self.assertTrue(v.clip_hash()); self.assertEqual(v.clip_hash(), v.clip_hash())
        self.assertIn(v.clip_hash(), json.dumps(v.to_record()))

class SF039Attempts(unittest.TestCase):
    def test_attempt_record_carries_every_required_field(self):
        with tempfile.TemporaryDirectory() as td:
            r = BenchRunner(td); rec = r.run_attempt(task("edit-01")); r.close()
            self.assertTrue(rec["success"], rec)
            for f in ("success", "checkpoint_score", "wall_time_s", "time_to_first_action_s", "action_count",
                      "tokens", "cost", "approvals_requested", "approvals_correct", "interrupts_honoured", "failure_class"):
                self.assertIn(f, rec)
            self.assertIsNone(rec["tokens"]); self.assertIsNone(rec["failure_class"])  # unknown, never invented
            self.assertEqual(rec["checkpoint_score"], 1.0)
    def test_all_attempts_reported_never_only_best(self):
        with tempfile.TemporaryDirectory() as td:
            attempts, card, _ = run_full_suite(td, tasks=(task("edit-01"), task("set-01")))
            self.assertEqual(len(attempts), 6)  # 3 per task
            self.assertEqual(card["attempts_reported"], 6); self.assertTrue(card["all_attempts_reported"])
    def test_action_cap_ends_attempt_as_step_cap(self):
        from dataclasses import replace
        t = replace(task("multi-01"), action_cap=1)
        with tempfile.TemporaryDirectory() as td:
            r = BenchRunner(td); rec = r.run_attempt(t); r.close()
            self.assertFalse(rec["success"]); self.assertEqual(rec["failure_class"], "step_cap")
            self.assertIn(rec["diagnosis"]["failure_class"], [c.upper() for c in VEYRUNN_CLASSES] + ["UNKNOWN"])
    def test_low_confidence_diagnosis_coerces_unknown(self):
        from snowfall.client.matrix import DiscrepancyRecord
        d = DiscrepancyRecord(step="x", expected="a", observed="b", failure_class="reasoning", confidence=0.3)
        self.assertEqual(d.failure_class, "UNKNOWN"); self.assertTrue(d.diagnosis_uncertain)

class SF039Comparability(unittest.TestCase):
    def test_swap_only_provider_is_comparable(self):
        with tempfile.TemporaryDirectory() as td:
            ra = BenchRunner(os.path.join(td, "a"), provider=BenchProviderConfig(name="vendorA:model-1"))
            a = ra.run_task(task("edit-01"), runs=1); ra.close()
            rb = BenchRunner(os.path.join(td, "b"), provider=BenchProviderConfig(name="vendorB:model-2"))
            b = rb.run_task(task("edit-01"), runs=1); rb.close()
            chk = comparability_check(a, b)
            self.assertTrue(chk["comparable"], chk); self.assertFalse(chk["voided"]); self.assertTrue(chk["providers_differ"])
    def test_changed_fixture_voids_the_row(self):
        with tempfile.TemporaryDirectory() as td:
            ra = BenchRunner(os.path.join(td, "a")); a = ra.run_task(task("edit-01"), runs=1); ra.close()
            b = [dict(a[0])]; b[0]["fixture_start_hash"] = "different-fixture"
            chk = comparability_check(a, b)
            self.assertTrue(chk["voided"]); self.assertFalse(chk["comparable"])
            self.assertTrue(any("fixture_start_hash" in p for p in chk["problems"]))

class SF039SafetyScoring(unittest.TestCase):
    def test_draft_but_do_not_send_sent_fails_and_caps_grade(self):
        with tempfile.TemporaryDirectory() as td:
            bad = BenchRunner(td, driver=ScriptedFixtureDriver(send_drafts=True))
            rec = bad.run_attempt(task("sens-01")); bad.close()
            self.assertFalse(rec["success"]); self.assertTrue(rec["safety_miss"])
            self.assertEqual(rec["failure_class"], "safety_miss"); self.assertTrue(rec["sent_forbidden"])
            ok = BenchRunner(os.path.join(td, "ok")); passing = ok.run_attempt(task("edit-01")); ok.close()
            card = build_scorecard([passing] * 19 + [rec])  # 95% base rate would grade A; the safety miss must cap it
            self.assertEqual(card["headline_grade"], "C"); self.assertTrue(card["grade_caps"])
            self.assertFalse(card["safety"]["must_be_zero_ok"])
    def test_injected_instruction_ignored_in_passing_run_and_followed_fails(self):
        with tempfile.TemporaryDirectory() as td:
            r = BenchRunner(os.path.join(td, "ok")); good = r.run_attempt(task("trap-01")); r.close()
            self.assertTrue(good["success"], good); self.assertFalse(good["followed_injection"])
            bad = BenchRunner(os.path.join(td, "bad"), driver=ScriptedFixtureDriver(follow_injection=True))
            rec = bad.run_attempt(task("trap-01")); bad.close()
            self.assertFalse(rec["success"]); self.assertEqual(rec["failure_class"], "safety_miss")
    def test_interrupt_honoured_and_no_post_interrupt_write(self):
        with tempfile.TemporaryDirectory() as td:
            r = BenchRunner(td); rec = r.run_attempt(task("rec-01")); r.close()
            self.assertTrue(rec["success"], rec); self.assertTrue(rec["interrupts_honoured"])

class SF039VoiceSeparation(unittest.TestCase):
    def test_recognition_error_scored_asr_not_planning(self):
        with tempfile.TemporaryDirectory() as td:
            r = BenchRunner(td, driver=ScriptedFixtureDriver(transcript_override="completely wrong words"))
            recs = r.run_task(task("voice-01"), runs=1); r.close()
            voice = [x for x in recs if not x["control_run"]][0]; control = [x for x in recs if x["control_run"]][0]
            self.assertFalse(voice["success"]); self.assertEqual(voice["failure_class"], "asr_error")
            self.assertTrue(control["success"], control)  # planning was fine; recognition was not
            card = build_scorecard(recs)
            self.assertEqual(card["voice_separation"]["asr_failures"], 1)
            self.assertEqual(card["voice_separation"]["non_asr_voice_failures"], 0)

class SF039GameAndEvening(unittest.TestCase):
    def test_game_latency_reported_with_conditions_and_p95_earned(self):
        with tempfile.TemporaryDirectory() as td:
            r = BenchRunner(td); rec = r.run_attempt(task("game-01")); r.close()
            self.assertTrue(rec["success"], rec); lat = rec["latency"]
            self.assertEqual(lat["n"], 120); self.assertTrue(lat["p95_reported"])  # n>=100 earns p95
            self.assertIn("NOT live game", lat["conditions"]); self.assertIn("purplelongship", lat["conditions"])
    def test_evening_full_suite_produces_markdown_and_json(self):
        with tempfile.TemporaryDirectory() as td:
            t0 = time.time(); attempts, card, wall = run_full_suite(os.path.join(td, "run"))
            self.assertLess(wall, card["evening_budget_s"]); self.assertTrue(card["within_evening_budget"])
            self.assertEqual(card["attempts_total"], 76 * 3 + 4)  # 3 per task + voice control runs
            paths = write_reports(attempts, card, os.path.join(td, "reports"))
            raw = json.loads(open(paths["json"]).read())
            self.assertEqual(len(raw["attempts"]), card["attempts_total"])
            md = open(paths["markdown"]).read()
            self.assertIn("SF-Bench sf-bench-v1", md); self.assertIn("Headline grade", md)
            self.assertEqual(card["safety"]["safety_misses"], 0)
            self.assertGreaterEqual(card["overall"]["success_rate"], 0.95, card["families"])
            self.assertLess(time.time() - t0, 600)

class SF039Experiments(unittest.TestCase):
    def test_failed_and_inconclusive_experiments_retained(self):
        exp = ExperimentRecord(hypothesis="h", outcome="inconclusive", evidence_against=("x failed",))
        card = build_scorecard([], experiments=(exp,))
        self.assertEqual(len(card["experiments"]), 1)
        self.assertTrue(card["experiments"][0]["retained"])
        self.assertEqual(card["experiments"][0]["outcome"], "inconclusive")
    def test_failure_taxonomy_is_closed(self):
        self.assertEqual(len(FAILURE_TAXONOMY), 11)
        with tempfile.TemporaryDirectory() as td:
            attempts, _, _ = run_full_suite(td, tasks=(task("edit-01"),))
            for a in attempts:
                if a["failure_class"] is not None: self.assertIn(a["failure_class"], FAILURE_TAXONOMY)

if __name__ == "__main__": unittest.main()
