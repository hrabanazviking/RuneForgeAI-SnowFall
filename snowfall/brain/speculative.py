"""Speculative intent over the SF-013 PlannerLoop (SF-014).
Clean-room, original code. Once a PROVISIONAL transcript contains a
complete verb phrase AND a resolvable target, planning may begin
tagged speculative. Rules (ROADMAP SF-014):
 - a revised transcript cancels ALL undispatched speculative steps
   and re-plans; the run log shows the cancellation and the new plan;
 - an already-executed reversible step is REPORTED (in the revision
   result and the log), never silently undone - no inverse command is
   ever dispatched by this module;
 - speculative steps NEVER cross a confirmation boundary (rulebook
   classes send/delete/purchase/credentials) until the transcript is
   final: such steps are held as held_speculative and, on finalise(),
   released through the ordinary SF-009/SF-010/SF-011 gate path,
   where a confirm verdict holds them for ordinary confirmation.
"""
from __future__ import annotations
import time
from snowfall.brain.planner import parse_plan_line
from snowfall.brain.rulebook import CLASS_RANK, classify_action
from snowfall.protocol.commands import parse_line

CONFIRM_BOUNDARY_RANK = CLASS_RANK["send"]
_VERB_PHRASES = ("scroll down", "scroll up", "next tab", "previous tab", "open", "close", "send", "type", "click", "delete", "buy", "go to", "show", "find", "read", "write", "play", "stop")
_UNDISPATCHED = ("pending", "held_stale", "confirm_pending", "held_speculative")

def has_complete_verb_phrase(text):
    t = " " + " ".join(str(text or "").strip().lower().split()) + " "
    return any((" " + vp + " ") in t or (" " + vp) in t for vp in _VERB_PHRASES)

def _step_class(step):
    payload = {}
    if step.verb == "type": payload = {"text": step.args}
    low = step.args.lower()
    if "recipient=" in low or step.verb in ("send",): payload["recipient"] = "x"
    if "delete=" in low: payload["delete"] = True  # SF-031: delete-class marker token, as recipient= marks send
    if "amount=" in low: payload["amount"] = "x"  # SF-031: purchase-class marker token
    if step.verb in ("send", "submit", "post"): payload["send"] = True
    return classify_action(step.verb, payload)

class SpeculativePlanner:
    def __init__(self, planner):
        self.planner = planner; self.reports = []
    def _log(self, kind, detail):
        self.planner.events.append({"kind": kind, "at": time.monotonic(), "detail": detail})
        try: self.planner.journal.log(f"speculative_{kind}", str(detail))
        except Exception: pass
    def on_provisional(self, text, plan_lines, target_resolvable=True, task_id=""):
        """Begin speculative planning, or return None (preconditions unmet)."""
        self.planner.feed_transcript_event(text, final=False)
        if not has_complete_verb_phrase(text):
            self._log("speculative_skipped", f"text={text!r} reason=no_complete_verb_phrase"); return None
        if not target_resolvable:
            self._log("speculative_skipped", f"text={text!r} reason=target_unresolvable"); return None
        plan = self.planner.new_plan(intent_text=text, task_id=task_id, speculative=True)
        for line in plan_lines:
            step = parse_plan_line(line, seq=len(plan.steps))
            cls = _step_class(step)
            if CLASS_RANK[cls] >= CONFIRM_BOUNDARY_RANK:
                step.status = "held_speculative"; step.result = {"status": "held_speculative", "reason": f"class_{cls}_at_confirmation_boundary_until_final"}
                plan.steps.append(step)
                self._log("speculative_step_held", f"plan={plan.plan_id} step={step.step_id} class={cls}")
            else:
                self.planner.feed_line(plan.plan_id, line)
        self._log("speculative_plan_started", f"plan={plan.plan_id} text={text!r}")
        return plan
    def on_revision(self, old_plan_id, new_text, new_plan_lines, target_resolvable=True):
        """Cancel undispatched speculative steps, report executed ones, re-plan."""
        old = self.planner.plans[old_plan_id]
        cancelled, executed_report = [], []
        for s in old.steps:
            if s.status in _UNDISPATCHED: s.status = "discarded"; cancelled.append(s.step_id)
            elif s.status == "dispatched": executed_report.append({"step_id": s.step_id, "verb": s.verb, "command": s.command_line, "note": "already_executed_reversible_step_reported_not_undone"})
        old.status = "interrupted"; old.interruption = {"reason": "transcript_revised", "at": time.monotonic(), "discarded": cancelled}
        report = {"old_plan_id": old_plan_id, "cancelled": cancelled, "executed_reported": executed_report, "new_text": new_text}
        self.reports.append(report)
        self._log("speculative_cancelled", f"plan={old_plan_id} cancelled={cancelled} executed_reported={[e['step_id'] for e in executed_report]}")
        new_plan = self.on_provisional(new_text, new_plan_lines, target_resolvable=target_resolvable, task_id=old.task_id)
        if new_plan is not None: report["new_plan_id"] = new_plan.plan_id
        self._log("speculative_replanned", f"old={old_plan_id} new={report.get('new_plan_id')}")
        return report, new_plan
    def finalise(self, plan_id, final_text=""):
        """Release held boundary steps through the ordinary gate path."""
        plan = self.planner.plans[plan_id]
        if final_text: self.planner.feed_transcript_event(final_text, final=True)
        plan.speculative = False
        released = []
        held = [s for s in plan.steps if s.status == "held_speculative"]
        # remove held steps from the list; feed_line re-parses + dispatches via gate
        plan.steps = [s for s in plan.steps if s.status != "held_speculative"]
        for s in held:
            ns = self.planner.feed_line(plan_id, s.command_line + (f" | target={s.target_window}" if "target=" not in s.command_line else ""))
            released.append(ns)
        self._log("speculative_finalised", f"plan={plan_id} released={[s.step_id for s in released if s]}")
        return released
