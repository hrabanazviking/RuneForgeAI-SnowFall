"""Mouse buttons and wheel (SF-069). Clean-room, original code.
Claim C-200 (docs/ROADMAP.md, docs/CLAIMS.md).
Every mouse button and the wheel are individual skills:
- BUTTONS AS INDIVIDUAL SKILLS: left, right, middle, and the two
  side buttons (back / forward) are named skills in their own
  right - each can be pressed, released, and clicked, and a click
  is graded on the button that actually produced it. An unknown
  button name is refused by name, never mapped to a neighbour.
- CLICK TIMING AS DISTINCT INTENTIONS: single, double, and triple
  clicks are different intentions carried by timing alone. The
  service issues the press/release pairs inside the double-click
  window at one spot; the fixture world groups raw clicks the way
  an OS does (same button, same element, within the window and
  the tolerance) and reports the produced count. Two slow clicks
  are two singles - graded honestly as NOT the double that was
  intended when the gap runs past the window.
- CHORDS: several buttons held at once, pressed in a named order
  and released in reverse; the chord is proven by the peak
  simultaneous pressed set the world actually observed.
- CLICK-DURING-DRAG: while one button holds a dragged object, a
  second button can click mid-path; the object must stay held for
  the whole drag and land on its target, and the mid-drag click is
  recorded with the buttons that were held when it fired.
- WHEEL IN TICKS AND SMOOTH SCROLL, PLUS HORIZONTAL: discrete
  ticks are separate wheel events of a configured size; smooth
  scroll is a minimum-jerk ramp of fractional deltas over a named
  duration - the two are distinct intentions and produce distinct
  event streams. The horizontal axis scrolls sideways by the same
  rules. EVERY wheel skill is graded by produced movement: the
  scroll offset the world actually moved, beside the movement
  requested. At a scroll end the world clamps, produced falls
  short of requested, and the result says so - never proven.
- STUCK BUTTONS ARE A NAMED DEFECT: a button that does not come
  back up on release raises StuckButtonError; a click or chord is
  never reported done with a button still down.
- HONEST LIMITS: the shipped backend is an in-memory fixture
  world standing where a portal/libei/XTest pointer backend binds
  on a live seat; no live seat, display, or mouse was driven,
  live_proven=False in every result.
"""
from __future__ import annotations
import math, time
from dataclasses import dataclass
from snowfall.brain.rulebook import classify_action
from snowfall.client.mouse import minimum_jerk

class ButtonsRefused(Exception):
    """A buttons/wheel operation refused by discipline, naming why."""

class StuckButtonError(Exception):
    """A button stayed down after release: the stuck-button
    defect class (SF-069)."""

# Buttons as data: name -> X11-style button number. Side buttons
# are first-class entries, not an afterthought.
BUTTONS = {"left": 1, "middle": 2, "right": 3, "side_back": 8, "side_forward": 9}

def button_names(): return tuple(sorted(BUTTONS))

def button_number(name):
    n = BUTTONS.get(str(name or "").strip().lower())
    if n is None: raise ButtonsRefused(f"unknown mouse button {name!r} (known: {list(button_names())})")
    return n

def _inside(rect, x, y):
    rx, ry, rw, rh = (float(v) for v in rect)
    return rx <= float(x) < rx + rw and ry <= float(y) < ry + rh

class MemoryButtonBackend:
    """In-memory fixture world for buttons and wheel: a pointer,
    clickable elements, draggable cards, and scroll regions with
    real offsets that clamp at their ends. Raw clicks are grouped
    into multi-clicks by timing and position, the way an OS does.
    stick_buttons simulates the stuck-button defect so the battery
    can prove the service names it."""
    def __init__(self, clickables=None, cards=None, scrolls=None, start=(0.0, 0.0),
                 double_click_ms=400.0, click_tolerance_px=4.0):
        self.clickables = {str(k): tuple(float(v) for v in r) for k, r in dict(clickables or {}).items()}
        self.cards = {str(k): tuple(float(v) for v in r) for k, r in dict(cards or {}).items()}
        self.scrolls = {}
        for k, spec in dict(scrolls or {}).items():
            self.scrolls[str(k)] = {"rect": tuple(float(v) for v in spec["rect"]),
                "max_x": float(spec.get("max_x", 0.0)), "max_y": float(spec.get("max_y", 0.0)),
                "x": float(spec.get("x", 0.0)), "y": float(spec.get("y", 0.0))}
        self.pointer = (float(start[0]), float(start[1]))
        self.pressed = {}          # button name -> (ts, x, y)
        self.events = []; self.clicks = []
        self.held_card = None; self._grab_offset = (0.0, 0.0)
        self.stick_buttons = set()
        self.double_click_ms = float(double_click_ms); self.click_tolerance_px = float(click_tolerance_px)
    def element_at(self, x, y):
        for name, rect in self.cards.items():
            if _inside(rect, x, y): return name
        for name, rect in self.clickables.items():
            if _inside(rect, x, y): return name
        return None
    def scroll_at(self, x, y):
        for name, s in self.scrolls.items():
            if _inside(s["rect"], x, y): return name
        return None
    def card_centre(self, name):
        r = self.cards.get(str(name))
        return (r[0] + r[2] / 2.0, r[1] + r[3] / 2.0) if r else None
    def move_pointer(self, x, y, ts, lane):
        self.pointer = (float(x), float(y))
        self.events.append({"kind": "motion", "ts": float(ts), "lane": lane})
        if self.held_card is not None:
            r = self.cards[self.held_card]
            cx, cy = self.pointer[0] - self._grab_offset[0], self.pointer[1] - self._grab_offset[1]
            self.cards[self.held_card] = (cx - r[2] / 2.0, cy - r[3] / 2.0, r[2], r[3])
    def button_down(self, button, ts, lane):
        button_number(button)
        x, y = self.pointer
        self.pressed[str(button)] = (float(ts), x, y)
        self.events.append({"kind": "press", "button": str(button), "ts": float(ts), "lane": lane})
        if str(button) == "left" and self.held_card is None:
            for name, rect in self.cards.items():
                if _inside(rect, x, y):
                    self.held_card = name; c = self.card_centre(name)
                    self._grab_offset = (x - c[0], y - c[1]); break
        return self.element_at(x, y)
    def button_up(self, button, ts, lane):
        button_number(button)
        name = str(button)
        self.events.append({"kind": "release", "button": name, "ts": float(ts), "lane": lane})
        if name in self.stick_buttons:
            return False  # the button physically stays down: defect simulated
        press = self.pressed.pop(name, None)
        if name == "left" and self.held_card is not None and not any(
                b == "left" for b in self.pressed):
            self.held_card = None
        if press is None: return True
        pts, px, py = press
        x, y = self.pointer
        moved = math.hypot(x - px, y - py)
        if moved <= self.click_tolerance_px:
            element = self.element_at(x, y)
            held_others = tuple(sorted(b for b in self.pressed if b != name))
            count = 1
            for prev in reversed(self.clicks):
                if prev["button"] == name and prev["element"] == element:
                    gap_ms = (float(ts) - prev["ts"]) * 1000.0
                    near = math.hypot(x - prev["pos"][0], y - prev["pos"][1]) <= self.click_tolerance_px
                    if gap_ms <= self.double_click_ms and near: count = prev["count"] + 1
                    break
            self.clicks.append({"button": name, "element": element, "count": count,
                                "ts": float(ts), "pos": (x, y), "held_others": held_others})
        return True
    def wheel(self, dx_px, dy_px, ts, lane, kind):
        """One wheel event at the pointer. Returns the produced
        (dx, dy) after clamping at the scroll region's ends."""
        target = self.scroll_at(*self.pointer)
        produced = (0.0, 0.0)
        if target is not None:
            s = self.scrolls[target]
            nx = min(s["max_x"], max(0.0, s["x"] + float(dx_px)))
            ny = min(s["max_y"], max(0.0, s["y"] + float(dy_px)))
            produced = (nx - s["x"], ny - s["y"]); s["x"], s["y"] = nx, ny
        self.events.append({"kind": "wheel", "wheel_kind": kind, "target": target,
                            "produced": produced, "ts": float(ts), "lane": lane})
        return produced
    def read_back(self):
        return {"pointer": self.pointer, "pressed": tuple(sorted(self.pressed)),
                "held_card": self.held_card,
                "card_centres": {n: self.card_centre(n) for n in self.cards},
                "scrolls": {n: (s["x"], s["y"]) for n, s in self.scrolls.items()},
                "clicks": list(self.clicks), "events": len(self.events), "live_proven": False}

@dataclass
class ButtonConfig:
    enabled: bool = True; double_click_ms: float = 400.0
    click_tolerance_px: float = 4.0; press_ms: float = 60.0
    click_gap_ms: float = 90.0; wheel_tick_px: float = 48.0
    wheel_step_ms: float = 16.0; smooth_step_ms: float = 16.0
    require_proof: bool = True
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, ButtonConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "buttons_enabled", True)),
            double_click_ms=float(getattr(cfg, "buttons_double_click_ms", 400.0)),
            click_tolerance_px=float(getattr(cfg, "buttons_click_tolerance_px", 4.0)),
            press_ms=float(getattr(cfg, "buttons_press_ms", 60.0)),
            click_gap_ms=float(getattr(cfg, "buttons_click_gap_ms", 90.0)),
            wheel_tick_px=float(getattr(cfg, "buttons_wheel_tick_px", 48.0)),
            wheel_step_ms=float(getattr(cfg, "buttons_wheel_step_ms", 16.0)),
            smooth_step_ms=float(getattr(cfg, "buttons_smooth_step_ms", 16.0)),
            require_proof=bool(getattr(cfg, "buttons_require_proof", True)))

@dataclass
class ClickResult:
    button: str = ""; intended_count: int = 1; produced_counts: tuple = ()
    element: object = None; proven: bool = False; reasons: tuple = ()
    live_proven: bool = False; action_class: str = "click"

@dataclass
class ChordResult:
    buttons: tuple = (); peak_pressed: tuple = (); clicks_produced: int = 0
    proven: bool = False; reasons: tuple = (); live_proven: bool = False

@dataclass
class DragClickResult:
    element: str = ""; mid_button: str = ""; end_centre: object = None
    error: float = 0.0; held_throughout: bool = False; mid_click: object = None
    proven: bool = False; reasons: tuple = (); live_proven: bool = False

@dataclass
class WheelResult:
    kind: str = ""; axis: str = "vertical"; requested_px: float = 0.0
    produced_px: float = 0.0; events: int = 0; target: object = None
    clamped: bool = False; proven: bool = False; reasons: tuple = ()
    live_proven: bool = False; action_class: str = "scroll"

@dataclass
class WheelReport:
    trials: tuple = (); requested_total: float = 0.0; produced_total: float = 0.0
    proven: bool = False; live_proven: bool = False

class ButtonService:
    def __init__(self, backend, config=None, clock=None, sleeper=None):
        self.config = ButtonConfig.from_config(config)
        self.backend = backend if backend is not None else MemoryButtonBackend(
            double_click_ms=self.config.double_click_ms,
            click_tolerance_px=self.config.click_tolerance_px)
        self.clock = clock or time.monotonic
        self.sleeper = sleeper or (lambda ms: time.sleep(ms / 1000.0))
        self.journal = []
    def _check(self):
        if not self.config.enabled: raise ButtonsRefused("buttons/wheel disabled by config")
    def place(self, x, y):
        """Position the pointer (SF-068 owns movement skill; here
        placement is test setup for the button/wheel skills)."""
        self.backend.move_pointer(float(x), float(y), self.clock(), "standard")
    def press(self, button):
        self._check(); button_number(button)
        return self.backend.button_down(str(button).lower(), self.clock(), "standard")
    def release(self, button):
        self._check(); button_number(button); name = str(button).lower()
        self.backend.button_up(name, self.clock(), "standard")
        if name in self.backend.read_back()["pressed"]:
            raise StuckButtonError(f"button {name!r} stayed down after release - stuck-button defect")
    def click(self, button, count=1, gap_ms=None):
        """A click intention: count press/release pairs at the
        pointer, gaps inside the double-click window. Graded on
        the counts the world produced."""
        self._check(); button_number(button); name = str(button).lower()
        n = int(count)
        if n < 1 or n > 3: raise ButtonsRefused("click count must be 1, 2, or 3 - single, double, or triple")
        gap = float(gap_ms) if gap_ms is not None else self.config.click_gap_ms
        before = len(self.backend.read_back()["clicks"])
        for i in range(n):
            self.press(name); self.sleeper(self.config.press_ms); self.release(name)
            if i < n - 1: self.sleeper(gap)
        new = self.backend.read_back()["clicks"][before:]
        produced = tuple(c["count"] for c in new if c["button"] == name)
        element = new[-1]["element"] if new else None
        # Grading, plainly: the world records each raw click with
        # its OS-grouped count, so a true double/triple shows the
        # rising sequence (1, 2) / (1, 2, 3); two slow singles
        # show (1, 1) and are graded NOT the intended double.
        proven = produced == tuple(range(1, n + 1))
        reasons = ()
        if not proven: reasons = (f"intended a count-{n} click of {name!r}, the world produced counts {produced!r}",)
        if element is None: reasons += ("the click landed on no element",)
        r = ClickResult(name, n, produced, element, bool(proven and element is not None), reasons, False, classify_action("click", {}))
        self.journal.append(("click", name, n, r.proven)); return r
    def chord(self, buttons, hold_ms=120.0):
        """Press buttons in order, hold together, release in
        reverse. Proven by the peak simultaneous pressed set."""
        self._check()
        names = tuple(str(b).lower() for b in buttons)
        if len(names) < 2: raise ButtonsRefused("a chord needs at least two buttons")
        for b in names: button_number(b)
        if len(set(names)) != len(names): raise ButtonsRefused("a chord names each button once")
        clicks_before = len(self.backend.read_back()["clicks"])
        peak = ()
        try:
            for b in names:
                self.press(b)
                peak = self.backend.read_back()["pressed"]
            self.sleeper(float(hold_ms))
            peak = self.backend.read_back()["pressed"]
        finally:
            for b in reversed(names):
                try: self.release(b)
                except StuckButtonError: raise
        clicks = len(self.backend.read_back()["clicks"]) - clicks_before
        proven = tuple(sorted(names)) == peak
        reasons = () if proven else (f"chord peak pressed set {peak!r} != intended {tuple(sorted(names))!r}",)
        r = ChordResult(names, peak, clicks, proven, reasons, False)
        self.journal.append(("chord", names, proven)); return r
    def click_during_drag(self, element, target, mid_button="right", steps=12):
        """Drag a card with the left button; click mid_button at
        the path midpoint without letting go. Proven when the
        card lands on target, stayed held throughout, and the
        mid click was recorded with 'left' among its held others."""
        self._check(); button_number(mid_button); mid = str(mid_button).lower()
        if mid == "left": raise ButtonsRefused("the mid-drag click needs a second button - left is holding the drag")
        centre = self.backend.card_centre(element)
        if centre is None: raise ButtonsRefused(f"no card named {element!r} in the fixture world")
        self.place(*centre); self.press("left")
        if self.backend.read_back()["held_card"] != str(element):
            self.release("left")
            raise ButtonsRefused(f"press at {centre!r} did not grab card {element!r} - drag refused")
        tx, ty = float(target[0]), float(target[1])
        held_ok = True; mid_click = None
        clicks_before = len(self.backend.read_back()["clicks"])
        try:
            for i in range(1, int(steps) + 1):
                t = i / int(steps); s = minimum_jerk(t)
                self.backend.move_pointer(centre[0] + (tx - centre[0]) * s,
                                          centre[1] + (ty - centre[1]) * s, self.clock(), "standard")
                self.sleeper(self.config.wheel_step_ms)
                if self.backend.read_back()["held_card"] != str(element): held_ok = False
                if i == int(steps) // 2:
                    self.press(mid); self.sleeper(self.config.press_ms); self.release(mid)
                    new = self.backend.read_back()["clicks"][clicks_before:]
                    mid_click = new[-1] if new else None
            if self.backend.read_back()["held_card"] != str(element): held_ok = False
        finally:
            if "left" in self.backend.read_back()["pressed"]: self.release("left")
        end_centre = self.backend.card_centre(element)
        error = math.hypot(end_centre[0] - tx, end_centre[1] - ty) if end_centre else float("inf")
        mid_ok = bool(mid_click and mid_click["button"] == mid and "left" in mid_click["held_others"])
        proven = held_ok and mid_ok and error <= self.config.click_tolerance_px
        reasons = ()
        if not held_ok: reasons += ("the dragged card was not held for the whole path",)
        if not mid_ok: reasons += (f"no mid-drag click of {mid!r} recorded with left held (got {mid_click!r})",)
        if error > self.config.click_tolerance_px: reasons += (f"drag ended {error:.3f} px from target {(tx, ty)!r}",)
        r = DragClickResult(str(element), mid, end_centre, error, held_ok, mid_click, proven, reasons, False)
        self.journal.append(("drag_click", str(element), mid, proven)); return r
    def wheel_ticks(self, ticks, axis="vertical"):
        """Discrete wheel ticks: each tick is its own wheel event
        of wheel_tick_px. Graded by produced movement."""
        self._check()
        ax = str(axis or "").strip().lower()
        if ax not in ("vertical", "horizontal"): raise ButtonsRefused(f"wheel axis must be vertical or horizontal, not {axis!r}")
        n = int(ticks)
        if n == 0: raise ButtonsRefused("a wheel skill needs at least one tick")
        sign = 1 if n > 0 else -1
        requested = n * self.config.wheel_tick_px
        produced_total = 0.0; target = None; events = 0
        for _ in range(abs(n)):
            dx, dy = (sign * self.config.wheel_tick_px, 0.0) if ax == "horizontal" else (0.0, sign * self.config.wheel_tick_px)
            p = self.backend.wheel(dx, dy, self.clock(), "standard", "tick")
            produced_total += p[0] if ax == "horizontal" else p[1]; events += 1
            target = self.backend.scroll_at(*self.backend.pointer)
            self.sleeper(self.config.wheel_step_ms)
        clamped = abs(produced_total) < abs(requested) - 1e-9
        proven = not clamped and target is not None
        reasons = ()
        if target is None: reasons = ("the wheel turned over no scroll region - nothing could move",)
        elif clamped: reasons = (f"scroll end reached: requested {requested:.1f} px, produced {produced_total:.1f} px - clamped, not proven",)
        r = WheelResult("tick", ax, float(requested), float(produced_total), events, target, clamped, proven, reasons, False, classify_action("scroll", {}))
        self.journal.append(("wheel_ticks", ax, n, proven)); return r
    def smooth_scroll(self, distance_px, duration_ms=480.0, axis="vertical"):
        """Smooth scroll: a minimum-jerk ramp of fractional wheel
        deltas over the named duration - a distinct intention from
        ticks, producing a distinct (fractional, many-step) event
        stream. Graded by produced movement."""
        self._check()
        ax = str(axis or "").strip().lower()
        if ax not in ("vertical", "horizontal"): raise ButtonsRefused(f"wheel axis must be vertical or horizontal, not {axis!r}")
        total = float(distance_px)
        if total == 0.0 or not math.isfinite(total): raise ButtonsRefused("smooth scroll distance must be finite and non-zero")
        dur = float(duration_ms)
        if dur <= 0.0: raise ButtonsRefused("smooth scroll duration must be positive")
        steps = max(3, int(math.ceil(dur / self.config.smooth_step_ms)))
        produced_total = 0.0; prev = 0.0; target = None
        for i in range(1, steps + 1):
            cum = total * minimum_jerk(i / steps); delta = cum - prev; prev = cum
            dx, dy = (delta, 0.0) if ax == "horizontal" else (0.0, delta)
            p = self.backend.wheel(dx, dy, self.clock(), "standard", "smooth")
            produced_total += p[0] if ax == "horizontal" else p[1]
            target = self.backend.scroll_at(*self.backend.pointer)
            self.sleeper(self.config.smooth_step_ms)
        clamped = abs(produced_total - total) > 1.0
        proven = not clamped and target is not None
        reasons = ()
        if target is None: reasons = ("the wheel turned over no scroll region - nothing could move",)
        elif clamped: reasons = (f"scroll end reached during smooth scroll: requested {total:.1f} px, produced {produced_total:.1f} px - clamped, not proven",)
        r = WheelResult("smooth", ax, total, float(produced_total), steps, target, clamped, proven, reasons, False, classify_action("scroll", {}))
        self.journal.append(("smooth_scroll", ax, total, proven)); return r
    def grade_wheel(self, cases, axis="vertical"):
        """cases: iterable of tick counts. The battery is graded
        by produced movement summed against requested (C-200)."""
        self._check(); trials = [self.wheel_ticks(c, axis=axis) for c in cases]
        req = sum(t.requested_px for t in trials); prod = sum(t.produced_px for t in trials)
        return WheelReport(tuple(trials), req, prod, bool(trials) and all(t.proven for t in trials), False)
    def state(self): return self.backend.read_back()
