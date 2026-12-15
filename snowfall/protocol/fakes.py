"""SnowFall fakes behind the REAL protocol interfaces (SF-007).
Clean-room, original code. TEST-ONLY: nothing in production code imports
this module, and production config can never select a fake (see the
load_config guard in snowfall/config.py: a provider value naming a fake
is refused). Fakes prove CONTRACTS only (Standing Rule): no real
capture, AX, or input proof is claimed here - that is Wave 4.

Three fakes:
- FakeClient: speaks the full protocol through the real SF-003
  negotiation, SF-004 frame pipeline, SF-005 snapshotter/registry and
  SF-006 dispatcher, but RECORDS every command it is asked to execute
  instead of injecting input. Its `injected` list is always empty; any
  test finding an entry there has found a defect. Held input is tracked
  as names only (keys/buttons a command asked to hold) so interruption
  can prove release.
- FakeBrain: a scripted planner. Each script step is a batch of command
  dicts (SF-006 command_from_dict shape); frame/geometry placeholders
  are re-based onto the current frame when the step is issued.
- FakeProvider: canned streamed responses with controllable delay and
  failure (timeout / dropped connection / malformed response). Every
  failure raises a specified ProviderError subclass - never a hang:
  the simulated delay is bounded by the caller's timeout budget.

Confirmation + interruption (Wire 14.4 live-suite analogues, seeded):
- A denied confirmation posts NO input: the command is invalidated,
  a permission-scope nack is produced, and nothing is recorded as
  executed.
- Double-Escape produces a `computer.input.nack` with scope `escape`:
  in-flight commands are invalidated, held input is released, and the
  session mode drops to dry-run until explicitly re-chosen.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from snowfall.protocol.ax import AXNode, AxSnapshotter, SnapshotRegistry
from snowfall.protocol.commands import Command, CommandDispatcher, command_from_dict
from snowfall.protocol.core import Journal
from snowfall.protocol.frames import FramePipeline, RawCapture
from snowfall.protocol.negotiation import SessionNegotiation

FAKE_CLIENT_NAME = "snowfall-fake-client"
PROVIDER_FAILURES = (None, "timeout", "drop", "malformed")

# ---- fake provider ----
class ProviderError(Exception):
    code = "provider_error"
class ProviderTimeout(ProviderError):
    code = "provider_timeout"
class ProviderDropped(ProviderError):
    code = "provider_dropped"
class ProviderMalformed(ProviderError):
    code = "provider_malformed"

class FakeProvider:
    """Canned streamed provider. Chunks are dicts {text: str}; stream()
    yields them in order after a simulated delay. collect() is the
    consuming contract: it enforces the caller's timeout budget and
    validates every chunk, raising the specified failure instead of
    hanging or returning partial/garbled text as if it were good."""
    def __init__(self, chunks=("planned ", "step"), delay_s: float = 0.0,
                 failure=None, name: str = "fake-provider"):
        if failure not in PROVIDER_FAILURES: raise ValueError(f"unknown fake provider failure {failure!r}")
        self.chunks = list(chunks); self.delay_s = float(delay_s)
        self.failure = failure; self.name = name; self.calls = 0
    def stream(self, timeout_s: float = 5.0):
        self.calls += 1
        budget = float(timeout_s) if timeout_s else 5.0
        if self.failure == "timeout" or self.delay_s > budget:
            # Bounded wait: sleep only up to the budget, then fail as specified.
            time.sleep(min(budget, 0.05))
            raise ProviderTimeout(f"fake provider exceeded the {budget}s timeout budget (delay {self.delay_s}s)")
        if self.delay_s: time.sleep(min(self.delay_s, 0.05))
        for i, chunk in enumerate(self.chunks):
            if self.failure == "drop" and i >= 1:
                raise ProviderDropped("fake provider dropped the connection mid-stream")
            if self.failure == "malformed":
                yield {"unexpected": chunk}  # no 'text' field: malformed by contract
            elif isinstance(chunk, dict):
                yield chunk
            else:
                yield {"text": str(chunk)}
        if self.failure == "drop" and len(self.chunks) <= 1:
            raise ProviderDropped("fake provider dropped the connection mid-stream")
    def collect(self, timeout_s: float = 5.0) -> str:
        parts = []
        for chunk in self.stream(timeout_s=timeout_s):
            if not isinstance(chunk, dict) or not isinstance(chunk.get("text"), str):
                raise ProviderMalformed(f"fake provider chunk is malformed: {chunk!r}")
            parts.append(chunk["text"])
        return "".join(parts)

# ---- fake brain ----
class FakeBrain:
    """Scripted planner. script: list of steps; each step is a list of
    command dicts. A command dict whose frame_seq/geometry_version is
    None is re-based onto the frame the brain is shown when planning."""
    def __init__(self, script=(), provider=None):
        self.script = [list(step) for step in script]
        self.provider = provider; self.asked = []
        self._step = 0
    def ask_provider(self, prompt: str = "plan", timeout_s: float = 5.0) -> str:
        if self.provider is None: raise ProviderError("fake brain has no provider configured")
        self.asked.append(prompt)
        return self.provider.collect(timeout_s=timeout_s)
    def next_commands(self, frame_seq=None, geometry_version=None):
        if self._step >= len(self.script): return []
        step = self.script[self._step]; self._step += 1
        out = []
        for i, raw in enumerate(step):
            d = dict(raw)
            if d.get("frame_seq") is None and frame_seq is not None: d["frame_seq"] = frame_seq
            if d.get("geometry_version") is None and geometry_version is not None: d["geometry_version"] = geometry_version
            out.append(command_from_dict(d, seq=i))
        return out
    @property
    def exhausted(self) -> bool: return self._step >= len(self.script)

# ---- fake client ----
FULL_PROBE = {"capture_path": True, "input_path": True, "ax": True, "mic": True, "provider_reachable": True}
ALL_PERMISSIONS = {"capture": True, "input": True, "mic": True, "ax": True}
DEFAULT_DISPLAY = {"id": "main", "width_pt": 800.0, "height_pt": 600.0, "scale": 1.0, "origin": [0.0, 0.0], "is_main": True}

class FakeClient:
    """Full-protocol fake client. The harness-facing interface is:
    negotiate() / capture_frame() / snapshot() / dispatch() /
    confirm_and_dispatch() / begin_in_flight() / hold() /
    double_escape() / teardown(). A real client implementing the same
    interface can be swapped in with no scenario change (proven in
    SF-020; open obligation recorded in PROJECT_MEMORY_MAP)."""
    def __init__(self, config=None, journal=None, mode: str = "drive", seat: str = "seat-0"):
        self.config = config; self.journal = journal or Journal()
        self.mode = mode; self.seat = seat
        self.recorded: list = []      # every command asked of the client, in order
        self.injected: list = []      # MUST stay empty: a fake never injects
        self.held: list = []          # names of inputs currently held
        self.in_flight: list = []     # cmd_ids begun but not yet completed
        self.invalidated: list = []   # cmd_ids invalidated by nack/deny
        self.nacks: list = []
        self.pipeline = FramePipeline(config, self.journal)
        self.snapshotter = AxSnapshotter(config, self.journal)
        self.registry = SnapshotRegistry(self.journal)
        self.dispatcher = CommandDispatcher(config, self.journal, snapshots=self.registry,
                                            recorder=self._record, session_mode=mode)
        self.negotiation = None; self.outcome = None; self.session_id = ""
        self.current_frame = None; self.current_table = None
        self.torn_down = False
    # -- negotiation (real SF-003) --
    def hello_body(self) -> dict:
        token = getattr(self.config, "install_token", "") if self.config else ""
        return {"client": {"name": FAKE_CLIENT_NAME}, "protocol_version": 1,
                "modes": ["dry-run", "guide", "background", "drive", "game"],
                "mode": self.mode, "capabilities": ["capture", "input", "ax", "mic", "text"],
                "displays": [dict(DEFAULT_DISPLAY)], "seat": self.seat,
                "input_backend": "fake-recorder", "token": token}
    def negotiate(self, probe=None, permissions=None) -> object:
        self.negotiation = SessionNegotiation(self.config, journal=self.journal)
        self.outcome = self.negotiation.negotiate("session.create", self.hello_body(),
                                                  probe_data=probe if probe is not None else dict(FULL_PROBE),
                                                  permissions=permissions if permissions is not None else dict(ALL_PERMISSIONS))
        if self.outcome.ok: self.session_id = self.outcome.session_id
        return self.outcome
    # -- frames (real SF-004) --
    def capture_frame(self, pixels: bytes, width: int = 8, height: int = 8, channels: int = 3, now: float = 1.0, reason: str = "request"):
        cap = RawCapture(pixels=pixels, width=width, height=height, channels=channels, ts_s=now)
        res = self.pipeline.submit(cap, now, reason=reason)
        if not res.get("sent"): return None
        frame = self.pipeline.deliver(now)
        self.current_frame = frame
        if frame is not None:
            self.dispatcher.note_frame(frame.seq, geometry_version=frame.geometry_version, target_id="app:fixture")
        return frame
    # -- snapshots (real SF-005) --
    def snapshot(self, root: AXNode, query_id: str = "q1"):
        if self.current_frame is None: raise RuntimeError("snapshot requested before any frame")
        f = self.current_frame
        result, table = self.snapshotter.handle_query({"query_id": query_id}, root, frame_seq=f.seq,
                                                      frame_width=f.width, frame_height=f.height,
                                                      scale=f.scale, geometry_version=f.geometry_version)
        self.registry.register(table); self.current_table = table
        return result, table
    # -- commands (real SF-006 dispatcher, recorder = this fake) --
    def _record(self, record: dict):
        rec = dict(record); self.recorded.append(rec)
        # Held-input bookkeeping from the recorded command only: a
        # 'key hold:<name>' / 'click hold:<name>' argument holds <name>.
        args = str(rec.get("args", ""))
        # dispatcher records carry no payload; held names ride the verb line via target dict in tests
        held = rec.get("held")
        if held: self.hold(str(held))
        return rec
    def hold(self, name: str):
        if name not in self.held: self.held.append(name)
    def release_all(self) -> list:
        released = list(self.held); self.held.clear(); return released
    def begin_in_flight(self, cmd_id: str):
        if cmd_id not in self.in_flight: self.in_flight.append(cmd_id)
    def dispatch(self, commands) -> object:
        cmds = list(commands)
        for c in cmds: self.begin_in_flight(c.cmd_id)
        outcome = self.dispatcher.dispatch_batch(cmds)
        done_ids = {r.get("cmd_id") for r in outcome.results}
        self.in_flight = [c for c in self.in_flight if c not in done_ids]
        # A recorded execution may ask to hold an input: convention is a
        # command target dict {"hold": name} on coordinate/key verbs.
        for c in cmds:
            t = c.target if isinstance(c.target, dict) else {}
            if t.get("hold") and c.cmd_id in {r.get("cmd_id") for r in outcome.results if r.get("status") == "ok"}:
                self.hold(str(t["hold"]))
        return outcome
    # -- confirmation (Wire 14.4 analogue: denied posts no input) --
    def confirm_and_dispatch(self, cmd: Command, decision: str) -> dict:
        if decision not in ("allow", "deny"): raise ValueError(f"bad confirmation decision {decision!r}")
        self.begin_in_flight(cmd.cmd_id)
        if decision == "deny":
            self.in_flight.remove(cmd.cmd_id); self.invalidated.append(cmd.cmd_id)
            nack = {"type": "computer.input.nack", "scope": "permission",
                    "cmd_ids": [cmd.cmd_id], "released": self.release_all()}
            self.nacks.append(nack)
            self.journal.log("confirmation_denied", f"cmd_id={cmd.cmd_id} no-input", self.mode)
            return {"outcome": "deny", "posted_input": False, "nack": nack, "result": None}
        outcome = self.dispatch([cmd])
        res = outcome.results[0] if outcome.results else None
        return {"outcome": "allow", "posted_input": bool(res and res.get("status") == "ok" and self.mode != "dry-run"),
                "nack": None, "result": res}
    # -- interruption (Wire 7.2 / 14.4: double-Escape nack) --
    def double_escape(self) -> dict:
        invalidated = list(self.in_flight); self.in_flight.clear()
        self.invalidated.extend(invalidated)
        nack = {"type": "computer.input.nack", "scope": "escape",
                "cmd_ids": invalidated, "released": self.release_all()}
        self.nacks.append(nack)
        self.mode = "dry-run"; self.dispatcher.session_mode = "dry-run"
        self.journal.log("double_escape", f"invalidated={invalidated} mode=dry-run", self.mode)
        return nack
    # -- teardown --
    def teardown(self) -> dict:
        released = self.release_all()
        invalidated = list(self.in_flight); self.in_flight.clear(); self.invalidated.extend(invalidated)
        self.torn_down = True
        self.journal.log("teardown", f"released={released}", self.mode)
        return {"released": released, "invalidated": invalidated, "torn_down": True}
