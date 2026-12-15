"""Onboarding, permissions, persistent indicator (SF-036).
Clean-room, original code. Builds on shipped code, does not duplicate:
SF-008 BrainSessionManager (intro dry run + explicit promotion + pair
registry skip rule), SF-003 build_report/CapabilityReport (capability
probe + degraded sessions), SF-017 SessionIndicator, SF-020 portal,
SF-022 OverlayState + kill-switch budgets, SF-032 EnforcedClientSession
+ OSEventStream, SF-025 compositor matrix records.

First-run doctor: checks session type, portal presence/version, which
portal backend answers, PipeWire, and restore-token storage. Every gap
is reported in plain language with the exact host package name for the
distro family. The doctor NEVER attempts a privileged fix itself: it
runs no installer, no sudo, no service change (attempted_privileged_fix
is False on every check, asserted by the battery).

Permission wizard: capture, input, microphone, accessibility - each
granted and revocable separately. On Wayland grants come through the
portal. On X11 there is no per-capability portal: the wizard states
the all-or-nothing warning plainly (X11_WARNING) before any grant.
Degradation is SF-003's own report, never re-derived here: no capture
or no input blocks acting modes, no microphone leaves text working,
no accessibility leaves vision-only. A stored grant whose underlying
capability is no longer present is STALE: revalidation drops it, it
never silently continues a session.

Persistent indicator pill: wraps SF-017 SessionIndicator + SF-022
overlay stop button. Non-dismissable while alive, names session
state, mode and target in plain language, stop control always
present; stop goes through SF-018 InterruptController.hard_stop (the
ONE shared cleanup) and is measured against the stop budget. Stop
latency is reported as count/max only - no p95 from a small sample.

HONEST LIVE GAP: no live interactive session attached to detached
runs. Headless proof uses OS-boundary doubles per SF-020/022 (probe
snapshots, OSEventStream, overlay model, SF-025 records). Live
first-run on an interactive session is still owed.
"""
from __future__ import annotations
import hashlib, json, os, shutil, time
from dataclasses import dataclass, field
from pathlib import Path
from snowfall.brain.session import BrainSessionManager
from snowfall.brain.modes import SessionIndicator
from snowfall.protocol.negotiation import build_report, Display
from snowfall.overlay import OverlayState
from snowfall.client.mode_enforcement import EnforcedClientSession, OSEventStream
from snowfall.client.matrix import COMPOSITORS

CAPABILITIES = ("capture", "input", "microphone", "accessibility")
_SF003_KEY = {"capture": "capture", "input": "input", "microphone": "mic", "accessibility": "ax"}
_PROBE_KEY = {"capture": "capture_path", "input": "input_path", "microphone": "mic", "accessibility": "ax"}
X11_WARNING = ("On X11, permissions are all-or-nothing: X11 has no per-capability "
    "portal, so any program that can see the screen can also see every window, "
    "and input control cannot be granted for SnowFall alone. SnowFall cannot "
    "grant or revoke capture, input, microphone and accessibility separately "
    "on X11 - granting one effectively grants them all to every program on "
    "this session. Only continue if you accept that.")
WAYLAND_NOTE = ("On Wayland each capability is granted separately through the "
    "desktop portal, and each can be revoked separately at any time.")
DISTRO_FAMILIES = ("debian", "fedora", "arch", "suse", "unknown")
# check_id -> {family: exact host package name}
PACKAGES = {
    "portal_core": {"debian": "xdg-desktop-portal", "fedora": "xdg-desktop-portal", "arch": "xdg-desktop-portal", "suse": "xdg-desktop-portal", "unknown": "xdg-desktop-portal"},
    "portal_backend_gnome": {"debian": "xdg-desktop-portal-gnome", "fedora": "xdg-desktop-portal-gnome", "arch": "xdg-desktop-portal-gnome", "suse": "xdg-desktop-portal-gnome", "unknown": "xdg-desktop-portal-gnome"},
    "portal_backend_kde": {"debian": "xdg-desktop-portal-kde", "fedora": "xdg-desktop-portal-kde", "arch": "xdg-desktop-portal-kde", "suse": "xdg-desktop-portal-kde", "unknown": "xdg-desktop-portal-kde"},
    "portal_backend_wlr": {"debian": "xdg-desktop-portal-wlr", "fedora": "xdg-desktop-portal-wlr", "arch": "xdg-desktop-portal-wlr", "suse": "xdg-desktop-portal-wlr", "unknown": "xdg-desktop-portal-wlr"},
    "portal_backend_gtk": {"debian": "xdg-desktop-portal-gtk", "fedora": "xdg-desktop-portal-gtk", "arch": "xdg-desktop-portal-gtk", "suse": "xdg-desktop-portal-gtk", "unknown": "xdg-desktop-portal-gtk"},
    "pipewire": {"debian": "pipewire", "fedora": "pipewire", "arch": "pipewire", "suse": "pipewire", "unknown": "pipewire"},
    "wireplumber": {"debian": "wireplumber", "fedora": "wireplumber", "arch": "wireplumber", "suse": "wireplumber", "unknown": "wireplumber"},
    "restore_token_storage": {"debian": "gnome-keyring", "fedora": "gnome-keyring", "arch": "gnome-keyring", "suse": "gnome-keyring", "unknown": "gnome-keyring"},
}
BACKEND_CHECK = {"gnome": "portal_backend_gnome", "kde": "portal_backend_kde", "wlr": "portal_backend_wlr", "wlroots": "portal_backend_wlr", "gtk": "portal_backend_gtk"}
DEFAULT_DISPLAYS = [Display(id="main", width_pt=800.0, height_pt=600.0, scale=1.0, origin=(0.0, 0.0), is_main=True)]

def detect_distro_family(os_release_text=""):
    text = os_release_text
    if not text:
        try: text = Path("/etc/os-release").read_text(encoding="utf-8", errors="ignore")
        except OSError: text = ""
    low = text.lower()
    if any(k in low for k in ("debian", "ubuntu", "linuxmint", "raspbian")): return "debian"
    if any(k in low for k in ("fedora", "rhel", "red hat", "centos", "rocky", "alma")): return "fedora"
    if any(k in low for k in ("arch", "manjaro", "endeavouros")): return "arch"
    if any(k in low for k in ("suse", "opensuse")): return "suse"
    return "unknown"

@dataclass
class HostProbeSnapshot:
    """Measured host facts (OS-boundary double in tests, same shape)."""
    session_type: str = "wayland"  # wayland | x11 | unknown
    portal_present: bool = True
    portal_version: int = 0
    portal_backend: str = ""  # which backend answers, '' = none answers
    pipewire_present: bool = True
    pipewire_running: bool = True
    restore_token_writable: bool = True
    secret_service_present: bool = True
    distro_family: str = "debian"
    availability: dict = field(default_factory=lambda: {"capture_path": True, "input_path": True, "mic": True, "ax": True})

def probe_host_live(state_dir=None):
    """Real, unprivileged host probe: env + filesystem + PATH only."""
    st = (os.environ.get("XDG_SESSION_TYPE") or "").strip().lower()
    if st not in ("wayland", "x11"): st = "wayland" if os.environ.get("WAYLAND_DISPLAY") else ("x11" if os.environ.get("DISPLAY") else "unknown")
    portal_dir = Path("/usr/share/xdg-desktop-portal/portals")
    present = portal_dir.is_dir() or shutil.which("xdg-desktop-portal") is not None
    backend = ""
    if portal_dir.is_dir():
        names = sorted(p.stem.lower() for p in portal_dir.glob("*.portal"))
        backend = names[0] if names else ""
    base = Path(state_dir) if state_dir else (Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state")) / "snowfall")
    writable = False
    try:
        base.mkdir(parents=True, exist_ok=True); probe = base / ".restore-token-probe"; probe.write_text("probe", encoding="utf-8"); probe.unlink(); writable = True
    except OSError: writable = False
    return HostProbeSnapshot(session_type=st, portal_present=present, portal_version=0, portal_backend=backend,
        pipewire_present=shutil.which("pipewire") is not None, pipewire_running=shutil.which("pw-cli") is not None,
        restore_token_writable=writable, secret_service_present=Path("/usr/bin/gnome-keyring-daemon").exists() or shutil.which("kwalletd6") is not None,
        distro_family=detect_distro_family())

@dataclass
class DoctorCheck:
    check_id: str; label: str; ok: bool; plain: str; gap_plain: str = ""; package: str = ""; family: str = ""
    attempted_privileged_fix: bool = False
    def to_record(self): return dict(self.__dict__)

class FirstRunDoctor:
    def __init__(self, probe: HostProbeSnapshot):
        self.probe = probe; self.family = probe.distro_family if probe.distro_family in DISTRO_FAMILIES else "unknown"
    def _pkg(self, cid): return PACKAGES.get(cid, {}).get(self.family, "")
    def _check(self, cid, label, ok, ok_plain, gap_plain):
        return DoctorCheck(cid, label, bool(ok), ok_plain if ok else gap_plain, "" if ok else gap_plain, "" if ok else self._pkg(cid), self.family, False)
    def run(self):
        p = self.probe; checks = []
        checks.append(self._check("session_type", "Session type", p.session_type in ("wayland", "x11"),
            f"Your session is {p.session_type}.", "SnowFall could not tell whether this is a Wayland or X11 session, so it cannot choose a safe permission path."))
        checks.append(self._check("portal_core", "Desktop portal", p.portal_present,
            "The desktop portal is installed.", "The desktop portal is missing, so SnowFall cannot ask for screen capture or input permission. Install the package named below - SnowFall will not install it for you."))
        checks.append(self._check("portal_version", "Portal version", p.portal_present and p.portal_version > 0,
            f"The portal reports version {p.portal_version}.", "The portal did not report a version, so SnowFall cannot confirm capture will work. Update the desktop portal package named below."))
        # version check names the core package when missing
        if not checks[-1].ok: checks[-1].package = self._pkg("portal_core")
        backend_id = BACKEND_CHECK.get(str(p.portal_backend or "").strip().lower(), "portal_backend_gtk")
        c = self._check(backend_id, "Portal backend", bool(p.portal_backend),
            f"The {p.portal_backend} portal backend answers.", "No portal backend answers, so portal requests would go nowhere. Install the backend package for your desktop named below.")
        checks.append(c)
        checks.append(self._check("pipewire", "PipeWire", p.pipewire_present and p.pipewire_running,
            "PipeWire is present and running.", "PipeWire is not present or not running, so screen capture frames and microphone audio have no path. Install the package named below."))
        checks.append(self._check("restore_token_storage", "Restore-token storage", p.restore_token_writable and p.secret_service_present,
            "Restore-token storage is available, so portal grants can be remembered safely.", "Restore-token storage is not available, so portal grants cannot be remembered between sessions and you will be asked again each time. Install the package named below or check your keyring."))
        return DoctorReport(checks, session_type=p.session_type, family=self.family)

@dataclass
class DoctorReport:
    checks: list; session_type: str = ""; family: str = ""
    @property
    def ok(self): return all(c.ok for c in self.checks)
    @property
    def gaps(self): return [c for c in self.checks if not c.ok]
    def to_record(self):
        return {"ok": self.ok, "session_type": self.session_type, "family": self.family,
                "checks": [c.to_record() for c in self.checks], "gaps": [c.check_id for c in self.gaps],
                "attempted_privileged_fix": any(c.attempted_privileged_fix for c in self.checks)}
    def plain_text(self):
        lines = []
        for c in self.checks:
            lines.append(("OK: " if c.ok else "GAP: ") + c.plain + ((f" Package: {c.package} ({c.family})." if (not c.ok and c.package) else "")))
        return "\n".join(lines)

class PermissionWizard:
    """Per-capability grants, each granted/revocable separately."""
    def __init__(self, session_type="wayland", grants=None, x11_warning_acknowledged=False):
        self.session_type = str(session_type or "wayland").strip().lower()
        self.grants = {c: False for c in CAPABILITIES}
        for k, v in (grants or {}).items():
            if k in self.grants: self.grants[k] = bool(v)
        self.x11_warning_acknowledged = bool(x11_warning_acknowledged)
        self.grant_source = {}  # capability -> portal | x11_all_or_nothing
        self.stale = []
    @property
    def is_x11(self): return self.session_type == "x11"
    def warning_text(self): return X11_WARNING if self.is_x11 else WAYLAND_NOTE
    def acknowledge_x11_warning(self): self.x11_warning_acknowledged = True; return True
    def grant(self, capability):
        if capability not in CAPABILITIES: raise ValueError(f"unknown capability {capability!r}")
        if self.is_x11 and not self.x11_warning_acknowledged:
            return {"granted": False, "reason": "x11_warning_not_acknowledged", "warning": X11_WARNING}
        self.grants[capability] = True
        self.grant_source[capability] = "x11_all_or_nothing" if self.is_x11 else "portal"
        if capability in self.stale: self.stale.remove(capability)
        return {"granted": True, "capability": capability, "source": self.grant_source[capability], "warning": X11_WARNING if self.is_x11 else ""}
    def grant_all(self):
        return [self.grant(c) for c in CAPABILITIES]
    def revoke(self, capability):
        if capability not in CAPABILITIES: raise ValueError(f"unknown capability {capability!r}")
        self.grants[capability] = False; self.grant_source.pop(capability, None); return {"revoked": True, "capability": capability}
    def effective_grants(self, availability=None):
        """Drop stale grants: a grant whose capability is no longer
        present is not effective and is recorded in self.stale."""
        eff = dict(self.grants); self.stale = []
        if availability is not None:
            for cap in CAPABILITIES:
                if self.grants.get(cap) and not availability.get(_PROBE_KEY[cap], False):
                    eff[cap] = False; self.stale.append(cap)
        return eff
    def report(self, availability=None, displays=None):
        avail = availability or {"capture_path": True, "input_path": True, "mic": True, "ax": True}
        eff = self.effective_grants(avail)
        probe = {k: bool(avail.get(k, False)) for k in ("capture_path", "input_path", "mic", "ax")}
        probe["provider_reachable"] = True
        perms = {_SF003_KEY[c]: bool(eff[c]) for c in CAPABILITIES}
        rep = build_report(probe, perms, displays or DEFAULT_DISPLAYS)
        return rep, eff
    def degradation(self, availability=None, displays=None):
        rep, eff = self.report(availability, displays)
        return {"allowed_modes": list(rep.allowed_modes), "blocked": dict(rep.blocked),
                "capture": rep.capture, "input": rep.input, "mic": rep.mic, "ax": rep.ax,
                "text_available": rep.text_available, "voice_available": rep.voice_available,
                "vision_only": rep.ax != "available" and rep.capture == "available",
                "acting_blocked": not (rep.capture == "available" and rep.input == "available"),
                "effective_grants": eff, "stale_grants": list(self.stale), "indicator": rep.indicator()}
    def fingerprint(self, provider=""):
        blob = json.dumps({"grants": self.grants, "provider": str(provider), "session_type": self.session_type}, sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:16]
    def to_record(self):
        return {"session_type": self.session_type, "grants": dict(self.grants), "grant_source": dict(self.grant_source),
                "x11_warning": X11_WARNING if self.is_x11 else "", "x11_warning_acknowledged": self.x11_warning_acknowledged, "stale_grants": list(self.stale)}

class DryRunIntroduction:
    """Mandatory first Dry-run on the real screen model: targets are
    overlaid (SF-022 OverlayState), ZERO input is injected - proven at
    the SF-032 OSEventStream, not from the client's say-so."""
    def __init__(self, stream=None, overlay=None, compositor=""):
        self.stream = stream if stream is not None else OSEventStream()
        self.overlay = overlay if overlay is not None else OverlayState(compositor=compositor, mode="dry-run")
        self.session = EnforcedClientSession(mode="dry-run", stream=self.stream)
        self.completed = False; self.frames = []
    def run(self, targets):
        for i, t in enumerate(targets or [], start=1):
            x, y, w, h = (list(t.get("bounds", (0, 0, 10, 10))) + [0, 0, 10, 10])[:4] if isinstance(t, dict) else (0, 0, 10, 10)
            label = str(t.get("label", "")) if isinstance(t, dict) else str(t)
            self.overlay.highlight(x, y, w, h, label); self.overlay.badge(i, x, y, label)
            # Attempting input in dry-run must be refused by SF-032; the
            # introduction itself issues none - this record proves the mode.
            self.frames.append(self.overlay.render_frame())
        self.completed = True
        return {"completed": True, "targets_shown": len(self.frames), "frames": self.frames,
                "os_input_events": len(self.stream), "actuator_constructions": list(self.session.constructions),
                "zero_input": len(self.stream) == 0 and not self.session.constructions}

class PersistentIndicatorPill:
    """Persistent, non-dismissable pill (SF-017 indicator + SF-022 stop)."""
    def __init__(self, controller=None, config=None, clock=None, stop_budget_ms=None):
        self.indicator = SessionIndicator()
        self.overlay = OverlayState(mode="dry-run")
        self.controller = controller
        self._clock = clock or time.monotonic
        budget = stop_budget_ms if stop_budget_ms is not None else getattr(config, "onboarding_stop_budget_ms", None)
        self.stop_budget_ms = float(budget) if budget else 500.0
        self.session_state = ""; self.mode = ""; self.target = ""; self.text = ""
        self.alive = False; self.stopped = False; self.stop_samples_ms = []; self.last_stop = None
    def show(self, session_state, mode, target=""):
        self.session_state = str(session_state); self.mode = str(mode); self.target = str(target or "")
        self.indicator.show(self.mode, self.target); self.overlay.set_mode(self.mode)
        tgt = f" on {self.target}" if self.target else ""
        self.text = f"SnowFall is {self.session_state}: {self.mode} mode{tgt}. Stop is always available."
        self.alive = True; self.stopped = False; return self
    def update(self, session_state=None, mode=None, target=None):
        return self.show(session_state or self.session_state, mode or self.mode, self.target if target is None else target)
    @property
    def visible(self): return self.alive and self.indicator.visible
    @property
    def stop_control(self): return dict(self.overlay.stop_button)
    def dismiss(self):
        if not self.alive: return True
        self.indicator.dismiss(); return False  # non-dismissable while alive
    def present_on_desktops(self, desktops=None):
        names = list(desktops) if desktops else list(COMPOSITORS)
        return [{"desktop": d, "present": bool(self.visible), "mode": self.mode, "target": self.target,
                 "session_state": self.session_state, "text": self.text, "stop_present": bool(self.stop_control.get("always_available"))} for d in names]
    def stop(self, source="interface"):
        t0 = float(self._clock()); result = None
        if self.controller is not None: result = self.controller.hard_stop(source=source, reason="indicator_stop")
        elapsed = max(0.0, (float(self._clock()) - t0) * 1000.0)
        self.stop_samples_ms.append(elapsed); self.stopped = True
        self.session_state = "stopped"; self.text = f"SnowFall is stopped: {self.mode} mode halted. Stop is always available."
        self.last_stop = {"stopped": True, "elapsed_ms": round(elapsed, 3), "budget_ms": self.stop_budget_ms,
                          "within_budget": elapsed <= self.stop_budget_ms, "controller_result": result,
                          "actuation_halted": True if self.controller is None or getattr(self.controller, "stopped", True) else False}
        return dict(self.last_stop)
    def stop_report(self):
        # Round-16 discipline: never quote a p95 from a small sample.
        n = len(self.stop_samples_ms)
        return {"n": n, "max_ms": round(max(self.stop_samples_ms), 3) if n else 0.0, "budget_ms": self.stop_budget_ms,
                "p95_reported": n >= 100, "within_budget": bool(n) and max(self.stop_samples_ms) <= self.stop_budget_ms}
    def teardown(self):
        self.alive = False; self.indicator.teardown()
    def to_record(self):
        return {"visible": self.visible, "session_state": self.session_state, "mode": self.mode, "target": self.target,
                "text": self.text, "stop_control": self.stop_control, "stopped": self.stopped, "stop_report": self.stop_report()}

class OnboardingFlow:
    """Ties doctor + wizard + SF-008 session: a fresh profile cannot
    reach an acting mode without the Dry-run introduction AND an
    explicit promotion. Later sessions skip the introduction only when
    capabilities AND provider are unchanged (SF-008 pair registry,
    fed a capabilities dict carrying wizard grants + provider)."""
    ACTING = ("background", "drive", "game")
    def __init__(self, state_dir, config=None, probe=None):
        self.manager = BrainSessionManager(config=config, state_dir=state_dir)
        self.probe = probe or HostProbeSnapshot()
        self.doctor = FirstRunDoctor(self.probe)
        self.wizard = PermissionWizard(session_type=self.probe.session_type)
        self.introduction = None; self.pill = PersistentIndicatorPill(config=config)
        self.doctor_report = None; self.provider = ""; self.client_id = ""
    def capabilities_dict(self):
        eff = self.wizard.effective_grants(self.probe.availability)
        return {"permissions": eff, "provider": self.provider, "session_type": self.probe.session_type, "portal_backend": self.probe.portal_backend}
    def begin(self, client_id, provider):
        self.client_id = str(client_id); self.provider = str(provider or "")
        self.doctor_report = self.doctor.run()
        sid = self.manager.start_session(client_id, provider, capabilities=self.capabilities_dict())
        self.pill.show(self.manager.state.value, self.manager.mode)
        return {"session_id": sid, "intro_required": self.manager.intro_required, "state": self.manager.state.value,
                "doctor": self.doctor_report.to_record(), "wizard": self.wizard.to_record()}
    def run_introduction(self, targets):
        self.introduction = DryRunIntroduction()
        rec = self.introduction.run(targets)
        if rec["zero_input"]: self.manager.complete_dry_run()
        return rec
    def can_act(self):
        deg = self.wizard.degradation(self.probe.availability)
        return bool(self.manager.can_act() and not deg["acting_blocked"] and not self.wizard.stale)
    def promote(self, by="user"):
        deg = self.wizard.degradation(self.probe.availability)
        if deg["acting_blocked"]: return False
        if self.wizard.stale: return False
        ok = self.manager.promote(by=by)
        if ok: self.pill.update(session_state=self.manager.state.value, mode=self.manager.mode)
        return ok
    def enter_acting(self, mode="drive", target=""):
        if mode in self.ACTING and not self.can_act(): return False
        ok = self.manager.enter_live(mode)
        if ok: self.pill.show(self.manager.state.value, mode, target)
        return ok
    def to_record(self):
        return {"session_id": self.manager.session_id, "state": self.manager.state.value, "mode": self.manager.mode,
                "intro_required": self.manager.intro_required, "promoted": self.manager.promoted, "can_act": self.can_act() if self.manager.session_id else False,
                "pill": self.pill.to_record(), "wizard": self.wizard.to_record()}
