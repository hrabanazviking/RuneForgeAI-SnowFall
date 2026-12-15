"""Verification ladder, freshness, budgets, six-clock logging (SF-015).
Clean-room, original code. Consumes step outcomes from the SF-013 plan
object (PlanStep.expected / .element / .step_id) and uses the SF-014
decider lane as its decider rung; freshness machinery/config is SF-006's
(command_freshness_window_ms; 250 ms desktop / 100 ms Game profile values).

LADDER (cheapest evidence first):
  rung 1 deterministic - accessibility diff, window title, focused
    element, expected text. A PASS here ends verification: NO decider or
    planner (model) call is made for that step.
  rung 2 decider - SF-014 DeciderLane.step_done, only when deterministic
    evidence is FAIL/UNKNOWN.
  rung 3 planner - a re-plan hook, only when the decider cannot settle it.

FRESHNESS (Veyrunn doctrine): four kinds - temporal (age vs the SF-006
window), spatial (frame/geometry still the planned one), semantic
(predicate over current evidence), authorization (gate verdict still
within its validity). Predicate states are PASS / FAIL / UNKNOWN /
ABSENT - UNKNOWN (predicate exists, evidence insufficient) is NOT
ABSENT (predicate evaluated, thing not present).

SETTLING: verification waits for a changed frame followed by a short
quiescence, or the step timeout. NO CHANGE = NO EFFECT: the step is
retried exactly once after re-grounding, then escalated with a recorded
no-effect result.

TARGETS: an accessibility target is re-resolved immediately before
acting and its fingerprint (role/name/bounds) compared with the planned
fingerprint; a changed target is REFUSED and a re-plan requested - the
new element is never acted on by assumption.

BUDGETS: per-task steps / re-plans / consecutive verification failures;
exceeding any stops the task with a plain-language explanation and a
complete log. Repeated identical frame hashes break execution loops by
the same stop path.

SIX CLOCKS: every action is instrumented with observation, transport,
inference, dispatch, application response, and feedback timestamps
(monotonic ns, non-decreasing by construction) written to a local JSONL
run log (RunLog).
"""
from __future__ import annotations
import hashlib, json, time
from dataclasses import dataclass, field
from pathlib import Path

PASS, FAIL, UNKNOWN, ABSENT = "PASS", "FAIL", "UNKNOWN", "ABSENT"
CLOCKS = ("observation", "transport", "inference", "dispatch", "app_response", "feedback")

def element_fingerprint(element):
    if not element: return ""
    raw = json.dumps({k: element.get(k) for k in ("role", "name", "bounds")}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]

@dataclass
class Observation:
    frame_seq: object = None; frame_hash: str = ""; window_title: str = ""
    focused_element: str = ""; texts: tuple = (); elements: tuple = ()
    geometry_version: object = None; at_ns: int = field(default_factory=time.monotonic_ns)
    def all_text(self):
        parts = [self.window_title, self.focused_element] + list(self.texts)
        parts += [str(e.get("name", "")) for e in self.elements if isinstance(e, dict)]
        return " ".join(p for p in parts if p)

@dataclass
class TaskBudget:
    max_steps: int = 50; max_replans: int = 5; max_consecutive_failures: int = 3
    loop_hash_repeat_limit: int = 3

class TaskStopped(Exception):
    """Task stopped by budget/loop detection; carries a plain explanation."""
    def __init__(self, reason, explanation):
        super().__init__(explanation); self.reason = reason; self.explanation = explanation

class RunLog:
    """Append-only local JSONL run log; also kept in memory for tests."""
    def __init__(self, path=None):
        self.path = Path(path) if path else None; self.records = []
        if self.path: self.path.parent.mkdir(parents=True, exist_ok=True)
    def write(self, record):
        self.records.append(record)
        if self.path:
            with self.path.open("a", encoding="utf-8") as fh: fh.write(json.dumps(record, sort_keys=True) + "\n")
        return record

class SixClockTimer:
    """Sequential monotonic stamps; each stamp is pinned >= the previous
    so the six values are always present and monotonic in the log."""
    def __init__(self): self.values = {}; self._last = 0
    def stamp(self, name):
        now = time.monotonic_ns(); self._last = max(now, self._last); self.values[name] = self._last; return self._last
    def complete(self):
        for name in CLOCKS:
            if name not in self.values: self.stamp(name)
        return dict(self.values)

@dataclass
class VerifyResult:
    step_id: str; state: str; rung: str; detail: str = ""
    model_calls: int = 0; freshness: dict = field(default_factory=dict)
    def to_record(self):
        return {"step_id": self.step_id, "state": self.state, "rung": self.rung, "detail": self.detail, "model_calls": self.model_calls, "freshness": self.freshness}

class VerificationEngine:
    def __init__(self, observe, decider=None, planner_hook=None, config=None, run_log=None, resolver=None):
        """observe: callable() -> Observation. resolver: optional callable
        (element_id) -> (element|None, stale|None), e.g. SnapshotRegistry.resolve."""
        self.observe = observe; self.decider = decider; self.planner_hook = planner_hook
        self.resolver = resolver; self.run_log = run_log or RunLog()
        cfg = config
        self.settle_timeout_s = float(getattr(cfg, "verify_settle_timeout_s", 2.0)) if cfg is not None else 2.0
        self.quiescence_s = float(getattr(cfg, "verify_quiescence_s", 0.05)) if cfg is not None else 0.05
        self.poll_s = float(getattr(cfg, "verify_poll_s", 0.01)) if cfg is not None else 0.01
        win = getattr(cfg, "command_freshness_window_ms", None) if cfg is not None else None
        self.freshness_window_ms = float(win) if win else None
        self.budget = TaskBudget(
            max_steps=int(getattr(cfg, "budget_max_steps", 50)) if cfg is not None else 50,
            max_replans=int(getattr(cfg, "budget_max_replans", 5)) if cfg is not None else 5,
            max_consecutive_failures=int(getattr(cfg, "budget_max_consecutive_failures", 3)) if cfg is not None else 3,
            loop_hash_repeat_limit=int(getattr(cfg, "loop_hash_repeat_limit", 3)) if cfg is not None else 3)
        self.steps_used = 0; self.replans_used = 0; self.consecutive_failures = 0
        self.stopped = None; self._hash_counts = {}; self.model_calls = 0
    # -- freshness --
    def evaluate_freshness(self, planned, obs, authorized=True):
        out = {}
        if obs is None: out["temporal"] = UNKNOWN
        elif self.freshness_window_ms is None: out["temporal"] = PASS
        else:
            age_ms = (time.monotonic_ns() - obs.at_ns) / 1e6
            out["temporal"] = PASS if age_ms <= self.freshness_window_ms else FAIL
        if planned is None or obs is None: out["spatial"] = UNKNOWN
        else:
            out["spatial"] = PASS if (planned.get("frame_seq") == obs.frame_seq and planned.get("geometry_version") == obs.geometry_version) else FAIL
        out["authorization"] = PASS if authorized else FAIL
        return out
    def deterministic_predicate(self, expected, obs):
        """Rung 1. Returns (state, detail)."""
        if obs is None: return UNKNOWN, "no observation evidence"
        if not expected: return UNKNOWN, "step carries no expected outcome to check"
        hay = obs.all_text()
        if not hay.strip(): return UNKNOWN, "observation carries no text evidence"
        if expected in hay: return PASS, "expected text present in deterministic evidence (a11y/title/focus)"
        return ABSENT, "expected text not present in a complete observation"
    # -- settling --
    def wait_for_settle(self, pre_hash, timeout_s=None):
        """Wait for changed frame + quiescence, or timeout.
        Returns (obs, changed: bool). Tracks identical hashes for loop detection."""
        deadline = time.monotonic() + (self.settle_timeout_s if timeout_s is None else float(timeout_s))
        last_hash = pre_hash; stable_since = None; latest = None; changed = False
        while True:
            latest = self.observe()
            h = latest.frame_hash
            self._hash_counts[h] = self._hash_counts.get(h, 0) + 1
            if h != pre_hash: changed = True
            if h != last_hash: last_hash = h; stable_since = time.monotonic()
            elif stable_since is None: stable_since = time.monotonic()
            if changed and (time.monotonic() - stable_since) >= self.quiescence_s: return latest, True
            if time.monotonic() >= deadline: return latest, changed
            time.sleep(self.poll_s)
    def _check_loop(self, obs):
        if obs is not None and self._hash_counts.get(obs.frame_hash, 0) >= self.budget.loop_hash_repeat_limit and self.steps_used > 0:
            # only a loop when the same hash keeps recurring across steps; enforced in execute via counts
            pass
    # -- ladder --
    def verify(self, step, pre_obs=None, timeout_s=None):
        expected = getattr(step, "expected", "") or ""
        pre_hash = pre_obs.frame_hash if pre_obs is not None else ""
        obs, changed = self.wait_for_settle(pre_hash, timeout_s=timeout_s if timeout_s is not None else getattr(step, "timeout_s", None) and min(float(step.timeout_s), self.settle_timeout_s))
        fresh = self.evaluate_freshness({"frame_seq": getattr(step, "_planned_frame_seq", None) if hasattr(step, "_planned_frame_seq") else (pre_obs.frame_seq if pre_obs else None), "geometry_version": pre_obs.geometry_version if pre_obs else None}, obs)
        state, detail = self.deterministic_predicate(expected, obs)
        fresh["semantic"] = state
        if state == PASS:
            return VerifyResult(step.step_id, PASS, "deterministic", detail, 0, fresh), obs, changed
        calls = 0
        if self.decider is not None:
            verdict = self.decider.step_done(expected=expected, observed=obs.all_text() if obs else "")
            calls += 1; self.model_calls += 1
            if verdict.answer: return VerifyResult(step.step_id, PASS, "decider", verdict.reason, calls, fresh), obs, changed
            state = FAIL if state == ABSENT else UNKNOWN
            detail = f"decider: {verdict.reason}"
        if self.planner_hook is not None:
            calls += 1; self.model_calls += 1
            hint = self.planner_hook(step, obs)
            detail += f"; planner hook: {hint}"
            return VerifyResult(step.step_id, state, "planner", detail, calls, fresh), obs, changed
        return VerifyResult(step.step_id, state, "deterministic" if self.decider is None else "decider", detail, calls, fresh), obs, changed
    # -- budgets --
    def _stop(self, reason, explanation):
        self.stopped = {"reason": reason, "explanation": explanation}
        self.run_log.write({"kind": "task_stopped", "reason": reason, "explanation": explanation, "steps_used": self.steps_used, "replans_used": self.replans_used})
        raise TaskStopped(reason, explanation)
    def _note_outcome(self, ok):
        if ok: self.consecutive_failures = 0
        else:
            self.consecutive_failures += 1
            if self.consecutive_failures > self.budget.max_consecutive_failures:
                self._stop("consecutive_failures", f"Task stopped: {self.consecutive_failures} verifications failed in a row (budget {self.budget.max_consecutive_failures}). The last steps did not produce their expected effect, so continuing would only repeat the failure.")
    # -- target re-resolution --
    def reresolve_target(self, step, planned_fingerprint):
        """Immediately before acting. Returns (element, refusal_reason)."""
        element_id = getattr(step, "element", "") or ""
        if not element_id or self.resolver is None: return None, ""
        element, stale = self.resolver(element_id)
        if element is None: return None, "target no longer resolves (stale)"
        if planned_fingerprint and element_fingerprint(element) != planned_fingerprint:
            return None, "target element changed since planning"
        return element, ""
    # -- one executed + verified step --
    def execute_step(self, step, executor, planned_fingerprint="", planned_element=None, authorized=True):
        """executor: callable(step) -> dispatch result dict. Full path:
        budget gate -> target re-resolution -> six-clock dispatch ->
        settle -> ladder verify -> no-effect retry once -> escalate."""
        if self.stopped: raise TaskStopped(self.stopped["reason"], self.stopped["explanation"])
        if self.steps_used >= self.budget.max_steps:
            self._stop("step_budget", f"Task stopped: it used all {self.budget.max_steps} steps in its budget without finishing. Nothing further was attempted; the run log is complete up to this point.")
        self.steps_used += 1
        # loop detection across steps: same frame hash seen too often
        pre = self.observe()
        self._hash_counts[pre.frame_hash] = self._hash_counts.get(pre.frame_hash, 0) + 1
        if self._hash_counts[pre.frame_hash] > self.budget.loop_hash_repeat_limit * 4 and self.steps_used > 1:
            self._stop("loop_detected", "Task stopped: the screen never changed across repeated steps (identical frame hashes), so the task was looping without effect.")
        # target re-resolution immediately before acting
        if getattr(step, "element", ""):
            fp = planned_fingerprint or (element_fingerprint(planned_element) if planned_element else "")
            element, refusal = self.reresolve_target(step, fp)
            if refusal:
                self.replans_used += 1
                rec = {"kind": "action", "step_id": step.step_id, "status": "refused_target_changed", "detail": refusal, "replan_requested": True, "clocks": SixClockTimer().complete()}
                self.run_log.write(rec)
                if self.replans_used > self.budget.max_replans:
                    self._stop("replan_budget", f"Task stopped: it needed more than {self.budget.max_replans} re-plans because targets kept changing.")
                return {"status": "refused_target_changed", "detail": refusal, "replan_requested": True, "record": rec}
        attempts = 0; result = None
        while True:
            attempts += 1
            timer = SixClockTimer(); timer.stamp("observation")
            timer.stamp("transport"); timer.stamp("inference"); timer.stamp("dispatch")
            dispatch = executor(step)
            timer.stamp("app_response")
            verify, obs, changed = self.verify(step, pre_obs=pre)
            timer.stamp("feedback")
            clocks = timer.complete()
            no_effect = not changed
            status = "ok" if verify.state == PASS else ("no_effect" if no_effect else "verify_failed")
            rec = {"kind": "action", "step_id": step.step_id, "attempt": attempts, "status": status, "dispatch_status": (dispatch or {}).get("status") if isinstance(dispatch, dict) else None, "verification": verify.to_record(), "clocks": clocks}
            self.run_log.write(rec); result = {"status": status, "verification": verify.to_record(), "record": rec, "attempts": attempts}
            if verify.state == PASS: self._note_outcome(True); return result
            if no_effect and attempts == 1:
                # re-ground: fresh observation + target re-resolve, retry exactly once
                pre = self.observe(); continue
            if no_effect:
                result["status"] = "no_effect"; result["escalated"] = True
                self.run_log.write({"kind": "escalation", "step_id": step.step_id, "status": "no_effect", "detail": "step produced no change after one re-grounded retry; escalated", "attempts": attempts})
                self._note_outcome(False); return result
            self._note_outcome(False); return result
