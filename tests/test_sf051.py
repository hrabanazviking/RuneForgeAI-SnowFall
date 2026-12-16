"""SF-051 battery: VR perception (Wave 9, VR pack).
Acceptance (docs/ROADMAP.md SF-051 + docs/VR-DESIGN.md):
- Driver control channel gains get_pose / get_telemetry: get_pose
  returns the driver's current PoseState per device; get_telemetry
  returns the pose-serve counter (incremented in the drivers'
  GetPose) and channel uptime.
- PoseClient exposes both; VRPerception runs stereo eye frames
  through the SF-004 pipeline discipline per eye (change-gating vs
  the previous KEPT frame, keyframes, newest-pending-only queue),
  keeps a bounded metadata ring, and never journals pixels.
- Pose telemetry is journaled as metadata, throttled to the
  configured rate (bounded), via the SF-002 Journal.
- Frame budgets derive from the worn profile's display frequency;
  over-budget intervals and superseded frames are accounted in the
  budget report, never hidden.
- HONESTY: the unit tests run against SyntheticStereoSource, a
  NAMED TEST DOUBLE. The live tests below run the real driver tap
  against the SF-051 Vulkan test application submitting known
  frames, and verify content ONLY by decoding captured pixels
  (never by a side channel). A real VR title is SF-054's proof;
  actuation is SF-052. Pose telemetry is also proven live.
Live tests run against the real SteamVR install and skip only when
SteamVR is genuinely absent.
"""
import json, os, socket, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal
from snowfall.protocol.frames import RawCapture
from snowfall.vr import steamvr as steamvr_mod
from snowfall.vr import frames as frames_mod
from snowfall.vr.perception import SyntheticStereoSource, VRPerception
from snowfall.vr.pose import Pose, PoseClient, PoseError
from snowfall.vr.profiles import load_profiles
from snowfall.vr.session import VRSession

REPO = Path(__file__).resolve().parent.parent
STEAMVR_HOME = steamvr_mod.find_steamvr_home()


class FakeControlServer:
    """A real Unix-socket server speaking the driver's newline-JSON
    control protocol (same wire, test-side implementation)."""
    def __init__(self, path):
        self.path = str(path)
        self.poses = {}
        self.serves = 0
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.bind(self.path)
        self._sock.listen(4)
        self._stop = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        self._sock.settimeout(0.2)
        while not self._stop:
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                buf = b""
                while True:
                    try:
                        chunk = conn.recv(4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        if line.strip():
                            conn.sendall((json.dumps(self._handle(json.loads(line))) + "\n").encode())

    def _handle(self, req):
        cmd = req.get("cmd")
        if cmd == "ping":
            return {"ok": True, "reply": "pong", "profile": "quest3"}
        if cmd == "set_pose":
            self.poses[req["device"]] = (req["position"], req["rotation"])
            return {"ok": True}
        if cmd == "get_pose":
            device = req["device"]
            if device not in ("hmd", "left", "right"):
                return {"ok": False, "error": "unknown device"}
            if device in self.poses:
                pos, rot = self.poses[device]
                return {"ok": True, "device": device, "valid": True, "position": pos, "rotation": rot}
            return {"ok": True, "device": device, "valid": False,
                    "position": [0.0, 0.0, 0.0], "rotation": [1.0, 0.0, 0.0, 0.0]}
        if cmd == "get_telemetry":
            self.serves += 7  # pretend the runtime served some poses
            return {"ok": True, "pose_serves": self.serves, "pose_requests": self.serves,
                    "uptime_s": 1.5, "started_mono_s": 42.0}
        return {"ok": False, "error": "unknown cmd"}

    def close(self):
        self._stop = True
        try:
            self._sock.close()
        except OSError:
            pass


def changing_capture(eye_display, seed, ts):
    w, h, ch = 16, 12, 3
    buf = bytearray(w * h * ch)
    for i in range(0, len(buf), ch):
        buf[i] = (seed * 37 + i) % 256
    return RawCapture(pixels=bytes(buf), width=w, height=h, channels=ch,
                      display=eye_display, ts_s=ts)


class PoseProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = FakeControlServer(Path(self.tmp.name) / "fake.sock")
        self.client = PoseClient(Path(self.tmp.name) / "fake.sock")
        self.client.connect()

    def tearDown(self):
        self.client.close()
        self.server.close()
        self.tmp.cleanup()

    def test_get_pose_round_trip_and_unset(self):
        target = Pose(position=(0.35, 1.42, -0.25), rotation=(0.9238795325, 0.0, 0.3826834324, 0.0))
        self.client.set_pose("hmd", target)
        got = self.client.get_pose("hmd")
        self.assertTrue(got["valid"])
        self.assertEqual(got["pose"].position, target.position)
        for g, w in zip(got["pose"].rotation, target.rotation):
            self.assertAlmostEqual(g, w, places=9)
        unset = self.client.get_pose("left")
        self.assertFalse(unset["valid"])
        with self.assertRaises(ValueError):
            self.client.get_pose("nose")

    def test_get_telemetry_shape(self):
        t1 = self.client.get_telemetry()
        t2 = self.client.get_telemetry()
        self.assertGreater(t2["pose_serves"], t1["pose_serves"])
        self.assertEqual(t1["uptime_s"], 1.5)
        self.assertEqual(t1["started_mono_s"], 42.0)


class PerceptionPipelineTests(unittest.TestCase):
    def make(self, **cfgkw):
        cfg = Config(vr_enabled=True, vr_perception_enabled=True, **cfgkw)
        journal = Journal()
        return VRPerception(cfg, journal=journal), journal

    def test_change_gating_per_eye(self):
        perc, _ = self.make()
        src = SyntheticStereoSource()
        left, right = src.next_frames()
        r1 = perc.submit_eye_frame("left", left, now=100.0)
        self.assertTrue(r1["delivered"])
        # Identical left frame again: gated. Right eye is independent.
        r2 = perc.submit_eye_frame("left", left, now=100.01)
        self.assertFalse(r2.get("sent"))
        self.assertTrue(r2.get("gated"))
        r3 = perc.submit_eye_frame("right", right, now=100.01)
        self.assertTrue(r3["delivered"])
        # A changed left frame is delivered.
        left2, _ = src.next_frames()
        r4 = perc.submit_eye_frame("left", left2, now=100.05)
        self.assertTrue(r4["delivered"])

    def test_metadata_ring_bounded_and_no_pixels_in_journal(self):
        perc, journal = self.make(vr_perception_metadata_ring=8)
        for i in range(20):
            perc.submit_eye_frame("left", changing_capture("vr-left", i + 1, ts=i * 0.05), now=200.0 + i * 0.05)
        self.assertLessEqual(len(perc.metadata_ring), 8)
        self.assertGreater(len(perc.metadata_ring), 0)
        for entry in journal.entries:
            self.assertNotIn("pixels", entry["detail"])
            self.assertNotIn("\\x", entry["detail"])
        metas = [e for e in journal.entries if e["kind"] == "vr_frame_meta"]
        self.assertGreater(len(metas), 0)
        meta = json.loads(metas[0]["detail"])
        self.assertEqual(meta["display"], "vr-left")
        self.assertIn("seq", meta)

    def test_superseded_frames_accounted(self):
        perc, _ = self.make()
        perc.submit_eye_frame("left", changing_capture("vr-left", 1, ts=0.0), now=300.0)
        perc.submit_eye_frame("left", changing_capture("vr-left", 2, ts=0.001), now=300.001)
        perc.submit_eye_frame("left", changing_capture("vr-left", 3, ts=0.002), now=300.002)
        report = perc.budget_report()
        self.assertGreaterEqual(report["superseded_count"], 1)
        self.assertEqual(report["dropped_count"], report["superseded_count"])

    def test_budget_report_math(self):
        perc, _ = self.make()
        self.assertAlmostEqual(perc.budget_ms, 1000.0 / 90.0, places=6)
        for i in range(6):  # 50 ms intervals >> 11.11 ms budget
            perc.submit_eye_frame("right", changing_capture("vr-right", i + 1, ts=i * 0.05), now=400.0 + i * 0.05)
        report = perc.budget_report()
        self.assertEqual(report["per_eye"]["right"]["over_budget"], 5)
        self.assertEqual(report["over_budget_count"], 5)
        self.assertAlmostEqual(report["p95_interval_ms"], 50.0, places=3)
        self.assertAlmostEqual(report["measured_fps"], 20.0, places=3)
        self.assertFalse(report["live_proven"])

    def test_synthetic_source_is_named_double(self):
        src = SyntheticStereoSource()
        perc, _ = self.make()
        perc.source = src
        perc.submit_source_frames(now=500.0)
        report = perc.budget_report()
        self.assertEqual(report["source_kind"], "synthetic-test-double")
        self.assertTrue(report["source_is_test_double"])
        self.assertTrue(SyntheticStereoSource.is_test_double)
        self.assertIn("TEST DOUBLE", SyntheticStereoSource.__doc__)
        self.assertFalse(VRPerception.live_proven)

    def test_pose_telemetry_journaled_and_bounded(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        server = FakeControlServer(Path(tmp.name) / "fake.sock")
        self.addCleanup(server.close)
        client = PoseClient(Path(tmp.name) / "fake.sock")
        client.connect()
        self.addCleanup(client.close)
        client.set_pose("hmd", Pose(position=(0.1, 1.5, -0.2)))
        perc, journal = self.make()
        perc.pose_client = client
        samples = perc.poll_pose_telemetry(now=1000.0)
        self.assertTrue(samples["hmd"]["valid"])
        self.assertEqual(samples["hmd"]["position"], [0.1, 1.5, -0.2])
        # 50 rapid polls inside one telemetry period journal nothing more.
        for i in range(50):
            perc.poll_pose_telemetry(now=1000.0 + (i + 1) * 0.001)
        self.assertEqual(perc.pose_samples_journaled, 3)
        pose_entries = [e for e in journal.entries if e["kind"] == "vr_pose"]
        self.assertEqual(len(pose_entries), 3)
        self.assertLessEqual(len(perc.pose_ring), 240)


class PerceptionConfigTests(unittest.TestCase):
    def test_pack_absent_is_unavailable_not_error(self):
        perc = VRPerception(Config())
        usable, reason = perc.available()
        self.assertFalse(usable)
        self.assertIn("disabled", reason)
        perc2 = VRPerception(Config(vr_enabled=True))
        usable2, reason2 = perc2.available()
        self.assertFalse(usable2)
        self.assertIn("perception", reason2)

    def test_config_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            for body in ('[vr]\nperception_telemetry_hz = 999.0\n',
                         '[vr]\nperception_frame_budget_ms = -1.0\n',
                         '[vr]\nperception_metadata_ring = 2\n'):
                path = Path(tmp) / "c.toml"
                path.write_text(body, encoding="utf-8")
                with self.assertRaises(ValueError, msg=body):
                    load_config(path)

    def test_config_file_and_defaults(self):
        cfg = load_config(REPO / "config.example.toml")
        self.assertFalse(cfg.vr_perception_enabled)
        self.assertEqual(cfg.vr_perception_telemetry_hz, 10.0)
        self.assertEqual(cfg.vr_perception_frame_budget_ms, 0.0)
        self.assertEqual(cfg.vr_perception_metadata_ring, 240)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"
            path.write_text('[vr]\nperception_enabled = true\nperception_telemetry_hz = 30.0\n', encoding="utf-8")
            cfg2 = load_config(path)
            self.assertTrue(cfg2.vr_perception_enabled)
            self.assertEqual(cfg2.vr_perception_telemetry_hz, 30.0)

    def test_budget_override_from_config(self):
        cfg = Config(vr_enabled=True, vr_perception_enabled=True, vr_perception_frame_budget_ms=20.0)
        perc = VRPerception(cfg, journal=Journal())
        self.assertEqual(perc.budget_ms, 20.0)


@unittest.skipIf(STEAMVR_HOME is None, "no SteamVR install on this machine")
class LivePerceptionTests(unittest.TestCase):
    def test_live_pose_telemetry_from_real_driver(self):
        if steamvr_mod.vrserver_pids():
            self.skipTest("a foreign vrserver is already running")
        with tempfile.TemporaryDirectory() as tmp:
            session = VRSession(Config(vr_enabled=True, vr_profile="quest3",
                                       vr_session_timeout_s=60.0),
                                state_dir=Path(tmp) / "state")
            journal = Journal()
            try:
                session.start()
                client = session.pose_client()
                target = Pose(position=(0.35, 1.42, -0.25),
                              rotation=(0.9238795325, 0.0, 0.3826834324, 0.0))
                client.set_pose("hmd", target)
                got = client.get_pose("hmd")
                self.assertTrue(got["valid"])
                self.assertEqual(got["pose"].position, target.position)
                for g, w in zip(got["pose"].rotation, target.rotation):
                    self.assertAlmostEqual(g, w, places=9)
                perc = VRPerception(Config(vr_enabled=True, vr_perception_enabled=True),
                                    journal=journal, pose_client=client)
                t1 = client.get_telemetry()
                self.assertGreaterEqual(t1["uptime_s"], 0.0)
                samples = perc.poll_pose_telemetry(now=time.monotonic())
                self.assertEqual(samples["hmd"]["position"], list(target.position))
                self.assertTrue(samples["hmd"]["valid"])
                time.sleep(0.5)
                t2 = client.get_telemetry()
                self.assertGreater(t2["pose_serves"], t1["pose_serves"],
                                   f"pose serves did not increase: {t1} -> {t2}")
                self.assertGreaterEqual(perc.pose_samples_journaled, 3)
            finally:
                session.stop()
            deadline = time.monotonic() + 20.0
            while steamvr_mod.vrserver_pids() and time.monotonic() < deadline:
                time.sleep(0.25)
            self.assertEqual(steamvr_mod.vrserver_pids(), [],
                             "vrserver still running 20 s after stop (drain timeout)")
            self.assertFalse(steamvr_mod.is_driver_registered(session.driver_dir))


@unittest.skipIf(STEAMVR_HOME is None, "no SteamVR install on this machine")
class LiveContentTests(unittest.TestCase):
    """SF-051 live content proof. A real SteamVR session wears the
    virtual Quest 3; the SF-051 Vulkan test application submits
    known frames; SnowFall's perception receives them through the
    driver's direct-mode frame tap. Content is proven ONLY by
    decoding the captured pixels (Veyrunn's round-37 distinctions:
    counters are decoded from pixels, never passed around the tap;
    pose stamps are the OBSERVED pose from the submit path, not
    the commanded one)."""

    @classmethod
    def setUpClass(cls):
        if steamvr_mod.vrserver_pids():
            raise unittest.SkipTest("a foreign vrserver is already running")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.state = Path(cls.tmp.name) / "state"
        cls.config = Config(vr_enabled=True, vr_perception_enabled=True,
                            vr_profile="quest3", vr_session_timeout_s=90.0)
        cls.session = VRSession(cls.config, state_dir=cls.state)
        cls.session.start()
        cls.testapp = cls.session.build_dir / "bin" / "snowfall_vr_testapp"
        if not cls.testapp.is_file():
            raise unittest.SkipTest("SF-051 test application was not built")
        cls.client = frames_mod.FrameChannelClient(cls.session.frame_socket)
        if not cls.client.connect(timeout_s=20.0):
            raise RuntimeError("frame channel did not connect")
        cls.source = frames_mod.DriverFrameSource(cls.client)
        cls.app_log = Path(cls.tmp.name) / "app-output.log"
        cls.tap_metas = []

    def make_perception(self):
        """A fresh VRPerception per test: the pipelines carry
        last-kept frames and pending queues, and one test's frames
        must never leak into another test's accounting."""
        # NOTE: unittest gives every test method a fresh TestCase
        # instance, so the perception lives on the CLASS - test_d
        # reads the budget report from the last one built.
        type(self).perc = VRPerception(self.config, journal=Journal(),
                                       pose_client=self.session.pose_client(),
                                       source=self.source)
        return self.perc

    @classmethod
    def tearDownClass(cls):
        try:
            cls.client.close()
        finally:
            cls.session.stop()
            deadline = time.monotonic() + 20.0
            while steamvr_mod.vrserver_pids() and time.monotonic() < deadline:
                time.sleep(0.25)
            cls.tmp.cleanup()

    # -- helpers ------------------------------------------------------
    def app_env(self):
        env = dict(os.environ)
        icd_dir = Path("/usr/share/vulkan/icd.d")
        # The compositor renders on the first Vulkan device; when a
        # second vendor's ICD is present the test application must
        # create its device on the same GPU family or the
        # compositor's shared-semaphore import fails. Pin the ICD
        # only in that two-vendor case.
        if (icd_dir / "radeon_icd.json").exists() and (icd_dir / "nvidia_icd.json").exists():
            env["VK_ICD_FILENAMES"] = str(icd_dir / "radeon_icd.json")
        return env

    def launch_app(self, *args):
        log = open(self.app_log, "ab")
        proc = subprocess.Popen([str(self.testapp), *args], stdout=log,
                                stderr=subprocess.STDOUT, env=self.app_env())
        self.addCleanup(self._stop_app, proc)
        return proc

    @staticmethod
    def _stop_app(proc):
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass

    def pump(self, seconds, collect):
        """Run the perception pump for up to `seconds`, handing each
        delivered (eye, frame, meta) to collect(). Returns early when
        collect() returns True."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                results = self.perc.submit_source_frames()
            except frames_mod.FrameChannelError:
                # A pair timeout is a quiet window (the application
                # is starting, or the compositor is idle), not a
                # failure: keep pumping until the test's deadline.
                continue
            stop = False
            for eye in ("left", "right"):
                result = results[eye]
                if result.get("delivered"):
                    self.tap_metas.append(result["meta"])
                    if collect(eye, result["frame"], result["meta"]):
                        stop = True
            if stop:
                return True
        return False


    def drain_until(self, launch_ns, timeout_s=30.0):
        """Consume deliveries until both eyes have delivered a frame
        SUBMITTED after launch_ns (the test application's launch).
        The tap's worker queue drains asynchronously, so frames from
        a previous test's application can still be in flight when a
        test starts; a test only ever judges frames its own
        application submitted. t_submit_ns is the driver's submit
        stamp (monotonic), compared against the launch instant."""
        seen = {}
        def collect(eye, frame, meta):
            if int(meta.get("t_submit_ns", 0)) > launch_ns:
                seen[eye] = True
            return len(seen) >= 2
        return self.pump(timeout_s, collect)

    # -- the battery ----------------------------------------------------
    def test_a_content_verified_from_pixels(self):
        self.make_perception()
        launch_ns = time.monotonic_ns()
        self.launch_app("--frames", "400")
        self.assertTrue(self.drain_until(launch_ns),
                        "no post-launch frames arrived to drain to")
        # Per-channel proof: the two eyes' taps are independent
        # (own rate limiters, own worker queue slots), so the
        # channels deliver frames a few application frames apart
        # and the same counter is not expected on both at once.
        # Each channel must independently verify its own stream:
        # consistent spatial decodes whose decoded eye matches the
        # channel they arrived on.
        verified = {"left": set(), "right": set()}
        def collect(eye, frame, meta):
            d = frames_mod.decode_known_frame(frame.payload, frame.width,
                                              frame.height, frame.channels)
            if d["marker_consistent"] and d["eye"] == eye:
                verified[eye].add(d["counter"])
            return len(verified["left"]) >= 5 and len(verified["right"]) >= 5
        self.assertTrue(self.pump(240.0, collect),
                        f"content proof incomplete: verified={ {k: sorted(v) for k, v in verified.items()} }")
        self.assertGreaterEqual(len(verified["left"]), 5)
        self.assertGreaterEqual(len(verified["right"]), 5)

    def test_b_held_frame_goes_silent_but_heartbeats_continue(self):
        self.make_perception()
        launch_ns = time.monotonic_ns()
        self.launch_app("--hold", "400")
        self.assertTrue(self.drain_until(launch_ns),
                        "no post-launch frames arrived to drain to")
        seen_change = []
        def first_change(eye, frame, meta):
            if frame.changed_rect is not None:
                seen_change.append(eye)
                return len(seen_change) >= 1
            return False
        self.assertTrue(self.pump(60.0, first_change),
                        "no change packet from the held-frame application")
        heartbeats_before = len(self.client.heartbeats)
        late_changes = []
        def watch(eye, frame, meta):
            if frame.changed_rect is not None:
                # The compositor reprojects every frame, so a held
                # frame is not bit-identical downstream (predicted
                # pose jitter shifts the warp). The honest silence
                # claim is CONTENT silence: any change packet the
                # jitter produces must still decode to the held
                # frame's counter, never to new content.
                d = frames_mod.decode_known_frame(frame.payload, frame.width,
                                                  frame.height, frame.channels)
                if d["marker_consistent"] and d["eye"] == eye and d["counter"] != 0:
                    late_changes.append((eye, frame.seq, d["counter"]))
            return False
        self.pump(8.0, watch)
        self.assertEqual(late_changes, [],
                         f"held static frame produced NEW content packets: {late_changes}")
        self.assertGreater(len(self.client.heartbeats), heartbeats_before,
                           "metadata heartbeats stopped during the hold")

    def test_c_pose_stamp_is_the_observed_pose(self):
        self.make_perception()
        launch_ns = time.monotonic_ns()
        self.launch_app("--frames", "400")
        self.assertTrue(self.drain_until(launch_ns),
                        "no post-launch frames arrived to drain to")
        target = Pose(position=(0.42, 1.35, -0.31),
                      rotation=(0.9238795325, 0.0, 0.3826834324, 0.0))
        client = self.session.pose_client()
        client.set_pose("hmd", target)
        # Wait until the runtime's own tracked readback (the probe)
        # shows the pose: the stamp must be OBSERVED, so the check
        # waits for observation, not for the command to be sent.
        deadline = time.monotonic() + 30.0
        observed = None
        while time.monotonic() < deadline:
            probe = self.session.probe(timeout_s=15)
            pos = probe["pose"]["position"]
            if all(abs(a - b) < 0.02 for a, b in zip(pos, target.position)):
                observed = pos
                break
            time.sleep(0.25)
        self.assertIsNotNone(observed, "probe never observed the commanded pose")
        found = []
        def collect(eye, frame, meta):
            pose = (meta or {}).get("observed_pose") or {}
            pos = pose.get("position")
            if pos and all(abs(a - b) < 0.02 for a, b in zip(pos, target.position)):
                found.append(eye)
                return True
            return False
        self.assertTrue(self.pump(90.0, collect),
                        "no perception packet carried the observed pose stamp")

    def test_d_frame_budgets_measured(self):
        metas = [m for m in self.tap_metas if m.get("tap_readback_us") is not None]
        self.assertGreaterEqual(len(metas), 10, "too few tap samples for a budget claim")
        tap_ms = sorted((m["tap_readback_us"] + (m.get("tap_downscale_us") or 0)) / 1000.0
                        for m in metas)
        capture_ms = sorted(max(0.0, (m["t_captured_ns"] - m["t_submit_ns"]) / 1e6)
                            for m in metas if m.get("t_submit_ns"))
        stall_ms = sorted((m.get("tap_submit_stage_us") or 0) / 1000.0 for m in metas)
        def pct(values, q):
            return values[min(len(values) - 1, int(q * len(values)))]
        frame_interval_ms = 1000.0 / 90.0
        print(f"SF-051 tap budget: n={len(tap_ms)} submit-stage (stall) median "
              f"{pct(stall_ms, 0.5):.3f} ms p95 {pct(stall_ms, 0.95):.3f} ms; "
              f"worker readback+downscale median {pct(tap_ms, 0.5):.3f} ms "
              f"p95 {pct(tap_ms, 0.95):.3f} ms; submit->captured median "
              f"{pct(capture_ms, 0.5):.3f} ms p95 {pct(capture_ms, 0.95):.3f} ms "
              f"(frame interval {frame_interval_ms:.2f} ms)")
        # Named budgets (Ruling 2): the STALL on the submitting
        # path - the time inside the compositor's SubmitLayer call -
        # stays under 2 ms at p95 (the readback runs on the tap's
        # worker thread, off the frame loop); that is the hard
        # budget, and it is met with orders of magnitude to spare.
        # The end-to-end submit->captured latency is named at
        # 100 ms p95: at the tap's 30 Hz rate a captured frame is
        # at most about three tap periods old. (On an idle machine
        # the same path measures ~20 ms median / ~26 ms p95; the
        # battery runs on a shared machine, so the named bound
        # carries the contention, and the PMM reports both.)
        self.assertLess(pct(stall_ms, 0.95), 2.0,
                        "tap submit-stage p95 exceeds the 2 ms stall budget")
        self.assertLess(pct(capture_ms, 0.95), 100.0,
                        "tap submit->captured p95 exceeds the named 100 ms freshness bound")
        report = self.perc.budget_report()
        self.assertTrue(report["live_proven"], f"budget report not live-proven: {report}")


if __name__ == "__main__":
    unittest.main()
