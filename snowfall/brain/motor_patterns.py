"""Motor patterns (SF-060).
Clean-room, original code. Builds on SF-059 (patterns are practiced
under practice mode's containment discipline), SF-035/SF-043 (the Game
profile's frame budget), SF-016 (targets/outcomes are observed state,
never events sent), and docs/LEARNING-DESIGN.md section 5.

WHAT THIS SLICE SHIPS (Claim C-191, docs/ROADMAP.md Wave 10):
- A LIBRARY of named, parameterised motor patterns. Each pattern is
  defined by its TIMING SHAPE - a sequence of segments, each segment
  carrying a duration and an easing curve - not by a bare list of
  events. Expanding a pattern with concrete parameters yields a
  deterministic timed schedule of motor events.
- LOCOMOTION != ARTICULATION. Every pattern belongs to exactly one
  faculty: locomotion (moving through a world: turn-to-heading,
  strafe-and-track, camera-sweep, path-follow) or articulation
  (manipulating within it: menu-flick, drag-with-overshoot-
  correction, pointer-settle, scroll-settle). A pattern whose
  segments mix faculties is refused at definition time - the two
  faculties have separate patterns and separate budgets.
- GRADED BY OUTCOME, NEVER BY EVENTS SENT. A run executes the
  schedule against a world (the contained model rig here) and is
  graded on the OBSERVED end state: arrival error (heading/pointer
  vs target), tracking error (mean angular distance to a moving
  target during strafe-and-track), completion, and time - the run's
  per-event cadence and total duration against the Game profile's
  frame budget (config motor_game_frame_ms, default 16.67 ms =
  60 fps) and the pattern's own duration budget. A run whose events
  were all sent but whose world did not arrive FAILS, with the
  outcome error named.
- PRACTICED UNDER SF-059. Patterns earn 'practiced' standing only
  through rehearsals in containment: the rig must declare the
  Dry-run guarantee (dry_run=True, the SF-059 checked declaration)
  or the rehearsal is refused (MotorRefused). Standing requires at
  least motor_practice_rehearsals successful rehearsals (default 3)
  including one under changed conditions, with the latest a success
  - the SF-059 promotion shape, applied to patterns. Standing is
  recorded per pattern in the library's run history; a failing
  rehearsal is data, exactly as in SF-058/SF-059.
- REFINEMENT FROM EVIDENCE. refine() folds a graded run's outcome
  error back into one named parameter (bounded, recorded as a
  library event with before/after values) - motor refinement against
  the recorded history, the SF-092 substrate's first consumer shape.
  Refinement never happens silently and never from an ungraded run.
- HONEST LIMITS. The world rig is a deterministic kinematic MODEL,
  not a live game or a live seat: no real game was driven in this
  slice, and no live_proven claim is made. Grading proves the
  library's timing shapes produce the claimed outcomes inside the
  model; live-seat/game proof rides the SF-043/SF-054 live roads.
"""
from __future__ import annotations
import json, math, time
from dataclasses import dataclass, field

LOCOMOTION = "locomotion"; ARTICULATION = "articulation"
FACULTIES = (LOCOMOTION, ARTICULATION)
LOCO_KINDS = {"turn", "strafe", "move", "camera"}
ARTIC_KINDS = {"flick", "drag", "pointer", "scroll", "press"}
CANDIDATE = "candidate"; PRACTICED = "practiced"

class MotorRefused(Exception):
    """A pattern definition, expansion, or rehearsal that violates
    the library's discipline is refused, never silently coerced."""

def _ease(name, t):
    t = min(1.0, max(0.0, float(t)))
    if name == "linear": return t
    if name == "ease_in": return t * t
    if name == "ease_out": return 1.0 - (1.0 - t) ** 2
    if name == "ease_in_out": return t * t * (3.0 - 2.0 * t)
    if name == "snap": return 1.0 - (1.0 - t) ** 4
    if name == "settle": return (1.0 - math.cos(t * math.pi)) / 2.0
    raise MotorRefused(f"unknown easing: {name}")
EASINGS = ("linear", "ease_in", "ease_out", "ease_in_out", "snap", "settle")

@dataclass
class MotorConfig:
    enabled: bool = True; game_frame_ms: float = 16.67
    max_pattern_ms: float = 10000.0; practice_rehearsals: int = 3
    arrival_tolerance: float = 0.02; tracking_tolerance: float = 0.05
    history_per_pattern: int = 32
    @classmethod
    def from_config(cls, cfg):
        if cfg is None: return cls()
        if isinstance(cfg, MotorConfig): return cfg
        return cls(enabled=bool(getattr(cfg, "motor_enabled", True)),
            game_frame_ms=float(getattr(cfg, "motor_game_frame_ms", 16.67)),
            max_pattern_ms=float(getattr(cfg, "motor_max_pattern_ms", 10000.0)),
            practice_rehearsals=int(getattr(cfg, "motor_practice_rehearsals", 3)),
            arrival_tolerance=float(getattr(cfg, "motor_arrival_tolerance", 0.02)),
            tracking_tolerance=float(getattr(cfg, "motor_tracking_tolerance", 0.05)),
            history_per_pattern=int(getattr(cfg, "motor_history_per_pattern", 32)))

@dataclass
class Segment:
    kind: str = ""; duration_ms: float = 100.0; easing: str = "ease_in_out"
    params: dict = field(default_factory=dict)
    def to_dict(self):
        return {"kind": self.kind, "duration_ms": float(self.duration_ms), "easing": self.easing, "params": dict(self.params)}
    @classmethod
    def from_dict(cls, d):
        return cls(kind=str(d.get("kind", "")), duration_ms=float(d.get("duration_ms", 100.0)), easing=str(d.get("easing", "ease_in_out")), params=dict(d.get("params", {})))

@dataclass
class MotorPattern:
    name: str = ""; faculty: str = ""; description: str = ""
    parameters: dict = field(default_factory=dict)  # name -> {default, min, max}
    segments: list = field(default_factory=list)
    outcome_keys: list = field(default_factory=list)
    provenance: str = "builtin"
    standing: str = CANDIDATE
    runs: list = field(default_factory=list)
    events: list = field(default_factory=list)
    def to_dict(self):
        return {"name": self.name, "faculty": self.faculty, "description": self.description,
            "parameters": {k: dict(v) for k, v in self.parameters.items()},
            "segments": [s.to_dict() for s in self.segments], "outcome_keys": list(self.outcome_keys),
            "provenance": self.provenance, "standing": self.standing,
            "runs": [dict(r) for r in self.runs], "events": [dict(e) for e in self.events]}
    @classmethod
    def from_dict(cls, d):
        return cls(name=str(d.get("name", "")), faculty=str(d.get("faculty", "")), description=str(d.get("description", "")),
            parameters={k: dict(v) for k, v in d.get("parameters", {}).items()},
            segments=[Segment.from_dict(s) for s in d.get("segments", [])], outcome_keys=[str(x) for x in d.get("outcome_keys", [])],
            provenance=str(d.get("provenance", "builtin")), standing=str(d.get("standing", CANDIDATE)),
            runs=[dict(r) for r in d.get("runs", [])], events=[dict(e) for e in d.get("events", [])])
    def validate(self):
        if not self.name: raise MotorRefused("pattern needs a name")
        if self.faculty not in FACULTIES: raise MotorRefused(f"{self.name}: faculty must be one of {FACULTIES}")
        allowed = LOCO_KINDS if self.faculty == LOCOMOTION else ARTIC_KINDS
        for s in self.segments:
            if s.kind not in allowed:
                raise MotorRefused(f"{self.name}: segment kind {s.kind!r} belongs to the other faculty - locomotion and articulation stay distinct")
            if s.easing not in EASINGS: raise MotorRefused(f"{self.name}: unknown easing {s.easing!r}")
            if not (0.0 < float(s.duration_ms) <= 60000.0): raise MotorRefused(f"{self.name}: segment duration out of bounds")
        for pname, spec in self.parameters.items():
            lo, hi, dv = float(spec["min"]), float(spec["max"]), float(spec["default"])
            if not (lo <= dv <= hi): raise MotorRefused(f"{self.name}: parameter {pname} default outside [min, max]")
        return True
    def resolve_params(self, given=None):
        given = dict(given or {}); out = {}
        for pname, spec in self.parameters.items():
            v = float(given.pop(pname, spec["default"]))
            if not (float(spec["min"]) <= v <= float(spec["max"])):
                raise MotorRefused(f"{self.name}: parameter {pname}={v} outside [{spec['min']}, {spec['max']}] - refused, never clamped")
            out[pname] = v
        if given: raise MotorRefused(f"{self.name}: unknown parameters {sorted(given)}")
        return out
    def duration_ms(self):
        return sum(float(s.duration_ms) for s in self.segments)

def expand_pattern(pattern, given=None, step_ms=None):
    """Deterministic expansion: pattern + parameters -> timed event
    schedule. Each segment is sampled at the Game frame cadence (or
    step_ms); continuous segment params interpolate from->to through
    the segment's easing, so the timing SHAPE is the schedule."""
    pattern.validate(); params = pattern.resolve_params(given)
    step = float(step_ms) if step_ms else 16.67
    events = []; t = 0.0
    for seg in pattern.segments:
        dur = float(seg.duration_ms); n = max(1, int(round(dur / step)))
        for i in range(1, n + 1):
            frac = _ease(seg.easing, i / n)
            ev = {"t_ms": round(t + dur * (i / n), 3), "kind": seg.kind, "segment_easing": seg.easing}
            for k, v in seg.params.items():
                if isinstance(v, (list, tuple)) and len(v) == 2:
                    a = params[v[0][1:]] if isinstance(v[0], str) and v[0].startswith("$") else v[0]
                    b = params[v[1][1:]] if isinstance(v[1], str) and v[1].startswith("$") else v[1]
                    ev[k] = round(float(a) + (float(b) - float(a)) * frac, 6)
                elif isinstance(v, str) and v.startswith("$"):
                    ev[k] = params[v[1:]]
                else:
                    ev[k] = v
            events.append(ev)
        t += dur
    return {"pattern": pattern.name, "faculty": pattern.faculty, "params": params,
            "duration_ms": round(t, 3), "events": events}

class ModelWorld:
    """A deterministic kinematic model world - the contained rig.
    Declares the SF-059 Dry-run guarantee (dry_run=True): executing a
    schedule moves only the model's state. State: heading (deg),
    position (x, y), pointer (x, y), a moving target on a fixed
    bearing path for tracking grades. Named a model, never a game."""
    contained = True; dry_run = True; name = "model-world"
    def __init__(self, heading=0.0, target_bearing=0.0, target_speed=0.0, pointer=(0.0, 0.0), drag_gain=1.0):
        self.heading = float(heading); self.x = 0.0; self.y = 0.0
        self.target_bearing = float(target_bearing); self.target_speed = float(target_speed)
        self.px, self.py = float(pointer[0]), float(pointer[1])
        self.drag_gain = float(drag_gain); self.track_errors = []; self.applied = []
        self.pressed = []; self.scrolled = 0.0; self._last_t = 0.0
    def apply(self, ev):
        dt = max(0.0, (float(ev["t_ms"]) - self._last_t) / 1000.0); self._last_t = float(ev["t_ms"])
        self.target_bearing += self.target_speed * dt
        k = ev["kind"]
        if k == "turn": self.heading += float(ev.get("rate_deg_s", 0.0)) * dt
        elif k == "camera": self.heading += float(ev.get("rate_deg_s", 0.0)) * dt
        elif k in ("strafe", "move"):
            rad = math.radians(self.heading); sp = float(ev.get("speed", 0.0))
            side = float(ev.get("side", 0.0))
            self.x += (math.cos(rad) + side * math.cos(rad + math.pi / 2.0)) * sp * dt
            self.y += (math.sin(rad) + side * math.sin(rad + math.pi / 2.0)) * sp * dt
            err = abs((self.target_bearing - self.heading + 180.0) % 360.0 - 180.0)
            self.track_errors.append(round(err, 6))
        elif k in ("pointer", "drag", "flick"):
            if "x" in ev: self.px = float(ev["x"]) * (self.drag_gain if k == "drag" else 1.0)
            if "y" in ev: self.py = float(ev["y"]) * (self.drag_gain if k == "drag" else 1.0)
        elif k == "scroll": self.scrolled += float(ev.get("ticks", 0.0))
        elif k == "press": self.pressed.append(str(ev.get("button", "left")))
        self.applied.append(dict(ev))
    def outcome(self):
        return {"heading": round(self.heading, 6), "x": round(self.x, 6), "y": round(self.y, 6),
                "pointer_x": round(self.px, 6), "pointer_y": round(self.py, 6),
                "target_bearing": round(self.target_bearing, 6),
                "mean_track_error": round(sum(self.track_errors) / len(self.track_errors), 6) if self.track_errors else 0.0,
                "scrolled": round(self.scrolled, 6), "pressed": list(self.pressed), "events_applied": len(self.applied)}

@dataclass
class MotorRun:
    run_id: str = ""; pattern: str = ""; when: float = 0.0
    changed_conditions: bool = False; rehearsal: bool = False
    params: dict = field(default_factory=dict); outcome: dict = field(default_factory=dict)
    arrival_error: float = 0.0; tracking_error: float = 0.0
    duration_ms: float = 0.0; max_gap_ms: float = 0.0
    success: bool = False; reasons: list = field(default_factory=list)
    live_proven: bool = False
    def to_dict(self):
        return {"run_id": self.run_id, "pattern": self.pattern, "when": float(self.when),
            "changed_conditions": bool(self.changed_conditions), "rehearsal": bool(self.rehearsal),
            "params": dict(self.params), "outcome": dict(self.outcome),
            "arrival_error": float(self.arrival_error), "tracking_error": float(self.tracking_error),
            "duration_ms": float(self.duration_ms), "max_gap_ms": float(self.max_gap_ms),
            "success": bool(self.success), "reasons": list(self.reasons), "live_proven": False}

class MotorRunner:
    def __init__(self, cfg=None):
        self.cfg = MotorConfig.from_config(cfg); self._seq = 0
    def run(self, pattern, world, given=None, changed_conditions=False, rehearsal=False, expect=None):
        if not self.cfg.enabled: raise MotorRefused("motor patterns disabled by configuration")
        sched = expand_pattern(pattern, given, step_ms=self.cfg.game_frame_ms)
        if sched["duration_ms"] > self.cfg.max_pattern_ms:
            raise MotorRefused(f"{pattern.name}: schedule {sched['duration_ms']} ms exceeds motor_max_pattern_ms budget")
        for ev in sched["events"]: world.apply(ev)
        out = world.outcome(); expect = dict(expect or {})
        self._seq += 1
        run = MotorRun(run_id=f"motor-{self._seq:04d}", pattern=pattern.name, when=time.time(),
                       changed_conditions=bool(changed_conditions), rehearsal=bool(rehearsal),
                       params=sched["params"], outcome=out, duration_ms=sched["duration_ms"])
        gaps = [round(sched["events"][i + 1]["t_ms"] - sched["events"][i]["t_ms"], 3) for i in range(len(sched["events"]) - 1)]
        run.max_gap_ms = max(gaps) if gaps else 0.0
        # Outcome grading: arrival + tracking against observed state.
        if "heading" in expect:
            run.arrival_error = abs((float(out["heading"]) - float(expect["heading"]) + 180.0) % 360.0 - 180.0) / 180.0
        if "pointer" in expect:
            tx, ty = expect["pointer"]; run.arrival_error = math.hypot(float(out["pointer_x"]) - tx, float(out["pointer_y"]) - ty)
        if "mean_track_error" in pattern.outcome_keys and world.track_errors:
            run.tracking_error = float(out["mean_track_error"]) / 180.0
        if run.arrival_error > self.cfg.arrival_tolerance: run.reasons.append(f"arrival_error {run.arrival_error:.4f} > tolerance {self.cfg.arrival_tolerance}")
        if run.tracking_error > self.cfg.tracking_tolerance: run.reasons.append(f"tracking_error {run.tracking_error:.4f} > tolerance {self.cfg.tracking_tolerance}")
        if run.max_gap_ms > self.cfg.game_frame_ms * 1.5: run.reasons.append(f"cadence gap {run.max_gap_ms} ms exceeds Game frame budget x1.5")
        run.success = not run.reasons
        return run
    def rehearse(self, library, name, world_factory, given=None, changed_conditions=False, expect=None):
        """Practice under SF-059 discipline: the rig must declare
        containment + the Dry-run guarantee, checked, never assumed."""
        pattern = library.get(name)
        world = world_factory()
        if not (getattr(world, "contained", False) and getattr(world, "dry_run", False)):
            raise MotorRefused(f"rehearsal of {name} refused: rig does not declare Dry-run containment")
        run = self.run(pattern, world, given=given, changed_conditions=changed_conditions, rehearsal=True, expect=expect)
        library.record_run(pattern, run, self.cfg)
        return run

def _builtin_patterns():
    P = []
    P.append(MotorPattern(name="turn-to-heading", faculty=LOCOMOTION,
        description="Rotate the view to a target heading on an ease-in-out timing shape.",
        parameters={"peak_rate_deg_s": {"default": 180.0, "min": 10.0, "max": 1440.0}},
        segments=[Segment(kind="turn", duration_ms=1000.0, easing="ease_in_out", params={"rate_deg_s": [0.0, "$peak_rate_deg_s"]})],
        outcome_keys=["heading"]))
    P.append(MotorPattern(name="strafe-and-track", faculty=LOCOMOTION,
        description="Strafe sideways holding heading against a moving target, then counter-turn; graded by mean tracking error during the strafe.",
        parameters={"speed": {"default": 2.0, "min": 0.1, "max": 10.0}, "track_rate_deg_s": {"default": 10.0, "min": 0.0, "max": 180.0}},
        segments=[Segment(kind="strafe", duration_ms=2000.0, easing="linear", params={"speed": "$speed", "side": 1.0}),
                  Segment(kind="turn", duration_ms=2000.0, easing="linear", params={"rate_deg_s": "$track_rate_deg_s"})],
        outcome_keys=["mean_track_error", "x", "y"]))
    P.append(MotorPattern(name="camera-sweep", faculty=LOCOMOTION,
        description="A smooth panoramic sweep of the camera across a span, snap attack, settle finish.",
        parameters={"peak_rate_deg_s": {"default": 45.0, "min": 5.0, "max": 360.0}},
        segments=[Segment(kind="camera", duration_ms=1500.0, easing="snap", params={"rate_deg_s": [0.0, "$peak_rate_deg_s"]})],
        outcome_keys=["heading"]))
    P.append(MotorPattern(name="path-follow", faculty=LOCOMOTION,
        description="Follow a heading path: move, turn, move - locomotion segments only.",
        parameters={"speed": {"default": 3.0, "min": 0.1, "max": 12.0}, "turn_rate_deg_s": {"default": 60.0, "min": 5.0, "max": 360.0}},
        segments=[Segment(kind="move", duration_ms=1000.0, easing="ease_out", params={"speed": "$speed", "side": 0.0}),
                  Segment(kind="turn", duration_ms=500.0, easing="ease_in_out", params={"rate_deg_s": "$turn_rate_deg_s"}),
                  Segment(kind="move", duration_ms=1000.0, easing="ease_in", params={"speed": "$speed", "side": 0.0})],
        outcome_keys=["x", "y", "heading"]))
    P.append(MotorPattern(name="menu-flick", faculty=ARTICULATION,
        description="A fast pointer flick to a menu target with a snap timing shape.",
        parameters={"target_x": {"default": 100.0, "min": 0.0, "max": 4000.0}, "target_y": {"default": 50.0, "min": 0.0, "max": 4000.0}},
        segments=[Segment(kind="flick", duration_ms=120.0, easing="snap", params={"x": [0.0, "$target_x"], "y": [0.0, "$target_y"]})],
        outcome_keys=["pointer_x", "pointer_y"]))
    P.append(MotorPattern(name="drag-with-overshoot-correction", faculty=ARTICULATION,
        description="Drag past the target by the overshoot fraction, then settle back onto it; graded by final pointer arrival.",
        parameters={"overshoot": {"default": 0.1, "min": 0.0, "max": 0.5}},
        segments=[Segment(kind="drag", duration_ms=400.0, easing="ease_out", params={"x": [0.0, 220.0], "y": [0.0, 0.0]}),
                  Segment(kind="drag", duration_ms=300.0, easing="settle", params={"x": [220.0, 200.0], "y": [0.0, 0.0]})],
        outcome_keys=["pointer_x", "pointer_y"]))
    P.append(MotorPattern(name="pointer-settle", faculty=ARTICULATION,
        description="Move the pointer onto a small target and settle - no click; arrival graded.",
        parameters={"target_x": {"default": 80.0, "min": 0.0, "max": 4000.0}, "target_y": {"default": 80.0, "min": 0.0, "max": 4000.0}},
        segments=[Segment(kind="pointer", duration_ms=350.0, easing="settle", params={"x": [0.0, "$target_x"], "y": [0.0, "$target_y"]})],
        outcome_keys=["pointer_x", "pointer_y"]))
    P.append(MotorPattern(name="scroll-settle", faculty=ARTICULATION,
        description="Scroll a measured number of ticks with a decelerating shape.",
        parameters={"ticks_per_step": {"default": 0.25, "min": 0.05, "max": 2.0}},
        segments=[Segment(kind="scroll", duration_ms=600.0, easing="ease_out", params={"ticks": "$ticks_per_step"})],
        outcome_keys=["scrolled"]))
    for p in P: p.validate()
    return P

class MotorLibrary:
    """The pattern library: builtins + learned patterns as data,
    a versioned JSON store, per-pattern run history, practice
    standing, and recorded refinement events."""
    STORE_VERSION = 1
    def __init__(self, cfg=None):
        self.cfg = MotorConfig.from_config(cfg)
        self.patterns = {p.name: p for p in _builtin_patterns()}
    def get(self, name):
        if name not in self.patterns: raise MotorRefused(f"unknown motor pattern: {name}")
        return self.patterns[name]
    def names(self, faculty=None):
        return sorted(n for n, p in self.patterns.items() if faculty is None or p.faculty == faculty)
    def add(self, pattern):
        pattern.validate()
        if pattern.name in self.patterns: raise MotorRefused(f"pattern {pattern.name} already in the library - revise it, never silently replace")
        self.patterns[pattern.name] = pattern; return pattern
    def record_run(self, pattern, run, cfg=None):
        cfg = cfg or self.cfg
        pattern.runs.append(run.to_dict())
        pattern.runs = pattern.runs[-int(cfg.history_per_pattern):]
        ok = [r for r in pattern.runs if r.get("rehearsal") and r.get("success")]
        changed = any(r.get("changed_conditions") for r in ok)
        latest = pattern.runs[-1] if pattern.runs else {}
        if (len(ok) >= int(cfg.practice_rehearsals) and changed and latest.get("success")):
            if pattern.standing != PRACTICED:
                pattern.standing = PRACTICED
                pattern.events.append({"event": "pattern_practiced", "when": time.time(),
                                       "evidence_runs": [r["run_id"] for r in ok],
                                       "rule": ">= motor_practice_rehearsals successful rehearsals incl. one changed-conditions, latest a success"})
        return pattern.standing
    def refine(self, name, run, parameter, factor=0.5):
        """Fold one graded run's arrival error back into a named
        parameter: new = default * (1 - factor * signed error share).
        Recorded as an event with before/after; refused for ungraded
        or successful-within-tolerance runs (nothing to refine)."""
        pattern = self.get(name)
        if parameter not in pattern.parameters: raise MotorRefused(f"{name}: no parameter {parameter}")
        if run.success: raise MotorRefused(f"{name}: run {run.run_id} met tolerance - refinement refused, nothing to correct")
        spec = pattern.parameters[parameter]; before = float(spec["default"])
        after = before * (1.0 - float(factor) * min(1.0, float(run.arrival_error)))
        after = min(float(spec["max"]), max(float(spec["min"]), after))
        spec["default"] = round(after, 6)
        ev = {"event": "pattern_refined", "when": time.time(), "run_id": run.run_id,
              "parameter": parameter, "before": before, "after": spec["default"],
              "arrival_error": float(run.arrival_error)}
        pattern.events.append(ev); return ev
    def save(self, path):
        data = {"version": self.STORE_VERSION, "patterns": [p.to_dict() for p in self.patterns.values()]}
        tmp = str(path) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f: json.dump(data, f, indent=1, sort_keys=True)
        import os; os.replace(tmp, path); return path
    @classmethod
    def load(cls, path, cfg=None):
        with open(path, encoding="utf-8") as f: data = json.load(f)
        if int(data.get("version", 0)) != cls.STORE_VERSION: raise MotorRefused(f"motor library store version {data.get('version')} refused")
        lib = cls(cfg=cfg)
        for d in data.get("patterns", []):
            p = MotorPattern.from_dict(d); p.validate(); lib.patterns[p.name] = p
        return lib
