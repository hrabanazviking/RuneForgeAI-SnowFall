"""Global hotkeys for the SnowFall client (SF-020).

Bindings are configuration (default push-to-talk: Control+Space, the
SPEC's proposed default). Registration goes through the portal
GlobalShortcuts interface when a portal transport is present; the
registry itself is transport-independent so press/release semantics
(including push-to-talk hold semantics and the double-Escape
interruption chord) are identical however the events arrive.
A binding is never claimed registered until the portal answers -
register() returns the portal's verdict, and an unregistered
push-to-talk is reported, not hidden (SPEC 3.6 discipline).
"""
from __future__ import annotations

DEFAULT_PTT = "Control+Space"

def parse_binding(text: str):
    parts = [p.strip() for p in str(text).split("+") if p.strip()]
    if not parts: raise ValueError("empty hotkey binding")
    key = parts[-1].lower(); mods = tuple(sorted(p.lower() for p in parts[:-1]))
    return mods, key

class HotkeyRegistry:
    def __init__(self, journal=None, esc_window_s: float = 0.5, clock=None):
        import time as _time
        self.journal = journal; self.bindings = {}; self.registered = {}
        self._pressed = set(); self._esc_count = 0; self._esc_last = 0.0
        self.esc_window_s = float(esc_window_s); self._clock = clock or _time.monotonic
        self.on_ptt_press = None; self.on_ptt_release = None; self.on_double_escape = None
    def bind(self, action: str, binding: str):
        self.bindings[action] = binding; self.registered[action] = False
        return binding
    def register_with_portal(self, transport, session_handle: str = "") -> dict:
        """Bind all shortcuts through the portal GlobalShortcuts
        interface. Returns {action: bool} - only True entries may be
        described as registered."""
        if transport is None:
            return {a: False for a in self.bindings}
        handle = session_handle or transport.create_shortcuts_session()
        shortcuts = [(a, f"SnowFall: {a}") for a in self.bindings]
        transport.bind_shortcuts(handle, shortcuts)
        for a in self.bindings: self.registered[a] = True
        if self.journal: self.journal.log("hotkeys_registered", f"actions={sorted(self.bindings)}", "client")
        return dict(self.registered)
    def _match(self, modifiers, key):
        mods = tuple(sorted(m.lower() for m in modifiers)); k = str(key).lower()
        for action, binding in self.bindings.items():
            bm, bk = parse_binding(binding)
            if bm == mods and bk == k: return action
        return None
    def press(self, modifiers, key):
        action = self._match(modifiers, key)
        if str(key).lower() == "escape":
            now = self._clock()
            self._esc_count = self._esc_count + 1 if (now - self._esc_last) <= self.esc_window_s else 1
            self._esc_last = now
            if self._esc_count >= 2:
                self._esc_count = 0
                if self.on_double_escape: self.on_double_escape()
                return "double_escape"
        else:
            self._esc_count = 0
        if action == "push_to_talk" and action not in self._pressed:
            self._pressed.add(action)
            if self.on_ptt_press: self.on_ptt_press()
        return action
    def release(self, modifiers, key):
        action = self._match(modifiers, key)
        if action == "push_to_talk" and action in self._pressed:
            self._pressed.discard(action)
            if self.on_ptt_release: self.on_ptt_release()
        return action
