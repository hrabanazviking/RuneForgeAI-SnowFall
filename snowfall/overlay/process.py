"""Overlay process supervision (SF-022). Plain child process, like the
SF-020 BrainHandle pattern: the client spawns it, teardown terminates
exactly the process it spawned, measured against the 500 ms teardown
budget. No service units."""
from __future__ import annotations
import json, subprocess, sys, time
from pathlib import Path

class OverlayProcess:
    def __init__(self, frame_file=None, compositor=""):
        self.frame_file = Path(frame_file) if frame_file else None
        self.compositor = str(compositor or "")
        self.process = None; self.spawned = False
    def start(self):
        cmd = [sys.executable, "-m", "snowfall.overlay", "--hold"]
        if self.frame_file: cmd += ["--frame-file", str(self.frame_file)]
        if self.compositor: cmd += ["--compositor", self.compositor]
        self.process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.spawned = True; return self
    def alive(self): return self.process is not None and self.process.poll() is None
    def latest_frame(self):
        if not self.frame_file or not self.frame_file.is_file(): return None
        lines = self.frame_file.read_text(encoding="utf-8").strip().splitlines()
        return json.loads(lines[-1]) if lines else None
    def wait_frame(self, timeout_s=5.0):
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            frame = self.latest_frame()
            if frame is not None: return frame
            time.sleep(0.02)
        return None
    def stop(self):
        """Terminate; returns teardown duration in ms."""
        if self.process is None: return 0.0
        t0 = time.monotonic()
        if self.process.poll() is None:
            self.process.terminate()
            try: self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill(); self.process.wait(timeout=2)
        ms = (time.monotonic() - t0) * 1000.0
        self.process = None; self.spawned = False; return ms
    def __enter__(self): return self.start()
    def __exit__(self, *exc): self.stop()
