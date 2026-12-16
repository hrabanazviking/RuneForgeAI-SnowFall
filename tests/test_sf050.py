"""SF-050 battery: SteamVR driver harness (Wave 9, VR pack).
Acceptance (docs/ROADMAP.md SF-050 + docs/VR-DESIGN.md):
- The native driver builds and a real vrserver loads it; an OpenVR
  probe connects and finds the HMD.
- Identity: the probe reads back model, manufacturer, serial,
  tracking system, display frequency, and controller input type
  matching the chosen profile field for field (Quest 3 in depth;
  the Index profile round-trips too). The recommended render target
  is the profile's per-eye size as SteamVR presents it: SteamVR
  scales it by the machine's recorded GpuSpeed render-target scale
  (an area scale - the linear factor is its square root, with
  SteamVR's own rounding), so the battery computes the expectation
  from the recorded scale and allows SteamVR's rounding (<= 8 px).
  With no GpuSpeed record the expectation is the profile size exact.
- Pose round-trip: a head pose set through the driver's control
  channel is the pose the probe reads back from SteamVR.
- Lifecycle: start/stop/restart clean, driver unregistered and no
  orphan vrserver after teardown; a killed vrserver is recovered as
  a NEW linked session with the crash recorded and the last pose
  re-sent (the SF-047 pattern).
- Pack-absent: disabled or no SteamVR -> no VR surface, no error;
  the desktop product is unaffected (the full suite staying green
  is the other half of that proof).
Live tests run against the real SteamVR install on this machine and
skip only when SteamVR is genuinely absent.
"""
import json, math, os, signal, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from snowfall.config import Config, load_config
from snowfall.vr import steamvr as steamvr_mod
from snowfall.vr.build import assemble_driver_dir, build_driver
from snowfall.vr.pose import Pose
from snowfall.vr.profiles import (DEFAULT_PROFILES, get_profile,
                                  load_profiles)
from snowfall.vr.session import VRSession, VRSessionError

REPO = Path(__file__).resolve().parent.parent
STEAMVR_HOME = steamvr_mod.find_steamvr_home()


def expected_render_target(profile):
    scale = steamvr_mod.gpu_render_target_scale()
    if not scale:
        return (profile.render_width, profile.render_height), 0
    linear = math.sqrt(scale)
    return ((round(profile.render_width * linear),
             round(profile.render_height * linear)), 8)


def assert_identity(case, report, profile):
    case.assertTrue(report["hmd_found"], report)
    case.assertEqual(report["model"], profile.model)
    case.assertEqual(report["manufacturer"], profile.manufacturer)
    case.assertEqual(report["serial"], profile.serial_number)
    case.assertEqual(report["tracking_system"], profile.tracking_system)
    case.assertAlmostEqual(report["display_frequency"], profile.display_frequency, places=2)
    (exp_w, exp_h), tol = expected_render_target(profile)
    got_w, got_h = report["render_target"]
    case.assertLessEqual(abs(got_w - exp_w), tol, f"render width {got_w} vs expected {exp_w}")
    case.assertLessEqual(abs(got_h - exp_h), tol, f"render height {got_h} vs expected {exp_h}")
    controllers = report["controllers"]
    case.assertEqual(len(controllers), 2, controllers)
    case.assertEqual({c["role"] for c in controllers}, {1, 2})
    for c in controllers:
        case.assertEqual(c["controller_type"], profile.controller_type)
        case.assertEqual(c["model"], profile.model)
        case.assertTrue(c["serial"].startswith(profile.serial_number + "-"), c)
        case.assertTrue(c["input_profile"].endswith(profile.input_profile_filename), c)


def assert_pose_close(case, report_pose, pose, tol=0.01):
    case.assertTrue(report_pose["valid"], report_pose)
    for got, want in zip(report_pose["position"], pose.position):
        case.assertAlmostEqual(got, want, delta=tol)
    dot = abs(sum(g * w for g, w in zip(report_pose["rotation"], pose.rotation)))
    case.assertGreater(dot, 1.0 - tol)


class ProfileLibraryTests(unittest.TestCase):
    def test_delivered_library_specs(self):
        lib = load_profiles()
        self.assertEqual(sorted(lib), ["index", "pico4", "quest3", "quest3s", "vive"])
        q3 = lib["quest3"]
        self.assertEqual((q3.model, q3.manufacturer), ("Meta Quest 3", "Oculus"))
        self.assertEqual((q3.render_width, q3.render_height), (2064, 2208))
        self.assertEqual(q3.display_frequency, 90.0)
        self.assertEqual(q3.display_frequencies, (72.0, 90.0, 120.0))
        self.assertEqual(q3.controller_type, "oculus_touch")
        idx = lib["index"]
        self.assertEqual((idx.render_width, idx.render_height), (1440, 1600))
        self.assertEqual(idx.display_frequencies, (80.0, 90.0, 120.0, 144.0))
        self.assertEqual(idx.controller_type, "knuckles")

    def test_example_toml_library_matches_code_library(self):
        cfg = load_config(REPO / "config.example.toml")
        lib = load_profiles(cfg.vr_profiles)
        for key, raw in DEFAULT_PROFILES.items():
            profile = lib[key]
            for field_name, want in raw.items():
                got = getattr(profile, field_name)
                self.assertEqual(got, tuple(want) if field_name == "display_frequencies" else want,
                                 f"{key}.{field_name}")

    def test_malformed_profiles_fail_closed(self):
        with self.assertRaises(ValueError):
            load_profiles({"bad": {"model": "X"}})
        bad = dict(DEFAULT_PROFILES["quest3"])
        bad["display_frequency"] = 60.0
        with self.assertRaises(ValueError):
            load_profiles({"quest3": bad})
        with self.assertRaises(ValueError):
            get_profile(load_profiles(), "nope")

    def test_config_unknown_profile_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text('[vr]\nprofile = "nope"\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(path)


class BuildTests(unittest.TestCase):
    def test_driver_builds_and_assembles(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = build_driver(REPO, Path(tmp) / "build", steamvr_home=STEAMVR_HOME)
            self.assertTrue(built["library"].is_file())
            if STEAMVR_HOME is not None:
                self.assertIsNotNone(built["probe"])
            profile = load_profiles()["quest3"]
            dest = assemble_driver_dir(REPO, built["library"], Path(tmp) / "driver",
                                       profile, control_socket="/tmp/x.sock")
            manifest = json.loads((dest / "driver.vrdrivermanifest").read_text())
            self.assertEqual(manifest["name"], "snowfall_vr")
            self.assertTrue((dest / "bin" / "linux64" / "driver_snowfall_vr.so").is_file())
            settings = json.loads((dest / "resources" / "settings" / "default.vrsettings").read_text())
            section = settings["driver_snowfall_vr"]
            self.assertEqual(section["modelNumber"], "Meta Quest 3")
            self.assertEqual(section["renderWidth"], 2064)
            self.assertEqual(section["controlSocket"], "/tmp/x.sock")
            input_profile = json.loads((dest / "resources" / "input" / "oculus_touch_profile.json").read_text())
            self.assertEqual(input_profile["controller_type"], "oculus_touch")


def wait_for_vrserver_drain(timeout_s=20.0):
    """Poll until no vrserver process remains, or the timeout
    expires. Returns True when drained. A just-stopped session's
    vrserver can take seconds to finish exiting (it reaps its own
    children first); an instantaneous pids()==[] assertion races
    that drain and flakes under load (the audit-fix wave's
    hand-off, folded into SF-051)."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if not steamvr_mod.vrserver_pids():
            return True
        time.sleep(0.25)
    return not steamvr_mod.vrserver_pids()


class PackAbsentTests(unittest.TestCase):
    def test_disabled_pack_has_no_surface(self):
        session = VRSession(Config(vr_enabled=False))
        usable, reason = session.available()
        self.assertFalse(usable)
        self.assertIn("disabled", reason)
        with self.assertRaises(VRSessionError):
            session.start()
        self.assertTrue(wait_for_vrserver_drain(),
                        "vrserver still running 20 s after a refused start (drain timeout)")

    def test_missing_steamvr_has_no_surface(self):
        session = VRSession(Config(vr_enabled=True, vr_steamvr_home="/nonexistent-snowfall-vr"))
        usable, reason = session.available()
        self.assertFalse(usable)
        self.assertIn("no SteamVR", reason)
        with self.assertRaises(VRSessionError):
            session.start()
        self.assertTrue(wait_for_vrserver_drain(),
                        "vrserver still running 20 s after a refused start (drain timeout)")

    def test_default_config_has_pack_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(Path(tmp) / "absent.toml")
        self.assertFalse(cfg.vr_enabled)
        self.assertEqual(cfg.vr_profile, "quest3")


@unittest.skipIf(STEAMVR_HOME is None, "no SteamVR install on this machine")
class LiveQuest3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if steamvr_mod.vrserver_pids():
            raise unittest.SkipTest("a foreign vrserver is already running")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.state = Path(cls.tmp.name) / "state"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def make_session(self):
        return VRSession(Config(vr_enabled=True, vr_profile="quest3",
                                vr_session_timeout_s=60.0), state_dir=self.state)

    def assert_clean_teardown(self, session):
        self.assertTrue(wait_for_vrserver_drain(),
                        "vrserver still running 20 s after session stop (drain timeout)")
        self.assertFalse(steamvr_mod.is_driver_registered(session.driver_dir))

    def test_identity_pose_lifecycle_restart(self):
        session = self.make_session()
        profile = load_profiles()["quest3"]
        try:
            info = session.start()
            self.assertEqual(info.profile_key, "quest3")
            assert_identity(self, info.probe, profile)
            assert_pose_close(self, info.probe["pose"], Pose())
            self.assertEqual(session.pose_client().ping()["profile"], "quest3")
            target = Pose(position=(0.35, 1.42, -0.25),
                          rotation=(0.9238795325, 0.0, 0.3826834324, 0.0))
            session.set_head_pose(target)
            time.sleep(0.5)
            assert_pose_close(self, session.probe(timeout_s=15)["pose"], target)
        finally:
            session.stop()
        self.assert_clean_teardown(session)
        # Restart: a fresh start on the same install works and is clean.
        session2 = self.make_session()
        try:
            info2 = session2.start()
            assert_identity(self, info2.probe, profile)
        finally:
            session2.stop()
        self.assert_clean_teardown(session2)

    def test_crash_recovery_new_linked_session(self):
        session = self.make_session()
        try:
            info = session.start()
            target = Pose(position=(-0.2, 1.55, 0.1), rotation=(1.0, 0.0, 0.0, 0.0))
            session.set_head_pose(target)
            crashed_pid = info.vrserver_pid
            os.kill(crashed_pid, signal.SIGKILL)
            deadline = time.time() + 15.0
            while time.time() < deadline and session._process.poll() is None:
                time.sleep(0.2)
            self.assertIsNotNone(session._process.poll())
            recovered = session.recover()
            self.assertNotEqual(recovered.session_id, info.session_id)
            self.assertEqual(recovered.previous_session_id, info.session_id)
            self.assertIsNotNone(recovered.crash)
            self.assertEqual(recovered.crash["crashed_pid"], crashed_pid)
            time.sleep(0.5)
            assert_pose_close(self, session.probe(timeout_s=15)["pose"], target)
        finally:
            session.stop()
        self.assert_clean_teardown(session)


@unittest.skipIf(STEAMVR_HOME is None, "no SteamVR install on this machine")
class LiveIndexTests(unittest.TestCase):
    def test_index_identity_roundtrip(self):
        if steamvr_mod.vrserver_pids():
            self.skipTest("a foreign vrserver is already running")
        with tempfile.TemporaryDirectory() as tmp:
            session = VRSession(Config(vr_enabled=True, vr_profile="index",
                                       vr_session_timeout_s=60.0),
                                state_dir=Path(tmp) / "state")
            profile = load_profiles()["index"]
            try:
                info = session.start()
                assert_identity(self, info.probe, profile)
                self.assertEqual(session.pose_client().ping()["profile"], "index")
            finally:
                session.stop()
            self.assertEqual(steamvr_mod.vrserver_pids(), [])
            self.assertFalse(steamvr_mod.is_driver_registered(session.driver_dir))


if __name__ == "__main__":
    unittest.main()
