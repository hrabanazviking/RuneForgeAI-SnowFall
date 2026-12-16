"""VR perception for the SnowFall VR pack (SF-051).

Stereo eye frames enter the SAME discipline as desktop frames
(SF-004): each eye is a RawCapture (display "vr-left" / "vr-right")
run through its own FramePipeline - change-gating against the
previous KEPT frame of that eye, keyframe scheduling, and the
newest-pending-only MediaQueue, so superseded frames are accounted
in the journal, never silently dropped. Frame metadata lands in a
bounded ring; pixels are NEVER journaled (metadata only, exactly
like the desktop lane).

Pose telemetry rides beside the frames: the driver's current
HMD/left/right poses are polled through PoseClient.get_pose and
journaled as metadata samples via the SF-002 Journal, throttled to
the configured rate so journaling is bounded in time, with the
recent samples also kept in a bounded ring.

Frame budgets (Ruling 2 fast lane): the per-frame budget is derived
from the worn profile's display frequency (90 Hz -> 11.11 ms) unless
config overrides it. Per-eye frame intervals and capture-to-delivery
latencies are measured; the budget report accounts over-budget
frames and superseded (dropped) frames - nothing is hidden.

HONESTY: eye frames come from an EyeFrameSource. Two sources ship:
SyntheticStereoSource, a NAMED TEST DOUBLE producing deterministic
synthetic buffers, and DriverFrameSource (snowfall/vr/frames.py),
the real tap: frames a live application submitted to SteamVR, read
back by the driver that is the display, content-verified from
pixels by the SF-051 live battery. live_proven is reported per
source in the budget report - True only when frames actually
arrived through the driver tap. Driving a real VR title end to
end remains SF-054. Pose telemetry is proven against the real
driver in the live battery.
"""
from __future__ import annotations

import json
import time
from collections import deque
from types import SimpleNamespace
from typing import Protocol, runtime_checkable

from snowfall.protocol.core import Journal
from snowfall.protocol.frames import FramePipeline, RawCapture
from snowfall.vr.pose import DEVICES
from snowfall.vr.profiles import get_profile, load_profiles

EYES = ("left", "right")
DISPLAYS = {"left": "vr-left", "right": "vr-right"}


@runtime_checkable
class EyeFrameSource(Protocol):
    """Anything that can hand perception the next stereo pair.
    kind names the source honestly in every report."""
    kind: str
    def next_frames(self):
        """Return (left RawCapture, right RawCapture)."""
        ...


class SyntheticStereoSource:
    """NAMED TEST DOUBLE: deterministic synthetic eye buffers.

    Not a renderer and not an application: a moving bright block on a
    dark field, offset per eye, so change-gating is genuinely
    exercised (consecutive frames differ; a frozen index repeats
    exactly). Exists so the perception pipeline can be proven before
    any application renders to the headset (SF-054).
    """
    kind = "synthetic-test-double"
    is_test_double = True

    def __init__(self, width=32, height=24, channels=3, fps=90.0):
        self.width = int(width); self.height = int(height)
        self.channels = int(channels); self.fps = float(fps)
        self.index = 0

    def _eye(self, eye, index):
        w, h, ch = self.width, self.height, self.channels
        buf = bytearray(w * h * ch)
        block = 4
        bx = (index * 2 + (0 if eye == "left" else 2)) % max(1, w - block)
        by = (index) % max(1, h - block)
        for y in range(by, by + block):
            for x in range(bx, bx + block):
                base = (y * w + x) * ch
                for c in range(ch):
                    buf[base + c] = 200 if eye == "left" else 160
        return RawCapture(pixels=bytes(buf), width=w, height=h, channels=ch,
                          display=DISPLAYS[eye], ts_s=index / self.fps)

    def next_frames(self):
        index = self.index
        self.index += 1
        return self._eye("left", index), self._eye("right", index)


class VRPerception:
    """Stereo perception + pose telemetry for one worn profile.
    live_proven follows the source: True only for frames that
    arrived through the real driver frame tap."""
    live_proven = False

    def __init__(self, config=None, journal=None, pose_client=None, profile=None, source=None):
        self.config = config
        self.journal = journal or Journal()
        self.pose_client = pose_client
        self.source = source
        if profile is not None:
            self.profile = profile
        else:
            library = load_profiles(getattr(config, "vr_profiles", None))
            self.profile = get_profile(library, getattr(config, "vr_profile", "quest3"))
        override = float(getattr(config, "vr_perception_frame_budget_ms", 0.0) or 0.0)
        self.budget_ms = override if override > 0 else 1000.0 / float(self.profile.display_frequency)
        ring_size = int(getattr(config, "vr_perception_metadata_ring", 240))
        self.metadata_ring = deque(maxlen=ring_size)
        self.pose_ring = deque(maxlen=ring_size)
        self.telemetry_hz = float(getattr(config, "vr_perception_telemetry_hz", 10.0))
        shim = SimpleNamespace(
            frame_longest_edge=max(int(self.profile.render_width), int(self.profile.render_height)),
            frame_keyframe_interval_s=float(getattr(config, "frame_keyframe_interval_s", 2.0)),
            frame_fps_desktop=float(self.profile.display_frequency),
            frame_fps_live=float(self.profile.display_frequency),
            frame_fps_game=float(self.profile.display_frequency),
            frame_material_diff=int(getattr(config, "frame_material_diff", 1)))
        self.pipelines = {eye: FramePipeline(config=shim, journal=self.journal, profile="game")
                          for eye in EYES}
        self._stats = {eye: {"submitted": 0, "delivered": 0, "gated": 0,
                             "intervals_ms": [], "latencies_ms": [], "over_budget": 0,
                             "last_capture_ts": None} for eye in EYES}
        self._last_pose_journal_at = None
        self.pose_samples_journaled = 0

    # -- availability -------------------------------------------------
    def available(self):
        """(usable, reason). Pack-absent is a plain fact, not an error."""
        if self.config is not None and not getattr(self.config, "vr_enabled", False):
            return False, "vr pack disabled in config (vr_enabled is false)"
        if self.config is not None and not getattr(self.config, "vr_perception_enabled", False):
            return False, "vr perception disabled in config (vr_perception_enabled is false)"
        return True, f"vr perception available for profile {self.profile.key}"

    # -- eye frames ---------------------------------------------------
    def submit_eye_frame(self, eye, capture, now=None):
        if eye not in EYES:
            raise ValueError(f"unknown eye {eye!r} (expected one of {EYES})")
        if capture.display != DISPLAYS[eye]:
            capture = RawCapture(pixels=capture.pixels, width=capture.width, height=capture.height,
                                 channels=capture.channels, display=DISPLAYS[eye], scale=capture.scale,
                                 ts_s=capture.ts_s, pid=capture.pid, start_time=capture.start_time,
                                 capturable=capture.capturable, foreign=capture.foreign)
        now = time.monotonic() if now is None else float(now)
        st = self._stats[eye]
        st["submitted"] += 1
        if st["last_capture_ts"] is not None:
            interval_ms = (float(capture.ts_s) - st["last_capture_ts"]) * 1000.0
            if interval_ms >= 0:
                st["intervals_ms"].append(interval_ms)
                if interval_ms > self.budget_ms:
                    st["over_budget"] += 1
        st["last_capture_ts"] = float(capture.ts_s)
        result = self.pipelines[eye].submit(capture, now=now)
        if not result.get("sent"):
            if result.get("gated"):
                st["gated"] += 1
            return result
        frame = self.pipelines[eye].deliver(now=now)
        if frame is None:
            return {"sent": True, "delivered": False, "pending": True}
        st["delivered"] += 1
        # Capture-to-delivery latency on the caller's clock (submit
        # and deliver happen in this call, so this is the pipeline's
        # own handling latency, not the source's frame period).
        st["latencies_ms"].append(max(0.0, (now - float(capture.ts_s)) * 1000.0) if float(capture.ts_s) <= now else 0.0)
        meta = frame.meta()
        meta["eye"] = eye
        meta["source_kind"] = getattr(self.source, "kind", "direct-submit")
        frame_meta = getattr(self.source, "frame_meta", None)
        if callable(frame_meta):
            # SF-051 real source: the OBSERVED pose stamp + tap
            # stage timings ride the packet metadata (never pixels).
            meta.update(frame_meta(eye))
        self.metadata_ring.append(meta)
        self.journal.log("vr_frame_meta", json.dumps(meta, sort_keys=True))
        return {"sent": True, "delivered": True, "frame": frame, "meta": meta}

    def submit_source_frames(self, now=None):
        if self.source is None:
            raise RuntimeError("no eye frame source configured")
        left, right = self.source.next_frames()
        return {"left": self.submit_eye_frame("left", left, now=now),
                "right": self.submit_eye_frame("right", right, now=now)}

    # -- pose telemetry -----------------------------------------------
    def poll_pose_telemetry(self, now=None):
        """Poll all three devices. Returns the samples; journaling is
        throttled to the configured rate (bounded in time) and the
        ring is bounded in size. Samples are metadata only."""
        if self.pose_client is None:
            return None
        now = time.monotonic() if now is None else float(now)
        samples = {}
        for device in DEVICES:
            got = self.pose_client.get_pose(device)
            samples[device] = {"device": device, "ts": now, "valid": got["valid"],
                               "position": list(got["pose"].position),
                               "rotation": list(got["pose"].rotation)}
        due = self._last_pose_journal_at is None or (now - self._last_pose_journal_at) >= 1.0 / self.telemetry_hz
        if due:
            self._last_pose_journal_at = now
            for device in DEVICES:
                self.pose_ring.append(samples[device])
                self.journal.log("vr_pose", json.dumps(samples[device], sort_keys=True))
                self.pose_samples_journaled += 1
        return samples

    def driver_telemetry(self):
        if self.pose_client is None:
            return None
        return self.pose_client.get_telemetry()

    # -- budget report --------------------------------------------------
    def budget_report(self):
        per_eye = {}
        total_over = 0; total_superseded = 0; all_intervals = []
        for eye in EYES:
            st = self._stats[eye]
            intervals = sorted(st["intervals_ms"])
            all_intervals.extend(intervals)
            p95 = intervals[min(len(intervals) - 1, int(0.95 * len(intervals)))] if intervals else 0.0
            superseded = len(self.pipelines[eye].queue.skipped)
            total_over += st["over_budget"]; total_superseded += superseded
            per_eye[eye] = {"submitted": st["submitted"], "delivered": st["delivered"],
                            "gated": st["gated"], "superseded": superseded,
                            "over_budget": st["over_budget"], "p95_interval_ms": p95,
                            "mean_latency_ms": (sum(st["latencies_ms"]) / len(st["latencies_ms"])) if st["latencies_ms"] else 0.0}
        all_intervals.sort()
        elapsed_frames = sum(self._stats[e]["submitted"] for e in EYES)
        mean_interval = (sum(all_intervals) / len(all_intervals)) if all_intervals else 0.0
        return {"profile": self.profile.key,
                "display_frequency_hz": float(self.profile.display_frequency),
                "budget_ms": self.budget_ms,
                "measured_fps": (1000.0 / mean_interval) if mean_interval > 0 else 0.0,
                "p95_interval_ms": all_intervals[min(len(all_intervals) - 1, int(0.95 * len(all_intervals)))] if all_intervals else 0.0,
                "over_budget_count": total_over,
                "superseded_count": total_superseded,
                "dropped_count": total_superseded,
                "frames_submitted": elapsed_frames,
                "per_eye": per_eye,
                "source_kind": getattr(self.source, "kind", "direct-submit"),
                "source_is_test_double": bool(getattr(self.source, "is_test_double", False)),
                "live_proven": bool(getattr(self.source, "kind", "") == "driver-frame-tap"
                                    and elapsed_frames > 0)}
