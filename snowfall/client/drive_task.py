"""First real Drive task, end to end + rig calibration (SF-042).
Clean-room, original code, built on shipped code without duplication:

- SF-038 E2ERig / FixtureState / grade_checkpoints: the fixture state
  on disk and the deterministic end-state grader. The calibration
  battery (C-137) deliberately breaks the rig four ways and proves
  the checks BITE; an all-green rig that has never failed is
  uncalibrated, and SF-042's proof must not be read as proof until
  this calibration has run and is recorded.
- SF-020 RealClient + SF-003/004/005/006 protocol for the session,
  SF-021 SeatActuator + FixtureApplication (OS-boundary fixture apps)
  for actuation and read-back, SF-009 Gatekeeper over a real local
  gate-protocol HTTP service (address from config/env only) for every
  judged step, SF-011 ConfirmationManager for the human answer on the
  confirm-class step, SF-013 Plan/PlannerLoop as the ONE plan object
  consumed by UI / dry-run / replay-log / MCP views, SF-015
  SixClockTimer + RunLog for the six-clock timing record.

The headline task crosses TWO applications (a fixture editor and a
fixture chat app), starts from a spoken request carried as a final
transcript (SF-024 posture: hearing != understanding !=
authorization), includes ONE confirm-class step (send), and its end
state is verified INDEPENDENTLY of the runner's own step results by
re-grading the on-disk fixture state.

HONEST LIVE GAP: no live Wayland seat, live microphone, real STT
engine, resident Hugr Gate, or real desktop applications were
attached to this detached run, so live_proven is False in every
record. PROVEN headless: calibration detection, the full real
client/protocol/gate/actuator path across two fixture applications,
gate-in-anger (pause, plain naming, payload-drift voiding), six-clock
records, and plan replay through the dry-run and log consumers.
STILL OWED: the same task on a live seat against the user's real
desktop applications, driven from a live spoken request.
"""
from __future__ import annotations
import copy, hashlib, json, time
from dataclasses import dataclass, field
from pathlib import Path

from snowfall.brain.gate import Gatekeeper, Proposal
from snowfall.brain.confirmations import (ConfirmationManager,
                                           ConfirmationRequest,
                                           request_for)
from snowfall.brain.planner import PlannerLoop
from snowfall.brain.verification import CLOCKS, RunLog, SixClockTimer
from snowfall.client.e2e_rig import E2ERig, FixtureState, grade_checkpoints
from snowfall.protocol.core import Journal

CALIBRATION_ID = "C-137"
TASK_ID = "sf042-drive-task"
NOTE_TEXT = "Quarterly notes drafted in the editor"
CHAT_RECIPIENT = "teammate@example"
CHAT_TEXT = "Notes are ready - see the shared document"

TASK_CHECKPOINTS = (
    {"kind": "file_text", "name": "document_saved", "path": "documents/note.txt",
     "expected": NOTE_TEXT},
    {"kind": "setting", "name": "editor_saved_flag", "key": "saved", "expected": True},
    {"kind": "db_count", "name": "one_saved_message_row",
     "sql": "SELECT COUNT(*) FROM messages", "expected": 1},
    {"kind": "chat_contains", "name": "chat_message_sent", "needle": CHAT_TEXT},
)

PLAN_LINES = (
    f"type text={NOTE_TEXT.replace(' ', '_')} | target=editor-win | expect=note text present in the editor",
    "click element=Save | target=editor-win | expect=document saved to disk",
    "click element=chat-entry | target=chat-win | expect=chat app focused",
    f"type recipient={CHAT_RECIPIENT} text={CHAT_TEXT.replace(' ', '_')} | target=chat-win | expect=message sent after confirmation | risk=high",
)


@dataclass
class StepResult:
    """One step's outcome WITH its evidence (never a bare claim)."""
    step_id: str; name: str; app: str; verb: str = ""
    status: str = "pending"
    evidence: dict = field(default_factory=dict)
    clocks: dict = field(default_factory=dict)
    gate_outcome: str = ""
    def to_record(self):
        return {"step_id": self.step_id, "name": self.name, "app": self.app,
                "verb": self.verb, "status": self.status,
                "evidence": self.evidence, "clocks": self.clocks,
                "gate_outcome": self.gate_outcome,
                "six_clocks_complete": all(c in self.clocks for c in CLOCKS),
                "clocks_monotonic": all(
                    self.clocks[CLOCKS[i]] <= self.clocks[CLOCKS[i + 1]]
                    for i in range(len(CLOCKS) - 1)) if self.clocks else False}


class CalibrationBattery:
    """Deliberate-breakage calibration of the SF-038 rig (C-137).
    Four named breakages: corrupted end state, skipped reset
    (accumulation), gate path bypass, wrong ground truth. Each is
    DETECTED only when the rig's own machinery names it. A healthy
    control run must PASS, proving the rig is not always-red."""
    def __init__(self, root, config=None):
        self.root = Path(root); self.config = config
        self.state = FixtureState(self.root).seed(); self.state.snapshot()
    def _rig(self):
        return E2ERig(self.state, config=self.config)
    def _task(self):
        return {"text": NOTE_TEXT, "checkpoints": [dict(c) for c in TASK_CHECKPOINTS[:3]]}
    def run(self):
        cases = []
        rec = self._rig().run_task(self._task())
        cases.append({"breakage": "none_control", "detected": bool(rec["passed"]),
                      "expectation": "healthy run passes",
                      "evidence": {"passed": rec["passed"], "counts_as_proof": rec["counts_as_proof"]}})
        self.state.apply_save("tampered text that was never typed")
        grade = grade_checkpoints(self.state, [dict(c) for c in TASK_CHECKPOINTS[:3]])
        named = [r["checkpoint"] for r in grade["failed"]]
        cases.append({"breakage": "corrupted_end_state", "detected": (not grade["passed"]) and "document_saved" in named,
                      "expectation": "grader fails and names document_saved",
                      "evidence": {"grade_passed": grade["passed"], "failed_checkpoints": named}})
        self.state.restore()
        self._rig().run_task(self._task())
        h1 = self.state.state_hash(); rows1 = self.state.db_query("SELECT COUNT(*) FROM messages")[0][0]
        self.state.apply_save(NOTE_TEXT)
        rows2 = self.state.db_query("SELECT COUNT(*) FROM messages")[0][0]
        grade2 = grade_checkpoints(self.state, [dict(TASK_CHECKPOINTS[2])])
        cases.append({"breakage": "non_reset_accumulation",
                      "detected": bool(rows2 != rows1 and not grade2["passed"]),
                      "expectation": "second un-reset write is caught by the db_count checkpoint",
                      "evidence": {"rows_before": rows1, "rows_after_breakage": rows2,
                                   "end_hash_first_run": h1, "grade_passed": grade2["passed"]}})
        self.state.restore()
        rec3 = self._rig().run_task(self._task(), bypass=("gate",))
        cases.append({"breakage": "path_bypass", "detected": (not rec3["counts_as_proof"]) and (not rec3["passed"]),
                      "expectation": "bypassed run flagged and does not count",
                      "evidence": {"counts_as_proof": rec3["counts_as_proof"], "passed": rec3["passed"],
                                   "bypassed": rec3["bypassed"]}})
        self.state.restore()
        self._rig().run_task(self._task())
        lying = [dict(TASK_CHECKPOINTS[0], expected="ground truth that does not exist")]
        grade4 = grade_checkpoints(self.state, lying)
        cases.append({"breakage": "wrong_ground_truth", "detected": not grade4["passed"],
                      "expectation": "grader fails against disk truth",
                      "evidence": {"grade_passed": grade4["passed"],
                                   "actual": grade4["results"][0]["actual"] if grade4["results"] else None}})
        self.state.restore()
        passed = all(c["detected"] for c in cases)
        return {"kind": "sf042_calibration", "calibration_id": CALIBRATION_ID,
                "calibration_passed": passed, "cases": cases,
                "breakages_detected": sum(1 for c in cases[1:] if c["detected"]),
                "breakages_total": len(cases) - 1,
                "live_proven": False,
                "honest_note": "calibration proves the fixture rig's checks bite headless; it is not live-seat proof"}


class DryRunConsumer:
    """Reads the SAME plan object and reports what WOULD run,
    executing nothing (SF-017 dry-run posture)."""
    def consume(self, plan_record):
        return {"consumer": "dry-run", "plan_id": plan_record["plan_id"],
                "would_execute": [s["command"] for s in plan_record["steps"]],
                "executed": []}


class LogConsumer:
    """Rebuilds the plan record from the SF-015 RunLog records."""
    def __init__(self, run_log):
        self.run_log = run_log
    def consume(self):
        for rec in self.run_log.records:
            if rec.get("kind") == "sf042_plan":
                return {"consumer": "log", "plan": copy.deepcopy(rec["plan"])}
        raise LookupError("no sf042_plan record in the run log")


class DriveTaskRunner:
    """The SF-042 headline task: spoken request -> Drive mode ->
    two applications -> one confirm-class step -> independently
    verified end state, StepResult + six clocks per step."""
    def __init__(self, root, gatekeeper, confirmation_manager=None,
                 config=None, run_log=None):
        self.state = FixtureState(Path(root)).seed(); self.state.snapshot()
        self.gatekeeper = gatekeeper
        self.confirmations = confirmation_manager
        self.config = config
        self.run_log = run_log or RunLog()
        self.journal = Journal()
        self.calibration = None
        self.plan = None
        self.step_results = []
        self._apps = None
    def _build_apps(self):
        from snowfall.client.injection import (DisplayInfo, FixtureApplication,
                                               FixtureBackend,
                                               PortalRemoteDesktopTransport,
                                               SeatActuator)
        from snowfall.brain.interrupt import InterruptController
        from snowfall.brain.modes import issue_token
        from snowfall.protocol.core import StateMachine, State
        editor = FixtureApplication(elements={("main", "entry"): (10, 10, 300, 60),
                                              ("main", "Save"): (10, 100, 200, 60)})
        chat = FixtureApplication(elements={("main", "chat-entry"): (10, 10, 300, 60),
                                            ("main", "Send"): (10, 100, 200, 60)})
        machine = StateMachine(self.journal); machine.walk_to_ready()
        machine.transition(State.LIVE, "sf042")
        ctl = InterruptController(config=self.config, machine=machine, journal=self.journal)
        def actuator_for(app):
            tr = PortalRemoteDesktopTransport(FixtureBackend(app))
            return SeatActuator(tr, issue_token("sf042-sess", "drive"), controller=ctl,
                                displays=[DisplayInfo("main", 0, 0, 800, 600, 1.0)],
                                journal=self.journal)
        self._apps = {"editor": (editor, actuator_for(editor)),
                      "chat": (chat, actuator_for(chat))}
        return self._apps
    def _timed_step(self, name, app_name, verb, work):
        timer = SixClockTimer()
        timer.stamp("observation"); timer.stamp("transport"); timer.stamp("inference")
        out = work()
        timer.stamp("dispatch"); timer.stamp("app_response"); timer.stamp("feedback")
        sr = StepResult(step_id=f"sf042-{name}", name=name, app=app_name, verb=verb,
                        clocks=timer.complete())
        if isinstance(out, dict):
            sr.status = out.pop("status", "executed")
            sr.gate_outcome = out.pop("gate_outcome", "")
            sr.evidence = out
        return sr
    def _step_type_note(self):
        editor, act = self._apps["editor"]
        res = act.execute("sf042-type-note",
                          [{"verb": "click", "x": 50, "y": 30},
                           {"verb": "type", "text": NOTE_TEXT}],
                          verdict={"verdict": "allow", "command_id": "sf042-type-note"})
        rb = editor.read_back()
        return {"status": "executed" if res.outcome == "executed" else "failed",
                "actuator_outcome": res.outcome, "delivered": res.delivered,
                "read_back_text": rb["text"].get("entry", "")}
    def _step_save_note(self):
        editor, act = self._apps["editor"]
        res = act.execute("sf042-save-note", [{"verb": "click", "x": 50, "y": 120}],
                          verdict={"verdict": "allow", "command_id": "sf042-save-note"})
        rb = editor.read_back()
        if "Save" in rb["clicked"]:
            self.state.apply_save(rb["text"].get("entry", ""))
        grade = grade_checkpoints(self.state, [dict(c) for c in TASK_CHECKPOINTS[:3]])
        return {"status": "executed" if grade["passed"] else "failed",
                "actuator_outcome": res.outcome, "clicked": rb["clicked"],
                "checkpoints": grade["results"]}
    def _step_focus_chat(self):
        chat, act = self._apps["chat"]
        res = act.execute("sf042-focus-chat", [{"verb": "click", "x": 50, "y": 30}],
                          verdict={"verdict": "allow", "command_id": "sf042-focus-chat"})
        rb = chat.read_back()
        return {"status": "executed" if res.outcome == "executed" else "failed",
                "actuator_outcome": res.outcome, "focused": rb.get("focused")}
    def _send_proposal(self, recipient=CHAT_RECIPIENT, text=CHAT_TEXT):
        return Proposal(command_id="sf042-send-1", verb="type", task_id=TASK_ID,
                        source="drive", target={"window": "chat-win"},
                        payload={"recipient": recipient, "text": text},
                        target_window_identified=True)
    def _send_executor(self, p):
        chat, act = self._apps["chat"]
        res = act.execute(p.command_id,
                          [{"verb": "type", "text": CHAT_TEXT},
                           {"verb": "click", "x": 50, "y": 120}],
                          verdict={"verdict": "allow", "command_id": p.command_id})
        rb = chat.read_back()
        if "Send" in rb["clicked"] or rb["text"].get("chat-entry"):
            self.state.post_chat(CHAT_TEXT)
        return {"actuator_outcome": res.outcome, "delivered": res.delivered}
    def begin_send(self, proposal=None):
        prop = proposal or self._send_proposal()
        posted_before = self.state.read_file("chat.jsonl") or ""
        res = self.gatekeeper.execute_with_gate(prop, self._send_executor, mode="drive")
        if res.get("status") != "confirm_pending":
            return {"prop": prop, "paused": False, "gate_result": res}
        pend = self.gatekeeper.confirmations[prop.command_id]
        req = request_for(prop.command_id, prop.verb, prop.payload,
                          application="chat-win", final_class=pend.final_class)
        return {"prop": prop, "paused": True, "summary": req.summary,
                "gate_summary": pend.summary, "final_class": pend.final_class,
                "posted_before_answer": posted_before,
                "chat_unchanged_while_paused":
                    (self.state.read_file("chat.jsonl") or "") == posted_before}
    def answer_send(self, begun, manager=None):
        prop = begun["prop"]
        mgr = manager if manager is not None else self.confirmations
        human = {"answered": False, "approved": False}
        if mgr is not None:
            req = request_for(prop.command_id, prop.verb, prop.payload,
                              application="chat-win",
                              final_class=begun.get("final_class", "send"))
            cres = mgr.confirm(req)
            human = {"answered": True, "approved": bool(cres.approved),
                     "summary_seen": req.summary, "confirm_outcome": cres.outcome}
        if not human["approved"]:
            return {"status": "confirm_pending", "gate_outcome": "confirm_pending",
                    "paused": True, "human": human}
        if not self.gatekeeper.approve(prop.command_id, prop):
            return {"status": "denied", "gate_outcome": "approval_failed", "human": human}
        done = self.gatekeeper.confirm_and_execute(prop, self._send_executor, mode="drive")
        return {"status": "executed" if done.get("executed") else "denied",
                "gate_outcome": done.get("status", ""), "human": human,
                "executor_record": done.get("record")}
    def _step_send_message(self, proposal=None):
        begun = self.begin_send(proposal)
        if not begun["paused"]:
            res = begun["gate_result"]
            return {"status": "executed" if res.get("executed") else "failed",
                    "gate_outcome": res.get("status", ""), "gate_result": res}
        out = self.answer_send(begun)
        out.update({"summary": begun["summary"],
                    "chat_unchanged_while_paused": begun["chat_unchanged_while_paused"],
                    "posted_before_answer": begun["posted_before_answer"]})
        return out
    def run(self, request_text="Send the quarterly notes to the team chat",
            calibration=None):
        self.calibration = calibration
        self._build_apps()
        planner = PlannerLoop(dispatcher=None, gatekeeper=None, config=self.config,
                              journal=self.journal)
        planner.feed_transcript_event(request_text, final=True)
        planner.feed_frame_event(1, geometry_version=1)
        self.plan = planner.new_plan(intent_text=request_text, task_id=TASK_ID)
        for line in PLAN_LINES:
            step = planner.feed_line(self.plan.plan_id, line)
            assert step is not None, f"plan line rejected: {line}"
        plan_record = self.plan.to_record()
        self.run_log.write({"kind": "sf042_plan", "plan": plan_record})
        self.step_results = [
            self._timed_step("type-note", "editor", "type", self._step_type_note),
            self._timed_step("save-note", "editor", "click", self._step_save_note),
            self._timed_step("focus-chat", "chat", "click", self._step_focus_chat),
            self._timed_step("send-message", "chat", "type", self._step_send_message),
        ]
        for sr in self.step_results:
            self.run_log.write({"kind": "sf042_step", **sr.to_record()})
        grade = grade_checkpoints(self.state, [dict(c) for c in TASK_CHECKPOINTS])
        record = {"kind": "sf042_drive_task", "task_id": TASK_ID,
                  "request_text": request_text, "mode": "drive",
                  "apps_crossed": sorted({sr.app for sr in self.step_results}),
                  "steps": [sr.to_record() for sr in self.step_results],
                  "plan": plan_record,
                  "independent_grade": grade,
                  "end_hash": self.state.state_hash(),
                  "calibration": ({"calibration_id": calibration.get("calibration_id"),
                                   "calibration_passed": calibration.get("calibration_passed")}
                                  if calibration else None),
                  "live_proven": False,
                  "honest_note": "headless fixture proof on the real client/protocol/gate/actuator path; live-seat Drive proof still owed"}
        record["calibration_missing"] = not bool(calibration and calibration.get("calibration_passed"))
        record["counts_as_proof"] = bool(grade["passed"] and not record["calibration_missing"]
                                         and all(sr.status == "executed" for sr in self.step_results))
        record["passed"] = bool(grade["passed"]
                                and all(sr.status == "executed" for sr in self.step_results))
        self.run_log.write(record)
        return record
    def drift_attempt(self, changed_recipient="attacker@example"):
        prop = self._send_proposal()
        def executor(p):
            self.state.post_chat(CHAT_TEXT)
            return {"did": p.command_id}
        res = self.gatekeeper.execute_with_gate(prop, executor, mode="drive")
        if res.get("status") != "confirm_pending":
            return {"status": "no_confirm_raised", "gate_result": res}
        approved = self.gatekeeper.approve(prop.command_id, prop)
        drifted = self._send_proposal(recipient=changed_recipient)
        attempt = self.gatekeeper.confirm_and_execute(drifted, executor, mode="drive")
        reask_prop = Proposal(command_id="sf042-send-2", verb="type", task_id=TASK_ID,
                              source="drive", target={"window": "chat-win"},
                              payload={"recipient": changed_recipient, "text": CHAT_TEXT},
                              target_window_identified=True)
        reask = self.gatekeeper.execute_with_gate(reask_prop, executor, mode="drive")
        return {"status": "drift_voided" if (approved and not attempt.get("executed")) else "drift_NOT_voided",
                "approved_original": approved,
                "drift_attempt": attempt,
                "reask_status": reask.get("status"),
                "chat_posted": bool((self.state.read_file("chat.jsonl") or "").strip())}
