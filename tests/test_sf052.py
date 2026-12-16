"""SF-052 battery: VR actuation (Wave 9, VR pack).
Acceptance (docs/ROADMAP.md SF-052 + docs/VR-DESIGN.md):
- Head/controller pose + button/axis injection through the SF-021
  ten-gate lane (verdict, binding, approval expiry, payload hash,
  mode token, temporal, spatial, semantic, predicate requirements,
  stop_epoch LAST, re-sampled before every event - SF-018).
- Commanded != observed: executed commands are verified by reading
  the served state back through the SF-051 path (get_pose /
  get_input); a mismatch is verification_failed, never success.
- Stop in VR: freeze at the last SERVED pose + release every
  controller input, latency measured against the budget fixed in
  config before measurement (default 100 ms).
- Invalid poses/inputs are refused, never clamped or coerced.
FakeControlServer is a real Unix-socket server speaking the driver's
control protocol (same wire, test-side implementation, as SF-051).
Live tests drive the REAL driver under a real vrserver.
HONESTY: application-side consumption of the driven OpenVR input
components is NOT proven here (no app has rendered/run yet - SF-054);
what is proven live is pose+input state served by the real driver
and read back through its own control channel.
"""
import json, os, socket, sys, tempfile, threading, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from snowfall.brain.interrupt import InterruptController
from snowfall.brain.modes import issue_token
from snowfall.client.injection import InjectionAudit, payload_fingerprint
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal, State, StateMachine
from snowfall.vr import steamvr as steamvr_mod
from snowfall.vr.actuation import VRActuator, expand_vr_actions
from snowfall.vr.pose import Pose, PoseClient, PoseError
from snowfall.vr.session import VRSession

REPO = Path(__file__).resolve().parent.parent
STEAMVR_HOME = steamvr_mod.find_steamvr_home()


class FakeControlServer:
    def __init__(self, path):
        self.path = str(path); self.poses = {}; self.inputs = {"left": {"bools": {}, "scalars": {}, "updates": 0}, "right": {"bools": {}, "scalars": {}, "updates": 0}}
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.bind(self.path); self._sock.listen(4); self._stop = False
        self._thread = threading.Thread(target=self._run, daemon=True); self._thread.start()
    def _run(self):
        self._sock.settimeout(0.2)
        while not self._stop:
            try: conn, _ = self._sock.accept()
            except socket.timeout: continue
            except OSError: break
            with conn:
                buf = b""
                while True:
                    try: chunk = conn.recv(4096)
                    except OSError: break
                    if not chunk: break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        if line.strip(): conn.sendall((json.dumps(self._handle(json.loads(line))) + "\n").encode())
    def _handle(self, req):
        cmd = req.get("cmd")
        if cmd == "ping": return {"ok": True, "reply": "pong", "profile": "quest3"}
        if cmd == "set_pose": self.poses[req["device"]] = (req["position"], req["rotation"]); return {"ok": True}
        if cmd == "get_pose":
            d = req["device"]
            if d in self.poses: pos, rot = self.poses[d]; return {"ok": True, "device": d, "valid": True, "position": pos, "rotation": rot}
            return {"ok": True, "device": d, "valid": False, "position": [0.0, 0.0, 0.0], "rotation": [1.0, 0.0, 0.0, 0.0]}
        if cmd == "set_input":
            st = self.inputs[req["device"]]; st["updates"] += 1
            if req["kind"] == "bool": st["bools"][req["path"]] = bool(req["value"])
            else: st["scalars"][req["path"]] = float(req["value"])
            return {"ok": True}
        if cmd == "get_input":
            st = self.inputs[req["device"]]
            return {"ok": True, "device": req["device"], "bools": dict(st["bools"]), "scalars": dict(st["scalars"]), "updates": st["updates"]}
        if cmd == "release_inputs":
            released = []
            for d in (("left", "right") if req["device"] == "all" else (req["device"],)):
                st = self.inputs[d]
                for k, v in st["bools"].items():
                    if v: released.append(f"{d}:{k}"); st["bools"][k] = False; st["updates"] += 1
                for k, v in st["scalars"].items():
                    if v != 0.0: released.append(f"{d}:{k}"); st["scalars"][k] = 0.0; st["updates"] += 1
            return {"ok": True, "released": released}
        if cmd == "get_telemetry": return {"ok": True, "pose_serves": 1, "pose_requests": 1, "uptime_s": 1.0, "started_mono_s": 1.0}
        return {"ok": False, "error": "unknown cmd"}
    def close(self):
        self._stop = True
        try: self._sock.close()
        except OSError: pass


def make_controller():
    cfg = Config(); journal = Journal(); machine = StateMachine(journal)
    machine.walk_to_ready(); machine.transition(State.LIVE, "test")
    return InterruptController(config=cfg, machine=machine, journal=journal), journal

def allow(cid, **kw):
    v = {"verdict": "allow", "command_id": cid}; v.update(kw); return v

POSE_ACT = [{"verb": "pose", "device": "hmd", "position": [0.35, 1.42, -0.25], "rotation": [0.9238795325, 0.0, 0.3826834324, 0.0]},
            {"verb": "pose", "device": "left", "position": [-0.2, 1.2, -0.4], "rotation": [1.0, 0.0, 0.0, 0.0]},
            {"verb": "button", "device": "left", "path": "/input/trigger/click", "pressed": True},
            {"verb": "axis", "device": "left", "path": "/input/trigger/value", "value": 0.75},
            {"verb": "axis", "device": "right", "path": "/input/thumbstick/x", "value": -0.5}]


class ActuationFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.server = FakeControlServer(Path(self.tmp.name) / "fake.sock"); self.addCleanup(self.server.close)
        self.client = PoseClient(Path(self.tmp.name) / "fake.sock"); self.client.connect(); self.addCleanup(self.client.close)
        self.ctl, self.journal = make_controller()
        self.audit = InjectionAudit()
        self.act = VRActuator(self.client, issue_token("sess-1", "drive"), controller=self.ctl,
                              audit=self.audit, journal=self.journal)
    def test_executed_and_verified_by_readback(self):
        res = self.act.execute("vr-1", POSE_ACT, verdict=allow("vr-1"), session_id="sess-1")
        self.assertEqual(res.outcome, "executed", res.reason)
        self.assertEqual(res.gates_passed, list(VRActuator.GATES))
        self.assertEqual(res.delivered, len(POSE_ACT))
        got = self.client.get_pose("hmd"); self.assertTrue(got["valid"]); self.assertEqual(got["pose"].position, (0.35, 1.42, -0.25))
        inp = self.client.get_input("left")
        self.assertTrue(inp["bools"]["/input/trigger/click"]); self.assertEqual(inp["scalars"]["/input/trigger/value"], 0.75)
        self.assertIsNotNone(res.read_back)
        self.assertEqual(self.audit.phases_for("vr-1"), ["intent", "outcome"])
    def test_no_verdict_no_motion(self):
        res = self.act.execute("vr-2", POSE_ACT, verdict=None)
        self.assertEqual((res.outcome, res.reason), ("cancelled", "verdict_missing"))
        self.assertFalse(self.client.get_pose("hmd")["valid"])
        res2 = self.act.execute("vr-2b", POSE_ACT, verdict={"verdict": "deny", "command_id": "vr-2b"})
        self.assertEqual(res2.outcome, "cancelled"); self.assertIn("verdict_not_allow", res2.reason)
        self.assertFalse(self.client.get_pose("hmd")["valid"])
    def test_binding_and_payload_hash(self):
        res = self.act.execute("vr-3", POSE_ACT, verdict=allow("other"))
        self.assertEqual(res.reason, "binding_command_mismatch")
        fp = payload_fingerprint("vr-3b", [{"verb": "pose", "device": "hmd", "position": [9, 9, 9], "rotation": [1, 0, 0, 0]}])
        res2 = self.act.execute("vr-3b", POSE_ACT, verdict=allow("vr-3b", payload_fingerprint=fp))
        self.assertEqual(res2.reason, "payload_hash_mismatch")
        self.assertFalse(self.client.get_pose("hmd")["valid"])
    def test_expired_approval_refused(self):
        res = self.act.execute("vr-4", POSE_ACT, verdict=allow("vr-4", expires_mono=time.monotonic() - 1.0))
        self.assertEqual(res.reason, "approval_expired"); self.assertFalse(self.client.get_pose("hmd")["valid"])
    def test_mode_token_gate(self):
        act = VRActuator(self.client, issue_token("sess-1", "guide"), controller=self.ctl)
        res = act.execute("vr-5", POSE_ACT, verdict=allow("vr-5"))
        self.assertEqual(res.reason, "mode_token_holds_no_seat_actuator")
        self.assertFalse(self.client.get_pose("hmd")["valid"])
    def test_temporal_and_semantic_and_predicate_gates(self):
        act = VRActuator(self.client, issue_token("sess-1", "drive"), controller=self.ctl, freshness_window_ms=50.0)
        res = act.execute("vr-6", POSE_ACT, verdict=allow("vr-6"), base_ts=time.monotonic() - 5.0)
        self.assertEqual(res.reason, "temporal_freshness_expired")
        act2 = VRActuator(self.client, issue_token("sess-1", "drive"), controller=self.ctl, predicate=lambda **kw: "FAIL")
        self.assertEqual(act2.execute("vr-6b", POSE_ACT, verdict=allow("vr-6b")).reason, "semantic_predicate_fail")
        act3 = VRActuator(self.client, issue_token("sess-1", "drive"), controller=self.ctl, predicate_requirements=["target_present"])
        self.assertEqual(act3.execute("vr-6c", POSE_ACT, verdict=allow("vr-6c")).reason, "predicate_requirements_unmet:no_predicate")
    def test_spatial_refusals_never_clamped(self):
        bad = [[{"verb": "axis", "device": "left", "path": "/input/trigger/value", "value": 1.5}],
               [{"verb": "axis", "device": "left", "path": "/input/thumbstick/x", "value": -2.0}],
               [{"verb": "button", "device": "left", "path": "/input/trigger/value", "pressed": True}],
               [{"verb": "button", "device": "hmd", "path": "/input/a/click", "pressed": True}],
               [{"verb": "pose", "device": "hmd", "position": [0, 0, 0], "rotation": [0, 0, 0, 0]}],
               [{"verb": "teleport", "device": "hmd"}]]
        for i, acts in enumerate(bad):
            res = self.act.execute(f"vr-7-{i}", acts, verdict=allow(f"vr-7-{i}"))
            self.assertEqual(res.outcome, "cancelled", acts); self.assertTrue(res.reason.startswith("spatial:"), res.reason)
        self.assertFalse(self.client.get_pose("hmd")["valid"])
        with self.assertRaises(ValueError): self.client.set_input("left", "/input/trigger/value", 2.0)
        with self.assertRaises(ValueError): self.client.set_input("left", "/input/a/click", 1)
    def test_stop_epoch_at_gate_and_mid_batch(self):
        self.ctl.hard_stop()
        res = self.act.execute("vr-8", POSE_ACT, verdict=allow("vr-8"))
        self.assertEqual(res.reason, "stopped_at_gate"); self.assertFalse(self.client.get_pose("hmd")["valid"])
    def test_mid_batch_stop_neutralises_and_releases(self):
        ctl, journal = make_controller()
        orig = self.client.set_input
        def bump(device, path, value):
            r = orig(device, path, value); ctl.hard_stop(); return r
        self.client.set_input = bump
        act = VRActuator(self.client, issue_token("sess-1", "drive"), controller=ctl, journal=journal)
        res = act.execute("vr-9", POSE_ACT, verdict=allow("vr-9"))
        self.assertEqual(res.outcome, "neutralised", res.reason)
        self.assertIn("left:/input/trigger/click", res.released)
        inp = self.client.get_input("left")
        self.assertFalse(inp["bools"].get("/input/trigger/click", False))
        self.assertEqual(inp["scalars"].get("/input/trigger/value", 0.0), 0.0)
    def test_freeze_and_release_measured(self):
        res = self.act.execute("vr-10", POSE_ACT, verdict=allow("vr-10"))
        self.assertEqual(res.outcome, "executed", res.reason)
        rep = self.act.freeze_and_release()
        self.assertLessEqual(rep.latency_ms, rep.budget_ms, rep.to_record())
        self.assertTrue(rep.within_budget); self.assertTrue(rep.verified_released); self.assertTrue(rep.verified_frozen)
        self.assertEqual(rep.frozen_poses["hmd"].position, (0.35, 1.42, -0.25))
        inp = self.client.get_input("left"); self.assertFalse(any(inp["bools"].values())); self.assertTrue(all(v == 0.0 for v in inp["scalars"].values()))
        refused = self.act.execute("vr-10b", POSE_ACT, verdict=allow("vr-10b"))
        self.assertEqual(refused.reason, "frozen:vr_stop")
        self.act.resume()
        self.assertEqual(self.act.execute("vr-10c", POSE_ACT, verdict=allow("vr-10c")).outcome, "executed")
    def test_disabled_actuator_refuses(self):
        act = VRActuator(self.client, issue_token("sess-1", "drive"), controller=self.ctl, enabled=False)
        self.assertEqual(act.execute("vr-11", POSE_ACT, verdict=allow("vr-11")).reason, "vr_actuation_disabled")
    def test_expand_and_quaternion_sign_readback(self):
        ev = expand_vr_actions([{"verb": "pose", "device": "hmd", "position": [0, 1.6, 0], "rotation": [-1.0, 0, 0, 0]}])
        self.assertEqual(ev[0]["pose"].rotation, (-1.0, 0.0, 0.0, 0.0))
        res = self.act.execute("vr-12", [{"verb": "pose", "device": "hmd", "position": [0, 1.6, 0], "rotation": [-1.0, 0, 0, 0]}], verdict=allow("vr-12"))
        self.assertEqual(res.outcome, "executed", res.reason)  # -q == q rotation, read-back up to sign


class ActuationConfigTests(unittest.TestCase):
    def test_config_defaults_and_fail_closed(self):
        cfg = load_config(REPO / "config.example.toml")
        self.assertFalse(cfg.vr_actuation_enabled); self.assertEqual(cfg.vr_actuation_stop_budget_ms, 100.0); self.assertEqual(cfg.vr_actuation_freshness_window_ms, 0.0)
        with tempfile.TemporaryDirectory() as tmp:
            for body in ('[vr]\nactuation_stop_budget_ms = 0.5\n', '[vr]\nactuation_freshness_window_ms = -1.0\n'):
                path = Path(tmp) / "c.toml"; path.write_text(body, encoding="utf-8")
                with self.assertRaises(ValueError, msg=body): load_config(path)
            path = Path(tmp) / "c.toml"; path.write_text('[vr]\nactuation_enabled = true\nactuation_stop_budget_ms = 250.0\n', encoding="utf-8")
            cfg2 = load_config(path); self.assertTrue(cfg2.vr_actuation_enabled); self.assertEqual(cfg2.vr_actuation_stop_budget_ms, 250.0)
    def test_from_config(self):
        cfg = Config(vr_enabled=True, vr_actuation_enabled=True, vr_actuation_stop_budget_ms=250.0)
        act = VRActuator.from_config(cfg, object(), issue_token("s", "drive"))
        self.assertTrue(act.enabled); self.assertEqual(act.stop_budget_ms, 250.0); self.assertIsNone(act.freshness_window_ms)


@unittest.skipIf(STEAMVR_HOME is None, "no SteamVR install on this machine")
class LiveActuationTests(unittest.TestCase):
    def test_live_actuation_against_real_driver(self):
        if steamvr_mod.vrserver_pids(): self.skipTest("a foreign vrserver is already running")
        with tempfile.TemporaryDirectory() as tmp:
            session = VRSession(Config(vr_enabled=True, vr_profile="quest3", vr_session_timeout_s=60.0), state_dir=Path(tmp) / "state")
            ctl, journal = make_controller()
            try:
                session.start(); client = session.pose_client()
                act = VRActuator(client, issue_token("live-1", "drive"), controller=ctl, journal=journal)
                res = act.execute("live-vr-1", POSE_ACT, verdict=allow("live-vr-1"), session_id="live-1")
                self.assertEqual(res.outcome, "executed", res.reason)
                got = client.get_pose("left"); self.assertTrue(got["valid"]); self.assertEqual(got["pose"].position, (-0.2, 1.2, -0.4))
                inp = client.get_input("left"); self.assertTrue(inp["bools"]["/input/trigger/click"]); self.assertEqual(inp["scalars"]["/input/trigger/value"], 0.75)
                rep = act.freeze_and_release()
                self.assertTrue(rep.verified_released, rep.to_record()); self.assertTrue(rep.verified_frozen, rep.to_record())
                self.assertTrue(rep.within_budget, rep.to_record())
                inp2 = client.get_input("right"); self.assertTrue(all(v == 0.0 for v in inp2["scalars"].values()))
            finally:
                session.stop()
            self.assertEqual(steamvr_mod.vrserver_pids(), [])
            self.assertFalse(steamvr_mod.is_driver_registered(session.driver_dir))


if __name__ == "__main__":
    unittest.main()
