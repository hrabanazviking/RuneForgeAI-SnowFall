"""Decider lane: bounded questions, typed verdicts, safe fallback (SF-014).
Clean-room, original code. The decider answers ONLY bounded questions:
  addressed_to_agent - is this utterance addressed to the agent?
  step_done          - is this step observably done?
  action_risky       - is this action risky (send-class or above)?
  plan_stale         - is this plan's basis stale?
Every answer is a typed DeciderVerdict {question, answer(bool),
confidence(0..1), reason, source}. Verdicts are PROPOSALS into Hugr
Gate only (SF-009/SF-010): a decider verdict never authorises, executes
or confirms anything by itself - there is no execution path in here.
Backend: an injectable callable backend(question, context) ->
(answer, confidence, reason); the default backend is deterministic
offline heuristics (no network, no model). DOCUMENTED FALLBACK: when
the backend raises, times out, or returns a malformed answer, ask()
returns the deterministic safe-side fallback for that question -
addressed_to_agent=False, step_done=False, action_risky=True,
plan_stale=True - with source='fallback', confidence=0.5 and a reason
naming the outage. ask() NEVER raises, so a decider outage can never
block the planner lane.
"""
from __future__ import annotations
import re, time
from dataclasses import dataclass, field
from snowfall.brain.rulebook import CLASS_RANK, classify_action

QUESTIONS = ("addressed_to_agent", "step_done", "action_risky", "plan_stale")
FALLBACK_ANSWERS = {"addressed_to_agent": False, "step_done": False, "action_risky": True, "plan_stale": True}
_WAKE = ("snowfall", "agent", "assistant", "hey agent")
_IMPERATIVES = ("open", "close", "send", "type", "click", "scroll", "show", "find", "read", "play", "stop", "go", "make", "write", "delete", "buy")

@dataclass
class DeciderVerdict:
    question: str; answer: bool; confidence: float; reason: str; source: str = "heuristic"
    def to_record(self):
        return {"question": self.question, "answer": self.answer, "confidence": self.confidence, "reason": self.reason, "source": self.source}

def _clamp_conf(c):
    try: c = float(c)
    except Exception: raise ValueError("confidence not numeric")
    if c < 0.0 or c > 1.0: raise ValueError("confidence out of range")
    return c

class HeuristicDecider:
    """Deterministic offline heuristics; the always-available backend."""
    def __call__(self, question, context):
        ctx = context or {}
        if question == "addressed_to_agent":
            text = str(ctx.get("text", "")).strip().lower()
            if not text: return (False, 0.9, "empty utterance")
            if any(w in text for w in _WAKE): return (True, 0.95, "wake word present")
            first = re.split(r"[^a-z']+", text)[0]
            if first in _IMPERATIVES: return (True, 0.8, f"imperative opening {first!r}")
            return (False, 0.7, "no wake word or imperative opening; treated as ambient speech")
        if question == "step_done":
            expected = str(ctx.get("expected", "")).strip().lower(); observed = str(ctx.get("observed", "")).strip().lower()
            if expected and expected in observed: return (True, 0.9, "expected outcome text observed")
            if ctx.get("observed_ok") is True: return (True, 0.85, "observer reports the step outcome")
            return (False, 0.75, "expected outcome not observed")
        if question == "action_risky":
            cls = classify_action(ctx.get("verb", ""), ctx.get("payload") or {})
            risky = CLASS_RANK[cls] >= CLASS_RANK["send"]
            return (risky, 0.9, f"rulebook class {cls} is {'at/above' if risky else 'below'} the send boundary")
        if question == "plan_stale":
            if ctx.get("base_frame_seq") is not None and ctx.get("current_frame_seq") is not None and ctx.get("base_frame_seq") != ctx.get("current_frame_seq"):
                return (True, 0.95, "base frame superseded")
            win = ctx.get("freshness_window_ms"); ts = ctx.get("base_frame_ts_s")
            if win and ts is not None and (time.monotonic() - float(ts)) * 1000.0 > float(win):
                return (True, 0.9, "base frame older than the freshness window")
            return (False, 0.8, "base frame current and within window")
        raise ValueError(f"unknown question {question!r}")

class DeciderLane:
    """Ask bounded questions; never raises; never authorises."""
    def __init__(self, backend=None, journal=None):
        self.backend = backend if backend is not None else HeuristicDecider()
        self.journal = journal; self.verdicts = []; self.outages = []
    def _log(self, verdict):
        self.verdicts.append(verdict)
        if self.journal is not None:
            try: self.journal.log("decider_verdict", f"q={verdict.question} answer={verdict.answer} conf={verdict.confidence} source={verdict.source} reason={verdict.reason}")
            except TypeError: self.journal.log("decider_verdict", verdict.reason, "")
    def ask(self, question, context=None) -> DeciderVerdict:
        if question not in QUESTIONS: raise ValueError(f"unknown decider question {question!r}")
        try:
            out = self.backend(question, context or {})
            answer, confidence, reason = out
            verdict = DeciderVerdict(question, bool(answer), _clamp_conf(confidence), str(reason), getattr(self.backend, "source_name", "heuristic" if isinstance(self.backend, HeuristicDecider) else "model"))
        except Exception as exc:
            self.outages.append({"question": question, "error": type(exc).__name__})
            verdict = DeciderVerdict(question, FALLBACK_ANSWERS[question], 0.5, f"decider outage ({type(exc).__name__}); documented deterministic fallback applied", "fallback")
        self._log(verdict); return verdict
    # typed convenience wrappers
    def addressed_to_agent(self, text): return self.ask("addressed_to_agent", {"text": text})
    def step_done(self, expected="", observed="", observed_ok=None): return self.ask("step_done", {"expected": expected, "observed": observed, "observed_ok": observed_ok})
    def action_risky(self, verb, payload=None): return self.ask("action_risky", {"verb": verb, "payload": payload or {}})
    def plan_stale(self, base_frame_seq=None, current_frame_seq=None, base_frame_ts_s=None, freshness_window_ms=None):
        return self.ask("plan_stale", {"base_frame_seq": base_frame_seq, "current_frame_seq": current_frame_seq, "base_frame_ts_s": base_frame_ts_s, "freshness_window_ms": freshness_window_ms})
