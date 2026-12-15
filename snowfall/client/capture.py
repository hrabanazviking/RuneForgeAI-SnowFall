"""Portal screencast capture feeding the SF-004 pipeline (SF-020).

ScreencastSession drives the portal session lifecycle (create ->
select sources -> start -> open PipeWire remote) through a portal
transport, then turns PipeWire-format frames (BGRA, explicit stride,
the SPA video format shape a PipeWire stream delivers) into SF-004
RawCaptures and submits them to the real FramePipeline. Change
gating, keyframes and backpressure are SF-004's, unchanged.

Honesty rules: a denied grant yields a degraded session description
built with SF-003's own capability-report machinery - capture marked
unavailable, acting modes excluded - never a crash and never a silent
fallback to any other capture source. The PipeWire remote fd is held
for the session's life and closed on stop; frames arrive through
PipeWireFrameSource, whose real implementation reads framed buffers
from a PipeWire stream consumer and whose file/pipe form is used by
the headless battery (real bytes, real format conversion, real
pipeline). Frames reach submit_pw_frame()/pump_once() through
PipeWireFrameSource, which parses the framed-buffer stream a
PipeWire stream consumer writes (PWFR framing defined below). A
native libpipewire consumer binding is NOT in this slice: on a live
session the portal fd is opened and held, and pump_once() is the
single entry the live consumer feeds - recorded honestly in the PMM.
"""
from __future__ import annotations
import os, struct
from snowfall.protocol.frames import RawCapture, FramePipeline
from snowfall.protocol.negotiation import build_report, Display
from snowfall.client.portal import (PortalDenied, PortalUnavailable, PortalError,
                                    SOURCE_WINDOW, CURSOR_METADATA)

PW_HEADER = struct.Struct("<4sIIII")  # magic, width, height, stride, payload_len
PW_MAGIC = b"PWFR"

class PipeWireFrame:
    """One frame in PipeWire stream shape: BGRA pixels + stride."""
    def __init__(self, pixels: bytes, width: int, height: int, stride: int = 0, ts_s: float = 0.0, node_id: int = 0):
        self.pixels = bytes(pixels); self.width = int(width); self.height = int(height)
        self.stride = int(stride) if stride else self.width * 4
        self.ts_s = float(ts_s); self.node_id = int(node_id)
        if self.stride < self.width * 4: raise ValueError("stride smaller than width*4")
    def to_raw_capture(self, display="main", pid=0, start_time=0.0) -> RawCapture:
        """BGRA rows (stride-padded) -> tightly packed RGB for SF-004."""
        out = bytearray(self.width * self.height * 3)
        for y in range(self.height):
            src_row = y * self.stride; dst_row = y * self.width * 3
            for x in range(self.width):
                si = src_row + x * 4; di = dst_row + x * 3
                out[di] = self.pixels[si + 2]; out[di + 1] = self.pixels[si + 1]; out[di + 2] = self.pixels[si]
        return RawCapture(pixels=bytes(out), width=self.width, height=self.height, channels=3,
                          display=display, ts_s=self.ts_s, pid=pid, start_time=start_time)
    def encode(self) -> bytes:
        return PW_HEADER.pack(PW_MAGIC, self.width, self.height, self.stride, len(self.pixels)) + self.pixels
    @staticmethod
    def decode_from(buffer: bytes):
        if len(buffer) < PW_HEADER.size: return None, buffer
        magic, w, h, stride, n = PW_HEADER.unpack(bytes(buffer[:PW_HEADER.size]))
        if magic != PW_MAGIC: raise ValueError("bad PipeWire frame magic")
        if len(buffer) < PW_HEADER.size + n: return None, buffer
        frame = PipeWireFrame(bytes(buffer[PW_HEADER.size:PW_HEADER.size + n]), w, h, stride)
        return frame, buffer[PW_HEADER.size + n:]

class PipeWireFrameSource:
    """Reads PipeWireFrames from a byte stream (the PipeWire remote fd
    in production via a stream consumer writing this framing; a pipe or
    file in the headless battery - identical bytes either way)."""
    def __init__(self, stream):
        self.stream = stream; self._buf = b""; self.closed = False
    def next_frame(self):
        while True:
            frame, self._buf = PipeWireFrame.decode_from(self._buf)
            if frame is not None: return frame
            chunk = self.stream.read(65536) if hasattr(self.stream, "read") else os.read(self.stream, 65536)
            if not chunk: return None
            self._buf += chunk
    def close(self):
        self.closed = True
        try:
            if hasattr(self.stream, "close"): self.stream.close()
            else: os.close(self.stream)
        except OSError: pass

class ScreencastSession:
    """One portal screencast session. start() returns a status dict:
    {status: 'live', streams, node_id, size} on success, or
    {status: 'degraded', reason, report} when the grant is denied or
    the portal is unavailable - the SF-003 honest degraded session."""
    def __init__(self, transport, pipeline: FramePipeline | None = None, journal=None,
                 source_types: int = SOURCE_WINDOW, cursor_mode: int = CURSOR_METADATA):
        self.transport = transport; self.pipeline = pipeline; self.journal = journal
        self.source_types = source_types; self.cursor_mode = cursor_mode
        self.session_handle = ""; self.streams = []; self.pw_fd = None; self.frame_source = None
        self.live = False; self.degraded_reason = ""; self.report = None
        self.display = "main"
    def _log(self, kind, detail):
        if self.journal is not None: self.journal.log(kind, detail, "client")
    def _degraded(self, reason, displays):
        self.degraded_reason = reason; self.live = False
        probe = {"capture_path": False, "input_path": False, "mic": True, "ax": True}
        perms = {"capture": False, "input": False, "mic": True, "ax": True}
        self.report = build_report(probe, perms, displays or [Display(id="main", width_pt=800.0, height_pt=600.0, scale=1.0, origin=(0.0, 0.0), is_main=True)])
        self._log("capture_degraded", reason)
        return {"status": "degraded", "reason": reason, "report": self.report,
                "indicator": self.report.indicator(), "allowed_modes": list(self.report.allowed_modes)}
    def start(self, displays=None) -> dict:
        try:
            self.session_handle = self.transport.create_session()
            self.transport.select_sources(self.session_handle, self.source_types, self.cursor_mode)
            self.streams = self.transport.start(self.session_handle)
            self.pw_fd = self.transport.open_pipewire_remote(self.session_handle)
        except PortalDenied as exc:
            return self._degraded(f"screencast grant denied: {exc.message}", displays)
        except (PortalUnavailable, PortalError) as exc:
            return self._degraded(f"portal unavailable: {exc.message}", displays)
        if not self.streams:
            return self._degraded("portal returned no streams", displays)
        if self.pw_fd is not None:
            try: self.frame_source = PipeWireFrameSource(os.fdopen(self.pw_fd, "rb", buffering=0))
            except OSError: self.frame_source = None
        self.live = True
        self._log("capture_live", f"streams={len(self.streams)} node={self.streams[0]['node_id']}")
        return {"status": "live", "streams": self.streams, "node_id": self.streams[0]["node_id"],
                "size": self.streams[0].get("size"), "pw_fd": self.pw_fd}
    def submit_pw_frame(self, frame: PipeWireFrame, now: float, reason: str = "change"):
        """Feed one PipeWire-format frame through the real SF-004 pipeline."""
        if not self.live: raise RuntimeError("screencast session is not live")
        if self.pipeline is None: raise RuntimeError("no frame pipeline bound")
        cap = frame.to_raw_capture(display=self.display)
        res = self.pipeline.submit(cap, now, reason=reason)
        if not res.get("sent"): return None
        return self.pipeline.deliver(now)
    def pump_once(self, now: float, reason: str = "change"):
        """Read ONE framed buffer from the PipeWire stream source and
        feed it through the pipeline. None at end-of-stream."""
        if not self.live or self.frame_source is None: return None
        frame = self.frame_source.next_frame()
        if frame is None: return None
        frame.ts_s = float(now)
        return self.submit_pw_frame(frame, now, reason=reason)
    def stop(self) -> dict:
        was_live = self.live; self.live = False
        if self.frame_source is not None:
            self.frame_source.close(); self.frame_source = None; self.pw_fd = None
        elif self.pw_fd is not None:
            try: os.close(self.pw_fd)
            except OSError: pass
            self.pw_fd = None
        if self.session_handle:
            self.transport.close_session(self.session_handle); self.session_handle = ""
        self._log("capture_stopped", f"was_live={was_live}")
        return {"stopped": True, "was_live": was_live}
