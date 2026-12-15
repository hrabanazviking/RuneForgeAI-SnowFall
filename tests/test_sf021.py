"""SF-021 acceptance battery: input injection (portal / libei / XTest).
Real machinery only: SF-017 tokens, SF-018 InterruptController over the
SF-002 state machine, SF-021 SeatActuator + transports against a
FixtureApplication OS-boundary double. Every landing is verified by the
fixture application's OWN read-back, never by the client's log.
Live compositor session proof is still owed (see injection.py docstring)."""
import hashlib, json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.protocol.core import Journal, State, StateMachine
from snowfall.brain.interrupt import InterruptController
from snowfall.brain.modes import issue_token
from snowfall.brain.gate import Verdict as GateVerdict
from snowfall.client.injection import (DisplayInfo, FixtureApplication, FixtureBackend,
    InjectionAudit, LibeiTransport, PortalRemoteDesktopTransport, SeatActuator,
    TransportUnavailable, XTestTransport, expand_actions, payload_fingerprint, topology_fingerprint)

MAIN = DisplayInfo("main", 0, 0, 800, 600, 1.0)

def make_controller():
    cfg = Config(); journal = Journal(); machine = StateMachine(journal)
    machine.walk_to_ready(); machine.transition(State.LIVE, "test")
    ctl = InterruptController(config=cfg, machine=machine, journal=journal)
    return ctl, machine, journal

def allow(cid, **kw):
    v = {"verdict": "allow", "command_id": cid}; v.update(kw); return v

def fixture_app():
    return FixtureApplication(elements={
        ("main", "field"): (10, 10, 300, 60),
        ("main", "button"): (10, 100, 200, 160),
    })

def sequence():
    return [
        {"verb": "click", "x": 50, "y": 30},
        {"verb": "type", "text": "hi"},
        {"verb": "scroll", "dy": -3},
        {"verb": "key", "key": "Return"},
        {"verb": "drag", "x1": 20, "y1": 120, "x2": 150, "y2": 140},
    ]

def drive_actuator(transport, ctl=None, journal=None, **kw):
    tok = issue_token("sess-1", "drive")
    return SeatActuator(transport, tok, controller=ctl, displays=[MAIN], journal=journal, **kw)

def assert_landing(tc, res, transport, app):
    tc.assertEqual(res.outcome, "executed", res.reason)
    rb = app.read_back()
    tc.assertEqual(rb["text"]["field"], "hi")
    tc.assertIn("field", rb["clicked"])
    tc.assertTrue(any(s["dy"] == -3 for s in rb["scrolls"]), rb["scrolls"])
    tc.assertIn("Return", rb["keys"])
    tc.assertEqual(len(rb["drags"]), 1, rb["drags"])
    tc.assertEqual(rb["drags"][0]["element"], "button")
    tc.assertEqual(res.gates_passed, list(SeatActuator.GATES))
    tc.assertEqual(res.delivered, len(transport.sent))
    for ev in transport.sent:
        tc.assertTrue(ev["synthetic"]); tc.assertEqual(ev["source"], "snowfall")
        tc.assertEqual(ev["expected_path"], transport.EXPECTED_PATH)
        tc.assertIn("ts_mono", ev); tc.assertIn("stop_epoch", ev); tc.assertIn("seq", ev)
    return rb

class SF021Landing(unittest.TestCase):
    def test_portal_wayland_sequence_lands_by_readback(self):
        app = fixture_app(); tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        ctl, _m, j = make_controller(); act = drive_actuator(tr, ctl, j)
        res = act.execute_and_see("cmd-1", sequence(), verdict=allow("cmd-1"), app=app)
        assert_landing(self, res, tr, app)
        self.assertIsNotNone(res.read_back); self.assertEqual(res.read_back["text"]["field"], "hi")
    def test_same_landing_via_libei(self):
        app = fixture_app(); tr = LibeiTransport(FixtureBackend(app))
        act = drive_actuator(tr)
        res = act.execute("cmd-1", sequence(), verdict=allow("cmd-1"))
        assert_landing(self, res, tr, app)
        self.assertEqual(tr.EXPECTED_PATH, "libei:ei_device")
    def test_same_landing_via_xtest_x11(self):
        app = fixture_app(); tr = XTestTransport(FixtureBackend(app))
        act = drive_actuator(tr)
        res = act.execute("cmd-1", sequence(), verdict=allow("cmd-1"))
        assert_landing(self, res, tr, app)
        self.assertEqual(tr.EXPECTED_PATH, "x11:XTestFakeInput")
    def test_no_backend_transport_unavailable_honest(self):
        tr = PortalRemoteDesktopTransport()
        with self.assertRaises(TransportUnavailable): tr.deliver({"kind": "motion"})
        act = drive_actuator(tr)
        res = act.execute("cmd-1", sequence(), verdict=allow("cmd-1"))
        self.assertEqual(res.outcome, "cancelled"); self.assertIn("transport_unavailable", res.reason); self.assertEqual(res.delivered, 0)

class SF021Topology(unittest.TestCase):
    def test_scaling_and_two_displays(self):
        main = DisplayInfo("main", 0, 0, 800, 600, 1.5)
        side = DisplayInfo("side", 800, 0, 400, 600, 1.0)
        app = FixtureApplication(elements={("main", "field"): (10, 10, 300, 60), ("side", "side-button"): (10, 10, 200, 80)})
        tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        act = SeatActuator(tr, issue_token("s", "drive"), displays=[main, side])
        res = act.execute("c-main", [{"verb": "click", "x": 50, "y": 30}], verdict=allow("c-main"))
        self.assertEqual(res.outcome, "executed", res.reason)
        motions = [e for e in tr.sent if e["kind"] == "motion"]
        self.assertEqual(motions[0]["x"], 75)  # 50 logical pt * 1.5 scale
        self.assertEqual(motions[0]["display_id"], "main")
        res2 = act.execute("c-side", [{"verb": "click", "x": 850, "y": 30}], verdict=allow("c-side"))
        self.assertEqual(res2.outcome, "executed", res2.reason)
        self.assertIn("side-button", app.read_back()["clicked"])
        side_motions = [e for e in tr.sent if e.get("display_id") == "side"]
        self.assertTrue(side_motions); self.assertEqual(side_motions[0]["x"], 50)
    def test_unplug_pauses_and_asks_no_delivery(self):
        main = DisplayInfo("main", 0, 0, 800, 600, 1.0); side = DisplayInfo("side", 800, 0, 400, 600, 1.0)
        app = FixtureApplication(elements={("main", "field"): (10, 10, 300, 60)})
        tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        act = SeatActuator(tr, issue_token("s", "drive"), displays=[main, side])
        res = act.execute("c1", [{"verb": "click", "x": 50, "y": 30}], verdict=allow("c1"))
        self.assertEqual(res.outcome, "executed", res.reason)
        act.on_display_removed("side")
        self.assertTrue(act.paused); self.assertTrue(act.needs_user)
        self.assertTrue(any(e.get("kind") == "paused_and_asks" for e in act.log))
        n = app.read_back()["events"]
        res2 = act.execute("c2", [{"verb": "click", "x": 50, "y": 30}], verdict=allow("c2"))
        self.assertEqual(res2.delivered, 0); self.assertEqual(app.read_back()["events"], n)
        # scaling/topology anomaly: check_topology against a changed layout
        act2 = SeatActuator(PortalRemoteDesktopTransport(FixtureBackend(fixture_app())), issue_token("s", "drive"), displays=[MAIN])
        changed = [DisplayInfo("main", 0, 0, 800, 600, 1.5)]
        self.assertFalse(act2.check_topology(changed)); self.assertTrue(act2.paused); self.assertTrue(act2.needs_user)
        self.assertTrue(act2.resume_with_topology(changed)); self.assertFalse(act2.paused)
    def test_point_outside_all_displays_refused(self):
        app = fixture_app(); tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        act = drive_actuator(tr)
        res = act.execute("c-out", [{"verb": "click", "x": 5000, "y": 30}], verdict=allow("c-out"))
        self.assertEqual(res.outcome, "cancelled"); self.assertEqual(res.delivered, 0); self.assertEqual(app.read_back()["events"], 0)
        with self.assertRaises(ValueError): expand_actions([{"verb": "teleport", "x": 1, "y": 1}], [MAIN])

class SF021Refusals(unittest.TestCase):
    def _run(self, verdict, token_mode="drive", target="", cid="cmd-x"):
        app = fixture_app(); tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        tok = issue_token("sess-1", token_mode, target) if token_mode != "drive" else issue_token("sess-1", "drive")
        _ctl, _m, j = make_controller()
        act = SeatActuator(tr, tok, displays=[MAIN], journal=j)
        res = act.execute(cid, sequence(), verdict=verdict)
        return res, app, act
    def test_no_verdict_deny_and_wrong_command_refused(self):
        for verdict, cid in ((None, "cmd-x"), ({"verdict": "deny", "command_id": "cmd-x"}, "cmd-x"), (allow("other-cmd"), "cmd-x")):
            res, app, act = self._run(verdict, cid=cid)
            self.assertEqual(res.outcome, "cancelled", verdict); self.assertEqual(res.delivered, 0)
            self.assertEqual(app.read_back()["events"], 0)
            self.assertTrue(any(e.get("kind") == "injection_refused" for e in act.log))
    def test_no_seat_tokens_refused(self):
        for mode, target in (("dry-run", ""), ("guide", ""), ("background", "FixtureApp")):
            res, app, _act = self._run(allow("cmd-x"), token_mode=mode, target=target)
            self.assertEqual(res.delivered, 0, mode); self.assertIn("seat_actuator", res.reason)
            self.assertEqual(app.read_back()["events"], 0)
    def test_expired_and_payload_mismatch_refused(self):
        import time as _t
        res, app, _a = self._run({"verdict": "allow", "command_id": "cmd-x", "expires_mono": _t.monotonic() - 1})
        self.assertEqual(res.outcome, "cancelled"); self.assertIn("expired", res.reason); self.assertEqual(app.read_back()["events"], 0)
        res, app, _a = self._run({"verdict": "allow", "command_id": "cmd-x", "payload_fingerprint": "0" * 64})
        self.assertEqual(res.outcome, "cancelled"); self.assertIn("payload_hash", res.reason)
        good_fp = payload_fingerprint("cmd-x", sequence())
        res, app, _a = self._run({"verdict": "allow", "command_id": "cmd-x", "payload_fingerprint": good_fp})
        self.assertEqual(res.outcome, "executed", res.reason)
    def test_gate_verdict_object_and_freshness(self):
        import time as _t
        app = fixture_app(); tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        act = SeatActuator(tr, issue_token("s", "drive"), displays=[MAIN], freshness_window_ms=1000)
        v = GateVerdict(verdict="allow", command_id="cmd-g", payload_fingerprint=payload_fingerprint("cmd-g", sequence()))
        res = act.execute("cmd-g", sequence(), verdict=v, base_ts=_t.monotonic())
        self.assertEqual(res.outcome, "executed", res.reason)
        res2 = act.execute("cmd-g2", sequence(), verdict=allow("cmd-g2"), base_ts=_t.monotonic() - 10)
        self.assertEqual(res2.outcome, "cancelled"); self.assertIn("temporal", res2.reason)
    def test_predicate_gates(self):
        app = fixture_app(); tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        act = SeatActuator(tr, issue_token("s", "drive"), displays=[MAIN], predicate=lambda actions=None, **kw: "FAIL")
        res = act.execute("c-p", [{"verb": "click", "x": 50, "y": 30}], verdict=allow("c-p"))
        self.assertEqual(res.outcome, "cancelled"); self.assertIn("semantic", res.reason)
        act2 = SeatActuator(tr, issue_token("s", "drive"), displays=[MAIN], predicate=lambda actions=None, **kw: "UNKNOWN")
        res2 = act2.execute("c-p2", [{"verb": "click", "x": 50, "y": 30}], verdict=allow("c-p2"), action_class="send")
        self.assertEqual(res2.outcome, "cancelled"); self.assertIn("unknown", res2.reason)
        res3 = act2.execute("c-p3", [{"verb": "click", "x": 50, "y": 30}], verdict=allow("c-p3"), action_class="navigate")
        self.assertEqual(res3.outcome, "executed", res3.reason)
        act3 = SeatActuator(tr, issue_token("s", "drive"), displays=[MAIN], predicate_requirements=["target_visible"])
        res4 = act3.execute("c-p4", [{"verb": "click", "x": 50, "y": 30}], verdict=allow("c-p4"))
        self.assertEqual(res4.outcome, "cancelled"); self.assertIn("predicate_requirements", res4.reason)
        self.assertEqual(app.read_back()["text"]["field"], "")

class SF021VinceLane(unittest.TestCase):
    def test_hard_stopped_before_start_cancelled_with_audit_phases(self):
        ctl, _m, _j = make_controller(); ctl.hard_stop(source="chord")
        app = fixture_app(); tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        audit = InjectionAudit()
        act = SeatActuator(tr, issue_token("s", "drive"), controller=ctl, audit=audit, displays=[MAIN])
        res = act.execute("c-stop", sequence(), verdict=allow("c-stop"))
        self.assertEqual(res.outcome, "cancelled"); self.assertEqual(res.reason, "stopped_at_gate")
        self.assertEqual(res.delivered, 0); self.assertEqual(app.read_back()["events"], 0)
        phases = audit.phases_for("c-stop")
        self.assertIn("intent", phases); self.assertIn("outcome", phases)
        digests = [r["digest"] for r in audit.records]; self.assertEqual(len(digests), len(set(digests)))
    def test_stop_mid_drag_releases_held(self):
        ctl, _m, _j = make_controller(); app = fixture_app()
        tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        def hook(ev):
            if ev.get("kind") == "button" and ev.get("pressed"): ctl.hard_stop(source="chord")
        tr.on_event = hook
        act = SeatActuator(tr, issue_token("s", "drive"), controller=ctl, displays=[MAIN])
        actions = [{"verb": "drag", "x1": 20, "y1": 120, "x2": 150, "y2": 140}]
        full = len(expand_actions(actions, [MAIN]))
        res = act.execute("c-drag", actions, verdict=allow("c-drag"))
        self.assertIn(res.outcome, ("neutralised", "injected_after_stop"))
        self.assertEqual(act.held, [])
        releases = [e for e in tr.sent if e.get("kind") == "button" and not e.get("pressed")]
        self.assertTrue(releases, tr.sent)
        self.assertLess(res.delivered, full)
        if res.outcome == "injected_after_stop": self.assertEqual(res.residual_ms, 0.0)
    def test_audit_fail_intent_aborts_zero_events(self):
        app = fixture_app(); tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        act = SeatActuator(tr, issue_token("s", "drive"), audit=InjectionAudit(fail_intent=True), displays=[MAIN])
        res = act.execute("c-audit", sequence(), verdict=allow("c-audit"))
        self.assertEqual(res.outcome, "cancelled"); self.assertEqual(res.reason, "aborted_audit")
        self.assertEqual(res.delivered, 0); self.assertEqual(app.read_back()["events"], 0); self.assertEqual(tr.sent, [])
    def test_resolver_fresh_coords_replace_stale(self):
        app = fixture_app(); tr = PortalRemoteDesktopTransport(FixtureBackend(app))
        fresh = [{"verb": "click", "x": 50, "y": 30}, {"verb": "type", "text": "hi"}]
        act = SeatActuator(tr, issue_token("s", "drive"), displays=[MAIN], resolver=lambda actions=None, **kw: fresh)
        stale = [{"verb": "click", "x": 700, "y": 500}]
        res = act.execute("c-res", stale, verdict={"verdict": "allow", "command_id": "c-res"})
        self.assertEqual(res.outcome, "executed", res.reason)
        self.assertEqual(app.read_back()["text"]["field"], "hi")
        act2 = SeatActuator(tr, issue_token("s", "drive"), displays=[MAIN], resolver=lambda actions=None, **kw: None)
        res2 = act2.execute("c-res2", stale, verdict={"verdict": "allow", "command_id": "c-res2"})
        self.assertEqual(res2.outcome, "cancelled"); self.assertEqual(res2.reason, "target_stale_at_injection")
    def test_fingerprint_helpers(self):
        d = [DisplayInfo("a", 0, 0, 100, 100, 1.0), DisplayInfo("b", 100, 0, 100, 100, 2.0)]
        fp = topology_fingerprint(d)
        self.assertEqual(fp, topology_fingerprint(list(reversed(d))))
        self.assertNotEqual(fp, topology_fingerprint([DisplayInfo("a", 0, 0, 100, 100, 1.5), d[1]]))
        self.assertEqual(d[1].to_physical(150, 10), (100.0, 20.0))
        blob = json.dumps({"command_id": "x", "actions": []}, sort_keys=True, default=str)
        self.assertEqual(payload_fingerprint("x", []), hashlib.sha256(blob.encode()).hexdigest())

if __name__ == "__main__": unittest.main()
