"""On-demand launch (SF-001): the client spawns the brain as a plain child
process when no brain answers, and adopts an existing brain without owning
its lifetime. Quitting kills exactly a brain it spawned, never an adopted one.
No service units are created or used."""
from __future__ import annotations
import os, shlex, socket, subprocess, sys, time
from snowfall.config import Config

def brain_answers(config: Config, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((config.host, config.port), timeout=timeout) as s:
            s.sendall(b"ping\n")
            return s.recv(1024).startswith(b"snowfall-brain")
    except OSError:
        return False

class BrainHandle:
    def __init__(self, config: Config):
        self.config = config
        self.process: subprocess.Popen | None = None
        self.spawned = False
    @property
    def adopted(self) -> bool:
        return not self.spawned
    def ensure(self, spawn_timeout: float = 10.0) -> "BrainHandle":
        if brain_answers(self.config):
            self.spawned = False
            return self
        cmd = shlex.split(self.config.brain_command) if self.config.brain_command else [sys.executable, "-m", "snowfall.brain"]
        env = dict(os.environ)
        env["SNOWFALL_HOST"] = self.config.host
        env["SNOWFALL_PORT"] = str(self.config.port)
        env["SNOWFALL_MODE"] = self.config.mode
        self.process = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.spawned = True
        deadline = time.monotonic() + spawn_timeout
        while time.monotonic() < deadline:
            if brain_answers(self.config):
                return self
            if self.process.poll() is not None:
                raise RuntimeError(f"brain exited early with code {self.process.returncode}")
            time.sleep(0.05)
        self.close()
        raise TimeoutError("brain did not answer within spawn timeout")
    def close(self):
        if self.spawned and self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try: self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill(); self.process.wait(timeout=5)
        self.process = None
        self.spawned = False
    def __enter__(self): return self.ensure()
    def __exit__(self, *exc): self.close()
