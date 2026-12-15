"""Act-while-speaking: voice-side speculative dispatch (SF-031).
Clean-room, original code. Ties SF-014 brain-side speculation and
SF-024 voice pipeline together end to end (ROADMAP SF-031):
 - SF-024's VoicePipeline holds provisional steps undispatched until
   the final transcript. SF-014's SpeculativePlanner DISPATCHES
   non-boundary steps immediately. This module is the live voice
   behaviour between them: once a provisional transcript holds a
   complete verb phrase and a resolvable target, non-boundary steps
   dispatch AT ONCE, while the speaker is still finishing.
 - Live-start timing is MEASURED on the real machinery, never
   asserted: each run record carries verb_phrase_end_ts (when the
   first complete verb phrase was observed in a partial),
   first_dispatch_ts (the first step's real dispatched_at from the
   SF-013 planner), utterance_end_ts, live_start_ms (dispatch minus
   verb-phrase end) and speaker_still_finishing (dispatch before
   utterance end). Fixture runs publish all numbers in the record
   plus the majority verdict.
 - Revision (Veyrunn taxonomy: revision = discard-and-replace,
   amendments are never silently merged): a corrected target cancels
   every UNDISPATCHED speculative step (incl. held boundary steps)
   via SF-014 on_revision; already-executed reversible steps are
   REPORTED by name in the revision report, never silently undone.
 - Confirmation-boundary fence: send/delete/purchase/credentials
   steps are held speculative (SF-014) until the transcript is final
   AND Hugr Gate has judged them (SF-009/SF-013 gate path on
   finalise); with the gate unreachable they fail closed - the
   gatekeeper denies and nothing executes.
 - Intention taxonomy (Veyrunn): every incoming utterance is
   classified new / extension / revision / inquiry / suspension /
   interruption / withdrawal / beginning and the classification is
   recorded stage-labelled: hearing (audio/transcript arrival) is
   not understanding (intention classification) is not
   authorization (Hugr Gate verdict inside the dispatch path).
   This module exposes no approve surface: authorization stays
   with the gate path in the planner.
Plan-line payload convention (extends SF-014's recipient= marker):
 a step carrying a delete=<target> arg token is a delete-class step
 (SF-031 glue in speculative.py + planner.py payload extraction,
 so classification agrees at speculation, gate and rulebook).
"""
from __future__ import annotations
import re, time
from snowfall.brain.speculative import SpeculativePlanner, has_complete_verb_phrase
from snowfall.brain.voice import is_correction, is_stop_phrase

INTENTIONS = ("new", "extension", "revision", "inquiry", "suspension", "interruption", "withdrawal", "beginning")
_SUSPENSION_RE = re.compile(r"\b(hold on|wait a moment|pause|just a second)\b", re.I)
_WITHDRAWAL_RE = re.compile(r"\b(never mind|forget it|scrap that|drop it|cancel that)\b", re.I)
_BEGINNING_RE = re.compile(r"^\s*(snowfall|hey snowfall|ok snowfall)\b", re.I)

def classify_intention(text, has_open_plan=False):
    """Veyrunn intention taxonomy. Revision is discard-and-replace."""
    t = " ".join(str(text or "").strip().lower().split())
    if not t: return "new"
    if is_stop_phrase(t): return "interruption"
    if _WITHDRAWAL_RE.search(t): return "withdrawal"
    if _SUSPENSION_RE.search(t): return "suspension"
    if is_correction(t): return "revision"
    if t.endswith("?") or t.startswith(("what", "which", "is there", "can you tell")): return "inquiry"
    if _BEGINNING_RE.search(t): return "beginning"
    if has_open_plan: return "extension"
    return "new"

class ActWhileSpeaking:
    def __init__(self, planner, journal=None):
        self.planner = planner
        self.speculative = SpeculativePlanner(planner)
        self.journal = journal
        self.events = []  # stage-labelled: hearing/understanding/authorization/dispatch
        self.run_records = []
        self._open = None  # dict for the utterance currently being spoken
    def _log(self, stage, kind, detail="", ts=None):
        ts = time.monotonic() if ts is None else float(ts)
        self.events.append({"stage": stage, "kind": kind, "at": ts, "detail": str(detail)})
        if self.journal is not None:
            try: self.journal.log(f"aws_{kind}", str(detail))
            except Exception: pass
        return ts
    # -- live partial: dispatch non-boundary steps while speaking --
    def feed_partial(self, text, plan_lines, target_resolvable=True, task_id=""):
        heard_at = self._log("hearing", "transcript_partial", text)
        intention = classify_intention(text, has_open_plan=self._open is not None)
        self._log("understanding", "intention_classified", f"intention={intention} text={text!r}", heard_at)
        if self._open is not None and intention == "revision":
            return self.feed_revision(text, plan_lines, target_resolvable=target_resolvable)
        if self._open is not None:
            self._log("understanding", "partial_intent_update", f"plan={self._open['plan_id']} (no silent merge)", heard_at)
            return {"accepted": True, "kind": "intent_update", "intention": intention, "plan_id": self._open["plan_id"], "never_merged": True}
        if not has_complete_verb_phrase(text) or not target_resolvable:
            self._log("understanding", "speculative_skipped", f"text={text!r}", heard_at)
            return {"accepted": True, "kind": "partial_only", "intention": intention}
        verb_phrase_end_ts = heard_at
        plan = self.speculative.on_provisional(text, plan_lines, target_resolvable=target_resolvable, task_id=task_id)
        if plan is None:
            return {"accepted": True, "kind": "partial_only", "intention": intention}
        dispatched = [s for s in plan.steps if s.status == "dispatched"]
        first_dispatch_ts = min((s.dispatched_at for s in dispatched if s.dispatched_at is not None), default=None)
        held = [s.step_id for s in plan.steps if s.status == "held_speculative"]
        if first_dispatch_ts is not None:
            self._log("authorization", "gate_path_dispatch", f"plan={plan.plan_id} first_step={dispatched[0].step_id}", first_dispatch_ts)
            self._log("dispatch", "first_action_dispatched", f"plan={plan.plan_id} step={dispatched[0].step_id}", first_dispatch_ts)
        rec = {"plan_id": plan.plan_id, "task_id": plan.task_id, "intention": intention,
               "verb_phrase_end_ts": verb_phrase_end_ts, "first_dispatch_ts": first_dispatch_ts,
               "live_start_ms": (round((first_dispatch_ts - verb_phrase_end_ts) * 1000.0, 3) if first_dispatch_ts is not None else None),
               "utterance_end_ts": None, "speaker_still_finishing": None,
               "dispatched_step_ids": [s.step_id for s in dispatched], "held_boundary_step_ids": held,
               "text": text}
        self._open = {"plan_id": plan.plan_id, "record": rec}
        self.run_records.append(rec)
        return {"accepted": True, "kind": "speculative_dispatch", "intention": intention, "plan_id": plan.plan_id, "record": rec}
    # -- revision mid-sentence: discard-and-replace --
    def feed_revision(self, new_text, new_plan_lines, target_resolvable=True):
        if self._open is None: return {"accepted": False, "reason": "no_open_utterance"}
        old_plan_id = self._open["plan_id"]
        heard_at = self._log("hearing", "transcript_partial", new_text)
        self._log("understanding", "intention_classified", f"intention=revision text={new_text!r}", heard_at)
        report, new_plan = self.speculative.on_revision(old_plan_id, new_text, new_plan_lines, target_resolvable=target_resolvable)
        executed = report.get("executed_reported", [])
        self._log("understanding", "revision_discard_and_replace",
                  f"old={old_plan_id} cancelled={report.get('cancelled')} executed_reported={[e['step_id'] for e in executed]} new={report.get('new_plan_id')}", heard_at)
        self._open = {"plan_id": new_plan.plan_id, "record": self._open["record"]} if new_plan is not None else None
        return {"accepted": True, "kind": "revision", "intention": "revision", "report": report,
                "new_plan_id": report.get("new_plan_id"), "executed_reported": executed, "cancelled": report.get("cancelled", [])}
    # -- final transcript: close timing + release the fence --
    def feed_final(self, text):
        end_ts = self._log("hearing", "transcript_final", text)
        released = []
        if self._open is not None:
            plan_id = self._open["plan_id"]; rec = self._open["record"]
            rec["utterance_end_ts"] = end_ts
            if rec["first_dispatch_ts"] is not None:
                rec["speaker_still_finishing"] = bool(rec["first_dispatch_ts"] < end_ts)
            # release held boundary steps through the ordinary gate path;
            # speculative flag cleared by finalise (final transcript reached)
            plan = self.planner.plans.get(plan_id)
            if plan is not None and any(s.status == "held_speculative" for s in plan.steps):
                released = [s for s in self.speculative.finalise(plan_id, final_text=text) if s is not None]
                self._log("authorization", "boundary_release_judged",
                          f"plan={plan_id} released={[(s.step_id, s.status) for s in released]}", end_ts)
            self._open = None
        return {"accepted": True, "kind": "final", "utterance_end_ts": end_ts, "released": released}
    # -- fixture run record: numbers published, majority verdict --
    def live_start_summary(self):
        recs = [r for r in self.run_records if r["first_dispatch_ts"] is not None and r["utterance_end_ts"] is not None]
        while_speaking = sum(1 for r in recs if r["speaker_still_finishing"])
        return {"runs": len(recs), "while_speaking": while_speaking,
                "majority_while_speaking": bool(recs) and while_speaking * 2 > len(recs),
                "live_start_ms": [r["live_start_ms"] for r in recs],
                "records": [dict(r) for r in recs]}
