"""SF-015 acceptance battery: verification ladder, freshness, budgets,
six-clock logging. Real in-process objects only (a mutable fake desktop
observed through the real engine, the real SF-014 decider lane, the real
SF-005 SnapshotRegistry, the real SF-013 PlanStep) - no mock proof."""
import json, sys, tempfile, unittest
from dataclasses import replace
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from snowfall.config import Config
from snowfall.brain.decider import DeciderLane
from snowfall.brain.planner import PlanStep
from snowfall.brain.verification import (ABSENT, CLOCKS, PASS, UNKNOWN, Observation, RunLog, TaskStopped, VerificationEngine, element_fingerprint)
from snowfall.protocol.ax import ElementTable, SnapshotRegistry

def cfg(**kw):
    base = dict(verify_settle_timeout_s=0.4, verify_quiescence_s=0.02, verify_poll_s=0.005)
    base.update(kw); return replace(Config(), **base)

class CountingDecider:
    """Wraps the real DeciderLane and counts model-rung calls."""
    def __init__(self): self.lane = DeciderLane(); self.calls = 0
    def step_done(self, expected="", observed=""):
        self.calls += 1; return self.lane.step_done(expected=expected, observed=observed)

class Desktop:
    """A real mutable in-process desktop surface the engine observes."""
    def __init__(self, texts=(), title="App"):
        self.texts = list(texts); self.title = title; self.seq = 1; self.geom = 1
    def observe(self):
        import hashlib
        h = hashlib.sha256(("|".join(self.texts) + self.title).encode()).hexdigest()[:12]
        return Observation(frame_seq=self.seq, frame_hash=h, window_title=self.title, texts=tuple(self.texts), geometry_version=self.geom)
    def change(self, texts):
        self.texts = list(texts); self.seq += 1

def step(expected="Done", element="", sid="step-1"):
    return PlanStep(step_id=sid, command_line="activate", verb="activate", expected=expected, element=element, timeout_s=0.4)

class SF015Tests(unittest.TestCase):
    def test_1_deterministic_pass_no_model_call(self):
        desk = Desktop(texts=["Ready"]); dec = CountingDecider()
        eng = VerificationEngine(desk.observe, decider=dec, config=cfg())
        def ex(st): desk.change(["Done"]); return {"status": "ok"}
        res = eng.execute_step(step(), ex)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["verification"]["rung"], "deterministic")
        self.assertEqual(res["verification"]["model_calls"], 0)
        self.assertEqual(dec.calls, 0, "no model/decider call recorded for deterministic verification")
    def test_2_no_change_retried_once_then_escalated(self):
        desk = Desktop(texts=["Ready"])
        eng = VerificationEngine(desk.observe, decider=CountingDecider(), config=cfg())
        calls = []
        def ex(st): calls.append(1); return {"status": "ok"}  # produces no change
        res = eng.execute_step(step(), ex)
        self.assertEqual(len(calls), 2, "retried exactly once after re-grounding")
        self.assertEqual(res["status"], "no_effect"); self.assertTrue(res["escalated"])
        esc = [r for r in eng.run_log.records if r.get("kind") == "escalation"]
        self.assertEqual(len(esc), 1); self.assertEqual(esc[0]["status"], "no_effect")
    def test_3_target_changed_refuses_and_replans(self):
        desk = Desktop(texts=["Ready"])
        reg = SnapshotRegistry()
        el = {"id": "axt_1:0", "role": "button", "name": "Save", "bounds": [0, 0, 10, 10], "actions": ["press"], "editable": False, "sensitive": False}
        reg.register(ElementTable(table_id="axt_1", frame_seq=1, frame_width=100, frame_height=100, scale=1.0, geometry_version=1, elements=[el]))
        planned_fp = element_fingerprint(el)
        changed = dict(el); changed["name"] = "Delete everything"
        reg.register(ElementTable(table_id="axt_1", frame_seq=2, frame_width=100, frame_height=100, scale=1.0, geometry_version=1, elements=[changed]))
        eng = VerificationEngine(desk.observe, config=cfg(), resolver=reg.resolve)
        acted = []
        res = eng.execute_step(step(element="axt_1:0"), lambda st: acted.append(1) or {"status": "ok"}, planned_fingerprint=planned_fp)
        self.assertEqual(res["status"], "refused_target_changed"); self.assertTrue(res["replan_requested"])
        self.assertEqual(acted, [], "never acts on the new element by assumption")
    def test_4_step_budget_stops_with_explanation_and_log(self):
        with tempfile.TemporaryDirectory() as td:
            logpath = Path(td) / "run.jsonl"
            desk = Desktop(texts=["Ready"])
            eng = VerificationEngine(desk.observe, config=cfg(budget_max_steps=2), run_log=RunLog(str(logpath)))
            def ex(st): desk.change(["Done", str(desk.seq)]); return {"status": "ok"}
            eng.execute_step(step(sid="s1"), ex); eng.execute_step(step(sid="s2"), ex)
            with self.assertRaises(TaskStopped) as cm:
                eng.execute_step(step(sid="s3"), ex)
            self.assertIn("2 steps", cm.exception.explanation)
            lines = [json.loads(l) for l in logpath.read_text().splitlines() if l.strip()]
            self.assertTrue(any(r.get("kind") == "task_stopped" for r in lines), "complete log includes the stop record")
            self.assertTrue(any(r.get("kind") == "action" for r in lines))
    def test_4b_loop_detection_screen_never_changes(self):
        desk = Desktop(texts=["Frozen"])
        eng = VerificationEngine(desk.observe, decider=CountingDecider(), config=cfg(budget_max_consecutive_failures=2))
        stopped = None
        for i in range(6):
            try: eng.execute_step(step(expected="Never appears", sid=f"loop-{i}"), lambda st: {"status": "ok"})
            except TaskStopped as exc: stopped = exc; break
        self.assertIsNotNone(stopped, "looping task must terminate via the stop path")
        self.assertTrue(stopped.explanation)
        self.assertTrue(any(r.get("kind") == "task_stopped" for r in eng.run_log.records))
    def test_5_six_clocks_present_and_monotonic(self):
        with tempfile.TemporaryDirectory() as td:
            logpath = Path(td) / "run.jsonl"
            desk = Desktop(texts=["Ready"])
            eng = VerificationEngine(desk.observe, config=cfg(), run_log=RunLog(str(logpath)))
            def ex(st): desk.change(["Done"]); return {"status": "ok"}
            eng.execute_step(step(), ex)
            lines = [json.loads(l) for l in logpath.read_text().splitlines() if l.strip()]
            actions = [r for r in lines if r.get("kind") == "action"]
            self.assertTrue(actions)
            for rec in actions:
                vals = [rec["clocks"][c] for c in CLOCKS]
                self.assertTrue(all(isinstance(v, int) and v > 0 for v in vals))
                self.assertEqual(vals, sorted(vals), "six clocks monotonic")
    def test_predicate_states_unknown_is_not_absent(self):
        desk = Desktop(texts=[])
        eng = VerificationEngine(desk.observe, config=cfg())
        empty = Observation(frame_seq=1, frame_hash="x", texts=())
        state, _ = eng.deterministic_predicate("Hello", empty)
        self.assertEqual(state, UNKNOWN)
        full = Observation(frame_seq=1, frame_hash="y", window_title="App", texts=("Other",))
        state2, _ = eng.deterministic_predicate("Hello", full)
        self.assertEqual(state2, ABSENT)
        self.assertNotEqual(UNKNOWN, ABSENT)
    def test_decider_rung_used_when_deterministic_absent_but_decider_says_done(self):
        # expected text absent from a11y text, but decider backend (real lane
        # with observed_ok via context) - here deterministic ABSENT and the
        # real heuristic decider also says not done, so planner hook is rung 3.
        desk = Desktop(texts=["Ready"]); dec = CountingDecider(); hooked = []
        eng = VerificationEngine(desk.observe, decider=dec, planner_hook=lambda st, obs: hooked.append(1) or "replan suggested", config=cfg())
        def ex(st): desk.change(["Something else"]); return {"status": "ok"}
        res = eng.execute_step(step(), ex)
        self.assertEqual(dec.calls, 1); self.assertEqual(hooked, [1])
        self.assertEqual(res["verification"]["rung"], "planner")
    def test_freshness_four_kinds(self):
        desk = Desktop(); eng = VerificationEngine(desk.observe, config=cfg())
        obs = desk.observe()
        fresh = eng.evaluate_freshness({"frame_seq": 1, "geometry_version": 1}, obs, authorized=True)
        self.assertEqual(fresh["spatial"], PASS); self.assertEqual(fresh["authorization"], PASS)
        fresh2 = eng.evaluate_freshness({"frame_seq": 99, "geometry_version": 1}, obs, authorized=False)
        self.assertEqual(fresh2["spatial"], "FAIL"); self.assertEqual(fresh2["authorization"], "FAIL")

if __name__ == "__main__": unittest.main()
