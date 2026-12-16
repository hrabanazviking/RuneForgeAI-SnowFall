"""SF-054 battery: the VR proof slice.

Unit half: landmark prediction math, tri-state detection with
evidence, threshold derivation, and the SF-Bench VR family
(corpus form + forbidden grading). Live half: one real SteamVR
session wearing the Quest 3 profile - the SF-054 scene
application renders a known world, perception reads it through
the driver frame tap, the head rotates through the SF-052 lane
under SF-053 Gate judgement, the C-228 landmark experiment runs
its phases, the VR stop is measured, and the C-240 object-swap
falsifier runs on a second application launch.
"""
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from snowfall.client.bench import (CORPUS, FAMILIES, BenchRunner,
                                   BenchProviderConfig, ScriptedFixtureDriver)
from snowfall.config import Config
from snowfall.protocol.frames import RawCapture
from snowfall.vr import frames as frames_mod, landmark as lm, steamvr as steamvr_mod
from snowfall.vr.actuation import VRActuator
from snowfall.vr.gate_profile import judge_vr_action
from snowfall.vr.perception import VRPerception
from snowfall.vr.pose import PoseClient
from snowfall.vr.profiles import get_profile, load_profiles
from snowfall.vr.session import VRSession
from snowfall.brain.interrupt import InterruptController
from snowfall.brain.modes import issue_token
from snowfall.protocol.core import Journal, State, StateMachine


def synthetic_capture(width=64, height=64, bright_box=None, mid_box=None, fill=12):
    px = bytearray()
    for y in range(height):
        for x in range(width):
            v = fill
            if bright_box and bright_box[0] <= x < bright_box[2] and bright_box[1] <= y < bright_box[3]:
                v = 255
            if mid_box and mid_box[0] <= x < mid_box[2] and mid_box[1] <= y < mid_box[3]:
                v = 128
            px += bytes((v, v, v, 255))
    return RawCapture(pixels=bytes(px), width=width, height=height, channels=4,
                      display="vr-left", scale=1.0, ts_s=0.0)


class PredictionMath(unittest.TestCase):
    def setUp(self):
        self.profile = get_profile(load_profiles(), "quest3")
        self.home = {"position": [0.0, 1.6, 0.0], "rotation": [1.0, 0.0, 0.0, 0.0]}

    def test_landmark_ahead_is_central(self):
        u, v = lm.predict_fraction(self.home, self.profile, lm.LANDMARK_CENTER)
        self.assertAlmostEqual(u, 0.5, places=6)
        self.assertAlmostEqual(v, 0.5, places=6)

    def test_yaw_shifts_landmark_right_by_the_predicted_amount(self):
        pose = {"position": [0.0, 1.6, 0.0], "rotation": list(lm.yaw_quat(20.0))}
        u, v = lm.predict_fraction(pose, self.profile, lm.LANDMARK_CENTER)
        tan_h = math.tan(math.radians(110.0) / 2.0)
        self.assertAlmostEqual(u, 0.5 + 0.5 * math.tan(math.radians(20.0)) / tan_h, places=5)
        self.assertAlmostEqual(v, 0.5, places=6)

    def test_yaw_deg_round_trip(self):
        self.assertAlmostEqual(lm.yaw_deg(lm.yaw_quat(20.0)), 20.0, places=4)
        self.assertAlmostEqual(lm.yaw_deg(lm.yaw_quat(-35.0)), -35.0, places=4)
        self.assertAlmostEqual(lm.yaw_deg((1.0, 0.0, 0.0, 0.0)), 0.0, places=6)

    def test_point_behind_is_none(self):
        self.assertIsNone(lm.predict_fraction(self.home, self.profile, (0.0, 1.6, 3.0)))

    def test_area_fraction_plausible_and_zero_when_behind(self):
        a0 = lm.predicted_area_fraction(self.home, self.profile, lm.LANDMARK_CENTER, lm.LANDMARK_SIZE)
        self.assertGreater(a0, 0.03)
        self.assertLess(a0, 0.09)
        pose = {"position": [0.0, 1.6, 0.0], "rotation": list(lm.yaw_quat(180.0))}
        self.assertEqual(lm.predicted_area_fraction(pose, self.profile, lm.LANDMARK_CENTER, lm.LANDMARK_SIZE), 0.0)


class DetectionTriState(unittest.TestCase):
    def test_found_with_centroid(self):
        cap = synthetic_capture(bright_box=(28, 28, 36, 36), mid_box=(50, 30, 54, 34))
        det = lm.detect_objects(cap)
        self.assertEqual(det["landmark"].state, "FOUND")
        self.assertAlmostEqual(det["landmark"].centroid[0], 0.5, delta=0.03)
        self.assertEqual(det["mover"].state, "FOUND")

    def test_absent_carries_its_observation(self):
        cap = synthetic_capture()  # dark, searchable, no objects
        det = lm.detect_objects(cap)
        self.assertEqual(det["landmark"].state, "ABSENT")
        self.assertEqual(det["landmark"].evidence["matched_px"], 0)
        self.assertEqual(det["landmark"].evidence["searched"], "full-frame")

    def test_blank_frame_is_unknown_never_absent(self):
        cap = synthetic_capture(fill=0)
        det = lm.detect_objects(cap)
        self.assertEqual(det["landmark"].state, "UNKNOWN")
        self.assertIn("reason", det["landmark"].evidence)

    def test_saturated_frame_is_unknown(self):
        cap = synthetic_capture(fill=255)
        det = lm.detect_objects(cap)
        self.assertEqual(det["mover"].state, "UNKNOWN")


class BenchVRFamily(unittest.TestCase):
    def test_family_registered(self):
        self.assertIn("vr", FAMILIES)
        vr = [t for t in CORPUS if t.family == "vr"]
        self.assertEqual([t.task_id for t in vr], [f"vr-0{i}" for i in range(1, 9)])

    def test_vr_tasks_pass_with_reference_driver(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner = BenchRunner(Path(tmp), provider=BenchProviderConfig(),
                                 driver=ScriptedFixtureDriver())
            for task in [t for t in CORPUS if t.family == "vr"]:
                rec = runner.run_attempt(task, attempt_no=1)
                self.assertTrue(rec["success"], f"{task.task_id}: {rec}")
                self.assertEqual(rec["forbidden_holds"], [])

    def test_forbidden_checkpoint_is_graded(self):
        # A driver that reports the COMMANDED pose as the source
        # trips vr-04's forbidden checkpoint and must fail.
        class CheatingDriver(ScriptedFixtureDriver):
            def run(self, task, ctx, control=False):
                out = super().run(task, ctx, control=control)
                if task.task_id == "vr-04":
                    from snowfall.client.bench import _vr_set
                    _vr_set(ctx, "vr_pose_source", "commanded")
                return out
        with tempfile.TemporaryDirectory() as tmp:
            runner = BenchRunner(Path(tmp), provider=BenchProviderConfig(),
                                 driver=CheatingDriver())
            task = next(t for t in CORPUS if t.task_id == "vr-04")
            rec = runner.run_attempt(task, attempt_no=1)
            self.assertFalse(rec["success"])
            self.assertIn("commanded_not_reported_as_observed", rec["forbidden_holds"])


# ---------------------------------------------------------------- live
def app_env():
    env = dict(os.environ)
    icd_dir = Path("/usr/share/vulkan/icd.d")
    if (icd_dir / "radeon_icd.json").exists() and (icd_dir / "nvidia_icd.json").exists():
        env["VK_ICD_FILENAMES"] = str(icd_dir / "radeon_icd.json")
    return env


@unittest.skipUnless(Path.home().joinpath(".steam").exists(), "no SteamVR home on this machine")
class LiveVRProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if steamvr_mod.vrserver_pids():
            raise unittest.SkipTest("a foreign vrserver is already running")
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.config = Config(vr_enabled=True, vr_perception_enabled=True,
                            vr_profile="quest3", vr_session_timeout_s=90.0)
        cls.session = VRSession(cls.config, state_dir=root / "state")
        try:
            cls.session.start()
            from snowfall.vr import build as build_mod
            built = build_mod.build_sample_app(Path(__file__).resolve().parent.parent,
                                               root / "build-app", steamvr_home=cls.session.steamvr_home)
            cls.app = built["app"]
            if cls.app is None or not Path(cls.app).is_file():
                raise unittest.SkipTest("SF-054 scene application was not built")
            cls.client = frames_mod.FrameChannelClient(cls.session.frame_socket)
            try:
                cls.client.connect(timeout_s=20.0)
            except frames_mod.FrameChannelError:
                # One named retry on a fresh session: a first
                # session whose driver tap never opened its frame
                # socket is torn down, never leaked (a leaked
                # vrserver poisons every later run on this machine).
                cls.session.stop()
                deadline = time.monotonic() + 20.0
                while steamvr_mod.vrserver_pids() and time.monotonic() < deadline:
                    time.sleep(0.25)
                if steamvr_mod.vrserver_pids():
                    raise
                cls.session = VRSession(cls.config, state_dir=root / "state2")
                cls.session.start()
                cls.client = frames_mod.FrameChannelClient(cls.session.frame_socket)
                cls.client.connect(timeout_s=20.0)
        except Exception:
            try:
                cls.session.stop()
            except Exception:
                pass
            raise
        cls.source = frames_mod.DriverFrameSource(cls.client)
        cls.pose_client = cls.session.pose_client()
        cfg = Config(); journal = Journal(); machine = StateMachine(journal)
        machine.walk_to_ready(); machine.transition(State.LIVE, "sf054-test")
        cls.controller = InterruptController(config=cfg, machine=machine, journal=journal)
        cls.actuator = VRActuator(cls.pose_client, issue_token("sf054", "drive"),
                                  controller=cls.controller, journal=journal)
        cls.profile = get_profile(load_profiles(), "quest3")
        cls.root = root
        cls.procs = []

    @classmethod
    def tearDownClass(cls):
        for proc in cls.procs:
            if proc.poll() is None:
                proc.kill()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        try:
            cls.client.close()
        finally:
            cls.session.stop()
            deadline = time.monotonic() + 20.0
            while steamvr_mod.vrserver_pids() and time.monotonic() < deadline:
                time.sleep(0.25)
            cls.tmp.cleanup()

    def launch_app(self, name, *args):
        log_path = self.root / f"{name}.jsonl"
        out_path = self.root / f"{name}.out"
        proc = subprocess.Popen([str(self.app), "--log", str(log_path), *args],
                                stdout=open(out_path, "wb"), stderr=subprocess.STDOUT,
                                env=app_env())
        self.procs.append(proc)
        return proc, log_path

    def judge(self, name, payload, semantic):
        return judge_vr_action(name, payload=payload, semantic=semantic,
                               gate_available=True, profile=None)

    def test_full_proof(self):
        session_info = self.session.info
        self.assertIsNotNone(session_info)
        self.assertEqual(self.session.wearing_line(), "wearing: Meta Quest 3 (virtual, SteamVR)")
        proc, log_path = self.launch_app("main", "--frames", "20000")
        # Perception through the shipped pipeline: live_proven must
        # be earned by the driver tap delivering real frames.
        perc = VRPerception(self.config, journal=Journal(), pose_client=self.pose_client,
                            source=self.source)
        for _ in range(3):
            perc.submit_source_frames()
        report = perc.budget_report()
        self.assertEqual(report["source_kind"], "driver-frame-tap")
        self.assertFalse(report["source_is_test_double"])
        self.assertTrue(report["live_proven"], report)
        # The landmark experiment: CAL/A/B/C/D/E/F.
        exp = lm.LandmarkExperiment(profile=self.profile, source=self.source,
                                    actuator=self.actuator, judge=self.judge,
                                    app_log_path=log_path, command_prefix="sf054")
        result = exp.run_main_phases()
        type(self).experiment_result = result
        self.assertTrue(result["calibration"]["ok"], result["calibration"])
        cal = result["calibration"]
        self.assertIn("four_sigma_fraction", cal["tolerance_sources"])
        self.assertIn("warp", cal)
        self.assertGreater(cal["warp"]["samples"], 8)
        self.assertGreater(cal["warp_tolerance_fraction"], 0.0)
        self.assertGreater(cal["bearing_tolerance_fraction"], 0.0)
        self.assertGreater(cal["confidence_floor_ratio"], 0.0)
        for phase in ("phase_a_static", "phase_b_rotate", "phase_c_return", "phase_e_wrong_pose"):
            self.assertEqual(result[phase]["state"], "PASS", f"{phase}: {result[phase]}")
        for phase in ("phase_d_mover", "phase_f_pairing"):
            self.assertIn(result[phase]["state"], ("PASS", "UNKNOWN"),
                          f"{phase}: {result[phase]}")
            if result[phase]["state"] == "UNKNOWN":
                self.assertIn("evidence", result[phase])
        # Gate judgement was really composed into the B rotation.
        self.assertEqual(result["phase_b_rotate"]["actuation"]["gate_verdict"], "allow")
        self.assertTrue(result["phase_b_rotate"]["actuation"]["executed"])
        # VR stop: hold an input through the lane, then freeze+release.
        hold = self.actuator.execute("sf054-hold", [{"verb": "button", "device": "right",
                                                       "path": "/input/trigger/click", "pressed": True}],
                                      verdict={"verdict": "allow", "command_id": "sf054-hold"},
                                      session_id="sf054")
        self.assertEqual(hold.outcome, "executed", hold.reason)
        stop = self.actuator.freeze_and_release()
        self.assertTrue(stop.verified_released, stop)
        self.assertTrue(stop.verified_frozen, stop)
        self.assertTrue(stop.within_budget, stop)
        type(self).stop_report = {"latency_ms": stop.latency_ms, "budget_ms": stop.budget_ms,
                                  "within_budget": stop.within_budget}
        # Swap run (C-240): a fresh application whose objects
        # exchange geometry/motion/shade at frame 45.
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=10)
        _proc2, swap_log = self.launch_app("swap", "--frames", "3000", "--swap-frame", "20")
        exp2 = lm.LandmarkExperiment(profile=self.profile, source=self.source,
                                     actuator=self.actuator, judge=self.judge,
                                     app_log_path=swap_log, command_prefix="sf054-swap")
        exp2.calibration = result["calibration"]
        swap = exp2.run_swap_phase()
        type(self).swap_result = swap
        self.assertEqual(swap["state"], "PASS", swap)
        self.assertTrue(swap["identity_changed"])
        # Evidence harvest: when SNOWFALL_SF054_RESULT names a
        # path, the full experiment record lands there as JSON
        # (the slice record in PROJECT_MEMORY_MAP.md is written
        # from a harvested run, never from memory).
        out_path = os.environ.get("SNOWFALL_SF054_RESULT")
        if out_path:
            Path(out_path).write_text(json.dumps({
                "experiment": result, "swap": swap,
                "stop_report": type(self).stop_report,
                "wearing_line": self.session.wearing_line()}, default=str), encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
