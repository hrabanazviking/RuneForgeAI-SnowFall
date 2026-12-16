"""WASD and directional mastery (SF-066). Clean-room, original code.
Claim C-197 (docs/ROADMAP.md, docs/CLAIMS.md).
Movement is a deep skill, graded by the path travelled:
- SUSTAINED HOLDS WITH PROVEN RELEASES: a hold is ONE press kept
  down for its whole duration - never a train of taps (gaming-grade:
  the game sees a held key, Ruling 2). Every play ends by releasing
  every key it pressed, in a finally path, and the release is PROVEN
  by backend read-back: a key still held afterwards raises
  StuckKeyError - the stuck movement key is a named defect class
  (inherited from SF-064), never a shrug.
- DIAGONAL COMPOSITION AS ONE INTENTION: a diagonal (forward+right)
  presses both keys together as a single intention and its velocity
  vector is normalised, so diagonal speed equals cardinal speed -
  the classic unnormalised diagonal speed exploit is a grading
  failure here, not a feature.
- TAP-VERSUS-HOLD DISCIPLINE: a press at or under the configured
  tap threshold is a tap; longer is a hold. The two are distinct
  intentions with distinct names: tap() refuses a duration over the
  threshold and hold() refuses one at or under it - a caller may
  never blur them by accident.
- GENRE MOVEMENT SHAPES: shapes are data - named step sequences per
  genre (a first-person circle strafe, a grid step, a peek, a vehicle
  steer) played through the same hold/tap lane and graded by path.
- PER-GAME BINDING DISCOVERY: bindings come only from maps a game
  actually exposes (provenance-carrying entries, conflicts flagged
  when one key claims two directions). The one exception is the
  house default WASD profile, which is explicit data named as such,
  never a guess about a specific game.
- GRADED BY THE PATH TRAVELLED: every play reports the path the
  fixture world actually travelled (positions sampled as time
  advances), its length, its net displacement, its efficiency
  (displacement / length) and - when a target is named - the
  endpoint error. A play proves only when it ends where intended
  within tolerance with no key left held.
- HONEST LIMITS: the shipped backend is an in-memory fixture world
  standing where a portal/libei/XTest keyboard backend plus a game
  position feed bind on a live seat; no live game or seat was
  driven, live_proven=False in every result.
"""
from __future__ import annotations
import math, time
from dataclasses import dataclass, field
from snowfall.brain.rulebook import classify_action
from snowfall.client.keyboard import StuckKeyError

DIRECTIONS = {
    "forward": (0.0, -1.0), "back": (0.0, 1.0),
    "left": (-1.0, 0.0), "right": (1.0, 0.0),
}
DEFAULT_BINDINGS = {"forward": "W", "back": "S", "left": "A", "right": "D"}

class MovementRefused(Exception):
    """A movement operation refused by discipline, naming why."""

def _norm_dir(name):
    d = str(name or "").strip().lower()
    if d not in DIRECTIONS: raise MovementRefused(f"unknown direction {name!r} (known: {sorted(DIRECTIONS)})")
    return d

def vector_for(directions):
    """Unit vector for a direction set: diagonals are normalised,
    opposing directions cancel. Empty/opposed sets are refused."""
    dirs = tuple(_norm_dir(d) for d in directions)
    if not dirs: raise MovementRefused("a movement intention names no direction")
    if len(set(dirs)) != len(dirs): raise MovementRefused(f"duplicate direction in {dirs}")
    x = sum(DIRECTIONS[d][0] for d in dirs); y = sum(DIRECTIONS[d][1] for d in dirs)
    mag = math.hypot(x, y)
    if mag == 0.0: raise MovementRefused(f"directions {dirs} cancel out - no movement intention")
    return (x / mag, y / mag)

def classify_press(duration_ms, tap_max_ms):
    return "tap" if float(duration_ms) <= float(tap_max_ms) else "hold"

@dataclass
class BindingEntry:
    game_id: str = ""; direction: str = ""; key: str = ""; source: str = ""
    confidence: float = 1.0; conflict: bool = False; action_class: str = "type"

class BindingCatalog:
    """Per-game bindings discovered from exposed maps only."""
    def __init__(self): self._entries = []
    def discover(self, game_id, binding_map, source="binding_map"):
        added = []
        for direction, key in sorted(dict(binding_map or {}).items()):
            d = _norm_dir(direction)
            e = BindingEntry(str(game_id), d, str(key), str(source), 1.0, False, classify_action("move", {}))
            self._entries.append(e); added.append(e)
        self._mark_conflicts(str(game_id))
        return [e for e in self._entries if e.game_id == str(game_id) and e in added]
    def _mark_conflicts(self, game_id):
        by_key = {}
        for e in self._entries:
            if e.game_id == game_id: by_key.setdefault(e.key.lower(), set()).add(e.direction)
        for e in self._entries:
            if e.game_id == game_id and len(by_key.get(e.key.lower(), ())) > 1: e.conflict = True
    def entries(self, game_id=None):
        return [e for e in self._entries if game_id is None or e.game_id == str(game_id)]
    def profile_for(self, game_id):
        """Discovered profile for a game, or None: discovery never
        guesses - an unexposed game has no profile here."""
        ents = self.entries(game_id)
        if not ents: return None
        return MovementProfile(str(game_id), {e.direction: e.key for e in ents}, "discovered")

@dataclass(frozen=True)
class MovementProfile:
    name: str = "wasd-default"; bindings: dict = field(default_factory=lambda: dict(DEFAULT_BINDINGS))
    source: str = "house-default"
    def key_for(self, direction):
        d = _norm_dir(direction)
        if d not in self.bindings: raise MovementRefused(f"profile {self.name!r} binds no key for direction {d!r}")
        return self.bindings[d]
    def keys_for(self, directions): return tuple(self.key_for(d) for d in directions)

def default_profile(): return MovementProfile()

@dataclass(frozen=True)
class MoveStep:
    directions: tuple = (); duration_ms: float = 0.0; kind: str = ""  # "" = auto by duration
    @classmethod
    def of(cls, directions, duration_ms, kind=""):
        if isinstance(directions, str): directions = (directions,)
        return cls(tuple(_norm_dir(d) for d in directions), float(duration_ms), str(kind))

# Genre movement shapes as data: name -> (genre, tuple of MoveStep).
GENRE_SHAPES = {
    "circle_strafe": ("first_person", tuple(MoveStep.of(d, 250.0, "hold") for d in
        (("forward",), ("forward", "right"), ("right",), ("back", "right"),
         ("back",), ("back", "left"), ("left",), ("forward", "left")))),
    "peek": ("first_person", (MoveStep.of(("left",), 120.0, "tap"),
        MoveStep.of(("right",), 120.0, "tap"))),
    "grid_step": ("grid", (MoveStep.of(("forward",), 100.0, "tap"),
        MoveStep.of(("right",), 100.0, "tap"))),
    "vehicle_steer": ("vehicle", (MoveStep.of(("forward",), 800.0, "hold"),
        MoveStep.of(("forward", "right"), 400.0, "hold"),
        MoveStep.of(("forward",), 400.0, "hold"))),
}

def shape_names(): return tuple(sorted(GENRE_SHAPES))

class MemoryMovementBackend:
    """In-memory fixture world: tracks held keys, integrates the
    avatar position from the held set whenever time advances, and
    records the path travelled. drop_releases simulates the stuck-
    key defect so the battery can prove the service names it."""
    def __init__(self, speed_units_per_s=4.0):
        self.events = []; self.held = []; self.position = (0.0, 0.0)
        self.path = [(0.0, 0.0)]; self.speed = float(speed_units_per_s)
        self.drop_releases = False; self._last_ts = None; self._key_dir = {}
    def bind(self, key, direction): self._key_dir[str(key)] = _norm_dir(direction)
    def send(self, key, pressed, ts):
        self.advance_to(ts)
        self.events.append({"key": key, "pressed": bool(pressed), "ts": float(ts)})
        if pressed:
            if key not in self.held: self.held.append(key)
        elif not self.drop_releases and key in self.held: self.held.remove(key)
    def advance_to(self, ts):
        ts = float(ts)
        if self._last_ts is None: self._last_ts = ts; return
        dt = ts - self._last_ts; self._last_ts = ts
        if dt <= 0 or not self.held: return
        dirs = [self._key_dir[k] for k in self.held if k in self._key_dir]
        if not dirs: return
        vx, vy = vector_for(dirs)
        x, y = self.position
        self.position = (x + vx * self.speed * dt, y + vy * self.speed * dt)
        self.path.append(self.position)
    def read_back(self):
        return {"events": len(self.events), "held": list(self.held),
                "position": self.position, "path": list(self.path), "live_proven": False}

@dataclass
class MovementConfig:
    enabled: bool = True; tap_max_ms: float = 200.0; default_hold_ms: float = 500.0
    max_hold_ms: float = 10000.0; poll_interval_ms: float = 5.0
    require_release_proof: bool = True
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, MovementConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "movement_enabled", True)),
            tap_max_ms=float(getattr(cfg, "movement_tap_max_ms", 200.0)),
            default_hold_ms=float(getattr(cfg, "movement_default_hold_ms", 500.0)),
            max_hold_ms=float(getattr(cfg, "movement_max_hold_ms", 10000.0)),
            poll_interval_ms=float(getattr(cfg, "movement_poll_interval_ms", 5.0)),
            require_release_proof=bool(getattr(cfg, "movement_require_release_proof", True)))

@dataclass
class MoveResult:
    directions: tuple = (); kind: str = ""; duration_ms: float = 0.0
    path: tuple = (); distance: float = 0.0; displacement: float = 0.0
    efficiency: float = 0.0; end: tuple = (0.0, 0.0); target_error: object = None
    proven: bool = False; reasons: tuple = (); live_proven: bool = False

@dataclass
class SequenceResult:
    steps: tuple = (); path: tuple = (); distance: float = 0.0
    displacement: float = 0.0; end: tuple = (0.0, 0.0)
    proven: bool = False; reasons: tuple = (); live_proven: bool = False

def _path_stats(path):
    dist = 0.0
    for a, b in zip(path, path[1:]): dist += math.hypot(b[0] - a[0], b[1] - a[1])
    if not path: return 0.0, 0.0, (0.0, 0.0)
    disp = math.hypot(path[-1][0] - path[0][0], path[-1][1] - path[0][1])
    return dist, disp, path[-1]

class MovementService:
    def __init__(self, backend, config=None, profile=None, clock=None, sleeper=None):
        self.backend = backend; self.config = MovementConfig.from_config(config)
        self.profile = profile or default_profile()
        self.clock = clock or time.monotonic
        self.sleeper = sleeper or (lambda ms: time.sleep(ms / 1000.0))
        self.journal = []
        if backend is not None:
            for d, k in self.profile.bindings.items(): backend.bind(k, d)
    def _check(self):
        if not self.config.enabled: raise MovementRefused("movement disabled by config")
        if self.backend is None: raise MovementRefused("no movement backend bound")
    def set_profile(self, profile):
        self.profile = profile
        for d, k in profile.bindings.items(): self.backend.bind(k, d)
    def _prove_released(self, context):
        held = tuple(self.backend.read_back().get("held", ()))
        if held and self.config.require_release_proof:
            raise StuckKeyError(f"keys still held after {context}: {held} - stuck movement key defect")
        return held
    def release_all(self):
        self._check()
        for key in list(self.backend.read_back().get("held", ())):
            self.backend.send(key, False, self.clock())
        return self._prove_released("release_all")
    def _play_step(self, step):
        kind = step.kind or classify_press(step.duration_ms, self.config.tap_max_ms)
        if step.duration_ms <= 0: raise MovementRefused("movement duration must be positive")
        if step.duration_ms > self.config.max_hold_ms:
            raise MovementRefused(f"duration {step.duration_ms:g} ms exceeds movement_max_hold_ms {self.config.max_hold_ms:g}")
        if step.kind == "tap" and classify_press(step.duration_ms, self.config.tap_max_ms) != "tap":
            raise MovementRefused(f"tap of {step.duration_ms:g} ms exceeds tap threshold {self.config.tap_max_ms:g} ms - a tap is not a hold")
        if step.kind == "hold" and classify_press(step.duration_ms, self.config.tap_max_ms) != "hold":
            raise MovementRefused(f"hold of {step.duration_ms:g} ms is at/under tap threshold {self.config.tap_max_ms:g} ms - a hold is not a tap")
        keys = self.profile.keys_for(step.directions)
        vector_for(step.directions)  # refuses cancelled/empty intentions before any key lands
        start_path = len(self.backend.read_back()["path"])
        pressed = []
        try:
            for k in keys: self.backend.send(k, True, self.clock()); pressed.append(k)
            remaining = float(step.duration_ms)
            while remaining > 0:
                step_ms = min(float(self.config.poll_interval_ms), remaining)
                self.sleeper(step_ms); remaining -= step_ms
                self.backend.advance_to(self.clock())
        finally:
            for k in reversed(pressed): self.backend.send(k, False, self.clock())
        self._prove_released(f"{kind} {step.directions}")
        path = tuple(self.backend.read_back()["path"][start_path - 1 if start_path else 0:])
        if len(path) < 2: path = (self.backend.read_back()["path"][0], self.backend.read_back()["position"])
        dist, disp, end = _path_stats(path)
        eff = (disp / dist) if dist > 0 else 0.0
        return MoveResult(tuple(step.directions), kind, float(step.duration_ms), path,
                          dist, disp, eff, end, None, True, (), False)
    def tap(self, directions, duration_ms=100.0):
        self._check()
        r = self._play_step(MoveStep.of(directions, duration_ms, "tap"))
        self.journal.append(("tap", r.directions, r.distance)); return r
    def hold(self, directions, duration_ms=None, target=None, tolerance=0.25):
        self._check()
        dur = self.config.default_hold_ms if duration_ms is None else float(duration_ms)
        r = self._play_step(MoveStep.of(directions, dur, "hold"))
        if target is not None:
            err = math.hypot(r.end[0] - float(target[0]), r.end[1] - float(target[1]))
            reasons = () if err <= float(tolerance) else (f"endpoint error {err:.3f} exceeds tolerance {tolerance:g}",)
            r = MoveResult(r.directions, r.kind, r.duration_ms, r.path, r.distance,
                           r.displacement, r.efficiency, r.end, err, not reasons, reasons, False)
        self.journal.append(("hold", r.directions, r.distance)); return r
    def play(self, steps, target=None, tolerance=0.25):
        self._check(); results = []; reasons = []
        for s in steps: results.append(self._play_step(s))
        rb = self.backend.read_back(); path = tuple(rb["path"])
        dist, disp, end = _path_stats(path)
        if target is not None:
            err = math.hypot(end[0] - float(target[0]), end[1] - float(target[1]))
            if err > float(tolerance): reasons.append(f"endpoint error {err:.3f} exceeds tolerance {tolerance:g}")
        proven = not reasons and all(r.proven for r in results)
        self.journal.append(("sequence", len(results), dist))
        return SequenceResult(tuple(results), path, dist, disp, end, proven, tuple(reasons), False)
    def play_shape(self, name, target=None, tolerance=0.35):
        if str(name) not in GENRE_SHAPES: raise MovementRefused(f"unknown genre shape {name!r} (known: {list(shape_names())})")
        genre, steps = GENRE_SHAPES[str(name)]
        r = self.play(steps, target=target, tolerance=tolerance)
        self.journal.append(("shape", str(name), genre)); return r
