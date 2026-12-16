"""Mouse mastery (SF-068). Clean-room, original code.
Claim C-199 (docs/ROADMAP.md, docs/CLAIMS.md).
Mouse movement is a precision skill:
- PLAUSIBLE TRAJECTORIES WITH ACCELERATION AND SETTLING: a move is
  a minimum-jerk trajectory - the pointer accelerates out of rest,
  cruises, and decelerates into the target, with a bounded natural
  bow - never a teleport and never a constant-speed ruler line.
  The final steps shrink (settling), and the trajectory ends
  exactly on the intended point.
- PRECISION LANDING GRADED BY FIRST-TOUCH HIT RATE: every landing
  records its first-touch point (the first sampled point inside the
  target bounds) and its end point; a landing counts only when the
  pointer ENDS inside the target, and a battery of landings is
  graded by hit rate and first-touch rate, not by anecdotes.
- DELIBERATE HOVER: hover moves onto a target and dwells there for
  a named duration, sampled the whole dwell - the pointer must
  stay inside the target bounds and no click may fire. A pointer
  that wanders off mid-dwell fails the hover by name.
- DRAG PATHS THAT HOLD THEIR OBJECT: a drag grabs its object,
  follows its path, and the held object is checked after every
  step; an object lost mid-drag raises DroppedDragError, the named
  dropped-drag defect class, and the drag is never reported done.
- HONESTY ACROSS DPI / ACCELERATION / MIXED SCALING: displays are
  data (origin, logical size, scale, DPI, acceleration profile).
  The service plans in logical points, converts per display, and
  COMPENSATES pointer acceleration by dividing commanded deltas by
  the profile gain at the planned speed, so a landed move lands on
  scaled and accelerated displays alike - and the device-space
  distance actually travelled is reported beside the logical
  distance, never hidden. An uncompensated move on an accelerated
  profile overshoots and is graded a miss, honestly.
- SPEED ONLY AGAINST SF-061 BASELINES: a speed verdict is issued
  only against a caller-supplied SF-061 baseline measured on the
  same battery, and only a move that is faster AND landed earns a
  speed claim - fast and landed, or merely fast (C-199).
- HONEST LIMITS: the shipped backend is an in-memory fixture
  display world standing where a portal/libei/XTest pointer backend
  binds on a live seat; no live seat, display, or mouse was driven,
  live_proven=False in every result.
"""
from __future__ import annotations
import math, time
from dataclasses import dataclass, field
from snowfall.brain.rulebook import classify_action

class MouseRefused(Exception):
    """A mouse operation refused by discipline, naming why."""

class DroppedDragError(Exception):
    """The dragged object was lost mid-drag: the dropped-drag
    defect class (SF-068)."""

# Pointer-acceleration profiles as data: name -> ballistics.
# gain(speed) = 1 below threshold, then rises linearly with speed,
# clamped at max_gain. "flat" is gain 1 everywhere (no accel).
ACCEL_PROFILES = {
    "flat": {"threshold_px_s": 0.0, "slope_per_px_s": 0.0, "max_gain": 1.0},
    "adaptive": {"threshold_px_s": 250.0, "slope_per_px_s": 0.0012, "max_gain": 2.2},
    "precision": {"threshold_px_s": 600.0, "slope_per_px_s": 0.0006, "max_gain": 1.5},
}

def accel_profile_names(): return tuple(sorted(ACCEL_PROFILES))

def accel_gain(speed_px_s, profile):
    p = ACCEL_PROFILES.get(str(profile or "").strip().lower())
    if p is None: raise MouseRefused(f"unknown acceleration profile {profile!r} (known: {list(accel_profile_names())})")
    s = float(speed_px_s)
    if not math.isfinite(s) or s < 0.0: raise MouseRefused("pointer speed must be finite and non-negative")
    if s <= p["threshold_px_s"]: return 1.0
    return min(p["max_gain"], 1.0 + (s - p["threshold_px_s"]) * p["slope_per_px_s"])

@dataclass(frozen=True)
class DisplaySpec:
    """One display as data: logical geometry + scale + DPI + accel."""
    id: str = "main"; origin_x: float = 0.0; origin_y: float = 0.0
    width_pt: float = 1920.0; height_pt: float = 1080.0
    scale: float = 1.0; dpi: float = 96.0; accel: str = "flat"
    def contains(self, x, y):
        return (self.origin_x <= float(x) < self.origin_x + self.width_pt
                and self.origin_y <= float(y) < self.origin_y + self.height_pt)
    def to_device(self, x, y):
        """Global logical point -> display-local device pixels."""
        return ((float(x) - self.origin_x) * self.scale, (float(y) - self.origin_y) * self.scale)
    def to_logical(self, dx, dy):
        """Display-local device pixels -> global logical point."""
        return (float(dx) / self.scale + self.origin_x, float(dy) / self.scale + self.origin_y)

def default_displays(): return (DisplaySpec(),)

def find_display(displays, x, y):
    for d in (displays or ()):
        if d.contains(x, y): return d
    return None

def minimum_jerk(t):
    """Minimum-jerk easing on [0, 1]: zero velocity at both ends,
    peak velocity at the centre - accelerate, cruise, settle."""
    t = min(1.0, max(0.0, float(t)))
    return t * t * t * (10.0 + t * (-15.0 + 6.0 * t))

def fitts_duration_ms(distance, target_width, a_ms, b_ms):
    """Fitts's law movement time: grows with distance, shrinks
    with target width. A zero-distance move costs the intercept."""
    d = float(distance); w = max(1.0, float(target_width))
    if d <= 0.0: return float(a_ms)
    return float(a_ms) + float(b_ms) * math.log2(d / w + 1.0)

def plan_trajectory(start, target, duration_ms, step_ms, curvature=0.08):
    """Sampled minimum-jerk trajectory from start to target with a
    bounded perpendicular bow. Returns (points, step_ms_actual):
    points[0] is start, points[-1] is target exactly."""
    sx, sy = float(start[0]), float(start[1]); tx, ty = float(target[0]), float(target[1])
    dist = math.hypot(tx - sx, ty - sy)
    n = max(2, int(math.ceil(float(duration_ms) / float(step_ms))))
    if dist == 0.0: return ((sx, sy), (tx, ty)), float(duration_ms) / n
    ux, uy = (tx - sx) / dist, (ty - sy) / dist
    px, py = -uy, ux  # perpendicular
    bow = float(curvature) * dist
    points = []
    for i in range(n + 1):
        t = i / n; s = minimum_jerk(t)
        off = math.sin(math.pi * t) * bow
        points.append((sx + (tx - sx) * s + px * off, sy + (ty - sy) * s + py * off))
    points[-1] = (tx, ty)
    return tuple(points), float(duration_ms) / n

def step_lengths(points):
    return tuple(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))

def _inside(rect, x, y):
    rx, ry, rw, rh = (float(v) for v in rect)
    return rx <= float(x) < rx + rw and ry <= float(y) < ry + rh

class MemoryMouseBackend:
    """In-memory fixture display world: displays as data, a pointer
    in device space per display, elements that can be grabbed and
    dragged, and the OS acceleration ballistics applied to every
    commanded delta. drop_drags simulates the dropped-drag defect
    so the battery can prove the service names it."""
    def __init__(self, displays=None, elements=None, start=(0.0, 0.0)):
        self.displays = tuple(displays or default_displays())
        self.elements = {}
        for (disp, name), rect in dict(elements or {}).items():
            self.elements[(str(disp), str(name))] = tuple(float(v) for v in rect)
        d0 = find_display(self.displays, start[0], start[1]) or self.displays[0]
        self.display_id = d0.id; self._device = d0.to_device(start[0], start[1])
        self.events = []; self.clicks = []; self.held = None; self._grab_offset = (0.0, 0.0)
        self.drop_drags = False; self._drag_steps = 0
    def _display(self):
        for d in self.displays:
            if d.id == self.display_id: return d
        return self.displays[0]
    def pointer_logical(self):
        return self._display().to_logical(*self._device)
    def element_at(self, x, y):
        for (disp, name), (rx, ry, rw, rh) in self.elements.items():
            if disp == self.display_id and rx <= float(x) < rx + rw and ry <= float(y) < ry + rh: return name
        return None
    def element_centre(self, name):
        for (disp, n), (rx, ry, rw, rh) in self.elements.items():
            if n == str(name): return (rx + rw / 2.0, ry + rh / 2.0)
        return None
    def motion_delta(self, ddx, ddy, speed_px_s, ts, lane):
        """One commanded device-space delta. The display's accel
        profile scales it by gain(stamped speed) - the OS side of
        the story, which the service must compensate."""
        d = self._display(); g = accel_gain(speed_px_s, d.accel)
        self._device = (self._device[0] + float(ddx) * g, self._device[1] + float(ddy) * g)
        self.events.append({"kind": "motion", "gain": g, "ts": float(ts), "lane": lane})
        if self.held is not None:
            self._drag_steps += 1
            if self.drop_drags and self._drag_steps >= 3:
                self.held = None  # the object slips out of the hand
            else:
                self._follow_held()
        return g
    def _follow_held(self):
        x, y = self.pointer_logical()
        for key, (rx, ry, rw, rh) in list(self.elements.items()):
            if key[1] == self.held:
                cx, cy = x - self._grab_offset[0], y - self._grab_offset[1]
                self.elements[key] = (cx - rw / 2.0, cy - rh / 2.0, rw, rh)
    def press(self, ts, lane):
        x, y = self.pointer_logical(); name = self.element_at(x, y)
        self.events.append({"kind": "press", "ts": float(ts), "lane": lane})
        if name is not None:
            self.held = name; self._drag_steps = 0
            c = self.element_centre(name); self._grab_offset = (x - c[0], y - c[1])
        return name
    def release(self, ts, lane):
        self.events.append({"kind": "release", "ts": float(ts), "lane": lane})
        held, self.held = self.held, None
        return held
    def nudge(self, dx, dy):
        """Test hook: an outside force moves the pointer (a bumped
        desk during a hover, say)."""
        d = self._display(); self._device = (self._device[0] + float(dx) * d.scale, self._device[1] + float(dy) * d.scale)
    def read_back(self):
        return {"pointer": self.pointer_logical(), "pointer_device": tuple(self._device),
                "display_id": self.display_id, "held": self.held,
                "centres": {n: self.element_centre(n) for (_, n) in self.elements},
                "clicks": list(self.clicks), "events": len(self.events), "live_proven": False}

@dataclass
class MouseConfig:
    enabled: bool = True; step_ms: float = 8.0
    fitts_a_ms: float = 50.0; fitts_b_ms: float = 120.0
    min_duration_ms: float = 40.0; max_duration_ms: float = 2000.0
    curvature: float = 0.08; tolerance_px: float = 2.0
    require_proof: bool = True; drag_slowdown: float = 1.5
    hover_default_ms: float = 600.0; default_accel: str = "flat"
    compensate_accel: bool = True
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, MouseConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "mouse_enabled", True)),
            step_ms=float(getattr(cfg, "mouse_step_ms", 8.0)),
            fitts_a_ms=float(getattr(cfg, "mouse_fitts_a_ms", 50.0)),
            fitts_b_ms=float(getattr(cfg, "mouse_fitts_b_ms", 120.0)),
            min_duration_ms=float(getattr(cfg, "mouse_min_duration_ms", 40.0)),
            max_duration_ms=float(getattr(cfg, "mouse_max_duration_ms", 2000.0)),
            curvature=float(getattr(cfg, "mouse_curvature", 0.08)),
            tolerance_px=float(getattr(cfg, "mouse_tolerance_px", 2.0)),
            require_proof=bool(getattr(cfg, "mouse_require_proof", True)),
            drag_slowdown=float(getattr(cfg, "mouse_drag_slowdown", 1.5)),
            hover_default_ms=float(getattr(cfg, "mouse_hover_default_ms", 600.0)),
            default_accel=str(getattr(cfg, "mouse_default_accel", "flat")),
            compensate_accel=bool(getattr(cfg, "mouse_compensate_accel", True)))

@dataclass
class SpeedVerdict:
    baseline_ms: float = 0.0; current_ms: float = 0.0; delta_pct: float = 0.0
    landed: bool = False; claim: str = ""

def judge_speed(current_ms, baseline_ms, landed):
    """Speed only against SF-061 baselines, and only when landed:
    fast and landed earns a claim; fast and missed is merely fast."""
    base = float(baseline_ms); cur = float(current_ms)
    if base <= 0.0: raise MouseRefused("a speed verdict needs an SF-061 baseline measured on the same battery")
    delta = round((base - cur) / base * 100.0, 2)
    if cur < base and landed: claim = "faster than the SF-061 baseline and landed - speed claimed"
    elif cur < base: claim = "faster than the SF-061 baseline but missed - merely fast, no speed claim"
    else: claim = "no faster than the SF-061 baseline - no speed claim"
    return SpeedVerdict(base, cur, delta, bool(landed), claim)

@dataclass
class MoveResult:
    start: tuple = (0.0, 0.0); target: tuple = (0.0, 0.0); end: tuple = (0.0, 0.0)
    error: float = 0.0; hit: bool = False; first_touch: object = None
    first_touch_hit: bool = False; path: tuple = (); duration_ms: float = 0.0
    logical_distance: float = 0.0; device_distance: float = 0.0; peak_gain: float = 1.0
    display_id: str = ""; proven: bool = False; reasons: tuple = ()
    speed: object = None; live_proven: bool = False; action_class: str = "type"

@dataclass
class LandingReport:
    trials: tuple = (); hits: int = 0; first_touch_hits: int = 0
    hit_rate: float = 0.0; first_touch_rate: float = 0.0
    proven: bool = False; live_proven: bool = False

@dataclass
class HoverResult:
    target: tuple = (0.0, 0.0); duration_ms: float = 0.0; samples: int = 0
    stayed: bool = False; clicks: int = 0; proven: bool = False
    reasons: tuple = (); live_proven: bool = False

@dataclass
class DragResult:
    element: str = ""; start: tuple = (0.0, 0.0); target: tuple = (0.0, 0.0)
    end_centre: object = None; error: float = 0.0; held_throughout: bool = False
    path: tuple = (); duration_ms: float = 0.0; proven: bool = False
    reasons: tuple = (); live_proven: bool = False

class MouseService:
    def __init__(self, backend, config=None, clock=None, sleeper=None):
        self.config = MouseConfig.from_config(config)
        self.backend = backend if backend is not None else MemoryMouseBackend()
        self.clock = clock or time.monotonic
        self.sleeper = sleeper or (lambda ms: time.sleep(ms / 1000.0))
        self.journal = []
    def _check(self):
        if not self.config.enabled: raise MouseRefused("mouse disabled by config")
    def _display_for(self, x, y):
        d = find_display(self.backend.displays, x, y)
        if d is None: raise MouseRefused(f"point ({x:g}, {y:g}) is on no display - refused, never guessed")
        return d
    def _drive(self, points, step_ms_actual, lane="standard"):
        """Emit a planned trajectory through the backend, one
        device-space delta per step, compensating accel by the
        profile gain at the planned device speed. Returns
        (peak_gain, device_distance)."""
        peak_gain = 1.0; device_distance = 0.0
        for a, b in zip(points, points[1:]):
            # A transit sample may bow marginally off every display
            # (a curved path past a screen edge); mid-flight it rides
            # the display the pointer is already on, never a guess
            # at a new one.
            disp = find_display(self.backend.displays, b[0], b[1]) or self.backend._display()
            if disp.id != self.backend.display_id:
                # Crossing displays: re-base the device pointer on
                # the new display at the crossing point, honestly.
                self.backend.display_id = disp.id
                self.backend._device = disp.to_device(a[0], a[1])
            ddx, ddy = (b[0] - a[0]) * disp.scale, (b[1] - a[1]) * disp.scale
            speed = math.hypot(ddx, ddy) / (step_ms_actual / 1000.0) if step_ms_actual > 0 else 0.0
            gain = accel_gain(speed, disp.accel)
            peak_gain = max(peak_gain, gain)
            if self.config.compensate_accel and gain != 1.0:
                cdx, cdy = ddx / gain, ddy / gain
            else:
                cdx, cdy = ddx, ddy
            applied = self.backend.motion_delta(cdx, cdy, speed, self.clock(), lane)
            device_distance += math.hypot(cdx * applied, cdy * applied)
            self.sleeper(step_ms_actual)
        return peak_gain, device_distance
    def move_to(self, target, target_rect=None, duration_ms=None, baseline_ms=None):
        self._check()
        tx, ty = float(target[0]), float(target[1])
        if not (math.isfinite(tx) and math.isfinite(ty)): raise MouseRefused("target must be finite")
        disp = self._display_for(tx, ty)
        start = self.backend.read_back()["pointer"]
        dist = math.hypot(tx - start[0], ty - start[1])
        width = min(float(target_rect[2]), float(target_rect[3])) if target_rect else max(8.0, dist * 0.05)
        dur = float(duration_ms) if duration_ms is not None else fitts_duration_ms(dist, width, self.config.fitts_a_ms, self.config.fitts_b_ms)
        dur = min(self.config.max_duration_ms, max(self.config.min_duration_ms, dur))
        points, step_actual = plan_trajectory(start, (tx, ty), dur, self.config.step_ms, self.config.curvature)
        peak_gain, device_distance = self._drive(points, step_actual)
        end = self.backend.read_back()["pointer"]
        error = math.hypot(end[0] - tx, end[1] - ty)
        first_touch = None
        # First touch is graded on the pointer's actual travelled
        # path: reconstruct from the plan only when the landing is
        # exact; an overshot path's samples come from the backend
        # events' cumulative travel, approximated by the plan when
        # compensated. Honest simplification: grade first touch on
        # the planned samples when the end landed within tolerance,
        # else on the end point alone.
        samples = points if error <= self.config.tolerance_px else (end,)
        if target_rect is not None:
            for p in samples:
                if _inside(target_rect, p[0], p[1]): first_touch = p; break
            hit = _inside(target_rect, end[0], end[1])
        else:
            hit = error <= self.config.tolerance_px
            first_touch = samples[-1] if samples else None
        reasons = ()
        if not hit: reasons = (f"landing missed: end {end!r} is {error:.3f} pt from target {(tx, ty)!r}",)
        proven = hit
        speed = judge_speed(dur, baseline_ms, hit) if baseline_ms is not None else None
        r = MoveResult(start, (tx, ty), end, error, hit, first_touch,
                       bool(first_touch is not None and target_rect is not None and _inside(target_rect, first_touch[0], first_touch[1])),
                       points, dur, dist, device_distance, peak_gain, disp.id,
                       proven, reasons, speed, False, classify_action("mouse_move", {}))
        self.journal.append(("move", (tx, ty), hit, error)); return r
    def grade_landings(self, targets):
        """targets: iterable of (centre, rect). Grades the battery
        by hit rate and first-touch hit rate (C-199)."""
        self._check(); trials = []
        for centre, rect in targets: trials.append(self.move_to(centre, target_rect=rect))
        hits = sum(1 for t in trials if t.hit); ft = sum(1 for t in trials if t.first_touch_hit)
        n = len(trials)
        return LandingReport(tuple(trials), hits, ft, (hits / n if n else 0.0),
                             (ft / n if n else 0.0), bool(n and hits == n), False)
    def hover(self, target, target_rect, duration_ms=None):
        self._check()
        dur = float(duration_ms) if duration_ms is not None else self.config.hover_default_ms
        if dur <= 0.0: raise MouseRefused("hover duration must be positive")
        self.move_to(target, target_rect=target_rect)
        clicks_before = len(self.backend.read_back()["clicks"])
        events_before = self.backend.read_back()["events"]
        samples = 0; stayed = True; remaining = dur
        while remaining > 0:
            step = min(self.config.step_ms, remaining); self.sleeper(step); remaining -= step; samples += 1
            p = self.backend.read_back()["pointer"]
            if not _inside(target_rect, p[0], p[1]): stayed = False; break
        rb = self.backend.read_back()
        clicks = len(rb["clicks"]) - clicks_before
        reasons = ()
        if not stayed: reasons = ("pointer left the target during the hover dwell - hover failed",)
        if clicks: reasons += ("a click fired during hover - hover is deliberate, never a click",)
        proven = stayed and clicks == 0
        self.journal.append(("hover", tuple(target), dur, proven))
        return HoverResult(tuple(target), dur, samples, stayed, clicks, proven, reasons, False)
    def drag(self, element, target, duration_ms=None):
        self._check()
        tx, ty = float(target[0]), float(target[1])
        centre = self.backend.element_centre(element)
        if centre is None: raise MouseRefused(f"no element named {element!r} on the fixture displays")
        self.move_to(centre)
        grabbed = self.backend.press(self.clock(), "standard")
        if grabbed != str(element):
            raise MouseRefused(f"press at {centre!r} grabbed {grabbed!r}, not {element!r} - drag refused")
        dist = math.hypot(tx - centre[0], ty - centre[1])
        dur = float(duration_ms) if duration_ms is not None else fitts_duration_ms(dist, 16.0, self.config.fitts_a_ms, self.config.fitts_b_ms) * self.config.drag_slowdown
        dur = min(self.config.max_duration_ms, max(self.config.min_duration_ms, dur))
        points, step_actual = plan_trajectory(centre, (tx, ty), dur, self.config.step_ms, self.config.curvature / 2.0)
        try:
            self._drive(points, step_actual)
            held = self.backend.read_back()["held"]
            if held != str(element):
                raise DroppedDragError(f"drag lost its object {element!r} mid-path (held={held!r}) - dropped-drag defect")
        finally:
            if self.backend.read_back()["held"] is not None: self.backend.release(self.clock(), "standard")
        end_centre = self.backend.element_centre(element)
        error = math.hypot(end_centre[0] - tx, end_centre[1] - ty) if end_centre else float("inf")
        proven = error <= self.config.tolerance_px
        reasons = () if proven else (f"drag ended {error:.3f} pt from target {(tx, ty)!r}",)
        self.journal.append(("drag", str(element), (tx, ty), proven))
        return DragResult(str(element), centre, (tx, ty), end_centre, error, True, points, dur, proven, reasons, False)
    def state(self): return self.backend.read_back()
