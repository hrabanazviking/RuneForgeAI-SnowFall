"""Head-pose control channel client (SF-050).

SnowFall sets the virtual headset's pose by sending newline-delimited
JSON over the driver's Unix socket (see vr/driver/src/
control_channel.h for the wire protocol). The socket path comes from
config/session state - never a network address, never a literal IP.
"""
from __future__ import annotations

import json
import math
import socket
from dataclasses import dataclass

DEVICES = ("hmd", "left", "right")
HANDS = ("left", "right")
# SF-052: the input sources the driver creates components for - exactly
# the paths the generated input profile declares (controller_driver.cpp).
BOOL_INPUTS = ("/input/system/click", "/input/trigger/click", "/input/grip/click",
               "/input/thumbstick/click", "/input/a/click", "/input/b/click")
SCALAR_INPUTS = {"/input/trigger/value": (0.0, 1.0),
                 "/input/thumbstick/x": (-1.0, 1.0),
                 "/input/thumbstick/y": (-1.0, 1.0)}


@dataclass(frozen=True)
class Pose:
    """A tracked pose: position in metres (x right, y up, z back,
    SteamVR room space) and orientation as a unit quaternion
    (w, x, y, z)."""
    position: tuple = (0.0, 1.6, 0.0)
    rotation: tuple = (1.0, 0.0, 0.0, 0.0)

    def __post_init__(self):
        if len(self.position) != 3 or any(not math.isfinite(float(v)) for v in self.position):
            raise ValueError("pose position must be three finite numbers")
        if len(self.rotation) != 4 or any(not math.isfinite(float(v)) for v in self.rotation):
            raise ValueError("pose rotation must be four finite numbers (w, x, y, z)")
        norm = math.sqrt(sum(float(v) ** 2 for v in self.rotation))
        if norm < 1e-9:
            raise ValueError("pose rotation quaternion must be non-zero")
        object.__setattr__(self, "position", tuple(float(v) for v in self.position))
        object.__setattr__(self, "rotation", tuple(float(v) / norm for v in self.rotation))


class PoseError(RuntimeError):
    pass


class PoseClient:
    """One connection to the driver's control socket."""

    def __init__(self, socket_path, timeout_s=5.0):
        self.socket_path = str(socket_path)
        self.timeout_s = float(timeout_s)
        self._socket = None

    def connect(self):
        if self._socket is not None:
            return self
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout_s)
        try:
            sock.connect(self.socket_path)
        except OSError as exc:
            sock.close()
            raise PoseError(f"cannot connect to VR control socket {self.socket_path}: {exc}") from exc
        self._socket = sock
        self._buffer = b""
        return self

    def close(self):
        if self._socket is not None:
            try:
                self._socket.close()
            finally:
                self._socket = None

    def __enter__(self):
        return self.connect()

    def __exit__(self, *exc):
        self.close()
        return False

    def _request(self, payload) -> dict:
        if self._socket is None:
            self.connect()
        line = (json.dumps(payload) + "\n").encode("utf-8")
        try:
            self._socket.sendall(line)
            while b"\n" not in self._buffer:
                chunk = self._socket.recv(4096)
                if not chunk:
                    raise PoseError("VR control socket closed by the driver")
                self._buffer += chunk
        except OSError as exc:
            raise PoseError(f"VR control socket I/O failed: {exc}") from exc
        raw, self._buffer = self._buffer.split(b"\n", 1)
        try:
            reply = json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise PoseError(f"VR control socket sent a non-JSON reply: {raw!r}") from exc
        if not reply.get("ok"):
            raise PoseError(f"VR driver refused {payload.get('cmd')}: {reply.get('error', 'unknown error')}")
        return reply

    def ping(self) -> dict:
        return self._request({"cmd": "ping"})

    def set_pose(self, device, pose) -> dict:
        if device not in DEVICES:
            raise ValueError(f"unknown VR device {device!r} (expected one of {DEVICES})")
        if not isinstance(pose, Pose):
            pose = Pose(position=tuple(pose[0]), rotation=tuple(pose[1]))
        return self._request({
            "cmd": "set_pose", "device": device,
            "position": list(pose.position), "rotation": list(pose.rotation),
        })

    # SF-051: read-back + telemetry over the same channel.
    def get_pose(self, device) -> dict:
        """Return {device, valid, pose} for the driver's current pose
        state. An unset device reports valid=False with the driver's
        zero/identity state; the Pose is still well-formed."""
        if device not in DEVICES:
            raise ValueError(f"unknown VR device {device!r} (expected one of {DEVICES})")
        reply = self._request({"cmd": "get_pose", "device": device})
        pose = Pose(position=tuple(reply["position"]), rotation=tuple(reply["rotation"]))
        return {"device": reply.get("device", device), "valid": bool(reply.get("valid")), "pose": pose}

    # SF-052: driven controller inputs over the same channel.
    def set_input(self, device, path, value) -> dict:
        """Command one controller input. Bool paths take a bool;
        scalar paths take a number inside the path's range - out of
        range is REFUSED here, never silently clamped."""
        if device not in HANDS:
            raise ValueError(f"inputs belong to a hand, not {device!r} (expected one of {HANDS})")
        if path in BOOL_INPUTS:
            if not isinstance(value, bool):
                raise ValueError(f"{path} is a boolean input; value must be bool, got {type(value).__name__}")
            return self._request({"cmd": "set_input", "device": device, "path": path, "kind": "bool", "value": value})
        if path in SCALAR_INPUTS:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{path} is a scalar input; value must be a number")
            lo, hi = SCALAR_INPUTS[path]
            v = float(value)
            if not math.isfinite(v) or v < lo or v > hi:
                raise ValueError(f"{path} value {v} outside [{lo}, {hi}] - refused, not clamped")
            return self._request({"cmd": "set_input", "device": device, "path": path, "kind": "scalar", "value": v})
        raise ValueError(f"unknown VR input path {path!r}")

    def get_input(self, device) -> dict:
        """Read back the driver's commanded input state for a hand:
        {device, bools, scalars, updates}. This is the observed side
        of commanded-vs-observed verification for inputs."""
        if device not in HANDS:
            raise ValueError(f"inputs belong to a hand, not {device!r}")
        reply = self._request({"cmd": "get_input", "device": device})
        return {"device": reply.get("device", device),
                "bools": {str(k): bool(v) for k, v in dict(reply.get("bools") or {}).items()},
                "scalars": {str(k): float(v) for k, v in dict(reply.get("scalars") or {}).items()},
                "updates": int(reply.get("updates", 0))}

    def release_inputs(self, device="all") -> dict:
        """Release every driven input (bools false, scalars zero) for
        one hand or both. Returns the driver's release list."""
        if device not in HANDS + ("all",):
            raise ValueError(f"release target must be a hand or 'all', not {device!r}")
        reply = self._request({"cmd": "release_inputs", "device": device})
        return {"released": [str(x) for x in (reply.get("released") or [])]}

    def get_telemetry(self) -> dict:
        """Driver telemetry: pose serves counted in the drivers'
        GetPose (SF-051) and control-channel uptime."""
        reply = self._request({"cmd": "get_telemetry"})
        return {"pose_serves": int(reply.get("pose_serves", reply.get("pose_requests", 0))),
                "pose_requests": int(reply.get("pose_requests", reply.get("pose_serves", 0))),
                "uptime_s": float(reply.get("uptime_s", 0.0)),
                "started_mono_s": float(reply.get("started_mono_s", 0.0))}
