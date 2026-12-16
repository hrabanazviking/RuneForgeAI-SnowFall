"""VR profile and Gate classes for the SnowFall VR pack (SF-053).

The VR execution profile stands beside the desktop and Game profiles
(docs/VR-DESIGN.md SF-053): VR action classes (move, look, grab,
press, teleport, speak, purchase, social, exit) are judged under
Hugr Gate exactly as desktop classes are, through the SF-010 rulebook
machinery - this module is a classification and judgment layer over
that rulebook, not a second rulebook.

Dual classification: every VR action carries a fixed mapping to a
desktop rulebook class (its Gate class), AND the concrete verb +
payload is classified again by rulebook.classify_action; the stricter
class wins (rulebook order: observe < navigate < type < send <
delete < purchase < credentials). Hard refusals from the rulebook
surface as deny and cannot be confirmed away.

Exits-to-Gate: anything that leaves the current VR environment
(the "exit" action) or spends anything ("purchase") goes to the
Gate; exit ALWAYS confirms, even in a Game-flavoured fast lane.

Vince steering (binding, round 37): a coordinate action - move /
teleport / grab / press whose payload carries coordinates, a pose, a
position, or target coordinates - whose semantic predicate is absent
has a semantic gap, and the gap is logged (kind "semantic_gap").
Perception evidence NEVER clears the gap: evidence is not a
predicate, however excellent the evidence is.

Veyrunn's distinctions, preserved: locomotion != articulation
(move/teleport are the locomotion faculty; grab/press are
articulation; look is gaze; speak is voice; purchase is transaction;
social is social; exit is exit), and virtual embodiment !=
authorization - wearing a headset grants no permission by itself;
every VR action is decided by judge_vr_action, none is implicitly
allowed.

Fail closed (SF-009): while the Gate is unreachable, only the local
ceiling applies - observe / navigate classes may be allowed locally;
confirm-floor classes and exit are denied with reason
"gate_unreachable_fail_closed".

HONESTY: this is a classification/judgment layer only. No VR
application is driven by this slice (that is SF-054), and this Gate
profile is not proven against a live Hugr Gate server or a VR
application: live_proven=False for this slice's Gate profile until
proven against the real stack. No fakes or doubles are used here -
judgment runs on the real SF-010 Rulebook and the real SF-017 mode
tokens.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from snowfall.brain import modes as modes_mod
from snowfall.brain.rulebook import (CONFIRM_FLOOR, Rulebook,
                                     RulebookSettings, classify_action,
                                     stricter)

# The VR action classes (docs/VR-DESIGN.md). "exit" = leaving the
# current VR environment.
VR_ACTIONS = ("move", "look", "grab", "press", "teleport", "speak",
              "purchase", "social", "exit")

# Each VR action's fixed desktop rulebook (Gate) class.
GATE_CLASSES = {
    "move": "navigate",
    "look": "observe",
    "grab": "navigate",
    "press": "navigate",
    "teleport": "navigate",
    "speak": "send",
    "purchase": "purchase",
    "social": "send",
    "exit": "send",
}

# The representative desktop verb each VR action is classified under
# in the dual (payload) pass of rulebook.classify_action.
_DESKTOP_VERBS = {
    "move": "move", "look": "read", "grab": "move", "press": "click",
    "teleport": "move", "speak": "send", "purchase": "purchase",
    "social": "share", "exit": "send",
}

# Veyrunn distinction 4: locomotion != articulation. Each VR action
# belongs to exactly one motor / expressive faculty.
FACULTIES = {
    "move": "locomotion", "teleport": "locomotion",
    "grab": "articulation", "press": "articulation",
    "look": "gaze", "speak": "voice", "purchase": "transaction",
    "social": "social", "exit": "exit",
}

# Actions that act AT coordinates (Vince steering): with a coordinate
# payload and no semantic predicate they carry a semantic gap.
COORDINATE_ACTIONS = frozenset(("move", "teleport", "grab", "press"))
COORDINATE_KEYS = ("coordinates", "coordinate", "pose", "position",
                   "target_coordinates", "target_coordinate",
                   "target_pose", "target_position",
                   "destination_coordinates")

# The SF-009 local ceiling: the only classes deterministic local rules
# may allow while the Gate is unreachable.
CEILING_CLASSES = frozenset(("observe", "navigate"))


def _semantic_absent(semantic) -> bool:
    if semantic is None:
        return True
    if isinstance(semantic, str):
        return not semantic.strip()
    if isinstance(semantic, (list, tuple, dict, set, frozenset)):
        return len(semantic) == 0
    return False


def _has_coordinates(payload) -> bool:
    if not isinstance(payload, dict):
        return False
    return any(k in payload and payload[k] is not None
               for k in COORDINATE_KEYS)


@dataclass
class VRClassification:
    """One VR action's dual classification + rulebook policy verdict."""
    vr_action: str
    gate_class: str
    payload_class: str
    final_class: str
    verdict: str
    countdown_s: float = 0.0
    shows: tuple = ()
    requires_gate: bool = False
    semantic_gap: bool = False
    faculty: str = ""
    hard_refusal: bool = False
    reason: str = ""
    pattern_name: str = ""
    log: list = field(default_factory=list)

    def to_record(self):
        return {"vr_action": self.vr_action, "gate_class": self.gate_class,
                "payload_class": self.payload_class,
                "final_class": self.final_class, "verdict": self.verdict,
                "countdown_s": self.countdown_s, "shows": list(self.shows),
                "requires_gate": self.requires_gate,
                "semantic_gap": self.semantic_gap, "faculty": self.faculty,
                "hard_refusal": self.hard_refusal, "reason": self.reason,
                "pattern_name": self.pattern_name, "log": list(self.log)}


def classify_vr_action(action_name, payload=None, semantic=None,
                       perception_evidence=None, settings=None, log=None):
    """Dual-classify one VR action. -> VRClassification.

    The Gate class (fixed mapping) and the payload class
    (rulebook.classify_action over the representative desktop verb +
    the concrete payload) are combined with the stricter class
    winning. The policy verdict, countdown and shown fields come from
    the rulebook's policies for the final class (DEFAULT_POLICIES as
    modulated by `settings`, an optional RulebookSettings).

    Vince steering: a coordinate action (see COORDINATE_ACTIONS) with
    a coordinate payload and an absent semantic predicate sets
    semantic_gap=True and appends a {"kind": "semantic_gap"} record
    to the classification's log (and to the caller's `log` list when
    one is supplied). `perception_evidence` is accepted so callers
    can pass it, and it NEVER clears the gap - evidence is not a
    predicate.
    """
    name = str(action_name or "").strip().lower()
    payload = dict(payload or {})
    records = []
    if name not in GATE_CLASSES:
        return VRClassification(
            vr_action=name, gate_class="", payload_class="",
            final_class="", verdict="deny",
            reason=f"unknown_vr_action: {name!r} is not a VR action",
            log=records)
    gate_class = GATE_CLASSES[name]
    verb = _DESKTOP_VERBS[name]
    rb = Rulebook(settings if settings is not None else RulebookSettings())
    twi = payload.get("target_window_identified", True)
    decision = rb.evaluate(verb, payload, class_hint=gate_class,
                           target_window_identified=bool(twi))
    final_class = decision.final_class
    verdict = decision.verdict
    hard_refusal = bool(decision.hard_refusal)
    reason = decision.reason
    pattern_name = decision.pattern_name
    if not hard_refusal and payload.get("text"):
        # Typed text inside any VR payload is judged as typed text:
        # the rulebook's destructive-pattern list applies to it.
        extra = rb.hard_refusal_reason("type", payload,
                                       target_window_identified=bool(twi))
        if extra is not None:
            reason, pattern_name = extra
            hard_refusal = True
            verdict = "deny"
            final_class = stricter(final_class,
                                   classify_action("type", payload))
            records.append({"kind": "rulebook_hard_refusal",
                            "vr_action": name, "detail": reason})
    semantic_gap = bool(name in COORDINATE_ACTIONS
                        and _has_coordinates(payload)
                        and _semantic_absent(semantic))
    if semantic_gap:
        rec = {"kind": "semantic_gap", "vr_action": name,
               "detail": ("coordinate VR action carries coordinates but "
                          "no semantic predicate; perception evidence "
                          "is not a predicate and does not clear the gap")}
        records.append(rec)
        if log is not None:
            log.append(rec)
    return VRClassification(
        vr_action=name, gate_class=gate_class,
        payload_class=decision.payload_class, final_class=final_class,
        verdict=verdict, countdown_s=decision.countdown_s,
        shows=tuple(decision.shows),
        requires_gate=bool(final_class in CONFIRM_FLOOR
                           or name in ("exit", "purchase")),
        semantic_gap=semantic_gap, faculty=FACULTIES[name],
        hard_refusal=hard_refusal, reason=reason,
        pattern_name=pattern_name, log=records)


@dataclass
class VRProfile:
    """The VR execution profile, standing beside desktop and Game.

    base_mode is "drive" (VR under Drive semantics) or "game" (a
    Game-flavoured VR session under the Game profile's fast lane).
    fast_lane is True iff base_mode is "game"; exits_to_gate is
    always True - the fast lane never swallows an exit.
    live_proven is False: this slice proves the profile at the
    classification/binding layer, not against a live Gate or VR app.
    """
    name: str = "vr"
    base_mode: str = "drive"
    fast_lane: bool = False
    gate_classes: dict = field(default_factory=lambda: dict(GATE_CLASSES))
    exits_to_gate: bool = True
    game_flavoured: bool = False
    live_proven: bool = False

    def __post_init__(self):
        m = str(self.base_mode or "").strip().lower()
        if m not in ("drive", "game"):
            raise ValueError(f"VR profile base_mode must be drive|game, got {self.base_mode!r}")
        self.base_mode = m
        self.fast_lane = (m == "game")
        self.exits_to_gate = True
        self.gate_classes = dict(self.gate_classes or GATE_CLASSES)

    @classmethod
    def from_config(cls, config):
        """The profile a config selects: game-flavoured iff the
        config's vr_game_flavoured field is set."""
        return vr_profile_for_mode(
            "drive", game_flavoured=bool(getattr(config, "vr_game_flavoured", False)))

    def to_record(self):
        return {"name": self.name, "base_mode": self.base_mode,
                "fast_lane": self.fast_lane,
                "gate_classes": dict(self.gate_classes),
                "exits_to_gate": self.exits_to_gate,
                "game_flavoured": self.game_flavoured,
                "live_proven": self.live_proven}


def vr_profile_for_mode(mode, game_flavoured=False):
    """The VR profile for a SnowFall mode. "game" mode - or "drive"
    with game_flavoured=True - yields the Game-flavoured profile
    (fast lane, exits still to the Gate); "drive" yields the standard
    Drive-semantics profile. Other modes hold no VR profile."""
    m = str(mode or "").strip().lower()
    if m not in ("drive", "game"):
        raise ValueError(f"mode {mode!r} has no VR profile")
    if m == "game" or game_flavoured:
        return VRProfile(base_mode="game", game_flavoured=bool(game_flavoured))
    return VRProfile(base_mode="drive")


def from_config(config):
    """Module-level alias for VRProfile.from_config."""
    return VRProfile.from_config(config)


@dataclass
class VRDecision:
    """judge_vr_action's decision record."""
    vr_action: str
    final_class: str
    verdict: str
    reason: str
    requires_confirmation: bool = False
    semantic_gap: bool = False
    faculty: str = ""
    fast_lane: bool = False
    countdown_s: float = 0.0
    shows: tuple = ()
    hard_refusal: bool = False
    gate_available: bool = True
    classification: VRClassification | None = None

    def to_record(self):
        return {"vr_action": self.vr_action, "final_class": self.final_class,
                "verdict": self.verdict, "reason": self.reason,
                "requires_confirmation": self.requires_confirmation,
                "semantic_gap": self.semantic_gap, "faculty": self.faculty,
                "fast_lane": self.fast_lane, "countdown_s": self.countdown_s,
                "shows": list(self.shows), "hard_refusal": self.hard_refusal,
                "gate_available": self.gate_available,
                "classification": (self.classification.to_record()
                                   if self.classification is not None else None)}


def judge_vr_action(action_name, payload=None, semantic=None,
                    perception_evidence=None, gate_available=True,
                    settings=None, profile=None, log=None):
    """Decide one VR action through the rulebook. -> VRDecision with
    verdict allow | confirm | deny.

    Embodiment != authorization (Veyrunn distinction 5): no VR action
    is allowed merely because the agent wears a headset - every
    decision goes through this function and the SF-010 rulebook.
    Unknown VR actions and rulebook hard refusals deny. With the Gate
    unreachable, only observe/navigate classes are allowed (the SF-009
    local ceiling); confirm-floor classes and exit FAIL CLOSED with
    reason "gate_unreachable_fail_closed". With the Gate available
    the verdict is the rulebook policy verdict for the final class -
    except exit, which ALWAYS confirms (exits-to-Gate), even in the
    Game fast lane.
    """
    prof = profile if profile is not None else VRProfile()
    name = str(action_name or "").strip().lower()
    if name not in GATE_CLASSES:
        return VRDecision(
            vr_action=name, final_class="", verdict="deny",
            reason=f"unknown_vr_action: {name!r} is not a VR action",
            gate_available=bool(gate_available), fast_lane=prof.fast_lane)
    cls = classify_vr_action(name, payload=payload, semantic=semantic,
                             perception_evidence=perception_evidence,
                             settings=settings, log=log)
    base = {"vr_action": name, "final_class": cls.final_class,
            "semantic_gap": cls.semantic_gap, "faculty": cls.faculty,
            "fast_lane": prof.fast_lane, "countdown_s": cls.countdown_s,
            "shows": cls.shows, "hard_refusal": cls.hard_refusal,
            "gate_available": bool(gate_available), "classification": cls}
    if cls.hard_refusal:
        return VRDecision(verdict="deny", reason=cls.reason, **base)
    if not gate_available:
        if cls.final_class in CEILING_CLASSES:
            return VRDecision(verdict="allow",
                                reason="gate_unreachable_local_ceiling", **base)
        return VRDecision(verdict="deny",
                            reason="gate_unreachable_fail_closed", **base)
    verdict = cls.verdict
    reason = cls.reason
    if name == "exit":
        verdict = "confirm"
        reason = ("exits_to_gate: leaving the current VR environment "
                  "always goes to the Gate for confirmation")
    return VRDecision(verdict=verdict, reason=reason,
                      requires_confirmation=(verdict == "confirm"), **base)


def bind_vr_session(mode, game_flavoured=False, session_id=""):
    """Bind a SnowFall mode to a VR session. -> record dict.

    dry-run / guide REFUSE VR: those modes hold no VR input
    capability. background REFUSES VR: it names a desktop target, not
    a VR environment. drive binds the standard VR profile after a
    capability-token check (SF-017 issue_token: the token must carry
    input capability and the seat actuator). game binds the
    Game-flavoured profile (fast lane, exits_to_gate still True) under
    the same token check. Unknown modes refuse.
    """
    m = str(mode or "").strip().lower()
    record = {"bound": False, "mode": m, "reason": "", "session_id": "",
              "profile": None, "profile_record": None, "fast_lane": False,
              "exits_to_gate": True, "token": None}
    if m in modes_mod.NO_INPUT_MODES:
        record["reason"] = (f"mode_{m}_holds_no_vr_input_capability: mode {m} "
                             "holds no VR input capability, so it cannot bind a VR session")
        return record
    if m == "background":
        record["reason"] = ("background_names_a_desktop_target_not_a_vr_environment: "
                             "background mode names a desktop target, not a VR "
                             "environment, so it cannot bind a VR session")
        return record
    if m not in ("drive", "game"):
        record["reason"] = f"unknown_mode: {mode!r} is not a SnowFall mode"
        return record
    sid = str(session_id or ("vr-" + uuid.uuid4().hex[:12]))
    token = modes_mod.issue_token(sid, m)
    if not token.has_input_capability or token.actuator_kind != modes_mod.SEAT_ACTUATOR:
        record["reason"] = ("token_lacks_seat_actuator: the mode token carries no "
                             "seat actuator, so no VR session may bind")
        record["session_id"] = sid
        record["token"] = token.to_record()
        return record
    profile = vr_profile_for_mode(m, game_flavoured=game_flavoured)
    record.update({"bound": True, "session_id": sid, "profile": profile,
                   "profile_record": profile.to_record(),
                   "fast_lane": profile.fast_lane,
                   "exits_to_gate": profile.exits_to_gate,
                   "token": token.to_record(),
                   "reason": f"bound under the {m} VR profile"})
    return record


def wearing_line(profile_or_none, live=False):
    """The posture line naming the worn headset (docs/VR-DESIGN.md
    Identity): exactly "wearing: {model} (virtual, SteamVR)", present
    only when a VR session is live and a headset profile is given;
    otherwise None."""
    if not live or profile_or_none is None:
        return None
    if isinstance(profile_or_none, dict):
        model = profile_or_none.get("model")
    else:
        model = getattr(profile_or_none, "model", None)
    if not model:
        return None
    return f"wearing: {model} (virtual, SteamVR)"
