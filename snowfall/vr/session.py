"""VR session lifecycle for the SnowFall VR pack (SF-050).

A session owns exactly one vrserver process and one driver
registration, in the SF-047 pattern: what the session starts, the
session stops; nothing is left running or registered behind it.

    available()  - is the pack usable here at all (config on, SteamVR
                   found)? Pack-absent is a normal answer, not an
                   error: the desktop product simply has no VR
                   surface on such a machine.
    install()    - build the driver and assemble its directory for
                   the configured profile.
    start()      - register the driver, spawn vrserver as a plain
                   process, wait until the probe sees the HMD.
    stop()       - close the pose channel, stop vrserver (TERM, then
                   KILL), unregister the driver, verify no orphan.
    recover()    - if vrserver died under a live session, start a NEW
                   session linked to the crashed one and re-send the
                   last pose. Nothing is replayed blindly: the crash
                   is recorded on the new session's info.

No permanent service is created; vrserver lives and dies with the
session. No founder account is touched: vrserver runs standalone.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from snowfall.vr import build as build_mod
from snowfall.vr import profiles as profiles_mod
from snowfall.vr import steamvr as steamvr_mod
from snowfall.vr.pose import Pose, PoseClient


class VRSessionError(RuntimeError):
    pass


@dataclass
class SessionInfo:
    session_id: str
    profile_key: str
    driver_dir: str
    vrserver_pid: int | None = None
    started_at: float = 0.0
    previous_session_id: str = ""
    crash: dict | None = None
    probe: dict = field(default_factory=dict)


def default_state_dir(config) -> Path:
    log_location = getattr(config, "log_location", "") or ""
    if log_location:
        return Path(log_location).expanduser().parent / "vr"
    state = os.environ.get("XDG_STATE_HOME")
    base = Path(state).expanduser() if state else Path.home() / ".local" / "state"
    return base / "snowfall" / "vr"


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


class VRSession:
    def __init__(self, config, state_dir=None, root=None):
        self.config = config
        self.root = Path(root) if root else repo_root()
        self.state_dir = Path(state_dir) if state_dir else default_state_dir(config)
        self.library = profiles_mod.load_profiles(getattr(config, "vr_profiles", None))
        self.profile = profiles_mod.get_profile(self.library, getattr(config, "vr_profile", "quest3"))
        configured_driver_dir = getattr(config, "vr_driver_dir", "") or ""
        self.driver_dir = Path(configured_driver_dir).expanduser() if configured_driver_dir else self.state_dir / "driver"
        configured_socket = getattr(config, "vr_control_socket", "") or ""
        self.control_socket = Path(configured_socket).expanduser() if configured_socket else self.state_dir / "snowfall-vr.sock"
        configured_frame_socket = getattr(config, "vr_frame_socket", "") or ""
        self.frame_socket = (Path(configured_frame_socket).expanduser() if configured_frame_socket
                             else self.control_socket.with_name("snowfall-vr-frames.sock"))
        self.build_dir = self.state_dir / "build"
        self.steamvr_home = steamvr_mod.find_steamvr_home(getattr(config, "vr_steamvr_home", "") or "")
        self.info: SessionInfo | None = None
        self._process: subprocess.Popen | None = None
        self._pose_client: PoseClient | None = None
        self._last_pose: Pose | None = None
        self._built = False

    # -- availability -------------------------------------------------
    def available(self):
        """(usable, reason). Pack-absent reasons are plain facts."""
        if not getattr(self.config, "vr_enabled", False):
            return False, "vr pack disabled in config (vr_enabled is false)"
        if self.steamvr_home is None:
            return False, "no SteamVR install found (vr surface absent)"
        return True, f"SteamVR at {self.steamvr_home}, profile {self.profile.key}"

    def wearing_line(self):
        """SF-053: the posture line naming the worn headset, present
        exactly when this session is live (vrserver process held and
        session started); otherwise None."""
        from snowfall.vr.gate_profile import wearing_line as _wearing_line
        live = self._process is not None and self.info is not None
        return _wearing_line(self.profile, live=live)

    # -- install ------------------------------------------------------
    def install(self):
        usable, reason = self.available()
        if not usable:
            raise VRSessionError(reason)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        built = build_mod.build_driver(self.root, self.build_dir, steamvr_home=self.steamvr_home)
        build_mod.assemble_driver_dir(self.root, built["library"], self.driver_dir,
                                      self.profile, control_socket=str(self.control_socket),
                                      frame_socket=str(self.frame_socket),
                                      frame_max_edge=int(getattr(self.config, "vr_frame_max_edge", 512)),
                                      frame_rate_hz=float(getattr(self.config, "vr_frame_rate_hz", 30.0)))
        self._built = True
        self._probe_path = built["probe"]
        return self.driver_dir

    # -- lifecycle ----------------------------------------------------
    def start(self, timeout_s=None):
        if self._process is not None:
            raise VRSessionError("VR session already running")
        usable, reason = self.available()
        if not usable:
            raise VRSessionError(reason)
        foreign = [pid for pid in steamvr_mod.vrserver_pids()]
        if foreign:
            raise VRSessionError(f"vrserver already running (pids {foreign}) and not owned by this session; refusing to disturb it")
        if not self._built or not (self.driver_dir / "bin" / "linux64" / "driver_snowfall_vr.so").is_file():
            self.install()
        else:
            # Refresh the rendered identity even on a warm driver dir:
            # the profile in config today is the headset we wear.
            build_mod.assemble_driver_dir(self.root, self.build_dir / "lib" / "driver_snowfall_vr.so",
                                          self.driver_dir, self.profile, control_socket=str(self.control_socket),
                                          frame_socket=str(self.frame_socket),
                                          frame_max_edge=int(getattr(self.config, "vr_frame_max_edge", 512)),
                                          frame_rate_hz=float(getattr(self.config, "vr_frame_rate_hz", 30.0)))
        timeout = float(timeout_s if timeout_s is not None else getattr(self.config, "vr_session_timeout_s", 45.0))
        steamvr_mod.register_driver(self.steamvr_home, self.driver_dir)
        log_path = self.state_dir / "vrserver.log"
        session_id = uuid.uuid4().hex[:12]
        try:
            with open(log_path, "ab") as log_fh:
                self._process = subprocess.Popen(
                    [str(self.steamvr_home / "bin" / "linux64" / "vrserver")],
                    cwd=str(self.steamvr_home / "bin" / "linux64"), env=steamvr_mod.vrserver_environment(),
                    stdout=log_fh, stderr=subprocess.STDOUT, start_new_session=True)
            self.info = SessionInfo(session_id=session_id, profile_key=self.profile.key,
                                    driver_dir=str(self.driver_dir), vrserver_pid=self._process.pid,
                                    started_at=time.time())
            probe = self.probe(timeout_s=timeout)
            self.info.probe = probe
            return self.info
        except Exception:
            self.stop()
            raise

    def probe(self, timeout_s=20.0) -> dict:
        probe_path = getattr(self, "_probe_path", None) or (self.build_dir / "bin" / "snowfall_vr_probe")
        if not Path(probe_path).is_file():
            raise VRSessionError(f"VR probe not built at {probe_path}; call install() first")
        result = subprocess.run([str(probe_path), "--timeout", str(float(timeout_s))],
                                capture_output=True, text=True, timeout=float(timeout_s) + 30.0)
        lines = [line for line in result.stdout.splitlines() if line.strip().startswith("{")]
        if not lines:
            raise VRSessionError(f"VR probe produced no report (rc={result.returncode}): {result.stdout[-500:]} {result.stderr[-500:]}")
        report = json.loads(lines[-1])
        if not report.get("hmd_found"):
            raise VRSessionError(f"VR probe found no HMD: {report}")
        return report

    def pose_client(self) -> PoseClient:
        if self._pose_client is None:
            self._pose_client = PoseClient(self.control_socket,
                                           timeout_s=float(getattr(self.config, "vr_control_timeout_s", 5.0)))
            self._pose_client.connect()
        return self._pose_client

    def set_head_pose(self, pose) -> dict:
        if not isinstance(pose, Pose):
            pose = Pose(position=tuple(pose[0]), rotation=tuple(pose[1]))
        reply = self.pose_client().set_pose("hmd", pose)
        self._last_pose = pose
        return reply

    def stop(self):
        if self._pose_client is not None:
            self._pose_client.close()
            self._pose_client = None
        process, self._process = self._process, None
        if process is not None:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError):
                    process.terminate()
                try:
                    process.wait(timeout=8.0)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        process.kill()
                    process.wait(timeout=8.0)
            else:
                process.wait(timeout=5.0)
        if self.steamvr_home is not None and steamvr_mod.is_driver_registered(self.driver_dir):
            steamvr_mod.unregister_driver(self.steamvr_home, self.driver_dir)
        if self.info is not None:
            self.info.vrserver_pid = None

    def recover(self):
        """SF-047 pattern: a vrserver that died under a live session
        is replaced by a NEW session linked to the crashed one; the
        crash is recorded, the last pose re-sent, nothing replayed."""
        if self._process is None or self.info is None:
            raise VRSessionError("no live VR session to recover")
        if self._process.poll() is None:
            return self.info  # still alive; nothing to recover
        crashed = {"crashed_pid": self._process.pid, "exit_code": self._process.returncode,
                   "crashed_at": time.time(), "crashed_session_id": self.info.session_id}
        last_pose = self._last_pose
        self._process = None
        if self._pose_client is not None:
            self._pose_client.close()
            self._pose_client = None
        previous_id = self.info.session_id
        self.start()
        self.info.previous_session_id = previous_id
        self.info.crash = crashed
        if last_pose is not None:
            self.set_head_pose(last_pose)
        return self.info

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()
        return False
