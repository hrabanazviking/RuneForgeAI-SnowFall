"""Combination and escape mastery (SF-071). Clean-room, original code.
Claim C-202 (docs/ROADMAP.md, docs/CLAIMS.md).
Beyond SF-064's fluency: the SEMANTICS of combinations.
- ESCAPE IS THE LAYERED UNIVERSAL UNWIND: a context is a stack of
  layers (a menu over a dialog over a mode over the base surface,
  in opening order). One Escape press closes exactly one layer,
  the topmost, and nothing else. The stack is known BEFORE
  pressing: preview_unwind() reports, in order, what each
  successive press will close, without pressing anything, and
  press_escape() is graded on the world read back afterwards -
  the layer it closed is the layer the preview said it would.
- DOUBLE-ESCAPE IS THE HOUSE STOP: with no layer left to unwind,
  a first Escape is a known no-unwind press (recorded, closing
  nothing); a second Escape inside the configured window is
  SnowFall's own stop (the SF-020 / killswitch house law) -
  reported as snowfall_stop, never as an application effect.
  A press after the window, or after any intervening layer,
  starts the count again.
- COMBINATIONS CARRY MEANING, PER PROGRAM: a combination is a
  modifier chord, a plain key, or a sequence, and in a given
  program it MEANS an action with a named effect kind (invoke,
  toggle, open, unwind, navigate, text, or a caller-named kind).
  Meaning is looked up, never assumed: meaning_of() and
  resolve() answer from the per-program catalog only.
- CATALOGS ARE DISCOVERED, NEVER GUESSED: a CombinationCatalog is
  built only from combination maps a program (or its desktop)
  actually exposes, each entry carrying provenance and
  confidence. Where a catalog entry exists for a combination or
  an action, that entry governs - a conflicting guess is refused.
  Where a program HAS a catalog but the asked-for action or
  combination is absent, the lookup is a recorded MISS (the
  service keeps its misses by name), never a papered-over guess.
  Where no catalog exists at all, the answer is likewise a miss:
  SnowFall does not invent a program's combinations. Two exposed
  entries claiming one combination for different actions are a
  conflict, and a conflicted combination is refused at use.
- ESCAPE STACKS ARE DISCOVERED PER PROGRAM TOO: a program may
  expose its escape layers (what Escape closes, in order); that
  discovery seeds the unwind stack's layer meanings, so a layer
  name SnowFall uses is the program's own, not an invention.
- HONEST LIMITS: the shipped backend is an in-memory fixture
  world standing where a portal/libei/XTest keyboard backend
  plus a live program's exposed bindings bind on a live seat;
  no live seat or program was driven, live_proven=False.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from snowfall.client.keyboard import KeyChord

class EscapesRefused(Exception):
    """A combination/escape operation refused by discipline."""
class CatalogMiss(Exception):
    """A catalog lookup that missed - recorded, never guessed over."""

EFFECT_KINDS = ("invoke", "toggle", "open", "unwind", "navigate", "text", "stop", "other")

def parse_combination(text):
    """A combination is 'Key', 'Mod+Key', or a sequence written
    with spaces ('g g', 'Control+x Control+s'). Returns
    (kind, canonical labels tuple). Sequences keep step order;
    chords are canonicalised through SF-064's KeyChord."""
    raw = str(text or "").strip()
    if not raw: raise EscapesRefused("empty combination")
    steps = raw.split()
    labels = tuple(KeyChord.parse(s).label() for s in steps)
    kind = "sequence" if len(labels) > 1 else ("chord" if "+" in labels[0] else "key")
    return kind, labels

def combination_label(text): return " ".join(parse_combination(text)[1])

@dataclass
class CombinationEntry:
    app_id: str = ""; action: str = ""; combination: str = ""
    kind: str = "key"; effect_kind: str = "invoke"; effect: str = ""
    source: str = ""; confidence: float = 1.0; conflict: bool = False

class CombinationCatalog:
    """Per-program combination catalogs, discovered only."""
    def __init__(self): self._entries = []; self.misses = []
    def discover(self, app_id, combination_map, source="combination_map", effects=None):
        """combination_map: {action: combination-text} as exposed.
        effects: optional {action: (effect_kind, effect-text)}.
        An empty/absent map adds nothing and invents nothing."""
        added = []
        effects = dict(effects or {})
        for action, combo in sorted(dict(combination_map or {}).items()):
            kind, labels = parse_combination(combo)
            ek, et = effects.get(str(action), ("invoke", ""))
            if str(ek) not in EFFECT_KINDS: raise EscapesRefused(f"unknown effect kind {ek!r} for action {action!r}")
            e = CombinationEntry(str(app_id), str(action), " ".join(labels), kind, str(ek), str(et), str(source), 1.0, False)
            self._entries.append(e); added.append(e)
        self._mark_conflicts(str(app_id)); return added
    def _mark_conflicts(self, app_id):
        by_combo = {}
        for e in self._entries:
            if e.app_id == app_id: by_combo.setdefault(e.combination, set()).add(e.action)
        for e in self._entries:
            if e.app_id == app_id and len(by_combo.get(e.combination, ())) > 1: e.conflict = True
    def has_catalog(self, app_id): return any(e.app_id == str(app_id) for e in self._entries)
    def apps(self): return tuple(sorted({e.app_id for e in self._entries}))
    def entries(self, app_id=None): return [e for e in self._entries if app_id is None or e.app_id == str(app_id)]
    def lookup_action(self, app_id, action):
        for e in self._entries:
            if e.app_id == str(app_id) and e.action == str(action): return e
        return None
    def lookup_combination(self, app_id, combination):
        label = combination_label(combination)
        return [e for e in self._entries if e.app_id == str(app_id) and e.combination == label]
    def record_miss(self, app_id, what):
        m = (str(app_id), str(what)); self.misses.append(m); return m

@dataclass
class Layer:
    name: str = ""; closes: str = ""; app_id: str = ""

class MemoryEscapeBackend:
    """In-memory fixture world: one base surface plus a stack of
    layers (list order is opening order, last is topmost). Escape
    closes the topmost layer only. Combination uses are logged
    with the action they produced. A double Escape at the base
    inside the window sets the stop flag - the world records it,
    the service reads it back."""
    def __init__(self, base="application"):
        self.base = str(base); self.layers = []
        self.uses = []; self.escape_presses = []; self.stop_flag = False
    def push_layer(self, layer): self.layers.append(layer); return layer
    def pop_top(self): return self.layers.pop() if self.layers else None
    def use(self, app_id, combination, action):
        self.uses.append({"app_id": app_id, "combination": combination, "action": action}); return True
    def press_escape(self, at_base, stopped):
        self.escape_presses.append({"at_base": bool(at_base), "stopped": bool(stopped)})
        if stopped: self.stop_flag = True
    def read_back(self):
        return {"base": self.base, "layers": tuple(l.name for l in self.layers),
                "closes": tuple(l.closes for l in self.layers),
                "uses": list(self.uses), "escape_presses": list(self.escape_presses),
                "stopped": self.stop_flag, "live_proven": False}

@dataclass
class EscapesConfig:
    enabled: bool = True; require_proof: bool = True
    esc_window_ms: float = 500.0; settle_ms: float = 20.0
    max_layers: int = 32; miss_policy: str = "record_and_refuse"
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, EscapesConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "escapes_enabled", True)),
            require_proof=bool(getattr(cfg, "escapes_require_proof", True)),
            esc_window_ms=float(getattr(cfg, "escapes_esc_window_ms", 500.0)),
            settle_ms=float(getattr(cfg, "escapes_settle_ms", 20.0)),
            max_layers=int(getattr(cfg, "escapes_max_layers", 32)),
            miss_policy=str(getattr(cfg, "escapes_miss_policy", "record_and_refuse")))

@dataclass
class UnwindStep:
    press: int = 0; closes_layer: object = None; closes: str = ""; effect: str = ""
@dataclass
class PreviewReport:
    steps: tuple = (); depth: int = 0; proven: bool = False; live_proven: bool = False
@dataclass
class EscapeResult:
    closed_layer: object = None; closes: str = ""; remaining: tuple = ()
    stopped: bool = False; at_base: bool = False
    proven: bool = False; reasons: tuple = (); live_proven: bool = False
@dataclass
class UseResult:
    app_id: str = ""; action: str = ""; combination: str = ""
    effect_kind: str = ""; proven: bool = False; reasons: tuple = (); live_proven: bool = False

class EscapeService:
    def __init__(self, backend=None, catalog=None, config=None, clock=None, sleeper=None):
        self.config = EscapesConfig.from_config(config)
        self.backend = backend if backend is not None else MemoryEscapeBackend()
        self.catalog = catalog if catalog is not None else CombinationCatalog()
        self.clock = clock or time.monotonic
        self.sleeper = sleeper or (lambda ms: time.sleep(ms / 1000.0))
        self.journal = []; self._base_esc_at = None
    def _check(self):
        if not self.config.enabled: raise EscapesRefused("combination/escape mastery disabled by config")
    # -- layer stack --
    def open_layer(self, name, closes="", app_id=""):
        self._check()
        if not str(name).strip(): raise EscapesRefused("a layer needs a name")
        if len(self.backend.layers) >= int(self.config.max_layers):
            raise EscapesRefused(f"layer stack is at the configured maximum ({self.config.max_layers})")
        layer = Layer(str(name), str(closes or name), str(app_id))
        self.backend.push_layer(layer); self._base_esc_at = None
        self.journal.append(("open_layer", layer.name)); return layer
    def discover_escape_stack(self, app_id, layers, source="escape_map"):
        """layers: [(name, closes), ...] in opening order, as the
        program exposes them. Seeds the stack with the program's
        own layer meanings. An empty exposure seeds nothing."""
        self._check(); added = []
        for name, closes in list(layers or []):
            added.append(self.open_layer(name, closes, app_id=str(app_id)))
        self.journal.append(("discover_escape_stack", str(app_id), tuple(l.name for l in added)))
        return tuple(added)
    def stack(self):
        self._check(); rb = self.backend.read_back()
        return tuple(Layer(n, c) for n, c in zip(rb["layers"], rb["closes"]))
    def depth(self): return len(self.backend.layers)
    # -- known before pressing --
    def preview_unwind(self):
        """What each successive Escape press will do, in order,
        without pressing: one step per layer (topmost first),
        then the base steps - first a no-unwind press, second
        (inside the window) SnowFall's own stop. Pure read."""
        self._check(); rb = self.backend.read_back()
        steps = []
        for i, layer in enumerate(reversed(self.backend.layers)):
            steps.append(UnwindStep(i + 1, layer.name, layer.closes, f"closes {layer.name}"))
        n = len(steps)
        steps.append(UnwindStep(n + 1, None, "", "no layer to unwind - a first Escape at the base closes nothing"))
        steps.append(UnwindStep(n + 2, None, "", "snowfall_stop - a second Escape at the base inside the window stops SnowFall (house law)"))
        return PreviewReport(tuple(steps), len(self.backend.layers), True, False)
    def next_escape_effect(self):
        p = self.preview_unwind(); return p.steps[0] if p.steps else None
    # -- pressing, graded on read-back --
    def press_escape(self):
        self._check()
        before = self.backend.read_back()
        expected = self.next_escape_effect()
        stopped = False; at_base = not self.backend.layers
        if self.backend.layers:
            closed = self.backend.pop_top()
            self._base_esc_at = None
            self.backend.press_escape(False, False)
            self.sleeper(self.config.settle_ms)
            rb = self.backend.read_back()
            proven = closed.name not in rb["layers"] and len(rb["layers"]) == len(before["layers"]) - 1
            r = EscapeResult(closed.name, closed.closes, rb["layers"], False, False, proven,
                () if proven else (f"layer {closed.name!r} was not closed by the press",), False)
        else:
            now = float(self.clock())
            if self._base_esc_at is not None and (now - self._base_esc_at) * 1000.0 <= float(self.config.esc_window_ms):
                stopped = True; self._base_esc_at = None
            else:
                self._base_esc_at = now
            self.backend.press_escape(True, stopped)
            self.sleeper(self.config.settle_ms)
            rb = self.backend.read_back()
            proven = rb["layers"] == () and rb["stopped"] == stopped and bool(expected) and expected.closes_layer is None
            r = EscapeResult(None, "", (), stopped, True, proven,
                () if proven else ("the base Escape did not read back as known",), False)
        self.journal.append(("press_escape", r.closed_layer, r.stopped, r.proven)); return r
    def unwind_all(self):
        """Press Escape until the base - never one press further:
        unwinding stops AT the base, it does not stop SnowFall."""
        self._check(); closed = []
        while self.backend.layers:
            r = self.press_escape()
            if not r.proven: raise EscapesRefused(f"unwind failed at layer {r.closed_layer!r}: {r.reasons!r}")
            closed.append(r.closed_layer)
        self.journal.append(("unwind_all", tuple(closed))); return tuple(closed)
    def unwind_to(self, depth):
        self._check(); d = int(depth)
        if d < 0 or d > len(self.backend.layers): raise EscapesRefused(f"cannot unwind to depth {d} from depth {len(self.backend.layers)}")
        closed = []
        while len(self.backend.layers) > d:
            closed.append(self.press_escape().closed_layer)
        return tuple(closed)
    # -- combination semantics --
    def meaning_of(self, app_id, combination):
        """What this combination means in this program, from the
        catalog only. A miss is recorded and raised as such."""
        self._check(); hits = self.catalog.lookup_combination(app_id, combination)
        if not hits:
            self.catalog.record_miss(app_id, combination_label(combination))
            raise CatalogMiss(f"no catalog entry in {app_id!r} for combination {combination_label(combination)!r} - recorded as a miss, not guessed")
        if any(h.conflict for h in hits):
            raise EscapesRefused(f"combination {hits[0].combination!r} in {app_id!r} is conflicted between {sorted(h.action for h in hits)} - refused until resolved by name")
        return hits[0]
    def resolve(self, app_id, action):
        self._check(); e = self.catalog.lookup_action(app_id, action)
        if e is None:
            self.catalog.record_miss(app_id, str(action))
            raise CatalogMiss(f"no catalog entry in {app_id!r} for action {action!r} - recorded as a miss, not guessed")
        if e.conflict:
            raise EscapesRefused(f"action {action!r} in {app_id!r} uses conflicted combination {e.combination!r} - refused until resolved by name")
        return e
    def use(self, app_id, action):
        """Use a combination by its meaning: resolve from the
        catalog, perform it on the backend, grade on read-back.
        An 'unwind'-effect combination performs one Escape."""
        self._check(); e = self.resolve(app_id, action)
        if e.effect_kind == "unwind":
            r = self.press_escape()
            proven = bool(r.proven)
            res = UseResult(str(app_id), str(action), e.combination, e.effect_kind, proven,
                () if proven else ("the unwind the combination means did not complete",), False)
        else:
            self.backend.use(str(app_id), e.combination, str(action))
            self.sleeper(self.config.settle_ms)
            rb = self.backend.read_back()
            proven = any(u["app_id"] == str(app_id) and u["combination"] == e.combination and u["action"] == str(action) for u in rb["uses"])
            res = UseResult(str(app_id), str(action), e.combination, e.effect_kind, proven,
                () if proven else ("the combination use did not read back",), False)
        self.journal.append(("use", str(app_id), str(action), res.proven)); return res
    def misses(self): return tuple(self.catalog.misses)
    def state(self): return self.backend.read_back()
