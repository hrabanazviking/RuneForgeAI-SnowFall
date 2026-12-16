"""SnowFall frame pipeline: change-gating, keyframes, backpressure (SF-004).
Clean-room, original code. Builds on SF-002 envelope/journal and SF-003
negotiated display inventory.

Wire section 8: a frame travels as a metadata message (media.frame.meta)
IMMEDIATELY followed by its binary payload. The binary header is a fixed
13-byte big-endian struct: kind:u8, timestamp:f64 (session clock, seconds),
sequence:u32. Kind 1 = JPEG screen (client->brain), 2 = mic PCM (little-
endian samples - the deliberate interop asymmetry), 3 = voice-out PCM.
Sequence numbers are per kind and, for screen media, per display.

Change gating (Wire 8.3 / SPEC testing 9): a frame is sent only on a
material pixel change, plus a keyframe at least every configured interval
(SPEC 8.2 desktop default: 2 s; a heartbeat keyframe carries an EMPTY
changed_rect and diff 0), and forced keyframes on resize, focus change,
or explicit request. The diff/change score is always computed against the
previous KEPT (delivered) frame - never against a discarded/superseded
capture - so drops never break the comparison chain.

Backpressure (Wire 8.2): media is lossy, control never is. MediaQueue
keeps only the NEWEST pending frame; superseded frame ids are accounted
in the journal as skipped. ControlQueue is a plain FIFO that never drops.
An acknowledgement lets the sender discard superseded queued frames.
A binary payload with no preceding metadata is an orphan: dropped and
logged; the next well-formed frame is processed normally.

Size/rate caps are CONFIG-DRIVEN (Ruling 2): SPEC 8.2 fixes the desktop
lane (longest edge 1280 px, 5 fps normal / 10 fps live) and a receiver
may drop an over-cap frame with error code media_too_large. Those caps
are NOT a product ceiling: the Game profile runs the local fast lane at
60 fps class with its own configured longest edge, so no cap is hardcoded
as a silent limit - every value comes from Config (file/env).

No silent full-desktop fallback (Wire 10.4): app capture is bound to the
target's pid + process start-time. If the target becomes uncapturable,
the frame flow stops entirely and a re-pick is surfaced. A foreign frame
or a pid/start-time mismatch (pid reuse) stops capture PERMANENTLY for
the session. Journals never contain image bytes.
"""
from __future__ import annotations
import struct
from dataclasses import dataclass, field
from snowfall.protocol.core import Journal, ProtocolError

HEADER = struct.Struct(">BdI")  # kind:u8, timestamp:f64, sequence:u32 = 13 bytes
HEADER_SIZE = HEADER.size
KIND_JPEG = 1; KIND_AUDIO_IN = 2; KIND_AUDIO_OUT = 3
MEDIA_TOO_LARGE = "media_too_large"

def encode_binary(kind: int, timestamp_s: float, sequence: int, payload: bytes) -> bytes:
    return HEADER.pack(int(kind), float(timestamp_s), int(sequence)) + bytes(payload)

def decode_binary(data: bytes):
    """Return ((kind, timestamp_s, sequence), payload) or (None, ProtocolError)."""
    if data is None or len(data) < HEADER_SIZE:
        return None, ProtocolError("bad_envelope", "binary payload shorter than 13-byte header")
    kind, ts, seq = HEADER.unpack(bytes(data[:HEADER_SIZE]))
    return (kind, ts, seq), bytes(data[HEADER_SIZE:])

def downscale_dims(width: int, height: int, longest_edge: int):
    longest = max(width, height)
    if longest <= longest_edge or longest == 0: return (width, height)
    scale = longest_edge / longest
    return (max(1, round(width * scale)), max(1, round(height * scale)))

def downscale_pixels(pixels: bytes, width: int, height: int, channels: int, longest_edge: int):
    """Nearest-neighbour downscale of a raw buffer to the configured cap."""
    nw, nh = downscale_dims(width, height, longest_edge)
    if (nw, nh) == (width, height): return pixels, nw, nh
    out = bytearray(nw * nh * channels)
    for y in range(nh):
        sy = min(height - 1, int(y * height / nh))
        for x in range(nw):
            sx = min(width - 1, int(x * width / nw))
            si = (sy * width + sx) * channels; di = (y * nw + x) * channels
            out[di:di+channels] = pixels[si:si+channels]
    return bytes(out), nw, nh

def diff_frames(prev: bytes, cur: bytes, width: int, height: int, channels: int):
    """Return (diff_score 0..255, changed_rect (x,y,w,h) or None).
    Compares equal-sized buffers; caller handles geometry change."""
    if prev is None or len(prev) != len(cur): return 255, (0, 0, width, height)
    # SF-061: identical buffers are the common heartbeat case - the
    # bytes equality check is C-speed and exact, returning the same
    # (0, None) the per-pixel loop would, without the loop.
    if prev == cur: return 0, None
    total = 0; count = width * height; minx, miny, maxx, maxy = width, height, -1, -1
    row_len = width * channels
    for y in range(height):
        rbase = y * row_len
        # SF-061: an unchanged row (C-speed compare) contributes 0 to
        # the total and nothing to the bounding box - skip its pixels.
        if prev[rbase:rbase+row_len] == cur[rbase:rbase+row_len]: continue
        for x in range(width):
            base = rbase + x * channels; d = 0
            for c in range(channels):
                d = max(d, abs(cur[base+c] - prev[base+c]))
            total += d
            if d > 0:
                minx = min(minx, x); maxx = max(maxx, x); miny = min(miny, y); maxy = max(maxy, y)
    score = round(total / count) if count else 0
    if maxx < 0: return 0, None
    return score, (minx, miny, maxx - minx + 1, maxy - miny + 1)

@dataclass
class RawCapture:
    """One captured buffer from a target, before gating. pixels are the
    component under test (synthetic buffers exercise the real pipeline)."""
    pixels: bytes; width: int; height: int; channels: int = 3
    display: str = "main"; scale: float = 1.0; ts_s: float = 0.0
    pid: int = 0; start_time: float = 0.0; capturable: bool = True; foreign: bool = False

@dataclass
class Frame:
    seq: int; width: int; height: int; display: str; scale: float
    ts_s: float; changed_rect: object; diff: int; keyframe: bool
    payload: bytes; geometry_version: int; channels: int = 3
    def meta(self) -> dict:
        return {"seq": self.seq, "width": self.width, "height": self.height,
                "display": self.display, "scale": self.scale,
                "changed_rect": list(self.changed_rect) if self.changed_rect else [],
                "diff": self.diff, "keyframe": self.keyframe,
                "geometry_version": self.geometry_version, "ts_s": self.ts_s}
    def binary(self) -> bytes:
        return encode_binary(KIND_JPEG, self.ts_s, self.seq, self.payload)

class MediaQueue:
    """Newest-pending-only lossy queue for media. Superseded ids accounted."""
    def __init__(self, journal=None):
        self.journal = journal or Journal(); self.pending = None; self.skipped = []
    def put(self, frame: Frame):
        if self.pending is not None:
            self.skipped.append(self.pending.seq)
            self.journal.log("frame_skipped", f"seq={self.pending.seq} superseded by seq={frame.seq}")
        self.pending = frame; return frame
    def take(self):
        f = self.pending; self.pending = None; return f
    def discard_through(self, seq: int):
        """Ack handling: discard a pending frame at or below the acked seq."""
        if self.pending is not None and self.pending.seq <= seq:
            self.skipped.append(self.pending.seq)
            self.journal.log("frame_skipped", f"seq={self.pending.seq} discarded by ack {seq}")
            self.pending = None; return True
        return False

class ControlQueue:
    """Control traffic is never dropped for media pressure (Wire 8.2)."""
    def __init__(self): self.items = []
    def put(self, item): self.items.append(item)
    def take_all(self): out = list(self.items); self.items.clear(); return out
    def __len__(self): return len(self.items)

@dataclass
class FrameConfig:
    longest_edge: int = 1280; keyframe_interval_s: float = 2.0
    fps_desktop: float = 5.0; fps_live: float = 10.0; fps_game: float = 60.0
    material_diff: int = 1
    @classmethod
    def from_config(cls, cfg):
        if cfg is None: return cls()
        return cls(longest_edge=int(getattr(cfg, "frame_longest_edge", 1280)),
                   keyframe_interval_s=float(getattr(cfg, "frame_keyframe_interval_s", 2.0)),
                   fps_desktop=float(getattr(cfg, "frame_fps_desktop", 5.0)),
                   fps_live=float(getattr(cfg, "frame_fps_live", 10.0)),
                   fps_game=float(getattr(cfg, "frame_fps_game", 60.0)),
                   material_diff=int(getattr(cfg, "frame_material_diff", 1)))
    def fps_cap(self, profile: str) -> float:
        return {"live": self.fps_live, "game": self.fps_game}.get(profile, self.fps_desktop)

class FramePipeline:
    """Client-side sender: gate, keyframe, downscale, queue, account."""
    def __init__(self, config=None, journal=None, profile: str = "desktop"):
        self.cfg = FrameConfig.from_config(config); self.journal = journal or Journal()
        self.profile = profile; self.queue = MediaQueue(self.journal); self.control = ControlQueue()
        self.next_seq = 0; self.last_kept = None; self.last_delivered_at = None
        self.last_keyframe_at = None; self.geometry_version = 0; self.geometry = None
        self.bound_pid = None; self.bound_start = None; self.stopped = False
        self.stop_reason = ""; self.repick_required = False
    def bind_target(self, pid: int, start_time: float):
        self.bound_pid = pid; self.bound_start = start_time
    def _stop(self, reason: str, permanent: bool):
        self.stopped = True; self.stop_reason = reason; self.repick_required = True
        self.journal.log("frame_capture_stopped", f"{reason} permanent={permanent}")
        return {"sent": False, "stopped": True, "reason": reason, "repick_required": True}
    def submit(self, cap: RawCapture, now: float, reason: str = "change"):
        if self.stopped: return {"sent": False, "stopped": True, "reason": self.stop_reason, "repick_required": True}
        if cap.foreign:
            return self._stop("foreign frame for bound target; capture stopped permanently for this session", True)
        if self.bound_pid is not None and (cap.pid != self.bound_pid or cap.start_time != self.bound_start):
            return self._stop("target pid/start-time mismatch (possible pid reuse); capture stopped permanently for this session", True)
        if not cap.capturable:
            return self._stop("target uncapturable; frame flow stopped, re-pick required, no desktop frame substituted", False)
        geom = (cap.width, cap.height, cap.display)
        resized = self.geometry is not None and geom != self.geometry
        if resized: self.geometry_version += 1
        self.geometry = geom
        forced = reason in ("resize", "focus", "request") or resized or self.last_kept is None
        keyframe_due = self.last_keyframe_at is None or (now - self.last_keyframe_at) >= self.cfg.keyframe_interval_s
        # Downscale first, then diff in sent coordinates vs previous KEPT frame only.
        payload, nw, nh = downscale_pixels(cap.pixels, cap.width, cap.height, cap.channels, self.cfg.longest_edge)
        if self.last_kept is not None and (nw, nh) == (self.last_kept[1], self.last_kept[2]):
            score, rect = diff_frames(self.last_kept[0], payload, nw, nh, cap.channels)
        else: score, rect = 255, (0, 0, nw, nh)
        material = score >= self.cfg.material_diff and rect is not None
        is_keyframe = forced or keyframe_due
        if not material and not is_keyframe:
            return {"sent": False, "gated": True, "diff": score}
        if not material and is_keyframe:
            rect_out, diff_out = None, 0  # heartbeat keyframe: empty changed_rect
        else: rect_out, diff_out = rect, score
        frame = Frame(seq=self.next_seq, width=nw, height=nh, display=cap.display, scale=cap.scale,
                      ts_s=float(cap.ts_s), changed_rect=rect_out, diff=diff_out, keyframe=is_keyframe,
                      payload=payload, geometry_version=self.geometry_version, channels=cap.channels)
        self.next_seq += 1; self.queue.put(frame)
        if is_keyframe: self.last_keyframe_at = now
        self.journal.log("frame_queued", f"seq={frame.seq} keyframe={is_keyframe} diff={diff_out} geom_v={self.geometry_version}")
        return {"sent": True, "frame": frame, "keyframe": is_keyframe, "diff": diff_out}
    def deliver(self, now: float):
        """Consumer side of the sender queue: newest only, fps cap per profile.
        A change frame held by the rate cap stays pending; keyframes pass."""
        f = self.queue.pending
        if f is None: return None
        if not f.keyframe and self.last_delivered_at is not None:
            if (now - self.last_delivered_at) < 1.0 / self.cfg.fps_cap(self.profile): return None
        self.queue.take(); self.last_delivered_at = now
        self.last_kept = (f.payload, f.width, f.height)
        self.journal.log("frame_delivered", f"seq={f.seq}")
        return f
    def on_ack(self, seq: int) -> bool:
        return self.queue.discard_through(seq)
    def can_reference_geometry(self, geometry_version: int) -> bool:
        """A command may reference only the current geometry (resize rule)."""
        return (not self.stopped) and geometry_version == self.geometry_version

class FrameReceiver:
    """Brain-side receiver: meta immediately followed by binary; orphan
    binary dropped+logged; over-cap frames dropped with media_too_large."""
    def __init__(self, config=None, journal=None):
        self.cfg = FrameConfig.from_config(config); self.journal = journal or Journal()
        self.pending_meta = None; self.frames = []; self.errors = []
    def receive_meta(self, meta: dict):
        self.pending_meta = dict(meta); return None
    def receive_binary(self, data: bytes):
        if self.pending_meta is None:
            err = ProtocolError("orphan_binary", "binary payload with no preceding metadata; dropped")
            self.errors.append(err); self.journal.log("orphan_binary", err.message); return None, err
        header, rest = decode_binary(data)
        if header is None:
            self.pending_meta = None; self.errors.append(rest); return None, rest
        kind, ts, seq = header; meta = self.pending_meta; self.pending_meta = None
        if kind != KIND_JPEG or seq != meta.get("seq"):
            e = ProtocolError("bad_envelope", f"binary kind/seq does not match preceding metadata")
            self.errors.append(e); self.journal.log("frame_mismatch", e.message); return None, e
        if max(int(meta.get("width", 0)), int(meta.get("height", 0))) > self.cfg.longest_edge:
            e = ProtocolError(MEDIA_TOO_LARGE, f"frame longest edge exceeds configured cap {self.cfg.longest_edge}")
            self.errors.append(e); self.journal.log("error", f"{MEDIA_TOO_LARGE}: seq={seq}"); return None, e
        frame = {"meta": meta, "payload": data[HEADER_SIZE:], "kind": kind, "ts_s": ts, "seq": seq}
        self.frames.append(frame); self.journal.log("frame_received", f"seq={seq}")
        return frame, None
