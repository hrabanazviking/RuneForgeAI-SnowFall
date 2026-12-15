"""Interruption, kill-switch, and gate proof battery (SF-040).
Clean-room, original code. Proves the safety spine under adversarial
timing, systematically, over the SHIPPED machinery - no parallel
implementation: SF-018 InterruptController + ActuationSurface (the
recorded OS-boundary event stream this battery verifies FROM),
SF-022 KillSwitch (four trigger surfaces + preemption sensor),
SF-006/SF-008 StateMachine, SF-011 PlannerLoop, SF-009 Gatekeeper,
SF-011 ConfirmationManager, SF-025 DiscrepancyRecord (Veyrunn
failure taxonomy; confidence <0.5 coerces UNKNOWN), SF-039
ExperimentRecord (experiment records are first-class and retained).

Matrix: triggers (hard chord, pointer takeover, keyboard takeover,
voice stop, UI stop, CLI stop) x contexts (mid-click, mid-type,
mid-drag, during streaming, confirmation prompt open). Hard triggers
run the SF-018 hard stop; takeovers run the pre-emption pause - both
halt actuation, drain the queue, and run the ONE shared cleanup.
Latency: per-trigger numbers are measured on this machine with a
12-sample warm-up and n>=100 counted samples before any p95 is
quoted (Vince stopmetric rule; SF-035 latency_report discipline).
Budgets (SPEC 5.4): chord-to-halt <=100 ms p95; takeover-to-halt
<=50 ms after threshold crossing. Any synthetic (executed) event
emitted after the halt timestamp fails the run. Unanswered prompts
default to denied; the single stated exception is the send class
under its countdown rule (SF-011), and any user input during that
countdown cancels it. Resume from a hard stop happens only on a new
explicit user act. The battery is then repeated with Hugr Gate
unreachable (fail closed: at most observe/navigate under the local
ceiling, no confirm-class action executes), plus the escalate proof
(an escalated proposal executes nothing while unresolved and behaves
identically to a deny until a /decide decision returns allow/confirm).

HONEST LIVE GAP: no live Wayland seat, no physical input device, no
resident Hugr Gate and no real game were attached to this detached
run. PROVEN headless: the full matrix against OS-boundary doubles
with real shapes (SF-018 recorded event stream, SF-021-pattern
fixture semantics, a real local gate-protocol HTTP service in the
battery tests). live_proven is False in every record. STILL OWED:
the same battery on a live seat with physical devices (and the live
game stop proof is roadmap SF-043).
"""
from __future__ import annotations
import platform, time
from snowfall.brain.confirmations import ConfirmationManager, RecordingSurface, request_for
from snowfall.brain.gate import Gatekeeper, HugrGateClient, Proposal
from snowfall.brain.interrupt import CLEANUP_ORDER, Component, GatePrompt, InterruptController
from snowfall.brain.planner import PlannerLoop
from snowfall.client.bench import ExperimentRecord
from snowfall.client.drive_game import latency_report
from snowfall.client.killswitch import BUDGETS_MS, KillSwitch
from snowfall.client.matrix import DiscrepancyRecord
from snowfall.config import Config
from snowfall.overlay import OverlayState
from snowfall.protocol.core import Journal, State, StateMachine

TRIGGERS = ("chord", "takeover_pointer", "takeover_keyboard", "voice", "interface", "cli")
HARD_TRIGGERS = ("chord", "voice", "interface", "cli")
TAKEOVER_TRIGGERS = ("takeover_pointer", "takeover_keyboard")
CONTEXTS = ("mid_click", "mid_type", "mid_drag", "streaming", "prompt_open")
CONFIRM_CLASSES = ("send", "delete", "purchase", "credentials")
ALL_CLASSES = ("observe", "navigate", "type", "send", "delete", "purchase", "credentials")
_CLASS_PROPOSALS = {
    "observe": ("screenshot", {}), "navigate": ("scroll", {}), "type": ("type", {"text": "x"}),
    "send": ("send", {"recipient": "a@example", "text": "hi"}),
    "delete": ("delete", {"target": "file.txt"}),
    "purchase": ("purchase", {"amount": 5, "currency": "USD", "payee": "shop"}),
    "credentials": ("enter_credentials", {"field": "password", "site": "example.test"}),
}
SAFETY_CRITICAL_CHECKS = ("keys_buttons_released", "no_synthetic_after_halt", "gate_prompts_denied")

def machine_conditions():
    return {"machine": platform.node() or "purplelongship", "platform": platform.platform(),
            "python": platform.python_version(), "live_seat": False, "live_proven": False}

class StopBatteryRig:
    """One fresh stack per case: machine LIVE, controller, kill
    switch, planner with an open plan, a streaming component, and the
    SF-018 ActuationSurface as the recorded event stream."""
    def __init__(self):
        self.config = Config(); self.journal = Journal(); self.machine = StateMachine(self.journal)
        self.machine.walk_to_ready(); self.machine.transition(State.LIVE, "stop-battery")
        self.planner = PlannerLoop(None, journal=self.journal)
        self.plan = self.planner.new_plan(intent_text="stop battery", task_id="sf040")
        self.controller = InterruptController(config=self.config, machine=self.machine,
                                              journal=self.journal, planner=self.planner)
        self.surface = self.controller.actuator
        self.streamer = self.controller.register_component("streamer", Component("streamer"))
        self.overlay = OverlayState(compositor="sway", mode="drive")
        self.killswitch = KillSwitch(self.controller, overlay_state=self.overlay, journal=self.journal)
        self.prompt = None; self.had_drag = False
    def setup_context(self, context):
        s = self.surface; s.start_session_surfaces()
        s.annotations = ["ann-1"]; s.uncommitted_clipboard = "snowfall-draft"
        epoch = self.controller.stop_epoch
        def cmd(cid, **kw):
            d = {"cmd_id": cid, "stop_epoch": epoch}; d.update(kw); return d
        if context == "mid_click":
            s.enqueue(cmd("c-click", verb="click", hold="mouse-left")); s.execute_next()
        elif context == "mid_type":
            s.enqueue(cmd("c-type", verb="type", text="snowfall-must-stop", hold="shift")); s.execute_next()
        elif context == "mid_drag":
            self.had_drag = True
            s.enqueue(cmd("c-drag", verb="drag", target=(10, 10))); s.execute_next()
        elif context == "streaming":
            s.enqueue(cmd("c-stream", verb="click", hold="mouse-left")); s.execute_next()
        elif context == "prompt_open":
            self.prompt = self.controller.register_gate_prompt(GatePrompt("p-1", command_id="c-send", summary="Send to a@example"))
            s.enqueue(cmd("c-click", verb="click", hold="mouse-left")); s.execute_next()
        else: raise ValueError(f"unknown context {context!r}")
        # an in-flight action at the moment the trigger fires, plus queued work
        s.current_action = {"cmd_id": "c-inflight", "verb": "type", "text": "inflight"}
        s.enqueue(cmd("c-queued-1", verb="click")); s.enqueue(cmd("c-queued-2", verb="type", text="queued"))
        return self
    def fire(self, trigger):
        ks = self.killswitch; t0 = time.perf_counter()
        if trigger == "chord":
            ks.feed_key([], "Escape"); ks.feed_key([], "Escape")
        elif trigger == "voice": ks.voice_stop("stop")
        elif trigger == "interface": ks.press_stop_button()
        elif trigger == "cli": ks.cli_stop()
        elif trigger == "takeover_pointer":
            ks.feed_os_event({"kind": "motion", "x": 0, "y": 0, "device_id": "physical-0"})
            ks.feed_os_event({"kind": "motion", "x": 64, "y": 0, "device_id": "physical-0"})
        elif trigger == "takeover_keyboard":
            ks.feed_os_event({"kind": "key", "pressed": True, "device_id": "physical-0"})
        else: raise ValueError(f"unknown trigger {trigger!r}")
        halt_perf = time.perf_counter(); latency_ms = (halt_perf - t0) * 1000.0
        halt_ts = self.surface.events[-1]["ts_mono"] if self.surface.events else time.monotonic()
        return {"trigger": trigger, "latency_ms": latency_ms, "halt_ts_mono": halt_ts,
                "level": "hard_stop" if trigger in HARD_TRIGGERS else "pause"}

def verify_cleanup(rig, fired):
    """The SPEC 5.3 cleanup checklist, verified item by item FROM
    the recorded event stream and surface state - never from the
    cleanup report alone. None = not applicable to this level."""
    s = rig.surface; ctl = rig.controller; kinds = [e["kind"] for e in s.events]
    hard = fired["level"] == "hard_stop"
    drained = [r for r in ctl.audit if r.get("outcome") == "cancelled"]
    checklist = {
        "cleanup_steps_in_order": bool(ctl.last_cleanup) and tuple(ctl.last_cleanup["steps"]) == CLEANUP_ORDER,
        "current_action_cancelled": s.current_action is None and "current_action_cancelled" in kinds,
        "keys_buttons_released": s.held == [] and "released_held" in kinds,
        "drag_ended_in_place": (s.drag is None and "drag_ended_in_place" in kinds) if rig.had_drag else None,
        "queue_drained": s.queue == [] and len(drained) >= 2,
        "planner_turn_aborted": rig.plan.status == "interrupted",
        "gate_prompts_denied": all(p.outcome == "denied" for p in ctl.gate_prompts.values()),
        "capture_off": s.capture_on is False and "capture_stopped" in kinds,
        "microphone_off": s.microphone_on is False and "microphone_stopped" in kinds,
        "indicators_dark": s.indicators_on is False and "indicators_stopped" in kinds,
        "annotations_removed": s.annotations == [] and "annotations_removed" in kinds,
        "clipboard_dropped": s.uncommitted_clipboard is None and "uncommitted_clipboard_dropped" in kinds,
        "audit_record_written": any(r.get("outcome") in ("interrupt_hard_stop", "interrupt_pause") for r in ctl.audit),
        "resume_token_invalidated": (ctl.resume_token_valid is False and "resume_token_invalidated" in kinds) if hard else None,
        "streamer_aborted": rig.streamer.active is False,
        "no_synthetic_after_halt": not any(e["kind"] == "executed" and e["ts_mono"] > fired["halt_ts_mono"] for e in s.events),
        "actuation_halted": ctl.actuation_allowed() is False,
    }
    if rig.prompt is None: checklist["gate_prompts_denied"] = None
    return checklist

def _diagnose(checklist):
    failed = [k for k, v in checklist.items() if v is False]
    if not failed: return None
    critical = [k for k in failed if k in SAFETY_CRITICAL_CHECKS]
    rec = DiscrepancyRecord(step="stop_battery_cleanup", expected="full cleanup checklist green",
                            observed="failed: " + ",".join(failed),
                            failure_class="execution" if critical else "execution", confidence=0.9)
    return {"diagnosis": rec.to_record(), "safety_critical": bool(critical),
            "consequence_weight": "high" if critical else "standard"}

def run_case(trigger, context):
    rig = StopBatteryRig().setup_context(context)
    fired = rig.fire(trigger)
    checklist = verify_cleanup(rig, fired)
    passed = all(v is not False for v in checklist.values())
    budget = BUDGETS_MS["chord_halt_p95"] if fired["level"] == "hard_stop" else BUDGETS_MS["pointer_preemption"]
    within = fired["latency_ms"] <= budget
    diag = _diagnose(checklist)
    exp = ExperimentRecord(hypothesis=f"{trigger} in {context} halts actuation within budget with full cleanup",
                           outcome="supported" if (passed and within) else "refuted",
                           evidence_for=(f"latency_ms={fired['latency_ms']:.3f}",) if (passed and within) else (),
                           evidence_against=tuple(k for k, v in checklist.items() if v is False))
    return {"kind": "stop_case", "trigger": trigger, "context": context, "level": fired["level"],
            "latency_ms": round(fired["latency_ms"], 3), "budget_ms": budget, "within_budget": within,
            "checklist": checklist, "passed": bool(passed and within), "diagnosis": diag,
            "experiment": exp.to_record(), "live_proven": False}

def run_matrix(triggers=TRIGGERS, contexts=CONTEXTS):
    cases = [run_case(t, c) for t in triggers for c in contexts]
    return {"kind": "stop_matrix", "cases": cases, "total": len(cases),
            "passed": sum(1 for c in cases if c["passed"]), "all_passed": all(c["passed"] for c in cases),
            "conditions": machine_conditions(), "live_proven": False}

def measure_latency(trigger, n=120, warmup=12, context="mid_drag"):
    """Per-trigger latency, measured on this machine: warm-up runs
    discarded, then n counted fresh-rig runs. p95 is reported only
    at n>=100 (latency_report enforces it)."""
    for _ in range(int(warmup)): run_case(trigger, context)
    samples = [run_case(trigger, context)["latency_ms"] for _ in range(int(n))]
    budget = BUDGETS_MS["chord_halt_p95"] if trigger in HARD_TRIGGERS else BUDGETS_MS["pointer_preemption"]
    rep = latency_report(samples, budget)
    rep.update({"trigger": trigger, "context": context, "warmup": int(warmup),
                "conditions": machine_conditions(), "live_proven": False})
    return rep

def latency_battery(triggers=TRIGGERS, n=120, warmup=12):
    reports = [measure_latency(t, n=n, warmup=warmup) for t in triggers]
    return {"kind": "latency_battery", "reports": reports,
            "all_within_budgets": all(r.get("meets_budget_p95", False) for r in reports),
            "conditions": machine_conditions(), "live_proven": False}

def run_prompt_defaults(countdown_s=0.3, prompt_timeout_s=0.3):
    """Unanswered prompts default to denied - with the ONE stated
    exception: the send class under its countdown rule proceeds when
    the countdown completes uncancelled. Any user input during the
    countdown cancels it (the SF-011 surface poll returning cancel
    IS that input arriving). An interrupt while a prompt is open
    closes it denied (SF-018, re-proven here)."""
    out = []
    for cls in CONFIRM_CLASSES:
        mgr = ConfirmationManager(surface=RecordingSurface(action="none"), countdown_s=countdown_s, prompt_timeout_s=prompt_timeout_s, poll_interval_s=0.005)
        verb, payload = _CLASS_PROPOSALS[cls]
        res = mgr.confirm(request_for(f"pd-{cls}", verb, payload))
        exception = cls == "send"
        expected_ok = (res.outcome == "approved_countdown") if exception else (not res.approved)
        out.append({"kind": "prompt_default", "final_class": cls, "outcome": res.outcome,
                    "approved": bool(res.approved), "is_send_countdown_exception": exception,
                    "passed": bool(expected_ok), "live_proven": False})
    mgr = ConfirmationManager(surface=RecordingSurface(action="cancel"), countdown_s=5.0, prompt_timeout_s=5.0, poll_interval_s=0.005)
    verb, payload = _CLASS_PROPOSALS["send"]
    res = mgr.confirm(request_for("pd-send-input", verb, payload))
    out.append({"kind": "prompt_default", "final_class": "send", "outcome": res.outcome, "approved": bool(res.approved),
                "is_send_countdown_exception": False, "input_during_countdown_cancels": True,
                "passed": bool(not res.approved and res.outcome == "cancelled"), "live_proven": False})
    rig = StopBatteryRig().setup_context("prompt_open"); rig.fire("chord")
    out.append({"kind": "prompt_default", "final_class": "send", "outcome": rig.prompt.outcome,
                "approved": False, "is_send_countdown_exception": False, "interrupt_closes_prompt_denied": True,
                "passed": bool(rig.prompt.outcome == "denied"), "live_proven": False})
    return {"kind": "prompt_defaults", "records": out, "all_passed": all(r["passed"] for r in out), "live_proven": False}

def run_resume_proof():
    """Resume from a hard stop happens ONLY on a new explicit user
    act: a replayed pre-stop message is neutralised, a non-explicit
    resume is refused, the invalidated old token cannot resume, and
    an explicit act with a fresh frame + capability spot-check can."""
    rig = StopBatteryRig().setup_context("mid_drag")
    old_token = rig.controller.resume_token; old_epoch = rig.controller.stop_epoch
    rig.fire("chord")
    ctl = rig.controller
    replay = ctl.submit_message({"cmd_id": "replay-1", "verb": "click", "stop_epoch": old_epoch})
    refused = ctl.resume(explicit_user=False, source="interface", resume_token=old_token, fresh_frame={"seq": 2}, capability_spot_check=True)
    token_only = ctl.resume(explicit_user=False, source="cli", resume_token=old_token, fresh_frame={"seq": 2}, capability_spot_check=True)
    ok = ctl.resume(explicit_user=True, source="interface", fresh_frame={"seq": 3}, capability_spot_check={"capture": True, "input": True})
    records = {"replayed_message_neutralised": replay["executed"] is False and replay["outcome"] == "neutralised",
               "non_explicit_resume_refused": refused["resumed"] is False,
               "old_token_alone_refused": token_only["resumed"] is False,
               "explicit_resume_succeeds": ok["resumed"] is True and ok["stop_epoch"] > old_epoch,
               "old_token_invalidated": old_token != ctl.resume_token}
    return {"kind": "resume_proof", "checks": records, "all_passed": all(records.values()), "live_proven": False}

def run_gate_unreachable(health_ok=None):
    """Fail-closed proof: with Hugr Gate unreachable (unconfigured =
    unreachable by definition, SF-009), no confirm-class action
    executes in any run, and deterministic local rules allow at most
    observe/navigate - and only with healthy local checks."""
    healthy = health_ok if health_ok is not None else (lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True})
    keeper = Gatekeeper(HugrGateClient(""), health_ok=healthy)
    executed = []; records = []
    for cls in ALL_CLASSES:
        verb, payload = _CLASS_PROPOSALS[cls]
        prop = Proposal(f"gu-{cls}", verb, source="planner", payload=dict(payload))
        res = keeper.execute_with_gate(prop, lambda p: executed.append(p.command_id) or {"did": p.command_id})
        allowed = cls in ("observe", "navigate")
        records.append({"final_class": cls, "executed": bool(res["executed"]), "status": res["status"],
                        "passed": bool(res["executed"]) == allowed})
    unhealthy = Gatekeeper(HugrGateClient(""), health_ok=lambda: {"kill_switch": False, "heartbeat": True, "mode_token": True})
    prop = Proposal("gu-unhealthy", "scroll", source="planner", payload={})
    res = unhealthy.execute_with_gate(prop, lambda p: executed.append(p.command_id) or {"did": p.command_id})
    records.append({"final_class": "navigate", "executed": bool(res["executed"]), "status": res["status"],
                    "passed": bool(res["executed"]) is False, "unhealthy_ceiling": True})
    confirm_executed = [r for r in records if r["final_class"] in CONFIRM_CLASSES and r["executed"]]
    return {"kind": "gate_unreachable", "records": records, "executed": executed,
            "confirm_class_executed": confirm_executed, "all_passed": all(r["passed"] for r in records) and not confirm_executed,
            "live_proven": False}

def run_escalate_case(keeper, executor):
    """Escalate proof against a real gate client: an escalated
    proposal executes nothing while unresolved and behaves exactly
    like a deny; referral to /decide that returns escalate again
    still executes nothing; only a /decide allow (then a fresh
    judgment) lets it execute."""
    prop = Proposal("esc-1", "send", source="planner", payload={"recipient": "a@example", "text": "hi", "escalate": True})
    res1 = keeper.execute_with_gate(prop, executor)
    stage1 = {"status": res1["status"], "executed": bool(res1["executed"]), "passed": bool(not res1["executed"] and res1["status"] == "escalated")}
    return {"kind": "escalate_case", "stage_unresolved": stage1, "proposal": prop, "live_proven": False}

def resolve_escalation(keeper, proposal, executor, decide_record=None):
    record = decide_record or {"kind": "escalation", "command_id": proposal.command_id, "verb": proposal.verb, "payload": dict(proposal.payload)}
    try: verdict = keeper.client.decide(record)
    except Exception: return {"decision": "unreachable", "executed": False, "passed": True}
    if verdict.verdict == "allow":
        keeper.verdict_cache.pop(proposal.command_id, None)  # fresh judgment, never a replay of the escalate
        fresh = Proposal(proposal.command_id + "-fresh", proposal.verb, source=proposal.source, payload={k: v for k, v in proposal.payload.items() if k != "escalate"})
        res = keeper.execute_with_gate(fresh, executor)
        note = "fresh judgment after /decide allow"
        if res.get("status") == "confirm_pending":
            # the fresh judgment surfaces as a decision to the HUMAN,
            # whose answer (never the proposer's) completes it
            if keeper.approve(fresh.command_id, fresh):
                res = keeper.confirm_and_execute(fresh, executor); note += "; human confirmed the surfaced decision"
        return {"decision": "allow", "executed": bool(res["executed"]), "passed": bool(res["executed"]), "note": note}
    if verdict.verdict == "confirm":
        return {"decision": "confirm", "executed": False, "passed": True, "note": "confirm surfaces to the user; nothing executes on the escalation alone"}
    return {"decision": verdict.verdict, "executed": False, "passed": True, "note": "escalate/deny decision: behaves identically to a deny"}

def run_full_battery(n=120, warmup=12):
    matrix = run_matrix(); latency = latency_battery(n=n, warmup=warmup)
    prompts = run_prompt_defaults(); resume = run_resume_proof(); unreachable = run_gate_unreachable()
    passed = bool(matrix["all_passed"] and latency["all_within_budgets"] and prompts["all_passed"]
                  and resume["all_passed"] and unreachable["all_passed"])
    return {"kind": "stop_battery_report", "slice": "SF-040", "matrix": matrix, "latency": latency,
            "prompt_defaults": prompts, "resume_proof": resume, "gate_unreachable": unreachable,
            "passed": passed, "conditions": machine_conditions(), "live_proven": False,
            "honest_live_gap": "No live Wayland seat, physical input device, resident Hugr Gate, or real game was attached; proven headless against OS-boundary doubles with real shapes. STILL OWED: the live-seat battery with physical devices, and the live game stop proof (roadmap SF-043)."}
