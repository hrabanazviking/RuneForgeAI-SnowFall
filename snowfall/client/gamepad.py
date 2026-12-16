"""Virtual game controllers (SF-067). Clean-room, original code.
Claim C-198 (docs/ROADMAP.md, docs/CLAIMS.md).
Software-only virtual gamepads presented as real devices:
- PRESENTED AS REAL DEVICES: a virtual pad carries a device
  descriptor (name, vendor/product identity, axes, buttons, hat)
  and is presented/removed as a device; the system sees a pad,
  not an injection trick.
- GRADED STICKS AND ANALOGUE TRIGGERS: sticks are analogue pairs
  in [-1, 1] graded radially - the configured deadzone is removed,
  the magnitude is clamped to the unit circle (a full diagonal is
  full speed, never sqrt(2) speed), and every set is graded by
  read-back against the intended value. Triggers are analogue in
  [0, 1], graded the same way. Out-of-range values are refused by
  name, never silently clipped into a different intention.
- PROFILED LAYOUTS AS DATA: layouts are data on the Wave 9 wardrobe
  pattern - Xbox-style, PlayStation-style, and generic profiles
  naming the same logical controls (south/east/west/north face
  buttons, shoulders, sticks, triggers, d-pad) with each family's
  own labels and device identity. Code never branches on a family;
  it reads the profile.
- PHYSICAL CONTROLLERS THROUGH THE SAME LANE: a physical pad's
  controls can be triggered virtually through the identical
  service lane (same grading, same journal, same kill switch) -
  one lane for hands real and virtual.
- GAME-PROFILE FAST LANE (Ruling 2): in-game inputs ride the Game
  fast lane - events are emitted immediately, stamped with the
  fast-lane name, never queued behind poll sleeps.
- KILL SWITCH CENTRES AND RELEASES, PROVEN BY READBACK: the kill
  switch centres both sticks, zeroes both triggers, releases every
  button, and neutrals the d-pad - and the centred state is PROVEN
  by backend read-back. A pad still deflected or held afterwards
  raises StuckControlError, the named stuck-controller defect
  class, never a shrug.
- HONEST LIMITS: the shipped backend is an in-memory fixture
  device standing where a uinput virtual device binds on a live
  seat; no live game, seat, or /dev/uinput node was driven,
  live_proven=False in every result.
"""
from __future__ import annotations
import math, time
from dataclasses import dataclass, field
from snowfall.brain.rulebook import classify_action

LOGICAL_BUTTONS = ("south", "east", "west", "north", "lb", "rb",
                   "l3", "r3", "start", "select")
DPAD_DIRECTIONS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}

# Profiled layouts as data: family -> descriptor + logical->label map.
LAYOUTS = {
    "xbox-style": {"device_name": "SnowFall Virtual Pad (Xbox-style)",
        "vendor_id": 0x045E, "product_id": 0x028E,
        "buttons": {"south": "A", "east": "B", "west": "X", "north": "Y",
                    "lb": "LB", "rb": "RB", "l3": "LS", "r3": "RS",
                    "start": "Menu", "select": "View"}},
    "playstation-style": {"device_name": "SnowFall Virtual Pad (PlayStation-style)",
        "vendor_id": 0x054C, "product_id": 0x09CC,
        "buttons": {"south": "Cross", "east": "Circle", "west": "Square", "north": "Triangle",
                    "lb": "L1", "rb": "R1", "l3": "L3", "r3": "R3",
                    "start": "Options", "select": "Share"}},
    "generic": {"device_name": "SnowFall Virtual Pad (Generic)",
        "vendor_id": 0x0000, "product_id": 0x0000,
        "buttons": {"south": "B0", "east": "B1", "west": "B2", "north": "B3",
                    "lb": "B4", "rb": "B5", "l3": "B6", "r3": "B7",
                    "start": "B8", "select": "B9"}},
}

class GamepadRefused(Exception):
    """A gamepad operation refused by discipline, naming why."""

class StuckControlError(Exception):
    """A control still deflected/held after a proven centre/release:
    the stuck-controller defect class (SF-067, after SF-064/066)."""

def layout_names(): return tuple(sorted(LAYOUTS))

@dataclass(frozen=True)
class GamepadProfile:
    name: str = "xbox-style"; source: str = "house-data"
    @property
    def layout(self): return LAYOUTS[self.name]
    @property
    def device_name(self): return self.layout["device_name"]
    def label_for(self, logical):
        b = str(logical or "").strip().lower()
        if b not in LOGICAL_BUTTONS: raise GamepadRefused(f"unknown logical button {logical!r} (known: {sorted(LOGICAL_BUTTONS)})")
        return self.layout["buttons"][b]
    def logical_for(self, label):
        for logical, lab in self.layout["buttons"].items():
            if lab.lower() == str(label or "").strip().lower(): return logical
        raise GamepadRefused(f"profile {self.name!r} has no button labelled {label!r}")

def profile_named(name):
    n = str(name or "").strip().lower()
    if n not in LAYOUTS: raise GamepadRefused(f"unknown gamepad profile {name!r} (known: {list(layout_names())})")
    return GamepadProfile(n)

def grade_stick(x, y, deadzone=0.12):
    """Radial grading: deadzone removed, magnitude clamped to the
    unit circle, direction preserved. Refuses non-finite input."""
    x = float(x); y = float(y)
    if not (math.isfinite(x) and math.isfinite(y)): raise GamepadRefused("stick values must be finite")
    mag = math.hypot(x, y)
    if mag <= float(deadzone): return (0.0, 0.0)
    scaled = min(1.0, (mag - float(deadzone)) / (1.0 - float(deadzone)))
    return (x / mag * scaled, y / mag * scaled)

def grade_trigger(v):
    v = float(v)
    if not math.isfinite(v): raise GamepadRefused("trigger value must be finite")
    if v < 0.0 or v > 1.0: raise GamepadRefused(f"trigger value {v:g} outside [0, 1] - refused, not clipped")
    return v

def dpad_hat(directions):
    """Hat position (hx, hy) for a d-pad direction set; opposing
    directions cancel and are refused, as in SF-066 movement."""
    dirs = tuple(str(d or "").strip().lower() for d in directions)
    if not dirs: return (0, 0)
    for d in dirs:
        if d not in DPAD_DIRECTIONS: raise GamepadRefused(f"unknown d-pad direction {d!r}")
    if len(set(dirs)) != len(dirs): raise GamepadRefused(f"duplicate d-pad direction in {dirs}")
    hx = sum(DPAD_DIRECTIONS[d][0] for d in dirs); hy = sum(DPAD_DIRECTIONS[d][1] for d in dirs)
    if hx == 0 and hy == 0 and dirs: raise GamepadRefused(f"d-pad directions {dirs} cancel out")
    return (hx, hy)

NEUTRAL_STATE = {"left_stick": (0.0, 0.0), "right_stick": (0.0, 0.0),
                 "lt": 0.0, "rt": 0.0, "buttons": (), "dpad": (0, 0)}

class MemoryGamepadBackend:
    """In-memory fixture device: presented as a device, holds the
    pad state, records every event with its lane. drop_releases /
    drop_centring simulate the stuck-controller defect so the
    battery can prove the service names it."""
    def __init__(self, profile=None):
        self.profile = profile or profile_named("xbox-style")
        self.presented = False; self.events = []
        self.state = {"left_stick": (0.0, 0.0), "right_stick": (0.0, 0.0),
                      "lt": 0.0, "rt": 0.0, "buttons": [], "dpad": (0, 0)}
        self.drop_releases = False; self.drop_centring = False
    def present(self, ts):
        self.presented = True
        self.events.append({"kind": "present", "device": self.profile.device_name, "ts": float(ts), "lane": "device"})
        return {"name": self.profile.device_name, "vendor_id": self.profile.layout["vendor_id"],
                "product_id": self.profile.layout["product_id"], "axes": ("lx", "ly", "rx", "ry", "lt", "rt"),
                "buttons": tuple(self.profile.layout["buttons"].values()), "hat": "dpad"}
    def remove(self, ts):
        self.presented = False
        self.events.append({"kind": "remove", "ts": float(ts), "lane": "device"})
    def emit(self, kind, payload, ts, lane):
        self.events.append({"kind": kind, **payload, "ts": float(ts), "lane": lane})
        if kind == "stick": self.state[payload["stick"]] = payload["value"]
        elif kind == "trigger": self.state[payload["trigger"]] = payload["value"]
        elif kind == "button":
            b = payload["button"]
            if payload["pressed"]:
                if b not in self.state["buttons"]: self.state["buttons"].append(b)
            elif not self.drop_releases and b in self.state["buttons"]: self.state["buttons"].remove(b)
        elif kind == "dpad": self.state["dpad"] = payload["value"]
        elif kind == "centre_all":
            if not self.drop_centring:
                self.state = {"left_stick": (0.0, 0.0), "right_stick": (0.0, 0.0),
                              "lt": 0.0, "rt": 0.0, "buttons": [], "dpad": (0, 0)}
            elif not self.drop_releases:
                self.state["buttons"] = []
    def read_back(self):
        s = self.state
        return {"presented": self.presented, "left_stick": tuple(s["left_stick"]),
                "right_stick": tuple(s["right_stick"]), "lt": float(s["lt"]), "rt": float(s["rt"]),
                "buttons": tuple(s["buttons"]), "dpad": tuple(s["dpad"]),
                "events": len(self.events), "live_proven": False}

@dataclass
class GamepadConfig:
    enabled: bool = True; deadzone: float = 0.12; poll_interval_ms: float = 5.0
    require_readback_proof: bool = True; fast_lane: bool = True
    default_profile: str = "xbox-style"; tolerance: float = 1e-6
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, GamepadConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "gamepad_enabled", True)),
            deadzone=float(getattr(cfg, "gamepad_deadzone", 0.12)),
            poll_interval_ms=float(getattr(cfg, "gamepad_poll_interval_ms", 5.0)),
            require_readback_proof=bool(getattr(cfg, "gamepad_require_readback_proof", True)),
            fast_lane=bool(getattr(cfg, "gamepad_fast_lane", True)),
            default_profile=str(getattr(cfg, "gamepad_default_profile", "xbox-style")))

@dataclass
class ControlResult:
    kind: str = ""; intended: object = None; actual: object = None
    error: float = 0.0; proven: bool = False; reasons: tuple = ()
    lane: str = ""; live_proven: bool = False; action_class: str = "type"

class GamepadService:
    def __init__(self, backend, config=None, profile=None, clock=None):
        self.config = GamepadConfig.from_config(config)
        self.profile = profile or profile_named(self.config.default_profile)
        self.backend = backend if backend is not None else MemoryGamepadBackend(self.profile)
        self.clock = clock or time.monotonic
        self.journal = []
    def _check(self):
        if not self.config.enabled: raise GamepadRefused("gamepad disabled by config")
        if not self.backend.presented: raise GamepadRefused("virtual gamepad is not presented - call present() first")
    def _lane(self): return "game_fast" if self.config.fast_lane else "standard"
    def present(self):
        if not self.config.enabled: raise GamepadRefused("gamepad disabled by config")
        desc = self.backend.present(self.clock())
        self.journal.append(("present", desc["name"], classify_action("gamepad_present", {})))
        return desc
    def remove(self):
        self.kill_switch()
        self.backend.remove(self.clock()); self.journal.append(("remove",))
    def _grade(self, kind, intended, actual):
        if isinstance(intended, tuple):
            err = math.hypot(float(intended[0]) - float(actual[0]), float(intended[1]) - float(actual[1]))
        elif isinstance(intended, (int, float)):
            err = abs(float(intended) - float(actual))
        else:
            err = 0.0 if intended == actual else 1.0
        proven = err <= self.config.tolerance
        reasons = () if proven else (f"{kind} read-back {actual!r} differs from intended {intended!r} by {err:g}",)
        return ControlResult(kind, intended, actual, err, proven, reasons, self._lane(), False,
                             classify_action("gamepad_input", {}))
    def set_stick(self, which, x, y):
        self._check()
        w = str(which or "").strip().lower()
        if w not in ("left_stick", "right_stick"): raise GamepadRefused(f"unknown stick {which!r}")
        gx, gy = grade_stick(x, y, self.config.deadzone)
        if math.hypot(float(x), float(y)) > 1.0 + 1e-9: raise GamepadRefused(f"stick magnitude {math.hypot(float(x), float(y)):g} exceeds the unit circle - refused, not clipped")
        self.backend.emit("stick", {"stick": w, "value": (gx, gy)}, self.clock(), self._lane())
        r = self._grade("stick", (gx, gy), self.backend.read_back()[w])
        self.journal.append(("stick", w, r.actual, r.proven)); return r
    def set_trigger(self, which, value):
        self._check()
        w = str(which or "").strip().lower()
        if w not in ("lt", "rt"): raise GamepadRefused(f"unknown trigger {which!r}")
        gv = grade_trigger(value)
        self.backend.emit("trigger", {"trigger": w, "value": gv}, self.clock(), self._lane())
        r = self._grade("trigger", gv, self.backend.read_back()[w])
        self.journal.append(("trigger", w, r.actual, r.proven)); return r
    def _button(self, logical, pressed):
        self._check()
        label = self.profile.label_for(logical)
        self.backend.emit("button", {"button": label, "logical": str(logical).lower(), "pressed": bool(pressed)}, self.clock(), self._lane())
        held = label in self.backend.read_back()["buttons"]
        r = self._grade("button", bool(pressed), held)
        self.journal.append(("button", label, bool(pressed), r.proven)); return r
    def press_button(self, logical): return self._button(logical, True)
    def release_button(self, logical):
        r = self._button(logical, False)
        if not r.proven and self.config.require_readback_proof:
            raise StuckControlError(f"button {logical!r} still held after release - stuck controller defect")
        return r
    def set_dpad(self, directions):
        self._check()
        if isinstance(directions, str): directions = (directions,)
        hat = dpad_hat(directions)
        self.backend.emit("dpad", {"value": hat}, self.clock(), self._lane())
        r = self._grade("dpad", hat, self.backend.read_back()["dpad"])
        self.journal.append(("dpad", hat, r.proven)); return r
    def trigger_physical(self, logical_button=None, stick=None, stick_xy=None, trigger=None, trigger_value=None):
        """A physical controller's control, triggered virtually
        through the same lane: identical grading and journal."""
        self._check(); results = []
        if logical_button is not None: results.append(self.press_button(logical_button))
        if stick is not None: results.append(self.set_stick(stick, stick_xy[0], stick_xy[1]))
        if trigger is not None: results.append(self.set_trigger(trigger, trigger_value))
        if not results: raise GamepadRefused("physical trigger names no control")
        self.journal.append(("physical_trigger", len(results)))
        return tuple(results)
    def state(self): return self.backend.read_back()
    def kill_switch(self):
        """Centre and release everything, PROVEN by readback."""
        if not self.backend.presented: return dict(NEUTRAL_STATE)
        self.backend.emit("centre_all", {}, self.clock(), self._lane())
        rb = self.backend.read_back()
        actual = {"left_stick": rb["left_stick"], "right_stick": rb["right_stick"],
                  "lt": rb["lt"], "rt": rb["rt"], "buttons": rb["buttons"], "dpad": rb["dpad"]}
        if actual != NEUTRAL_STATE and self.config.require_readback_proof:
            raise StuckControlError(f"kill switch did not centre/release the pad: read-back {actual!r} - stuck controller defect")
        self.journal.append(("kill_switch", actual == NEUTRAL_STATE))
        return actual
