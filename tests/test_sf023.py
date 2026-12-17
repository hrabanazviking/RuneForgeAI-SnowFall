"""SF-023 acceptance battery: Background semantic > boxed > Drive last.
Real machinery: SF-017 tokens, SF-018 InterruptController, SF-021
SeatActuator on the fixture OS-boundary stream, SF-009 Gatekeeper
against a real local gate-protocol HTTP service. Fixture a11y/compositor
are OS-boundary doubles (SF-020 pattern); live Wayland proof still owed."""
import json, os, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.protocol.core import Journal, State, StateMachine
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.brain.interrupt import InterruptController
from snowfall.brain.modes import issue_token
from snowfall.client.injection import DisplayInfo, FixtureApplication, FixtureBackend, PortalRemoteDesktopTransport, SeatActuator
from snowfall.client.background import (BackgroundSession, BoxedEnvironment, DriveSession, FixtureA11yApp,
    TargetBinding, UserSeat, X11_EXPERIMENT_LABEL, x11_experiment_route)

MAIN = DisplayInfo("main", 0, 0, 800, 600, 1.0)

def editor_elements():
    return {"field": {"role": "text field", "actions": (), "editable": True},
            "save": {"role": "button", "actions": ("activate",), "editable": False},
            "volume": {"role": "slider", "actions": ("set_value",), "editable": False},
            "canvas": {"role": "canvas", "actions": (), "editable": False}}

def hg_result(v):
    dist = {o: 0.1 / 3 for o in ("allow", "confirm", "deny", "escalate") if o != v}; dist[v] = 0.9
    return {"value": v, "probability": 0.9, "distribution": dist, "accepted": True, "backend": "keyword", "model": "hg-t1-double", "latency_ms": 1.0, "metadata": {}}
def make_gate(decide="allow", judge="allow"):
    ledger=[]
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, o):
            b=json.dumps(o).encode(); self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self): self._send({"ok": True}) if self.path=="/health" else (self.send_response(404), self.end_headers())
        def do_POST(self):
            n=int(self.headers.get("Content-Length") or 0); rec=json.loads(self.rfile.read(n) or b"{}"); ledger.append((self.path, rec))
            if self.path=="/decide": self._send(hg_result(decide)); return
            self._send(hg_result(judge))
    srv=ThreadingHTTPServer(("127.0.0.1",0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ledger, f"http://127.0.0.1:{srv.server_address[1]}"

def bg_session(gatekeeper=None, boxed=None):
    app=FixtureA11yApp(elements=editor_elements()); seat=UserSeat(pointer=(500,400), focused="other-app", clipboard="user-data")
    b=TargetBinding(app.app_id, app.window_id, app.pid)
    return BackgroundSession(b, app, seat=seat, boxed=boxed, gatekeeper=gatekeeper), app, seat

def drive_stack(fire_at=None):
    cfg=Config(); journal=Journal(); machine=StateMachine(journal); machine.walk_to_ready(); machine.transition(State.LIVE,"test")
    ctl=InterruptController(config=cfg, machine=machine, journal=journal)
    app=FixtureApplication(elements={("main","field"):(10,10,300,60),("main","button"):(10,100,200,160)})
    tr=PortalRemoteDesktopTransport(FixtureBackend(app))
    act=SeatActuator(tr, issue_token("sess-d","drive"), controller=ctl, displays=[MAIN], journal=journal)
    seat=UserSeat(pointer=(500,400), focused="editor")
    if fire_at is not None:
        st={"n":0}
        def on_event(ev):
            st["n"]+=1
            if st["n"]==fire_at: ctl.hard_stop(source="pointer", reason="physical_interrupt")
        tr.on_event=on_event
    return DriveSession(act, app, seat, controller=ctl), app, ctl, seat

class SF023Semantic(unittest.TestCase):
    def test_semantic_task_user_pointer_unmoved_usable(self):
        s, app, seat = bg_session()
        before=seat.state()
        r1=s.run_step({"name":"type-title","element":"field","action":"set_text","arg":"hello snowfall"})
        seat.user_move(600,300)  # user keeps working in another app mid-task
        r2=s.run_step({"name":"save","element":"save","action":"activate"})
        self.assertTrue(r1["ok"], r1); self.assertTrue(r2["ok"], r2)
        self.assertEqual(app.read_back()["field"]["value"], "hello snowfall")
        # Background itself never moved pointer / stole focus / raised / used clipboard:
        self.assertEqual(seat.pointer, (600,300), "only the user's own move may change the pointer")
        self.assertEqual(seat.pointer_moves, [(600,300)])
        self.assertEqual(seat.focused, "other-app"); self.assertEqual(seat.clipboard, "user-data")
        self.assertEqual(seat.raise_events, []); self.assertEqual(seat.focus_events, [])
        self.assertEqual(r1["verification"]["kind"], "a11y_read_back"); self.assertTrue(r1["verification"]["verified"])
    def test_semantic_value_and_selection(self):
        s, app, seat = bg_session()
        self.assertTrue(s.run_step({"element":"volume","action":"set_value","arg":"7"})["ok"])
        self.assertTrue(s.run_step({"element":"field","action":"set_selection","arg":[0,5]})["ok"])
        self.assertEqual(app.read_back()["volume"]["value"], "7"); self.assertEqual(app.read_back()["field"]["selection"], [0,5])
    def test_kill_target_halts_no_retarget_to_lookalike(self):
        s, app, seat = bg_session()
        self.assertTrue(s.run_step({"element":"field","action":"set_text","arg":"x"})["ok"])
        app.kill()
        r=s.run_step({"element":"field","action":"set_text","arg":"y"})
        self.assertTrue(r["halted"], r); self.assertIn("target_exited", r["reason"]); self.assertIn("will not retarget", r["explanation"])
        lookalike=FixtureA11yApp(app_id=app.app_id, window_id=app.window_id, pid=app.pid, elements=editor_elements())
        s.app=lookalike; s.semantic.app=lookalike  # even if a lookalike appears, halted session stays halted
        r2=s.run_step({"element":"field","action":"set_text","arg":"z"})
        self.assertFalse(r2["ok"]); self.assertEqual(lookalike.read_back()["field"]["value"], "")
    def test_identity_mismatch_halts(self):
        s, app, seat = bg_session(); app.pid=9999
        r=s.run_step({"element":"field","action":"set_text","arg":"x"})
        self.assertTrue(r["halted"]); self.assertIn("identity_mismatch", r["reason"])

class SF023StopAndOffer(unittest.TestCase):
    def test_unperformable_step_stops_with_guide_and_promotion_offer(self):
        s, app, seat = bg_session()
        r=s.run_step({"name":"draw","element":"canvas","action":"drag_canvas","guide":"drag the canvas stroke by hand"})
        self.assertTrue(r["stopped"], r); self.assertFalse(r["ok"])
        self.assertIn("no Background tier", r["explanation"]); self.assertIn("drag the canvas", r["offer"]["guide"])
        self.assertFalse(r["offer"]["promotion"]["self_promotion"])
        self.assertEqual(app.calls, [])
    def test_declining_promotion_ends_step_nothing_more(self):
        s, app, seat = bg_session()
        s.run_step({"name":"draw","element":"canvas","action":"drag_canvas"})
        d, dapp, ctl, dseat = drive_stack()
        r=s.promote_one_step({"name":"draw","actions":[{"verb":"click","x":50,"y":30}]}, d, user_confirmed=False)
        self.assertFalse(r["executed"]); self.assertEqual(dapp.read_back()["count"], 0)
    def test_promotion_requires_gate_and_naming(self):
        s, app, seat = bg_session(gatekeeper=None)
        d, *_ = drive_stack()
        r=s.promote_one_step({"name":"draw","actions":[]}, d, user_confirmed=True, confirmation="drive")
        self.assertEqual(r["reason"], "gate_unreachable_fail_closed")
        r2=s.promote_one_step({"name":"draw","actions":[]}, d, user_confirmed=True, confirmation="yes")
        self.assertEqual(r2["reason"], "confirmation_must_name_drive")
    def test_promotion_through_gate_executes_one_step_and_logs_route_change(self):
        srv, ledger, url = make_gate(decide="allow")
        try:
            gk=Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=Journal())
            s, app, seat = bg_session(gatekeeper=gk)
            d, dapp, ctl, dseat = drive_stack()
            step={"name":"click-field","actions":[{"verb":"click","x":50,"y":30}]}
            r=s.promote_one_step(step, d, user_confirmed=True, confirmation={"confirmed_mode":"drive","explicit":True})
            self.assertTrue(r["ok"], r); self.assertEqual(r["route"], "seat")
            self.assertTrue(any(p=="/decide" and (rec.get("state") or {}).get("kind")=="one_step_promotion" for p,rec in ledger), ledger)  # HG-T1: kind travels inside state
            entry=[e for e in s.log.entries if e["step"]=="click-field"][0]
            self.assertTrue(entry["route_changed"]); self.assertEqual(entry["planned_route"], "semantic"); self.assertEqual(entry["route"], "seat")
        finally: srv.shutdown()
    def test_x11_route_experiment_only_never_default(self):
        r=x11_experiment_route(); self.assertFalse(r["ok"]); self.assertEqual(r["label"], X11_EXPERIMENT_LABEL)

class SF023Boxed(unittest.TestCase):
    def test_boxed_task_own_clipboard_separate_from_user(self):
        box=BoxedEnvironment()
        elems=editor_elements(); elems["boxfield"]={"role": "text field", "actions": (), "editable": True}
        box.launch(lambda profile: FixtureA11yApp(app_id="org.fixture.Editor", window_id="win-box", pid=7777, elements=elems, profile=profile))
        s, app, seat = bg_session(boxed=box)
        # boxfield exists only inside the box: semantic tier cannot perform it, boxed tier can (tier order proven)
        r=s.run_step({"name":"boxed-type","element":"boxfield","action":"set_text","arg":"boxed text","boxable":True,"clipboard":"boxed-clip"}, planned_route="boxed")
        self.assertTrue(r["ok"], r); self.assertEqual(r["route"], "boxed")
        self.assertEqual(box.clipboard, "boxed-clip"); self.assertEqual(seat.clipboard, "user-data")
        self.assertNotEqual(box.bus, "user-bus"); self.assertTrue(box.profile.startswith("boxed-profile"))
        self.assertEqual(box.app.read_back()["boxfield"]["value"], "boxed text")
        self.assertGreaterEqual(len(box.viewer_frames), 1, "boxed session must be watchable in a viewer")
    def test_boxed_is_new_instance_separate_profile(self):
        box=BoxedEnvironment(); inst=box.launch(lambda profile: FixtureA11yApp(pid=7777, elements=editor_elements(), profile=profile))
        self.assertEqual(inst.profile, box.profile); self.assertIs(box.app, inst)

class SF023Drive(unittest.TestCase):
    def test_drive_completes_with_every_step_verified(self):
        d, app, ctl, seat = drive_stack()
        r1=d.run_step({"name":"click-field","actions":[{"verb":"click","x":50,"y":30}]})
        r2=d.run_step({"name":"type","actions":[{"verb":"type","text":"drive text"}]})
        self.assertTrue(r1["ok"], r1); self.assertTrue(r2["ok"], r2)
        self.assertEqual(app.read_back()["text"].get("field"), "drive text")
        self.assertEqual(len(d.log.entries), 2)
        for e in d.log.entries: self.assertTrue(e["verification"]["verified"], e); self.assertEqual(e["route"], "seat"); self.assertEqual(e["mode"], "drive")
    def test_drive_interrupt_mid_step_pauses_within_step(self):
        d, app, ctl, seat = drive_stack(fire_at=3)
        before=(seat.pointer, seat.focused)
        r=d.run_step({"name":"long","actions":[{"verb":"click","x":50,"y":30},{"verb":"drag","x1":20,"y1":120,"x2":200,"y2":180,"steps":12},{"verb":"type","text":"must-not-finish"}]})
        self.assertTrue(r["paused"], r); self.assertTrue(d.paused)
        self.assertEqual((r["pointer"], r["focused"]), before, "pointer/focus left where they were (no return requested)")
        self.assertNotEqual(app.read_back()["text"].get("field",""), "must-not-finish")
    def test_drive_pointer_return_option(self):
        d, app, ctl, seat = drive_stack(); d.return_pointer=True; d.pre_pointer=(500,400)
        r=d.run_step({"name":"click","actions":[{"verb":"click","x":50,"y":30}]})
        self.assertTrue(r["ok"], r); fin=d.finish()
        self.assertEqual(fin["pointer"], (500,400)); self.assertTrue(fin["returned_pointer"])
    def test_drive_sensitive_step_needs_gate_confirmation(self):
        srv, ledger, url = make_gate(judge="confirm")
        try:
            gk=Gatekeeper(HugrGateClient(url, timeout_s=2.0), journal=Journal())
            d, app, ctl, seat = drive_stack(); d.gatekeeper=gk
            r=d.run_step({"name":"send","sensitive":True,"verb":"type","payload":{"text":"hi"},"actions":[{"verb":"type","text":"hi"}]})
            self.assertFalse(r["ok"]); self.assertEqual(r["reason"], "gate_confirmation_pending"); self.assertEqual(app.read_back()["count"], 0)
        finally: srv.shutdown()

class SF023Log(unittest.TestCase):
    def test_log_records_mode_target_route_verification(self):
        s, app, seat = bg_session()
        s.run_step({"name":"a","element":"field","action":"insert_text","arg":"hi"})
        s.run_step({"name":"b","element":"canvas","action":"drag_canvas"})
        e0, e1 = s.log.entries
        self.assertEqual(e0["mode"], "background"); self.assertEqual(e0["target"]["app_id"], app.app_id); self.assertEqual(e0["route"], "semantic"); self.assertFalse(e0["route_changed"])
        self.assertEqual(e0["verification"]["kind"], "a11y_read_back")
        self.assertEqual(e1["route"], "none"); self.assertIn("offer", e1["verification"])

if __name__ == "__main__": unittest.main()
