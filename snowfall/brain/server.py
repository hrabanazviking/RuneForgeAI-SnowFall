"""Minimal brain endpoint for SF-001: binds the configured address and
answers a plain-text ping so the launcher/client can prove liveness.
No capture, input, or model calls live here (later slices)."""
from __future__ import annotations
import socket, threading
from snowfall.config import Config

class BrainServer:
    def __init__(self, config: Config):
        self.config = config
        self._sock = None
        self._thread = None
        self._stopping = threading.Event()
    def start(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((self.config.host, self.config.port))
        s.listen(16)
        s.settimeout(0.2)
        self._sock = s
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self
    @property
    def address(self):
        return self._sock.getsockname() if self._sock else (self.config.host, self.config.port)
    def _serve(self):
        while not self._stopping.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                try:
                    data = conn.recv(1024)
                    if data.strip().lower().startswith(b"ping"):
                        conn.sendall(b"snowfall-brain/1 ok\n")
                    else:
                        conn.sendall(b"snowfall-brain/1 unknown\n")
                except OSError:
                    pass
    def stop(self):
        self._stopping.set()
        if self._sock:
            try: self._sock.close()
            except OSError: pass
        if self._thread:
            self._thread.join(timeout=2)
