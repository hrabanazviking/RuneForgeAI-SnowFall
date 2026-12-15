"""Mode enforcement by capability token in the real client (SF-032).
Clean-room, original code. Enforces CLIENT-SIDE the per-session
capability tokens whose brain-side form SF-017 built
(snowfall.brain.modes.CapabilityToken / ModeSession) - this module
does NOT re-implement that logic: mode ranking, token issuance,
confirmation naming and Hugr Gate raise decisions are delegated to
SF-017 ModeSession / SF-009 Gatekeeper. What lives here is only the
client-side consequence:
  - dry-run / guide: NO actuator object is constructed at all.
  - background: exactly one bound target; only semantic/boxed
    actuators; an action aimed at any other target is refused BEFORE
    any actuator call, and the refusal is logged with the token's
    bound target.
  - drive: the seat actuator (standard input profile).
  - game: the seat actuator with the game-tuned input profile
    (Ruling 2: game frame rate from config, low-latency/coalesced-off
    pointer path - values come from config/env only, never literals
    for addresses; there are no addresses here at all).
Mode names are identical in CLI, config and protocol:
dry-run, guide, background, drive, game. dry-run is the default.
Lowering is free and takes effect on the next step with no reconnect
(the same session object keeps dispatching; only its actuator is
rebuilt). Raising requires an explicit user confirmation NAMING the
new mode, judged through Hugr Gate via SF-017; with the gate
unreachable a raise fails closed and nothing changes.

HONEST LIVE GAP (SF-020/021 pattern): OSEventStream and the actuator
doubles below are OS-boundary doubles with real shapes - the stream
is the surface a live compositor/seat event tap would feed, and tests
verify zero events FROM THE STREAM, never from the client's say-so.
No live Wayland session was attached to this detached run, so
live-session proof is still owed.
"""
from __future__ import annotations
from snowfall.brain.modes import (INPUT_VERBS, NO_INPUT_MODES, ModeSession,
    BACKGROUND_ACTUATOR_KINDS, SEAT_ACTUATOR)

ALL_MODES = ("dry-run", "guide", "background", "drive", "game")
GAME_PROFILE_NAME = "game"

def game_input_profile(config=None):
    """Game-tuned input profile (Ruling 2). Frame rate comes from
    config (frame_fps_game, SF-00x frames config) when available."""
    fps = getattr(config, "frame_fps_game", None) if config is not None else None
    return {"profile": GAME_PROFILE_NAME, "frame_fps": float(fps) if fps else 60.0,
            "low_latency": True, "pointer_coalescing": False, "direct_key_path": True}

def standard_input_profile():
    return {"profile": "standard", "frame_fps": 30.0, "low_latency": False,
            "pointer_coalescing": True, "direct_key_path": False}

class OSEventStream:
    """The OS-level event stream (boundary double, SF-020 pattern).
    Actuators post here; verifiers read here."""
    def __init__(self): self.events = []
    def post(self, event): self.events.append(dict(event)); return event
    def __len__(self): return len(self.events)

class SeatActuatorDouble:
    kind = SEAT_ACTUATOR
    def __init__(self, stream, input_profile):
        self.stream = stream; self.input_profile = dict(input_profile); self.calls = 0
    def post(self, verb, target="", detail=""):
        self.calls += 1
        ev = {"verb": verb, "target": target, "actuator": self.kind,
              "profile": self.input_profile.get("profile", ""), "detail": detail}
        return self.stream.post(ev)

class ScopedActuatorDouble:
    """Semantic/boxed actuator for Background: posts only semantic
    events for the one bound target (target checked by the caller
    BEFORE any call reaches here)."""
    def __init__(self, stream, kind, bound_target):
        self.stream = stream; self.kind = kind; self.bound_target = bound_target; self.calls = 0
    def post(self, verb, target="", detail=""):
        self.calls += 1
        ev = {"verb": verb, "target": target, "actuator": self.kind,
              "bound_target": self.bound_target, "detail": detail}
        return self.stream.post(ev)

class EnforcedClientSession:
    """Client session enforcing its SF-017 token at the OS boundary.
    `constructions` records every actuator kind actually constructed;
    `refusals` records every refusal with the token's bound target."""
    def __init__(self, session_id="", mode="dry-run", target="", config=None,
                 session_manager=None, gatekeeper=None, clock=None, stream=None):
        self.config = config
        self.stream = stream if stream is not None else OSEventStream()
        self.constructions = []; self.refusals = []; self.actuator = None
        self.mode_session = ModeSession(session_id=session_id, mode=mode, target=target,
            config=config, session_manager=session_manager, gatekeeper=gatekeeper, clock=clock)
        self._rebuild_actuator()
    # -- token / mode views (delegated to SF-017, not duplicated) --
    @property
    def mode(self): return self.mode_session.mode
    @property
    def token(self): return self.mode_session.token
    @property
    def target(self): return self.mode_session.target
    def _rebuild_actuator(self):
        self.actuator = None
        tok = self.token
        if tok is None or tok.revoked or tok.mode in NO_INPUT_MODES: return
        if not tok.actuator_kind: return
        if tok.mode == "background":
            if tok.actuator_kind not in BACKGROUND_ACTUATOR_KINDS: return
            self.actuator = ScopedActuatorDouble(self.stream, tok.actuator_kind, tok.target)
        elif tok.mode in ("drive", "game"):
            if tok.actuator_kind != SEAT_ACTUATOR: return
            prof = game_input_profile(self.config) if tok.mode == "game" else standard_input_profile()
            self.actuator = SeatActuatorDouble(self.stream, prof)
        else: return
        self.constructions.append(self.actuator.kind)
    # -- dispatch: enforcement BEFORE any actuator call --
    def dispatch_input(self, verb, target="", detail=""):
        v = str(verb or "").strip().lower()
        if v not in INPUT_VERBS:
            return {"status": "ok", "executed": False, "verb": v, "via": "none", "reason": "non_input_verb"}
        if self.actuator is None:
            return self._refuse(v, target, f"mode_{self.mode}_holds_no_input_capability")
        ok, reason = self.token.check_target(target)
        if not ok: return self._refuse(v, target, reason)
        ev = self.actuator.post(v, target, detail)
        return {"status": "ok", "executed": True, "verb": v, "via": self.actuator.kind, "event": ev}
    def _refuse(self, verb, target, reason):
        rec = {"status": "rejected", "executed": False, "verb": verb, "target": target,
               "attempted_target": target, "bound_target": self.token.target if self.token else "",
               "mode": self.mode, "reason": reason}
        self.refusals.append(rec); return rec
    def run_hostile_plan(self, target=""):
        """Drive every input verb at the session (acceptance fixture)."""
        return [self.dispatch_input(v, target=target, detail="hostile-fixture") for v in sorted(INPUT_VERBS)]
    # -- mode changes: SF-017 decides; this client rebuilds its actuator --
    def lower_mode(self, new_mode, target=None):
        ok = self.mode_session.lower_mode(new_mode, target=target)
        if ok: self._rebuild_actuator()
        return ok
    def raise_mode(self, new_mode, confirmation=None, target=None):
        ok, reason = self.mode_session.raise_mode(new_mode, confirmation=confirmation, target=target)
        if ok: self._rebuild_actuator()
        return ok, reason
    def teardown(self):
        self.mode_session.teardown(); self.actuator = None
    def to_record(self):
        return {"mode": self.mode, "target": self.target, "token": self.token.to_record() if self.token else None,
                "constructions": list(self.constructions), "refusals": list(self.refusals),
                "os_events": len(self.stream)}
