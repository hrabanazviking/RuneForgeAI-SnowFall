"""Driver frame channel + real eye-frame source (SF-051).

The SteamVR driver's frame tap forwards captured eye frames over a
Unix socket (see vr/driver/src/frame_tap.cpp): one JSON header line
per message; frame messages are followed by exactly payload_bytes
of RGBA8 pixels (already downscaled at the tap). Heartbeat messages
carry tap metadata only - pixels are never journaled anywhere in
this path, they flow as frame references through the perception
pipeline exactly like desktop captures.

DriverFrameSource is the REAL source for VRPerception: frames an
application actually submitted to SteamVR, read back by the driver
that is the display. kind = "driver-frame-tap"; it is not a test
double. The pose stamped on each frame is the OBSERVED pose from
the submit path (the tracked pose the runtime served and the
application rendered with), never the last pose commanded through
the control channel.
"""
from __future__ import annotations

import json
import socket
import threading
import time
from collections import deque

from snowfall.protocol.frames import RawCapture
from snowfall.vr.perception import DISPLAYS, EYES


class FrameChannelError(RuntimeError):
    pass


class FrameChannelClient:
    """Reads the driver's frame channel on a background thread.
    Keeps the latest frame per eye plus a bounded heartbeat log."""

    def __init__(self, socket_path, heartbeat_ring=240):
        self.socket_path = str(socket_path)
        self._lock = threading.Lock()
        self._latest = {}          # eye -> (header dict, pixels bytes)
        self._seen_seq = {}        # eye -> last seq delivered to a reader
        self.heartbeats = deque(maxlen=int(heartbeat_ring))
        self.frames_received = 0
        self._thread = None
        self._running = False
        self._error = None
        self._new_frame = threading.Event()

    def connect(self, timeout_s=15.0):
        deadline = time.monotonic() + float(timeout_s)
        last_error = None
        while time.monotonic() < deadline:
            try:
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.settimeout(5.0)
                sock.connect(self.socket_path)
                break
            except OSError as exc:
                last_error = exc
                try:
                    sock.close()
                except Exception:
                    pass
                time.sleep(0.1)
        else:
            raise FrameChannelError(f"cannot connect to VR frame socket {self.socket_path}: {last_error}")
        self._socket = sock
        self._running = True
        self._thread = threading.Thread(target=self._reader, name="vr-frame-channel", daemon=True)
        self._thread.start()
        return self

    def close(self):
        self._running = False
        sock = getattr(self, "_socket", None)
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _reader(self):
        buffer = b""
        try:
            while self._running:
                try:
                    chunk = self._socket.recv(1 << 20)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if not line.strip():
                        continue
                    header = json.loads(line.decode("utf-8"))
                    if header.get("type") == "frame":
                        need = int(header["payload_bytes"])
                        while len(buffer) < need:
                            chunk = self._socket.recv(1 << 20)
                            if not chunk:
                                raise FrameChannelError("frame channel closed mid-payload")
                            buffer += chunk
                        payload, buffer = buffer[:need], buffer[need:]
                        with self._lock:
                            self._latest[header["eye"]] = (header, payload)
                            self.frames_received += 1
                        self._new_frame.set()
                    elif header.get("type") == "heartbeat":
                        with self._lock:
                            self.heartbeats.append(header)
        except (OSError, ValueError, FrameChannelError) as exc:
            self._error = exc
        finally:
            self._running = False
            self._new_frame.set()

    def latest(self, eye):
        with self._lock:
            return self._latest.get(eye)

    def wait_for_pair(self, timeout_s=20.0, after_seq=None):
        """Wait until both eyes have a frame newer than after_seq
        (a dict eye->seq; None = any). Returns {eye: (header, pixels)}."""
        after = dict(after_seq or {})
        deadline = time.monotonic() + float(timeout_s)
        while True:
            with self._lock:
                pair = {}
                ready = True
                for eye in EYES:
                    entry = self._latest.get(eye)
                    if entry is None or entry[0]["seq"] <= after.get(eye, 0):
                        ready = False
                        break
                    pair[eye] = entry
            if ready:
                return pair
            if self._error is not None:
                raise FrameChannelError(f"VR frame channel failed: {self._error}")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise FrameChannelError(f"timed out waiting for a stereo pair from {self.socket_path}")
            self._new_frame.wait(timeout=min(0.5, remaining))
            self._new_frame.clear()


class DriverFrameSource:
    """VRPerception source fed by the driver's frame tap. Real
    frames from a live SteamVR session - not a test double."""
    kind = "driver-frame-tap"
    is_test_double = False

    def __init__(self, client):
        self.client = client
        self._after_seq = {}
        self.last_headers = {}

    def next_frames(self, timeout_s=20.0):
        pair = self.client.wait_for_pair(timeout_s=timeout_s, after_seq=self._after_seq)
        captures = {}
        for eye in EYES:
            header, pixels = pair[eye]
            self._after_seq[eye] = header["seq"]
            self.last_headers[eye] = header
            captures[eye] = RawCapture(
                pixels=pixels, width=int(header["width"]), height=int(header["height"]),
                channels=4, display=DISPLAYS[eye], scale=float(header.get("scale", 1.0)),
                ts_s=int(header["t_submit_ns"]) / 1e9)
        return captures["left"], captures["right"]

    def frame_meta(self, eye):
        """Perception meta for the last frame of an eye: the
        OBSERVED pose stamp and tap stage timings from the submit
        path. Content counters are NOT here - they are decoded from
        pixels by whoever verifies content."""
        header = self.last_headers.get(eye)
        if not header:
            return {}
        return {"observed_pose": header.get("observed_pose"),
                "driver_pose": header.get("driver_pose"),
                "tap_readback_us": header.get("readback_us"),
                "tap_submit_stage_us": header.get("submit_stage_us"),
                "tap_downscale_us": header.get("downscale_us"),
                "tap_seq": header.get("seq"),
                "src_width": header.get("src_width"),
                "src_height": header.get("src_height"),
                "t_submit_ns": header.get("t_submit_ns"),
                "t_captured_ns": header.get("t_captured_ns")}


def decode_known_frame(pixels, width, height, channels=4):
    """Decode the SF-051 test application's known frame FROM PIXELS.

    The encoding is SPATIAL (vr/testapp/test_app.cpp): the frame
    is a flat grey field; in the top quarter, column block k is
    white when counter bit k is set; in the second quarter the
    complement is drawn (white when the bit is clear), so every
    column carries exactly one white block and the bit reads off
    as WHICH quarter is brighter - with the pair's brightness
    separation as the self-check. The eye is a white bottom
    half: left half white = left eye, right half = right eye.
    Brightness is sampled at block centres (away from edges the
    compositor's warp smears). Colour encodings were tried first
    and decoded unreliably through the compositor's colour
    processing; spatial blocks are indifferent to it. Nothing
    here trusts a side channel: if the pixels do not carry the
    pattern, the decode does not find it.
    """
    def patch_mean(cx0, cx1, cy0, cy1):
        total = 0.0; n = 0
        for y in range(cy0, cy1, 3):
            base = y * width * channels
            for x in range(cx0, cx1, 3):
                off = base + x * channels
                total += pixels[off] + pixels[off + 1] + pixels[off + 2]
                n += 3
        return total / n if n else 0.0

    block_w = max(1, width // 8)
    quarter_h = max(1, height // 4)
    inset_x = max(1, block_w // 4)
    inset_y = max(1, quarter_h // 4)
    counter = 0
    separations = []
    for k in range(8):
        x0 = k * block_w + inset_x
        x1 = (k + 1) * block_w - inset_x
        bits_row = patch_mean(x0, x1, inset_y, quarter_h - inset_y)
        comp_row = patch_mean(x0, x1, quarter_h + inset_y, 2 * quarter_h - inset_y)
        separations.append(abs(bits_row - comp_row))
        if bits_row > comp_row:
            counter |= (1 << k)
    # Eye: bottom half, left-centre vs right-centre brightness.
    y0 = height // 2 + inset_y
    y1 = height - inset_y
    left_bright = patch_mean(inset_x, width // 2 - inset_x, y0, y1)
    right_bright = patch_mean(width // 2 + inset_x, width - inset_x, y0, y1)
    eye = "left" if left_bright > right_bright else "right"
    eye_separation = abs(left_bright - right_bright)
    consistent = min(separations) > 25.0 and eye_separation > 25.0
    return {"counter": counter, "eye": eye,
            "eye_channel_ok": eye_separation > 25.0,
            "field_means": [0.0, 0.0, 0.0],
            "marker_index": counter % 8,
            "min_separation": min(separations),
            "marker_consistent": bool(consistent)}
