"""Overlay fluency (SF-070). Clean-room, original code.
Claim C-201 (docs/ROADMAP.md, docs/CLAIMS.md).
Overlays are understood and used as their own surfaces:
- OVERLAY KINDS AS DATA: Steam, Discord, GPU performance,
  recording, SnowFall's own, and the generic/unknown kind are
  named kinds, each carrying its known chrome (the controls that
  belong to the overlay, never to the application beneath), its
  open trigger, and its deliberate dismiss methods. An unknown
  kind is named unknown, never guessed at.
- PERCEPTION AS SURFACES: the fixture world holds one application
  surface plus a stack of overlays. Perception reports presence,
  stacking order (bottom to top), and input focus (the topmost
  focus-taking overlay, else the application). Every element is
  classified by the surface that owns it: overlay chrome is never
  mistaken for the application, and an application element covered
  by an overlay is reported occluded, never actionable through it.
- OPENED / NAVIGATED / DISMISSED DELIBERATELY: an overlay is
  opened by its named trigger, navigated by cycling focus among
  ITS OWN elements only (focus never leaks to the application
  beneath), and dismissed by one of its own dismiss methods
  (its close control, or Escape where the kind lists it). Each
  skill is graded on the world read back afterwards. Dismissing
  the top of a stack reveals the surface beneath, in order.
- A MID-ACTION OVERLAY IS A PERCEPTION EVENT: when an overlay
  appears while an intention is running, the intention PAUSES,
  the appearance is recorded as a perception event, the overlay
  is addressed (dismissed, or handled and left by design), and
  only then does the intention return and finish. Acting on the
  application while a focus-taking overlay covers it is blocked
  and recorded as blocked - the click never lands on the app.
- SNOWFALL'S OWN OVERLAY IS NOT A FOREIGN SURFACE: SnowFall's own
  overlay (SF-022) is capture-excluded and input-transparent; it
  is classified as our own, never blocks an intention, and is
  never 'addressed' or dismissed by this faculty.
- UNKNOWN OVERLAYS ESCALATE: an overlay of unknown kind with no
  known dismiss method is not dismissed blindly; the service
  raises OverlayEscalation naming it, so a human/gate decides.
- HONEST LIMITS: the shipped backend is an in-memory fixture
  world standing where a compositor/AX surface backend binds on
  a live seat; no live compositor, game, or overlay was driven,
  live_proven=False in every result.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field

class OverlaysRefused(Exception):
    """An overlay operation refused by discipline, naming why."""

class OverlayEscalation(Exception):
    """An unknown overlay that must not be handled blindly."""

# Overlay kinds as data: kind -> chrome labels, open trigger,
# dismiss methods. SnowFall's own overlay is special-cased: it is
# ours, capture-excluded (SF-022), and never a foreign surface.
OVERLAY_KINDS = {
    "steam": {"chrome": ("steam_close", "steam_friends", "steam_screenshot"),
              "trigger": "shift+tab", "dismiss": ("close_button", "escape", "trigger")},
    "discord": {"chrome": ("discord_close", "discord_mute", "discord_deafen"),
                "trigger": "discord_hotkey", "dismiss": ("close_button", "trigger")},
    "gpu": {"chrome": ("gpu_close", "gpu_fps_graph", "gpu_record_toggle"),
            "trigger": "gpu_hotkey", "dismiss": ("close_button", "trigger")},
    "recording": {"chrome": ("recording_stop", "recording_indicator"),
                  "trigger": "record_hotkey", "dismiss": ("close_button",)},
    "snowfall_own": {"chrome": ("snowfall_stop", "snowfall_mode_badge"),
                     "trigger": "", "dismiss": ()},
    "unknown": {"chrome": (), "trigger": "", "dismiss": ()},
}

def overlay_kinds(): return tuple(sorted(OVERLAY_KINDS))

def kind_info(kind):
    k = str(kind or "").strip().lower()
    if k not in OVERLAY_KINDS:
        raise OverlaysRefused(f"unknown overlay kind {kind!r} (known: {list(overlay_kinds())})")
    return OVERLAY_KINDS[k]

def _inside(rect, x, y):
    rx, ry, rw, rh = (float(v) for v in rect)
    return rx <= float(x) < rx + rw and ry <= float(y) < ry + rh

@dataclass
class OverlaySurface:
    overlay_id: str = ""; kind: str = "unknown"
    rect: tuple = (0.0, 0.0, 0.0, 0.0)
    elements: dict = field(default_factory=dict)  # label -> rect
    focus_taking: bool = True

class MemoryOverlayBackend:
    """In-memory fixture world: one application surface with
    named elements, plus a stack of overlay surfaces (list order
    is stacking order, last is topmost). Focus belongs to the
    topmost focus-taking overlay, else the application. App
    actions attempted while an overlay holds focus are blocked
    by the world itself and logged, never executed."""
    def __init__(self, app_elements=None, app_rect=(0.0, 0.0, 1280.0, 800.0)):
        self.app_rect = tuple(float(v) for v in app_rect)
        self.app_elements = {str(k): tuple(float(v) for v in r) for k, r in dict(app_elements or {}).items()}
        self.stack = []  # list[OverlaySurface], last = topmost
        self.app_actions = []; self.blocked_actions = []; self.events = []
        self.focus_index = {}  # overlay_id -> focused element label
    # -- world mutation (fixture setup / simulated appearances) --
    def push_overlay(self, surface):
        self.stack.append(surface)
        if surface.elements: self.focus_index[surface.overlay_id] = next(iter(surface.elements))
        self.events.append({"kind": "overlay_appeared", "overlay_id": surface.overlay_id, "overlay_kind": surface.kind})
        return surface
    def remove_overlay(self, overlay_id):
        for i, s in enumerate(self.stack):
            if s.overlay_id == overlay_id:
                gone = self.stack.pop(i); self.focus_index.pop(overlay_id, None)
                self.events.append({"kind": "overlay_dismissed", "overlay_id": overlay_id})
                return gone
        return None
    def top(self): return self.stack[-1] if self.stack else None
    def focus_owner(self):
        for s in reversed(self.stack):
            if s.focus_taking and s.kind != "snowfall_own": return s.overlay_id
        return "application"
    def surface_at(self, x, y):
        for s in reversed(self.stack):
            if _inside(s.rect, x, y): return s.overlay_id
        return "application" if _inside(self.app_rect, x, y) else None
    def element_owner(self, label):
        for s in reversed(self.stack):
            if label in s.elements: return s.overlay_id
        return "application" if label in self.app_elements else None
    def occluded(self, label):
        """An app element is occluded when any overlay rect covers
        its centre."""
        rect = self.app_elements.get(str(label))
        if rect is None: return False
        cx, cy = rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0
        return any(_inside(s.rect, cx, cy) for s in self.stack if s.kind != "snowfall_own")
    def act_on_app(self, action, label):
        owner = self.focus_owner()
        if owner != "application":
            self.blocked_actions.append({"action": action, "label": label, "blocked_by": owner})
            return False
        self.app_actions.append({"action": action, "label": label})
        return True
    def read_back(self):
        return {"stack": tuple(s.overlay_id for s in self.stack),
                "kinds": {s.overlay_id: s.kind for s in self.stack},
                "focus_owner": self.focus_owner(),
                "focused_element": {oid: lbl for oid, lbl in self.focus_index.items()},
                "app_actions": list(self.app_actions), "blocked_actions": list(self.blocked_actions),
                "events": list(self.events), "live_proven": False}

@dataclass
class OverlayConfig:
    enabled: bool = True; require_proof: bool = True
    focus_settle_ms: float = 30.0; dismiss_settle_ms: float = 30.0
    pause_on_overlay: bool = True; unknown_policy: str = "escalate"
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, OverlayConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "overlays_enabled", True)),
            require_proof=bool(getattr(cfg, "overlays_require_proof", True)),
            focus_settle_ms=float(getattr(cfg, "overlays_focus_settle_ms", 30.0)),
            dismiss_settle_ms=float(getattr(cfg, "overlays_dismiss_settle_ms", 30.0)),
            pause_on_overlay=bool(getattr(cfg, "overlays_pause_on_overlay", True)),
            unknown_policy=str(getattr(cfg, "overlays_unknown_policy", "escalate")))

@dataclass
class PerceptionReport:
    present: tuple = (); kinds: tuple = (); topmost: object = None
    focus_owner: str = "application"; own_present: bool = False
    proven: bool = False; live_proven: bool = False

@dataclass
class OverlayActionResult:
    action: str = ""; overlay_id: str = ""; kind: str = ""
    proven: bool = False; reasons: tuple = (); live_proven: bool = False
    focus_owner: str = ""; focused_element: object = None

@dataclass
class IntentionResult:
    intention: str = ""; completed_steps: tuple = (); paused: bool = False
    events: tuple = (); addressed: tuple = (); resumed: bool = False
    blocked: tuple = (); proven: bool = False; reasons: tuple = ()
    live_proven: bool = False

class OverlayService:
    def __init__(self, backend, config=None, clock=None, sleeper=None):
        self.config = OverlayConfig.from_config(config)
        self.backend = backend if backend is not None else MemoryOverlayBackend()
        self.clock = clock or time.monotonic
        self.sleeper = sleeper or (lambda ms: time.sleep(ms / 1000.0))
        self.journal = []; self._seq = 0
    def _check(self):
        if not self.config.enabled: raise OverlaysRefused("overlay fluency disabled by config")
    def _surface(self, overlay_id):
        for s in self.backend.stack:
            if s.overlay_id == str(overlay_id): return s
        return None
    # -- perception --
    def perceive(self):
        self._check(); rb = self.backend.read_back()
        foreign = tuple(oid for oid in rb["stack"] if rb["kinds"][oid] != "snowfall_own")
        r = PerceptionReport(present=rb["stack"], kinds=tuple(rb["kinds"][o] for o in rb["stack"]),
            topmost=foreign[-1] if foreign else None, focus_owner=rb["focus_owner"],
            own_present=any(rb["kinds"][o] == "snowfall_own" for o in rb["stack"]),
            proven=True, live_proven=False)
        self.journal.append(("perceive", r.present, r.focus_owner)); return r
    def classify_point(self, x, y):
        self._check(); return self.backend.surface_at(float(x), float(y))
    def classify_element(self, label):
        """Which surface owns this element - overlay chrome is
        never reported as the application."""
        self._check(); return self.backend.element_owner(str(label))
    def is_occluded(self, label):
        self._check()
        if str(label) not in self.backend.app_elements:
            raise OverlaysRefused(f"no application element named {label!r}")
        return self.backend.occluded(str(label))
    # -- deliberate open / navigate / dismiss --
    def open_overlay(self, kind, rect=(340.0, 150.0, 600.0, 500.0)):
        self._check(); info = kind_info(kind); k = str(kind).lower()
        if k == "snowfall_own": raise OverlaysRefused("SnowFall's own overlay is ours - it is not opened as a foreign surface")
        if not info["trigger"]: raise OverlaysRefused(f"overlay kind {k!r} has no known open trigger - not opened blindly")
        self._seq += 1; oid = f"{k}-{self._seq}"
        elements = {lbl: (float(rect[0]) + 20.0 + 60.0 * i, float(rect[1]) + 20.0, 50.0, 30.0)
                    for i, lbl in enumerate(info["chrome"])}
        self.backend.push_overlay(OverlaySurface(oid, k, tuple(float(v) for v in rect), elements, True))
        self.sleeper(self.config.focus_settle_ms)
        rb = self.backend.read_back()
        proven = oid in rb["stack"] and rb["focus_owner"] == oid
        r = OverlayActionResult("open", oid, k, proven,
            () if proven else (f"overlay {oid!r} did not take focus after its trigger",),
            False, rb["focus_owner"], rb["focused_element"].get(oid))
        self.journal.append(("open", k, oid, proven)); return r
    def navigate(self, overlay_id, steps=1):
        """Cycle focus among the overlay's OWN elements only."""
        self._check(); s = self._surface(overlay_id)
        if s is None: raise OverlaysRefused(f"no overlay present with id {overlay_id!r}")
        if s.kind == "snowfall_own": raise OverlaysRefused("SnowFall's own overlay takes no input focus - nothing to navigate")
        labels = list(s.elements)
        if not labels: raise OverlaysRefused(f"overlay {overlay_id!r} has no navigable elements")
        cur = self.backend.focus_index.get(s.overlay_id, labels[0])
        idx = labels.index(cur) if cur in labels else 0
        idx = (idx + int(steps)) % len(labels)
        self.backend.focus_index[s.overlay_id] = labels[idx]
        self.sleeper(self.config.focus_settle_ms)
        rb = self.backend.read_back()
        proven = rb["focused_element"].get(s.overlay_id) == labels[idx] and rb["focus_owner"] == s.overlay_id
        r = OverlayActionResult("navigate", s.overlay_id, s.kind, proven,
            () if proven else ("focus did not land where navigation directed it",),
            False, rb["focus_owner"], labels[idx])
        self.journal.append(("navigate", s.overlay_id, labels[idx], proven)); return r
    def dismiss(self, overlay_id, method="close_button"):
        self._check(); s = self._surface(overlay_id)
        if s is None: raise OverlaysRefused(f"no overlay present with id {overlay_id!r} - nothing to dismiss")
        if s.kind == "snowfall_own": raise OverlaysRefused("SnowFall's own overlay is not dismissed by the overlay faculty")
        info = kind_info(s.kind); m = str(method or "").strip().lower()
        if m not in info["dismiss"]:
            if s.kind == "unknown" or not info["dismiss"]:
                raise OverlayEscalation(f"overlay {overlay_id!r} of kind {s.kind!r} has no known dismiss method - escalated, not dismissed blindly")
            raise OverlaysRefused(f"method {m!r} does not dismiss a {s.kind!r} overlay (known: {list(info['dismiss'])})")
        self.backend.remove_overlay(s.overlay_id)
        self.sleeper(self.config.dismiss_settle_ms)
        rb = self.backend.read_back()
        proven = s.overlay_id not in rb["stack"]
        r = OverlayActionResult("dismiss", s.overlay_id, s.kind, proven,
            () if proven else (f"overlay {s.overlay_id!r} still present after dismiss",),
            False, rb["focus_owner"], None)
        self.journal.append(("dismiss", s.overlay_id, m, proven)); return r
    # -- application action, honestly blocked under an overlay --
    def act_on_app(self, label, action="click"):
        self._check()
        if str(label) not in self.backend.app_elements:
            raise OverlaysRefused(f"no application element named {label!r}")
        done = self.backend.act_on_app(str(action), str(label))
        rb = self.backend.read_back()
        r = OverlayActionResult(str(action), "", "application", bool(done),
            () if done else (f"blocked by overlay {rb['focus_owner']!r}: the action never landed on the application",),
            False, rb["focus_owner"], None)
        self.journal.append(("act_on_app", str(label), bool(done))); return r
    # -- the mid-action perception event --
    def run_intention(self, name, steps, appear_at=None, appear=None, address="dismiss"):
        """Run an intention: a sequence of application element
        labels acted on in order. If `appear` (an OverlaySurface)
        appears at step `appear_at`, that appearance is a
        perception event: the intention pauses, the overlay is
        addressed per `address` ('dismiss' uses its first known
        dismiss method; 'leave' records it and does not resume
        onto the covered application), then the intention returns
        and finishes. Proven only when every step completed on
        the application and no step was blocked."""
        self._check()
        steps = tuple(str(s) for s in steps)
        for s in steps:
            if s not in self.backend.app_elements:
                raise OverlaysRefused(f"intention names unknown application element {s!r}")
        completed = []; events = []; addressed = []; blocked = []
        paused = False; resumed = False
        for i, label in enumerate(steps):
            if appear is not None and appear_at is not None and i == int(appear_at):
                self.backend.push_overlay(appear)
                events.append({"kind": "overlay_appeared", "overlay_id": appear.overlay_id, "overlay_kind": appear.kind, "at_step": i})
                if self.config.pause_on_overlay: paused = True
                if address == "dismiss":
                    info = kind_info(appear.kind)
                    if not info["dismiss"]:
                        raise OverlayEscalation(f"overlay {appear.overlay_id!r} of kind {appear.kind!r} appeared mid-action with no known dismiss method - escalated, intention left paused")
                    self.dismiss(appear.overlay_id, method=info["dismiss"][0])
                    addressed.append((appear.overlay_id, info["dismiss"][0]))
                    resumed = True
                elif address == "leave":
                    addressed.append((appear.overlay_id, "left_in_place"))
                else:
                    raise OverlaysRefused(f"unknown address mode {address!r} (use 'dismiss' or 'leave')")
            r = self.act_on_app(label)
            if r.proven: completed.append(label)
            else: blocked.append(label)
        proven = tuple(completed) == steps and not blocked
        reasons = ()
        if blocked: reasons += (f"steps blocked by an overlay and never landed on the application: {blocked!r}",)
        if tuple(completed) != steps and not blocked: reasons += ("the intention did not complete every step",)
        r = IntentionResult(str(name), tuple(completed), paused, tuple(events), tuple(addressed),
                            bool(resumed), tuple(blocked), proven, reasons, False)
        self.journal.append(("intention", str(name), proven)); return r
    def state(self): return self.backend.read_back()
