"""Keyboard fluency (SF-064). Clean-room, original code.
Claim C-195 (docs/ROADMAP.md, docs/CLAIMS.md).
The keyboard is SnowFall's most precise hand, and fluency means:
- CHORDS AND SEQUENCES WITH CORRECT TIMING: a chord presses its
  modifiers in order, strikes the key, and releases in reverse order;
  a sequence plays its steps with the configured inter-step delay
  and per-step hold. Timing is not decoration: events carry the
  monotonic timestamps of an injectable clock, and a played sequence
  reports the timing it actually used. A key is never left held:
  every play releases in a finally path, and a backend read-back
  showing a still-held key is a named StuckKeyError - the stuck key
  is a defect class, not a shrug (SF-066 builds on this).
- SHORTCUT DISCOVERY, NEVER GUESSING: per-application shortcuts are
  discovered only from binding maps the application (or its desktop
  environment) actually exposes. Discovery returns provenance-
  carrying entries; an application exposing no map yields an empty
  catalog, never a guessed one. Two exposed bindings claiming the
  same chord for different actions are flagged as a conflict, and a
  conflicted chord is refused at play time until resolved by name.
- KEYBOARD-ONLY NAVIGATION: menus, dialogs and desktops are walked
  with Tab / Shift+Tab / arrows / mnemonics / Enter / Escape over an
  exposed focus graph. The navigator moves focus only along edges
  the surface exposes; a target with no keyboard path is reported
  unreachable, never clicked around.
- FOCUS PROVEN BEFORE ACTION: no key action lands on faith. When
  focus proof is required (the default), the service reads the
  focused element from a focus probe immediately before playing and
  refuses - KeyboardRefused - when focus is unknown or is not the
  expected target. The result carries the proven focus.
- FOREIGN-TEXT COMPOSITION: text is composed, not merely typed.
  Direct keys type directly; accented letters are planned as dead-
  key sequences, Compose-key sequences, or - where a caller-supplied
  input-method table names one - an input-method commit. A character
  no road can produce is named in a CompositionError, never silently
  dropped or approximated. The composition tables are data for the
  Latin dead-key / Compose roads; input methods are caller data, so
  no script is faked from a table SnowFall does not hold.
- HONEST LIMITS: the shipped backend is an in-memory fixture backend
  standing where a portal/libei/XTest keyboard backend binds on a
  live seat; no live seat was driven, live_proven=False.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from snowfall.brain.rulebook import classify_action

MODIFIERS = ("Control", "Alt", "Shift", "Super")
# Dead-key road: dead key name -> {base char: composed char}. Data, Latin-1 core.
DEAD_KEYS = {
    "dead_acute": {"a": "\u00e1", "e": "\u00e9", "i": "\u00ed", "o": "\u00f3", "u": "\u00fa", "y": "\u00fd", "A": "\u00c1", "E": "\u00c9", "I": "\u00cd", "O": "\u00d3", "U": "\u00da", " ": "\u00b4"},
    "dead_grave": {"a": "\u00e0", "e": "\u00e8", "i": "\u00ec", "o": "\u00f2", "u": "\u00f9", "A": "\u00c0", "E": "\u00c8", " ": "\u0060"},
    "dead_diaeresis": {"a": "\u00e4", "e": "\u00eb", "i": "\u00ef", "o": "\u00f6", "u": "\u00fc", "y": "\u00ff", "A": "\u00c4", "O": "\u00d6", "U": "\u00dc", " ": "\u00a8"},
    "dead_tilde": {"a": "\u00e3", "n": "\u00f1", "o": "\u00f5", "A": "\u00c3", "N": "\u00d1", "O": "\u00d5", " ": "~"},
    "dead_circumflex": {"a": "\u00e2", "e": "\u00ea", "i": "\u00ee", "o": "\u00f4", "u": "\u00fb", "A": "\u00c2", "E": "\u00ca", "O": "\u00d4", " ": "^"},
}
# Compose road: (first, second) keys after Multi_key -> char.
COMPOSE_SEQUENCES = {
    ("'", "e"): "\u00e9", ("'", "a"): "\u00e1", ("`", "e"): "\u00e8",
    ("\"", "u"): "\u00fc", ("\"", "o"): "\u00f6", ("~", "n"): "\u00f1",
    ("o", "e"): "\u0153", ("a", "e"): "\u00e6", ("s", "s"): "\u00df",
    ("-", "D"): "\u00d0", ("o", "/"): "\u00f8", ("a", "a"): "\u00e5",
    (",", "c"): "\u00e7", ("^", "o"): "\u00f4",
}
_DIRECT = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") | set(" .,;:!?@#%&*()-_=+[]{}<>/\\|'\"`~^$")

class KeyboardRefused(Exception):
    """A keyboard operation refused by discipline, naming why."""
class StuckKeyError(Exception):
    """A key still held after a play finished: a named defect class."""
class CompositionError(Exception):
    """Text a composition road cannot produce, naming the characters."""

def _norm_key(key):
    k = str(key or "").strip()
    if not k: raise KeyboardRefused("empty key name")
    low = k.lower()
    for m in MODIFIERS:
        if low == m.lower(): return m
    if len(k) == 1: return k
    return k[0].upper() + k[1:] if low not in ("space",) else "space"

@dataclass(frozen=True)
class KeyChord:
    modifiers: tuple = (); key: str = ""; hold_ms: float = 0.0
    @classmethod
    def parse(cls, text, hold_ms=0.0):
        parts = [p.strip() for p in str(text).split("+") if p.strip()]
        if not parts: raise KeyboardRefused(f"empty chord {text!r}")
        mods = tuple(_norm_key(p) for p in parts[:-1])
        for m in mods:
            if m not in MODIFIERS: raise KeyboardRefused(f"{m!r} is not a modifier in chord {text!r}")
        if len(set(mods)) != len(mods): raise KeyboardRefused(f"duplicate modifier in chord {text!r}")
        return cls(mods, _norm_key(parts[-1]), float(hold_ms))
    def label(self): return "+".join(self.modifiers + (self.key,))

@dataclass(frozen=True)
class KeyStep:
    chord: KeyChord; delay_after_ms: float = 0.0

@dataclass
class KeySequence:
    steps: tuple = (); name: str = ""
    @classmethod
    def of(cls, *texts, name="", delay_ms=0.0, hold_ms=0.0):
        steps = tuple(KeyStep(KeyChord.parse(t, hold_ms), float(delay_ms)) for t in texts)
        return cls(steps, str(name))
    def labels(self): return tuple(s.chord.label() for s in self.steps)

@dataclass
class ShortcutEntry:
    app_id: str = ""; action: str = ""; chord: str = ""; source: str = ""
    confidence: float = 1.0; conflict: bool = False; action_class: str = "type"

class ShortcutCatalog:
    """Shortcuts discovered from exposed binding maps only."""
    def __init__(self): self._entries = []
    def discover(self, app_id, binding_map, source="binding_map"):
        """binding_map: {action: chord-text} as the app exposes it.
        Returns the entries added for this app. Nothing is invented:
        an empty/absent map adds nothing."""
        added = []
        for action, chord_text in sorted(dict(binding_map or {}).items()):
            chord = KeyChord.parse(chord_text)
            e = ShortcutEntry(str(app_id), str(action), chord.label(), str(source), 1.0, False,
                                classify_action(str(action), {}))
            self._entries.append(e); added.append(e)
        self._mark_conflicts(str(app_id))
        return [e for e in self._entries if e.app_id == str(app_id) and e in added]
    def _mark_conflicts(self, app_id):
        by_chord = {}
        for e in self._entries:
            if e.app_id == app_id: by_chord.setdefault(e.chord, set()).add(e.action)
        for e in self._entries:
            if e.app_id == app_id and len(by_chord.get(e.chord, ())) > 1: e.conflict = True
    def entries(self, app_id=None):
        return [e for e in self._entries if app_id is None or e.app_id == app_id]
    def lookup(self, app_id, action):
        for e in self._entries:
            if e.app_id == app_id and e.action == action: return e
        return None
    def chord_owner(self, app_id, chord_label):
        return [e for e in self._entries if e.app_id == app_id and e.chord == chord_label]

@dataclass
class FocusNode:
    element_id: str = ""; tab_next: str = ""; tab_prev: str = ""
    arrows: dict = field(default_factory=dict)  # direction -> element_id
    mnemonic: str = ""  # single char, Alt+char activates

class FocusSurface:
    """An exposed focus graph: menus, dialogs, desktops as data."""
    def __init__(self, nodes, initial=""):
        self.nodes = {n.element_id: n for n in nodes}; self.initial = initial or (nodes[0].element_id if nodes else "")
    def node(self, element_id): return self.nodes.get(element_id)

class FocusNavigator:
    """Keyboard-only navigation over a FocusSurface. Every move is a
    key the service plays; focus is tracked from the surface's own
    edges and proven through the service's probe before acting."""
    def __init__(self, surface, start=None):
        self.surface = surface; self.focused = start or surface.initial
    def _move(self, target, via):
        if target not in self.surface.nodes:
            raise KeyboardRefused(f"no keyboard path: {via} from {self.focused!r} reaches nothing exposed")
        self.focused = target; return target
    def tab(self, shift=False):
        n = self.surface.node(self.focused)
        if n is None: raise KeyboardRefused(f"focus {self.focused!r} is not on the exposed surface")
        return self._move(n.tab_prev if shift else n.tab_next, "Shift+Tab" if shift else "Tab")
    def arrow(self, direction):
        n = self.surface.node(self.focused)
        if n is None: raise KeyboardRefused(f"focus {self.focused!r} is not on the exposed surface")
        return self._move(n.arrows.get(str(direction).lower(), ""), f"arrow {direction}")
    def mnemonic(self, char):
        for nid, n in self.surface.nodes.items():
            if n.mnemonic and n.mnemonic.lower() == str(char).lower():
                self.focused = nid; return nid
        raise KeyboardRefused(f"no exposed mnemonic {char!r} on this surface")
    def path_to(self, target, limit=64):
        """BFS over exposed Tab/arrow edges. Returns the key labels
        that walk focus to target, or raises KeyboardRefused."""
        if target not in self.surface.nodes: raise KeyboardRefused(f"target {target!r} is not on the exposed surface")
        from collections import deque
        seen = {self.focused: []}; q = deque([self.focused])
        while q and len(seen) <= limit * 4:
            cur = q.popleft()
            if cur == target: return seen[cur]
            n = self.surface.node(cur)
            if n is None: continue
            edges = [("Tab", n.tab_next), ("Shift+Tab", n.tab_prev)] + [(f"arrow:{d}", t) for d, t in sorted(n.arrows.items())]
            for label, nxt in edges:
                if nxt and nxt in self.surface.nodes and nxt not in seen:
                    seen[nxt] = seen[cur] + [label]; q.append(nxt)
        raise KeyboardRefused(f"target {target!r} unreachable by keyboard from {self.focused!r}")

# ------------------------------------------------------------ composition
@dataclass
class CompositionPlan:
    text: str = ""; events: tuple = ()  # (key, pressed) pairs
    roads: tuple = ()  # per-char road: direct/dead:<name>/compose/input_method
    def keys(self): return tuple(k for k, _ in self.events)

def compose_text(text, input_methods=None):
    """Plan the key events that compose `text`. input_methods is
    caller data {char: commit-string}; a char no road covers raises
    CompositionError naming every uncovered char."""
    im = dict(input_methods or {}); events = []; roads = []; missing = []
    dead_by_char = {}
    for dk, table in DEAD_KEYS.items():
        for base, composed in table.items():
            if base != " ": dead_by_char.setdefault(composed, (dk, base))
    compose_by_char = {v: k for k, v in COMPOSE_SEQUENCES.items()}
    for ch in str(text):
        if ch in im:
            for k in im[ch]: events += [(k, True), (k, False)]
            roads.append("input_method"); continue
        if ch in _DIRECT or ch == "\n" or ch == "\t":
            key = {" ": "space", "\n": "Return", "\t": "Tab"}.get(ch, ch)
            events += [(key, True), (key, False)]; roads.append("direct"); continue
        if ch in dead_by_char:
            dk, base = dead_by_char[ch]; bk = "space" if base == " " else base
            events += [(dk, True), (dk, False), (bk, True), (bk, False)]; roads.append(f"dead:{dk}"); continue
        if ch in compose_by_char:
            a, b = compose_by_char[ch]
            events += [("Multi_key", True), ("Multi_key", False), (a, True), (a, False), (b, True), (b, False)]
            roads.append("compose"); continue
        missing.append(ch)
    if missing: raise CompositionError(f"no composition road for: {''.join(sorted(set(missing)))!r}")
    return CompositionPlan(str(text), tuple(events), tuple(roads))

def render_composed(events):
    """Reference renderer: the text a conforming layout produces from
    a plan's press events (dead keys + Compose honoured). The battery
    grades plans by this read-back, never by the plan's own claim."""
    out = []; pending_dead = None; compose_keys = None
    for key, pressed in events:
        if not pressed: continue
        if compose_keys is not None:
            compose_keys.append(key)
            if len(compose_keys) == 2:
                pair = (compose_keys[0], compose_keys[1]); compose_keys = None
                out.append(COMPOSE_SEQUENCES.get(pair, ""))
            continue
        if key == "Multi_key": compose_keys = []; continue
        if key in DEAD_KEYS: pending_dead = key; continue
        ch = {"space": " "}.get(key, key if len(key) == 1 else None)
        if ch is None: continue
        if pending_dead:
            table = DEAD_KEYS[pending_dead]; pending_dead = None
            out.append(table.get(ch, table.get(" ", "") + ch)); continue
        out.append(ch)
    if pending_dead: out.append(DEAD_KEYS[pending_dead].get(" ", ""))
    return "".join(out)

# ------------------------------------------------------------ backend + service
class MemoryKeyboardBackend:
    """In-memory fixture backend: records events, tracks held keys."""
    def __init__(self): self.events = []; self.held = []; self.focused = ""
    def send(self, key, pressed, ts):
        self.events.append({"key": key, "pressed": bool(pressed), "ts": float(ts)})
        if pressed:
            if key not in self.held: self.held.append(key)
        elif key in self.held: self.held.remove(key)
    def read_back(self):
        return {"events": len(self.events), "held": list(self.held),
                "keys": [e["key"] for e in self.events if e["pressed"]], "live_proven": False}

@dataclass
class KeyboardConfig:
    enabled: bool = True; chord_hold_ms: float = 30.0; sequence_delay_ms: float = 40.0
    max_sequence_keys: int = 256; require_focus_proof: bool = True
    @classmethod
    def from_config(cls, cfg):
        if cfg is None: return cls()
        if isinstance(cfg, KeyboardConfig): return cfg
        return cls(enabled=bool(getattr(cfg, "keyboard_enabled", True)),
            chord_hold_ms=float(getattr(cfg, "keyboard_chord_hold_ms", 30.0)),
            sequence_delay_ms=float(getattr(cfg, "keyboard_sequence_delay_ms", 40.0)),
            max_sequence_keys=int(getattr(cfg, "keyboard_max_sequence_keys", 256)),
            require_focus_proof=bool(getattr(cfg, "keyboard_require_focus_proof", True)))

@dataclass
class PlayResult:
    delivered: int = 0; focus_proven: str = ""; timing: tuple = ()
    live_proven: bool = False; stuck: tuple = ()

class KeyboardService:
    def __init__(self, backend, config=None, clock=None, sleeper=None, focus_probe=None):
        self.backend = backend; self.config = KeyboardConfig.from_config(config)
        self.clock = clock or time.monotonic
        self.sleeper = sleeper or (lambda ms: time.sleep(ms / 1000.0))
        self.focus_probe = focus_probe  # callable -> focused element id or ""
        self.journal = []
    def _check(self):
        if not self.config.enabled: raise KeyboardRefused("keyboard disabled by config")
        if self.backend is None: raise KeyboardRefused("no keyboard backend bound")
    def prove_focus(self, expected=None):
        if not self.config.require_focus_proof: return ""
        if self.focus_probe is None: raise KeyboardRefused("focus proof required but no focus probe bound")
        focused = str(self.focus_probe() or "")
        if not focused: raise KeyboardRefused("focus unknown: no element reports focus")
        if expected and focused != expected:
            raise KeyboardRefused(f"focus proven as {focused!r}, not the expected {expected!r}")
        return focused
    def _emit(self, key, pressed, timing):
        ts = self.clock(); self.backend.send(key, pressed, ts); timing.append((key, bool(pressed), ts))
    def play_chord(self, chord, expected_focus=None):
        self._check(); proven = self.prove_focus(expected_focus)
        if isinstance(chord, str): chord = KeyChord.parse(chord)
        timing = []; pressed = []
        try:
            for m in chord.modifiers: self._emit(m, True, timing); pressed.append(m)
            self._emit(chord.key, True, timing); pressed.append(chord.key)
            hold = chord.hold_ms if chord.hold_ms else self.config.chord_hold_ms
            if hold: self.sleeper(hold)
            self._emit(chord.key, False, timing); pressed.remove(chord.key)
            for m in reversed(chord.modifiers): self._emit(m, False, timing); pressed.remove(m)
        finally:
            for k in reversed(list(pressed)): self._emit(k, False, timing)
        stuck = tuple(self.backend.read_back().get("held", ()))
        if stuck: raise StuckKeyError(f"keys still held after chord {chord.label()}: {stuck}")
        self.journal.append(("chord", chord.label(), proven))
        return PlayResult(len(timing), proven, tuple(timing), False, ())
    def play_sequence(self, sequence, expected_focus=None):
        self._check()
        if len(sequence.steps) > self.config.max_sequence_keys:
            raise KeyboardRefused(f"sequence of {len(sequence.steps)} steps exceeds keyboard_max_sequence_keys {self.config.max_sequence_keys}")
        total = PlayResult(0, self.prove_focus(expected_focus), (), False, ())
        all_timing = []
        for i, step in enumerate(sequence.steps):
            r = self.play_chord(step.chord)
            all_timing.extend(r.timing); total.delivered += r.delivered
            delay = step.delay_after_ms if step.delay_after_ms else (self.config.sequence_delay_ms if i < len(sequence.steps) - 1 else 0.0)
            if delay and i < len(sequence.steps) - 1: self.sleeper(delay)
        total.timing = tuple(all_timing)
        self.journal.append(("sequence", sequence.name or sequence.labels(), total.focus_proven))
        return total
    def play_shortcut(self, catalog, app_id, action, expected_focus=None):
        entry = catalog.lookup(app_id, action)
        if entry is None: raise KeyboardRefused(f"no discovered shortcut for {app_id}/{action}: discovery never guesses")
        if entry.conflict: raise KeyboardRefused(f"shortcut {entry.chord} for {app_id} is conflicted between actions; resolve by name first")
        result = self.play_chord(entry.chord, expected_focus)
        return result, entry
    def type_text(self, text, expected_focus=None, input_methods=None):
        self._check(); proven = self.prove_focus(expected_focus)
        plan = compose_text(text, input_methods)
        if len(plan.events) // 2 > self.config.max_sequence_keys:
            raise KeyboardRefused("composed text exceeds keyboard_max_sequence_keys")
        timing = []
        for key, pressed in plan.events: self._emit(key, pressed, timing)
        stuck = tuple(self.backend.read_back().get("held", ()))
        if stuck: raise StuckKeyError(f"keys still held after typing: {stuck}")
        self.journal.append(("type", plan.roads, proven))
        return PlayResult(len(timing), proven, tuple(timing), False, ()), plan
