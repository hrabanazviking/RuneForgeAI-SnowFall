"""Terminal mastery (SF-065). Clean-room, original code.
Claim C-196 (docs/ROADMAP.md, docs/CLAIMS.md).
The terminal grades itself out loud, and mastery is treating that
as a perception-action discipline rather than a text dump:
- THE LOOP: a command is issued only at a proven prompt, its output
  is perceived as it arrives, and the loop closes only when the
  prompt returns. Issuing a command while a process still runs is
  refused - the terminal is busy, and pretending otherwise would
  interleave two processes' output into one unreadable stream.
- EXIT CODES AS VERDICTS: every finished process yields an
  ExitVerdict - success (0), failure (the code, named), command-not-
  found (127, named as its own case), or signalled (killed by a
  named signal). A task is proven by its own output and exit status:
  a run proves only when the exit code matches the expectation
  (exit 0 by default), every output expectation is found in the
  output actually produced, and the prompt has returned.
- LONG PROCESSES AWAITED ON REAL SIGNALS: a long process is started
  and awaited by name - "output", "exited" - polling the backend's
  real signal record. A signal that never arrives within the budget
  raises TerminalTimeout naming the signal; a process that exits
  without emitting the awaited signal is named as such. Completion
  is never assumed from elapsed time.
- TUI NAVIGATION BY TEXT GRID: the screen is perceived as a text
  grid - rows, columns, findable text. Navigation moves the cursor
  with arrow keys to a label the grid actually shows and proves the
  landing by cursor read-back; a label the grid does not show is
  refused, never guessed at.
- HONEST LIMITS: the shipped backend is an in-memory fixture shell
  standing where a real PTY backend binds on a live seat; no live
  terminal, PTY, or TUI application was driven, live_proven=False.
"""
from __future__ import annotations
import shlex, time
from dataclasses import dataclass, field
from snowfall.brain.rulebook import classify_action

class TerminalRefused(Exception):
    """A terminal operation refused by discipline, naming why."""
class TerminalTimeout(Exception):
    """An awaited signal never arrived within its budget."""
class TerminalProofError(Exception):
    """A read-back contradicts the claimed terminal state."""

@dataclass(frozen=True)
class ExitVerdict:
    exit_code: object = None; kind: str = ""; ok: bool = False; signal: str = ""
    def describe(self):
        if self.kind == "success": return "exit 0: success"
        if self.kind == "signalled": return f"killed by signal {self.signal}"
        if self.kind == "not_found": return "exit 127: command not found"
        return f"exit {self.exit_code}: failure"

def verdict_for(exit_code, signal_name=""):
    if signal_name:
        return ExitVerdict(None, "signalled", False, str(signal_name))
    if exit_code is None:
        raise TerminalRefused("no verdict for a process that has not exited")
    code = int(exit_code)
    if code == 0: return ExitVerdict(0, "success", True)
    if code == 127: return ExitVerdict(127, "not_found", False)
    return ExitVerdict(code, "failure", False)

@dataclass(frozen=True)
class TextGrid:
    rows: tuple = ()
    @property
    def width(self): return max((len(r) for r in self.rows), default=0)
    def line(self, row):
        if row < 0 or row >= len(self.rows): raise TerminalRefused(f"grid row {row} out of range (0..{len(self.rows)-1})")
        return self.rows[row]
    def find(self, text):
        needle = str(text)
        for r, row in enumerate(self.rows):
            c = row.find(needle)
            if c >= 0: return (r, c)
        return None
    def find_all(self, text):
        needle = str(text); out = []
        for r, row in enumerate(self.rows):
            start = 0
            while True:
                c = row.find(needle, start)
                if c < 0: break
                out.append((r, c)); start = c + 1
        return tuple(out)
    def region(self, first, last):
        if first < 0 or last < first or last >= len(self.rows):
            raise TerminalRefused(f"grid region {first}..{last} out of range")
        return self.rows[first:last + 1]
    def text(self): return "\n".join(self.rows)

def parse_grid(text):
    lines = [ln.rstrip("\r") for ln in str(text).split("\n")]
    while lines and lines[-1] == "": lines.pop()
    return TextGrid(tuple(lines))

@dataclass
class ProcessHandle:
    pid: int = 0; command: str = ""; state: str = "running"
    exit_code: object = None; signal_name: str = ""
    output_lines: list = field(default_factory=list); signals: list = field(default_factory=list)
    polls_left: int = 0; chunks: list = field(default_factory=list)
    @property
    def output(self): return "\n".join(self.output_lines)

class MemoryTerminalBackend:
    """In-memory fixture shell. Handlers are data: fn(args, stdin) ->
    dict(exit_code=, chunks=[[...lines per poll...]], signal=).
    A process exits only when poll() has drained its chunks - long
    processes are real state machines here, not sleeps."""
    def __init__(self, prompt="$ "):
        self.prompt = prompt; self._handlers = {}; self._next_pid = 1000
        self.screen_lines = [prompt]; self.cursor = (0, 0); self.key_log = []
        self.show_prompt = True; self._procs = {}
        self.register("echo", lambda a, s: {"exit_code": 0, "chunks": [[" ".join(a)]]})
        self.register("true", lambda a, s: {"exit_code": 0, "chunks": []})
        self.register("false", lambda a, s: {"exit_code": 1, "chunks": []})
        self.register("pwd", lambda a, s: {"exit_code": 0, "chunks": [["/home/fixture"]]})
        self.register("whoami", lambda a, s: {"exit_code": 0, "chunks": [["fixture"]]})
    def register(self, name, handler): self._handlers[str(name)] = handler
    def spawn(self, command_line, stdin=""):
        try: parts = shlex.split(command_line)
        except ValueError as e: raise TerminalRefused(f"unparsable command {command_line!r}: {e}")
        if not parts: raise TerminalRefused("empty command")
        self._next_pid += 1
        h = ProcessHandle(pid=self._next_pid, command=command_line)
        h.signals.append("started")
        handler = self._handlers.get(parts[0])
        if handler is None:
            result = {"exit_code": 127, "chunks": [[f"{parts[0]}: command not found"]]}
        else:
            result = handler(parts[1:], stdin) or {}
        h.chunks = [list(c) for c in result.get("chunks", [])]
        h.polls_left = len(h.chunks)
        h._exit_code = int(result.get("exit_code", 0)); h._signal = str(result.get("signal", ""))
        self._procs[h.pid] = h
        if self.screen_lines and self.screen_lines[-1] == self.prompt: self.screen_lines.pop()
        self.screen_lines.append(f"{self.prompt}{command_line}")
        return h
    def poll(self, handle):
        h = self._procs[handle.pid]
        if h.state == "exited": return h
        if h.chunks:
            lines = h.chunks.pop(0); h.output_lines.extend(lines)
            self.screen_lines.extend(lines)
            if "output" not in h.signals or h.signals[-1] != "output": h.signals.append("output")
            h.polls_left = len(h.chunks)
        if not h.chunks:
            h.state = "exited"; h.exit_code = h._exit_code; h.signal_name = h._signal
            h.signals.append("exited")
            if self.show_prompt: self.screen_lines.append(self.prompt)
        return h
    def signals(self, handle): return tuple(self._procs[handle.pid].signals)
    def screen_text(self): return "\n".join(self.screen_lines)
    def set_screen(self, lines):
        self.screen_lines = [str(x) for x in lines]; self.cursor = (0, 0)
    def send_key(self, key):
        self.key_log.append(key)
        r, c = self.cursor; rows = self.screen_lines
        if key == "Down": r = min(r + 1, max(0, len(rows) - 1))
        elif key == "Up": r = max(r - 1, 0)
        elif key == "Right": c = c + 1
        elif key == "Left": c = max(c - 1, 0)
        elif key in ("Home",): c = 0
        else: raise TerminalRefused(f"fixture backend cannot send key {key!r}")
        if rows: c = min(c, len(rows[r]))
        self.cursor = (r, c)
        return self.cursor
    def read_cursor(self): return self.cursor

@dataclass
class RunResult:
    command: str = ""; exit_code: object = None; verdict: object = None
    output: str = ""; proven: bool = False; reasons: tuple = ()
    prompt_returned: bool = False; duration_ms: float = 0.0
    action_class: str = "type"; live_proven: bool = False

@dataclass
class AwaitResult:
    signal: str = ""; waited_ms: float = 0.0; polls: int = 0; live_proven: bool = False

@dataclass
class NavResult:
    label: str = ""; row: int = -1; col: int = -1; moves: tuple = (); live_proven: bool = False

@dataclass
class TaskProof:
    steps: tuple = (); proven: bool = False; failed_step: int = -1; live_proven: bool = False

@dataclass
class TerminalConfig:
    enabled: bool = True; await_timeout_ms: float = 30000.0
    poll_interval_ms: float = 5.0; max_command_chars: int = 4096
    require_prompt_proof: bool = True

class TerminalService:
    def __init__(self, backend, config=None, clock=None, sleeper=None):
        self.backend = backend; self.config = config or TerminalConfig()
        self._clock = clock or time.monotonic
        self._sleeper = sleeper or (lambda ms: time.sleep(ms / 1000.0))
        self._busy = None
    def _check_ready(self, command):
        if not self.config.enabled: raise TerminalRefused("terminal is disabled by configuration")
        if not str(command or "").strip(): raise TerminalRefused("empty command")
        if len(str(command)) > int(self.config.max_command_chars):
            raise TerminalRefused(f"command exceeds {self.config.max_command_chars} characters")
        if self._busy is not None and self._busy.state == "running":
            raise TerminalRefused(f"terminal busy: {self._busy.command!r} still running (prompt not returned)")
    def start(self, command):
        self._check_ready(command)
        h = self.backend.spawn(str(command))
        self._busy = h
        return h
    def await_signal(self, handle, signal, timeout_ms=None):
        budget = float(self.config.await_timeout_ms if timeout_ms is None else timeout_ms)
        t0 = self._clock(); polls = 0
        while True:
            if signal in self.backend.signals(handle):
                return AwaitResult(signal, (self._clock() - t0) * 1000.0, polls)
            if handle.state == "exited":
                raise TerminalRefused(f"process {handle.command!r} exited without signal {signal!r} (signals seen: {list(self.backend.signals(handle))})")
            if (self._clock() - t0) * 1000.0 >= budget:
                raise TerminalTimeout(f"signal {signal!r} never arrived within {budget:g} ms for {handle.command!r}")
            self.backend.poll(handle); polls += 1
            self._sleeper(float(self.config.poll_interval_ms))
    def run(self, command, expect_exit=None, expect_output=None, timeout_ms=None, payload=None):
        t0 = self._clock()
        h = self.start(command)
        try: self.await_signal(h, "exited", timeout_ms)
        finally:
            if h.state == "exited": self._busy = None
        verdict = verdict_for(h.exit_code, h.signal_name)
        reasons = []
        expected = 0 if expect_exit is None else int(expect_exit)
        if h.signal_name: reasons.append(f"process killed by signal {h.signal_name}")
        elif int(h.exit_code) != expected: reasons.append(f"exit {h.exit_code} != expected {expected}")
        if expect_output is not None:
            needles = (expect_output,) if isinstance(expect_output, str) else tuple(expect_output)
            for n in needles:
                if str(n) not in h.output: reasons.append(f"output missing {n!r}")
        grid = parse_grid(self.backend.screen_text())
        prompt_returned = bool(grid.rows) and grid.rows[-1].startswith(self.backend.prompt.rstrip()) if hasattr(self.backend, "prompt") else False
        if self.config.require_prompt_proof and not prompt_returned:
            reasons.append("prompt did not return after exit")
        cls = classify_action("run", payload or {})
        return RunResult(str(command), h.exit_code, verdict, h.output,
                         not reasons, tuple(reasons), prompt_returned,
                         (self._clock() - t0) * 1000.0, cls, False)
    def prove_task(self, steps):
        results = []; failed = -1
        for i, step in enumerate(steps):
            if isinstance(step, str): step = {"command": step}
            r = self.run(step["command"], step.get("expect_exit"), step.get("expect_output"))
            results.append(r)
            if not r.proven and failed < 0: failed = i
        return TaskProof(tuple(results), failed < 0, failed, False)
    def read_grid(self): return parse_grid(self.backend.screen_text())
    def navigate_to(self, label):
        grid = self.read_grid()
        spot = grid.find(label)
        if spot is None: raise TerminalRefused(f"label {label!r} is not on the terminal grid - refusing to guess")
        row, col = spot; cr, cc = self.backend.read_cursor(); moves = []
        while cr < row: self.backend.send_key("Down"); moves.append("Down"); cr += 1
        while cr > row: self.backend.send_key("Up"); moves.append("Up"); cr -= 1
        while cc < col: self.backend.send_key("Right"); moves.append("Right"); cc += 1
        while cc > col: self.backend.send_key("Left"); moves.append("Left"); cc -= 1
        landed = self.backend.read_cursor()
        if landed != (row, col):
            raise TerminalProofError(f"cursor read-back {landed} != target {(row, col)} for {label!r}")
        return NavResult(str(label), row, col, tuple(moves), False)
