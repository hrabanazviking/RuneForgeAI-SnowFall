"""SnowFall session negotiation, capabilities, permission checks (SF-003).
Clean-room, original code. Builds on SF-002 envelope + frozen state machine.

Wire mapping: Roadmap 'hello' == Wire 'session.create' (SPEC 4.1) and must
be the FIRST message on a connection; any other first message is refused
with 'session_not_established'. Brain reply 'welcome' == Wire
'session.created' (SPEC 4.2). Negotiation walks the frozen SF-002 states:
DISCONNECTED -> PROBING -> PERMISSION_CHECK -> INTRO_DRY_RUN -> READY.

TENSION 6 (pending schema decision, flagged, NOT blocking): SPEC Wire 16
leaves a per-install token on loopback unadopted. SF-003 implements the
ROADMAP-required per-install random token anyway: the expected token comes
only from config / env / a keyring reference resolved into config, is
compared in constant time, and is NEVER logged or journalled. Whether the
token enters the frozen Wire schema is a schema decision still owed.

Refusals (SPEC 4.5): a refused session produces exactly one structured
error and NO further traffic: unsupported_mode, unsupported_capability,
bad_session_create, version_mismatch (plus auth_failed,
session_not_established, session_already_live for the SF-003 rules).
"""
from __future__ import annotations
import hmac, secrets, time
from dataclasses import dataclass, field
from snowfall.protocol.core import Journal, ProtocolError, State, StateMachine

SUPPORTED_MODES = ("dry-run", "guide", "background", "drive", "game")
ACTING_MODES = ("background", "drive", "game")
KNOWN_CAPABILITIES = ("capture", "input", "ax", "mic", "text", "voice",
                      "ax.query", "ax.elements", "live", "voice.out")
REFUSAL_CODES = ("unsupported_mode", "unsupported_capability",
                 "bad_session_create", "version_mismatch")
BRAIN_NAME = "snowfall-brain"
BRAIN_VERSION = "1"

def generate_install_token() -> str:
    """Per-install random token. Generated at install/first-run, stored in
    config/keyring only - never in code, never logged."""
    return secrets.token_hex(32)

def resolve_capture(target_app, capture):
    """SPEC 4.4: target_app + omitted capture => 'app', never full-screen."""
    if capture:
        return capture
    return "app" if target_app else "screen"

@dataclass
class Display:
    id: str; width_pt: float; height_pt: float; scale: float
    origin: tuple; is_main: bool = False
    def expected_px(self):
        return (round(self.width_pt * self.scale), round(self.height_pt * self.scale))

def parse_display(raw):
    """Measured geometry only: every field must be present and positive;
    a defaulted scale/geometry is a defect (SPEC 4.3)."""
    if not isinstance(raw, dict):
        return None, ProtocolError("bad_session_create", "display entry is not an object", fatal=True)
    for name in ("id", "width_pt", "height_pt", "scale", "origin"):
        if name not in raw:
            return None, ProtocolError("bad_session_create", f"display missing measured field: {name}", fatal=True)
    try:
        d = Display(id=str(raw["id"]), width_pt=float(raw["width_pt"]),
                    height_pt=float(raw["height_pt"]), scale=float(raw["scale"]),
                    origin=(float(raw["origin"][0]), float(raw["origin"][1])),
                    is_main=bool(raw.get("is_main", False)))
    except Exception:
        return None, ProtocolError("bad_session_create", "display geometry is not numeric", fatal=True)
    if d.width_pt <= 0 or d.height_pt <= 0 or d.scale <= 0:
        return None, ProtocolError("bad_session_create", "display geometry must be measured and positive", fatal=True)
    return d, None

@dataclass
class CapabilityReport:
    capture: str = "unavailable"; input: str = "unavailable"
    ax: str = "unavailable"; mic: str = "unavailable"
    provider_reachable: bool = False; voice_available: bool = False
    text_available: bool = True
    allowed_modes: list = field(default_factory=lambda: ["dry-run", "guide"])
    blocked: dict = field(default_factory=dict)
    anomaly: str = ""
    probe_elapsed_s: float = 0.0; probe_budget_s: float = 5.0
    probe_over_budget: bool = False
    def to_dict(self):
        return {"capture": self.capture, "input": self.input, "ax": self.ax,
                "mic": self.mic, "provider_reachable": self.provider_reachable,
                "voice_available": self.voice_available, "text_available": self.text_available,
                "allowed_modes": list(self.allowed_modes), "blocked": dict(self.blocked),
                "anomaly": self.anomaly, "probe_elapsed_s": round(self.probe_elapsed_s, 4),
                "probe_budget_s": self.probe_budget_s, "probe_over_budget": self.probe_over_budget}
    def indicator(self) -> str:
        """Plain-language session indicator text."""
        if self.anomaly:
            return f"Paused: {self.anomaly} Please check the display setup."
        if self.blocked:
            reasons = "; ".join(self.blocked.values())
            return (f"{reasons} Acting modes are blocked; "
                    f"you can use: {', '.join(self.allowed_modes)}.")
        return f"Ready. Modes available: {', '.join(self.allowed_modes)}."

def build_report(probe: dict, permissions: dict, displays, capture_sizes=None,
                 budget_s: float = 5.0, elapsed_s: float = 0.0) -> CapabilityReport:
    """probe: measured availability {capture_path, input_path, ax, mic,
    provider_reachable}. permissions: per-capability grants {capture,
    input, mic, ax} checked separately. Honest degradation, never silent."""
    rep = CapabilityReport(probe_budget_s=float(budget_s), probe_elapsed_s=float(elapsed_s))
    rep.probe_over_budget = rep.probe_elapsed_s > rep.probe_budget_s
    def status(avail_key, perm_key):
        if not probe.get(avail_key): return "unavailable"
        if not permissions.get(perm_key, False): return "denied"
        return "available"
    rep.capture = status("capture_path", "capture")
    rep.input = status("input_path", "input")
    rep.ax = status("ax", "ax")
    rep.mic = status("mic", "mic")
    rep.provider_reachable = bool(probe.get("provider_reachable"))
    rep.voice_available = rep.mic == "available"
    rep.text_available = True
    if rep.capture != "available":
        rep.blocked["capture"] = "Screen capture is not available or not permitted, so SnowFall cannot see the screen."
    if rep.input != "available":
        rep.blocked["input"] = "Input control is not available or not permitted (for example no Wayland input path), so SnowFall cannot click or type for you."
    if rep.mic != "available":
        rep.blocked["mic"] = "Microphone is not available or not permitted, so voice is unavailable; text still works."
    if rep.ax != "available":
        rep.blocked["ax"] = "Accessibility reading is not available or not permitted, so SnowFall works from vision only."
    if rep.capture == "available" and rep.input == "available":
        rep.allowed_modes = list(SUPPORTED_MODES)
    else:
        rep.allowed_modes = ["dry-run", "guide"]
    if capture_sizes:
        by_id = {d.id: d for d in displays}
        for disp_id, size in capture_sizes.items():
            d = by_id.get(disp_id)
            if d is None: continue
            exp = d.expected_px()
            if tuple(size) != exp:
                rep.anomaly = (f"Display {disp_id} geometry disagrees with capture: "
                               f"display is {d.width_pt}x{d.height_pt} pt at scale {d.scale} "
                               f"(expected {exp[0]}x{exp[1]} px) but capture is {size[0]}x{size[1]} px.")
    return rep

class SeatRegistry:
    """One live session per desktop seat."""
    def __init__(self): self._live = {}
    def lookup(self, seat): return self._live.get(seat)
    def register(self, seat, session_id): self._live[seat] = session_id
    def release(self, seat, session_id=""):
        if seat in self._live and (not session_id or self._live[seat] == session_id):
            del self._live[seat]
    def live(self): return dict(self._live)

@dataclass
class Outcome:
    ok: bool; session_id: str = ""; welcome: dict | None = None
    error: ProtocolError | None = None; report: CapabilityReport | None = None
    state: str = ""; effective_mode: str = ""; capture: str = ""
    @property
    def refused(self): return not self.ok and self.error is not None

class SessionNegotiation:
    """Brain-side negotiation for one connection. Usage:
    begin(hello_type, hello_body) -> probe(...) -> finalize().
    revoke_permission() may be called any time before finalize() to model
    a grant lost mid-negotiation; the final report reflects it."""
    def __init__(self, config=None, registry: SeatRegistry | None = None,
                 journal: Journal | None = None, session_id: str = ""):
        import uuid
        self.config = config; self.registry = registry or SeatRegistry()
        self.journal = journal or Journal(); self.machine = StateMachine(self.journal)
        self.session_id = session_id or ("sess_" + uuid.uuid4().hex[:12])
        self.hello = None; self.displays = []; self.permissions = {}
        self.probe_data = {}; self.report = None; self._error = None
        self.budget_s = float(getattr(config, "probe_budget_s", 5.0) or 5.0)
    def _fail(self, err: ProtocolError) -> Outcome:
        self._error = err; self.journal.log("refused", f"{err.code}: {err.message}", self.machine.state.value)
        return Outcome(ok=False, error=err, state=self.machine.state.value)
    def begin(self, hello_type: str, body) -> Outcome | None:
        """Validate the first message. Returns an Outcome on refusal, else None."""
        if hello_type not in ("session.create", "hello"):
            return self._fail(ProtocolError("session_not_established", "first message must be session.create (hello)", fatal=True))
        if not isinstance(body, dict):
            return self._fail(ProtocolError("bad_session_create", "session.create payload is not an object", fatal=True))
        version = body.get("protocol_version", 1)
        if version != 1:
            return self._fail(ProtocolError("version_mismatch", f"protocol version {version!r} refused; v1 only", fatal=True))
        expected = getattr(self.config, "install_token", "") if self.config else ""
        token = body.get("token", "")
        if expected:
            if not token or not hmac.compare_digest(str(token), str(expected)):
                return self._fail(ProtocolError("auth_failed", "per-install token did not match the configured token", fatal=True))
        elif token and getattr(self.config, "require_token", False):
            return self._fail(ProtocolError("auth_failed", "no install token is configured on the brain", fatal=True))
        client = body.get("client")
        if not isinstance(client, dict) or not client.get("name"):
            return self._fail(ProtocolError("bad_session_create", "session.create requires client.name", fatal=True))
        modes = body.get("modes")
        if not isinstance(modes, list) or not modes or modes[0] != "dry-run":
            return self._fail(ProtocolError("bad_session_create", "modes must be a non-empty list starting with dry-run", fatal=True))
        mode = body.get("mode", "dry-run")
        if mode not in SUPPORTED_MODES:
            return self._fail(ProtocolError("unsupported_mode", f"mode {mode!r} is not supported", fatal=True))
        if mode not in modes:
            return self._fail(ProtocolError("unsupported_mode", f"mode {mode!r} was not declared in modes", fatal=True))
        caps = body.get("capabilities")
        if not isinstance(caps, list) or not caps:
            return self._fail(ProtocolError("bad_session_create", "capabilities must be a non-empty list", fatal=True))
        for cap in body.get("required_capabilities", []):
            if cap not in KNOWN_CAPABILITIES:
                return self._fail(ProtocolError("unsupported_capability", f"required capability {cap!r} cannot be honoured", fatal=True))
        raw_displays = body.get("displays")
        if not isinstance(raw_displays, list) or not raw_displays:
            return self._fail(ProtocolError("bad_session_create", "displays must be a non-empty measured list", fatal=True))
        displays = []
        for raw in raw_displays:
            d, err = parse_display(raw)
            if err: return self._fail(err)
            displays.append(d)
        if sum(1 for d in displays if d.is_main) > 1:
            return self._fail(ProtocolError("bad_session_create", "more than one display claims is_main", fatal=True))
        seat = str(body.get("seat", "seat-0"))
        existing = self.registry.lookup(seat)
        if existing:
            return self._fail(ProtocolError("session_already_live", f"seat {seat} already has live session {existing}; second session refused", fatal=True))
        if not body.get("input_backend"):
            return self._fail(ProtocolError("bad_session_create", "input_backend identity is required", fatal=True))
        self.hello = body; self.displays = displays; self.seat = seat
        self.requested_mode = mode; self.modes = list(modes)
        self.permissions = {k: True for k in ("capture", "input", "mic", "ax")}
        self.machine.transition(State.PROBING, "session.create")
        return None
    def revoke_permission(self, capability: str, granted: bool = False):
        """A grant changed mid-negotiation (portal revoked, mic unplugged)."""
        self.permissions[capability] = bool(granted)
        self.journal.log("permission_change", f"{capability}={bool(granted)}", self.machine.state.value)
    def set_permissions(self, permissions: dict):
        for k, v in permissions.items(): self.permissions[k] = bool(v)
    def probe(self, probe_data: dict, permissions: dict | None = None,
              capture_sizes=None, elapsed_s: float | None = None,
              probe_fns: dict | None = None) -> CapabilityReport:
        """Run/accept the capability probe within the configured budget.
        probe_fns (name->callable) are timed with a monotonic clock; plain
        probe_data is accepted with a caller-measured elapsed_s."""
        started = time.monotonic(); data = dict(probe_data or {})
        if probe_fns:
            for name, fn in probe_fns.items(): data[name] = bool(fn())
            elapsed_s = time.monotonic() - started
        if permissions: self.set_permissions(permissions)
        self.probe_data = data
        if self.machine.state == State.PROBING:
            self.machine.transition(State.PERMISSION_CHECK, "probe")
        self.report = build_report(data, self.permissions, self.displays,
                                   capture_sizes=capture_sizes,
                                   budget_s=self.budget_s,
                                   elapsed_s=elapsed_s or 0.0)
        return self.report
    def finalize(self) -> Outcome:
        if self._error: return Outcome(ok=False, error=self._error, state=self.machine.state.value)
        if self.report is None: self.probe({})
        rep = self.report
        effective = self.requested_mode
        if effective in ACTING_MODES and effective not in rep.allowed_modes:
            effective = "dry-run" if "dry-run" in rep.allowed_modes else rep.allowed_modes[0]
        if effective not in self.modes and "dry-run" in self.modes: effective = "dry-run"
        self.machine.transition(State.INTRO_DRY_RUN, "negotiated")
        self.machine.transition(State.READY, "negotiated")
        if rep.anomaly:
            self.machine.transition(State.PAUSED_FAULT, "display anomaly")
            self.journal.log("anomaly", rep.anomaly, self.machine.state.value)
            return Outcome(ok=True, session_id=self.session_id, report=rep,
                           state=self.machine.state.value, effective_mode=effective,
                           capture=resolve_capture(self.hello.get("target_app"), self.hello.get("capture")))
        self.registry.register(self.seat, self.session_id)
        capture = resolve_capture(self.hello.get("target_app"), self.hello.get("capture"))
        welcome = {"session": self.session_id,
                   "brain": {"name": BRAIN_NAME, "version": BRAIN_VERSION},
                   "provider": getattr(self.config, "provider_planner", "") or None,
                   "decider": "hugr-gate",
                   "mode": effective, "requested_mode": self.requested_mode,
                   "capture": capture, "capabilities": rep.to_dict(),
                   "allowed_modes": list(rep.allowed_modes),
                   "indicator": rep.indicator()}
        return Outcome(ok=True, session_id=self.session_id, welcome=welcome, report=rep,
                       state=self.machine.state.value, effective_mode=effective, capture=capture)
    def negotiate(self, hello_type: str, body, probe_data=None, permissions=None,
                  capture_sizes=None, elapsed_s=None) -> Outcome:
        refused = self.begin(hello_type, body)
        if refused is not None: return refused
        self.probe(probe_data or {}, permissions=permissions,
                   capture_sizes=capture_sizes, elapsed_s=elapsed_s)
        return self.finalize()
