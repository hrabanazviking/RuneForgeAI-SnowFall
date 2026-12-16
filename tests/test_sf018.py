"""SF-018 acceptance battery: interruption contract in the brain.
Real machinery only: SF-002 state machine, SF-013 PlannerLoop over the
SF-006 dispatcher, SF-018 bus (in-process + real Unix socket), config
loader. Drag-and-type verification reads ONLY the recorded event stream."""
import os, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import load_config, Config
from snowfall.protocol.core import Journal, State, StateMachine
from snowfall.protocol.commands import CommandDispatcher
from snowfall.brain.planner import PlannerLoop
from snowfall.brain.interrupt import (CLEANUP_ORDER, Component, GatePrompt, Interrupt, InterruptController, pause_lattice)
from pathlib import Path

def make_controller(pause_order="takeover_first", with_planner=False):
    cfg = Config(pause_order=pause_order); journal = Journal(); machine = StateMachine(journal)
    machine.walk_to_ready(); machine.transition(State.LIVE, "test")
    ctl = InterruptController(config=cfg, machine=machine, journal=journal); planner = None
    if with_planner:
        disp = CommandDispatcher(cfg, journal, session_mode="drive"); planner = PlannerLoop(disp, config=cfg, journal=journal); ctl.set_planner(planner)
    return ctl, machine, planner

def held_from_stream(events):
    held = set()
    for ev in events:
        if ev["kind"] == "held": held.add(ev["detail"])
        elif ev["kind"] == "drag_started": held.add("mouse-left")
        elif ev["kind"] == "released_held":
            for name in [x for x in ev["detail"].split(",") if x]: held.discard(name)
    return held

class SF018(unittest.TestCase):
    def test_hard_stop_drag_and_type_event_stream(self):
        ctl, machine, _ = make_controller(); a = ctl.actuator; a.start_session_surfaces()
        a.enqueue({"cmd_id": "c1", "verb": "drag", "target": "win", "stop_epoch": 0})
        a.enqueue({"cmd_id": "c2", "verb": "key", "hold": "shift", "stop_epoch": 0})
        a.enqueue({"cmd_id": "c3", "verb": "type", "text": "hello", "stop_epoch": 0})
        a.enqueue({"cmd_id": "c4", "verb": "type", "text": "queued-never", "stop_epoch": 0})
        a.execute_next(); a.execute_next(); a.execute_next()
        self.assertEqual(held_from_stream(a.events), {"mouse-left", "shift"})
        ctl.hard_stop(source="chord"); self.assertEqual(machine.state, State.STOPPED)
        self.assertEqual(held_from_stream(a.events), set())
        kinds = [e["kind"] for e in a.events]; self.assertIn("drag_ended_in_place", kinds); self.assertIn("queue_drained", kinds)
        drained = [e for e in a.events if e["kind"] == "queue_drained"][-1]; self.assertIn("c4", drained["detail"])
        n = len(a.events); self.assertIsNone(a.execute_next()); self.assertEqual(len(a.events), n); self.assertEqual(a.queue, [])
    def test_gate_prompt_closes_denied_and_audited(self):
        ctl, machine, _ = make_controller(); p = ctl.register_gate_prompt(GatePrompt("prompt-1", command_id="cmd-9", summary="Send?"))
        ctl.hard_stop(source="keyboard"); self.assertEqual(p.outcome, "denied")
        outcomes = [r for r in ctl.audit if r.get("command_id") == "cmd-9"]
        self.assertTrue(any(r["phase"] == "intent" for r in outcomes)); self.assertTrue(any(r["phase"] == "outcome" and r["outcome"] == "denied" for r in outcomes))
        self.assertIn("prompt-1", ctl.last_cleanup["gate_prompts_denied"])
    def test_replay_after_hard_stop_neutralised(self):
        ctl, machine, _ = make_controller(); a = ctl.actuator; a.start_session_surfaces()
        captured = {"cmd_id": "pre-1", "verb": "type", "text": "x", "stop_epoch": ctl.stop_epoch}; ctl.hard_stop(source="chord")
        res = ctl.submit_message(dict(captured)); self.assertFalse(res["executed"]); self.assertEqual(res["outcome"], "neutralised")
        res2 = ctl.submit_message({"cmd_id": "mcp-1", "verb": "click", "stop_epoch": ctl.stop_epoch}); self.assertFalse(res2["executed"])
        self.assertFalse(any(e["kind"] == "executed" for e in a.events))
        bad = ctl.resume(explicit_user=False, fresh_frame={"seq": 9}, capability_spot_check=lambda: True); self.assertFalse(bad["resumed"])
        ok = ctl.resume(explicit_user=True, source="interface", fresh_frame={"seq": 9}, capability_spot_check=lambda: {"capture": True, "input": True}); self.assertTrue(ok["resumed"])
        machine.transition(State.LIVE, "enter live after resume")
        res3 = ctl.submit_message({"cmd_id": "post-1", "verb": "type", "text": "y", "stop_epoch": ctl.stop_epoch}); self.assertTrue(res3["executed"])
    def test_pause_resume_discards_queue_and_requires_fresh(self):
        ctl, machine, _ = make_controller(); a = ctl.actuator; a.start_session_surfaces()
        a.enqueue({"cmd_id": "q1", "verb": "click", "stop_epoch": 0}); a.enqueue({"cmd_id": "q2", "verb": "click", "stop_epoch": 0})
        ctl.pause(source="interface", pause_kind="user"); self.assertEqual(machine.state, State.PAUSED_USER); self.assertEqual(a.queue, [])
        cancelled = [r["command_id"] for r in ctl.audit if r["outcome"] == "cancelled"]; self.assertEqual(set(cancelled), {"q1", "q2"})
        self.assertFalse(ctl.resume(explicit_user=True, capability_spot_check=lambda: True)["resumed"])
        self.assertFalse(ctl.resume(explicit_user=True, fresh_frame={"seq": 5})["resumed"])
        epoch_before = ctl.stop_epoch
        ok = ctl.resume(explicit_user=True, resume_token=ctl.resume_token, fresh_frame={"seq": 5}, capability_spot_check=lambda: True)
        self.assertTrue(ok["resumed"]); self.assertGreater(ctl.stop_epoch, epoch_before); self.assertEqual(machine.state, State.READY)
    def test_repeated_hard_stop_idempotent(self):
        ctl, machine, _ = make_controller(); a = ctl.actuator; a.start_session_surfaces()
        a.enqueue({"cmd_id": "z1", "verb": "key", "hold": "ctrl", "stop_epoch": 0}); a.execute_next()
        ctl.hard_stop(source="chord"); snap_events = len(a.events); snap_audit = len(ctl.audit); runs = ctl.cleanup_runs
        r2 = ctl.hard_stop(source="chord")["controller"]; r3 = ctl.hard_stop(source="voice")["controller"]
        self.assertTrue(r2["idempotent"]); self.assertTrue(r3["idempotent"])
        self.assertEqual(ctl.cleanup_runs, runs); self.assertEqual(len(a.events), snap_events); self.assertEqual(len(ctl.audit), snap_audit); self.assertEqual(machine.state, State.STOPPED)
    def test_pause_lattice_takeover_first(self):
        ctl, machine, _ = make_controller("takeover_first")
        ctl.pause(pause_kind="fault"); self.assertEqual(machine.state, State.PAUSED_FAULT)
        ctl.pause(pause_kind="user"); self.assertEqual(machine.state, State.PAUSED_FAULT)
        ctl.pause(pause_kind="takeover"); self.assertEqual(machine.state, State.PAUSED_TAKEOVER)
        ctl.pause(pause_kind="safety"); self.assertEqual(machine.state, State.PAUSED_SAFETY)
    def test_pause_lattice_fault_first(self):
        ctl, machine, _ = make_controller("fault_first")
        ctl.pause(pause_kind="takeover"); self.assertEqual(machine.state, State.PAUSED_TAKEOVER)
        ctl.pause(pause_kind="fault"); self.assertEqual(machine.state, State.PAUSED_FAULT)
        ctl.pause(pause_kind="takeover"); self.assertEqual(machine.state, State.PAUSED_FAULT)
        self.assertEqual(pause_lattice("fault_first")[State.PAUSED_FAULT], 3)
        self.assertEqual(pause_lattice("fault_first")[State.PAUSED_SAFETY], 4)
    def test_pause_order_config_only(self):
        self.assertEqual(load_config().pause_order, "takeover_first")
        os.environ["SNOWFALL_PAUSE_ORDER"] = "fault_first"
        try: self.assertEqual(load_config().pause_order, "fault_first")
        finally: os.environ.pop("SNOWFALL_PAUSE_ORDER", None)
        os.environ["SNOWFALL_PAUSE_ORDER"] = "bogus"
        try: self.assertRaises(ValueError, load_config)
        finally: os.environ.pop("SNOWFALL_PAUSE_ORDER", None)
    def test_cleanup_single_shared_routine_order(self):
        ctl, machine, _ = make_controller(); a = ctl.actuator; a.start_session_surfaces(); a.annotations.append("ann-1"); a.uncommitted_clipboard = "draft"
        ctl.hard_stop(); self.assertEqual(tuple(ctl.last_cleanup["steps"]), CLEANUP_ORDER); self.assertEqual(ctl.cleanup_runs, 1)
        kinds = [e["kind"] for e in a.events]; self.assertLess(kinds.index("released_held"), kinds.index("capture_stopped"))
        self.assertFalse(a.capture_on or a.microphone_on or a.indicators_on); self.assertEqual(a.annotations, []); self.assertIsNone(a.uncommitted_clipboard); self.assertFalse(ctl.resume_token_valid)
    def test_bus_subscribers_and_planner_abort(self):
        ctl, machine, planner = make_controller(with_planner=True); comp = ctl.register_component("streamer", Component("streamer"))
        planner.feed_frame_event(1); plan = planner.new_plan(intent_text="do things"); planner.feed_line(plan.plan_id, "wait 1 | target=win")
        ctl.hard_stop(source="interface"); self.assertFalse(comp.active); self.assertIn("hard_stop", comp.interrupts)
        self.assertEqual(plan.status, "interrupted"); self.assertIn("interrupt_hard_stop", str(plan.interruption["reason"]))
    def test_unix_socket_interrupt(self):
        with tempfile.TemporaryDirectory() as td:
            ctl, machine, _ = make_controller(); ctl.bus.socket_path = Path(td) / "interrupt.sock"; ctl.bus.start_socket()
            try:
                ctl.bus.send(Interrupt(level="hard_stop", source="cli", reason="socket-test"))
                deadline = time.time() + 5
                while time.time() < deadline and machine.state != State.STOPPED: time.sleep(0.02)
                self.assertEqual(machine.state, State.STOPPED)
            finally: ctl.bus.stop_socket()
    def test_stop_epoch_monotonic_and_stale_epoch(self):
        ctl, machine, _ = make_controller(); e0 = ctl.stop_epoch
        ctl.pause(pause_kind="user"); ctl.resume(explicit_user=True, fresh_frame={"seq": 1}, capability_spot_check=lambda: True)
        e1 = ctl.stop_epoch; self.assertGreater(e1, e0)
        stale = ctl.submit_message({"cmd_id": "old", "verb": "click", "stop_epoch": e0}); self.assertEqual(stale["outcome"], "neutralised"); self.assertFalse(stale["executed"])
        ctl.hard_stop(); self.assertGreater(ctl.stop_epoch, e1)

if __name__ == "__main__": unittest.main()
