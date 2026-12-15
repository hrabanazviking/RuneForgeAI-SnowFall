"""Modes and capability tokens in the brain (SF-017).
Clean-room, original code. Builds on SF-008 BrainSessionManager
(raise_mode_via_gate is reused, not duplicated), SF-009 Gatekeeper
(mode raises are /decide matters), SF-013 PlannerLoop plan objects
(dry-run plans are documents over these steps), SF-016 targeting
(a Background token's named target is the target a command must
resolve to).

The four modes are side-effect promises, named identically in CLI,
configuration and protocol: `dry-run` (the default, never Drive),
`guide`, `background`, `drive`. (The Game profile of Ruling 2 joins
this family in a later wave and extends this machinery.)

Capability tokens: each session receives exactly one token scoped to
its mode.
  - dry-run / guide: NO input capability at all. The client constructs
    no actuator object for these sessions (verified by client
    instrumentation in the tests), and an input command emitted by a
    planner bug is a REJECTION, never input.
  - background: names exactly one target; only semantic or boxed
    actuators may be constructed. A token presented for any other
    target is refused by the client.
  - drive: names the seat actuator.
Tokens are opaque session-bound records; they carry no network
address and no secret. Config values (plan TTL) come only from
file/env via snowfall.config (no hardcoded addresses anywhere).

Dry-run plans are numbered DOCUMENTS over SF-013 plan steps: each
step carries number, target, action, expected result and a per-step
sensitivity flag. The user may edit a step or drop it. Approving a
plan approves the document ONLY: it executes zero steps and raises
no mode. A plan expires after ten minutes (configurable TTL, default
600 s) or on material window change, keyed by plan identifier plus a
screen-state hash; an expired or materially-changed plan is invalid
for any later hand-off.

Mode changes: lowering is always free, succeeds immediately and
takes effect on the next step. Raising requires explicit user
confirmation NAMING the new mode, decided through Hugr Gate
(SF-008 raise_mode_via_gate / SF-009 Gatekeeper.decide_mode_raise);
with no gate bound, or no valid confirmation, a raise fails closed
and the mode is unchanged.

Session indicator: a non-dismissable pill naming the current mode
(and the target, for Background) for as long as an acting mode runs.
dismiss() never hides it while the session is alive; it disappears
only at teardown.
"""
from __future__ import annotations
import hashlib, json, time, uuid
from dataclasses import dataclass, field

MODES = ("dry-run", "guide", "background", "drive", "game")
MODE_RANK = {"dry-run": 0, "guide": 1, "background": 2, "drive": 3, "game": 4}
ACTING_MODES = ("background", "drive", "game")
NO_INPUT_MODES = ("dry-run", "guide")
DEFAULT_PLAN_TTL_S = 600.0
SEMANTIC_ACTUATOR = "semantic"
BOXED_ACTUATOR = "boxed"
SEAT_ACTUATOR = "seat"
BACKGROUND_ACTUATOR_KINDS = (SEMANTIC_ACTUATOR, BOXED_ACTUATOR)
INPUT_VERBS = frozenset(("move", "click", "drag", "scroll", "key", "type", "activate"))
SENSITIVE_VERBS = frozenset(("type",))
# SF-033: per-step sensitivity FLAG categories (SPEC 4.2). A step carries
# at most one flag: the most consequential class its action names.
SENSITIVITY_FLAGS = ("send", "pay", "delete", "publish", "credential")
_SENS_WORDS = (
    ("credential", ("password", "credential", "passphrase", "secret", "api_key", "apikey", "api-key")),
    ("pay", ("pay", "payment", "purchase", "buy", "checkout", "check-out", "amount=", "price", "charge")),
    ("delete", ("delete", "remove", "erase", "trash", "destroy")),
    ("publish", ("publish", "post", "share", "upload")),
    ("send", ("send", "submit", "reply", "forward", "email", "mail")),
)
def classify_sensitivity(text="", verb=""):
    """-> one of SENSITIVITY_FLAGS or '' (no flag). Deterministic word
    match over the action text, most consequential class first."""
    raw = str(verb or "") + " " + str(text or "")
    blob = raw.lower()
    words = set()
    for tok in "".join(c if (c.isalnum() or c in "_=") else " " for c in raw).split():
        for part in tok.split("="):
            cur = ""  # CamelCase element names split too (SendButton -> send)
            for ch in part:
                if ch.isupper() and cur: words.add(cur.lower()); cur = ch
                else: cur += ch
            if cur: words.add(cur.lower())
    for flag, keys in _SENS_WORDS:
        for k in keys:
            if k in words or ("=" in k and k in blob): return flag
    return ""
HANDOFF_WHY = {
    "plan_expired": "the plan is older than its time limit (mode_plan_ttl_s) and plans are only valid against the moment they were made",
    "material_window_change": "the target window changed materially since the plan was made (its screen-state hash no longer matches), so the plan no longer describes the screen",
    "plan_not_approved": "the plan document was never approved; approving a plan approves the document only, and an unapproved document cannot be handed off",
}

def mode_rank(mode):
    return MODE_RANK.get(str(mode or "").strip().lower(), -1)

def is_valid_mode(mode):
    return str(mode or "").strip().lower() in MODE_RANK

def screen_state_hash(screen_state) -> str:
    """Hash of the material screen/window state a plan was made on."""
    blob = json.dumps(screen_state or {}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()

# ---------------------------------------------------------------- tokens
@dataclass
class CapabilityToken:
    session_id: str; mode: str; target: str = ""
    actuator_kind: str = ""  # '' = none | semantic | boxed | seat
    input_profile: str = ""  # '' = none | standard (drive) | game (Ruling 2)
    token_id: str = field(default_factory=lambda: "tok-" + uuid.uuid4().hex[:12])
    revoked: bool = False
    @property
    def has_input_capability(self): return bool(self.actuator_kind) and not self.revoked
    def allows_actuator(self, kind):
        if self.revoked or not kind: return False
        if self.mode in NO_INPUT_MODES: return False
        if self.mode == "background": return kind in BACKGROUND_ACTUATOR_KINDS
        if self.mode in ("drive", "game"): return kind == SEAT_ACTUATOR
        return False
    def check_target(self, target):
        """(ok, reason). Background tokens bind exactly one target."""
        if self.revoked: return False, "token_revoked"
        if self.mode in NO_INPUT_MODES: return False, f"mode_{self.mode}_holds_no_input_capability"
        if self.mode == "background":
            if not target or str(target) != self.target: return False, "background_target_mismatch"
            return True, ""
        return True, ""
    def to_record(self):
        return {"token_id": self.token_id, "session_id": self.session_id, "mode": self.mode,
                "target": self.target, "actuator_kind": self.actuator_kind, "input_profile": self.input_profile, "revoked": self.revoked,
                "has_input_capability": self.has_input_capability}

def issue_token(session_id, mode, target="") -> CapabilityToken:
    m = str(mode or "").strip().lower()
    if m not in MODE_RANK: raise ValueError(f"unknown SnowFall mode: {mode!r}")
    if m in NO_INPUT_MODES: return CapabilityToken(str(session_id), m, "", "")
    if m == "background":
        if not str(target or "").strip(): raise ValueError("background mode requires exactly one named target")
        return CapabilityToken(str(session_id), m, str(target), BOXED_ACTUATOR)
    if m == "game": return CapabilityToken(str(session_id), m, "", SEAT_ACTUATOR, "game")
    return CapabilityToken(str(session_id), m, "", SEAT_ACTUATOR, "standard")

# ---------------------------------------------------------------- client
class _Actuator:
    """Client actuator handle. Real OS injection is Wave 4 (SF-021);
    this records intended input honestly, like SF-006's recorder."""
    def __init__(self, kind, target="", input_profile=""):
        self.kind = kind; self.target = target; self.input_profile = input_profile; self.events = []
    def post(self, verb, target, detail=""):
        ev = {"verb": verb, "target": target, "actuator": self.kind, "detail": detail}
        self.events.append(ev); return ev

class ClientSession:
    """The client side of a mode session. `instrumentation` is a list
    the client appends the kind of every actuator it CONSTRUCTS to;
    tests read it to prove dry-run/guide construct none."""
    def __init__(self, token: CapabilityToken, instrumentation=None):
        self.token = token
        self.instrumentation = instrumentation if instrumentation is not None else []
        self.actuator = None; self.torn_down = False; self.rejections = []
        self._construct_for_token()
    def _construct_for_token(self):
        self.actuator = None
        if self.token.revoked or self.token.mode in NO_INPUT_MODES: return
        kind = self.token.actuator_kind
        act = _Actuator(kind, self.token.target if self.token.mode == "background" else "", getattr(self.token, "input_profile", ""))
        self.instrumentation.append(kind); self.actuator = act
    def set_token(self, token: CapabilityToken):
        self.token = token; self._construct_for_token()
    def dispatch_input(self, verb, target="", detail=""):
        v = str(verb or "").strip().lower()
        if self.torn_down:
            return self._reject(v, target, "session_torn_down")
        if v not in INPUT_VERBS:
            return {"status": "ok", "executed": False, "verb": v, "via": "none", "reason": "non_input_verb"}
        if self.actuator is None:
            return self._reject(v, target, f"mode_{self.token.mode}_holds_no_input_capability")
        ok, reason = self.token.check_target(target)
        if not ok: return self._reject(v, target, reason)
        ev = self.actuator.post(v, target, detail)
        return {"status": "ok", "executed": True, "verb": v, "via": self.actuator.kind, "event": ev}
    def _reject(self, verb, target, reason):
        rec = {"status": "rejected", "executed": False, "verb": verb, "target": target, "reason": reason}
        self.rejections.append(rec); return rec
    def teardown(self):
        self.torn_down = True; self.actuator = None

# ---------------------------------------------------------------- indicator
class SessionIndicator:
    """Non-dismissable mode pill. Visible while the session is alive
    (an acting mode in particular); dismiss() is refused until
    teardown, which is the only way it disappears."""
    def __init__(self):
        self.visible = False; self.mode = ""; self.target = ""; self.text = ""; self.dismiss_attempts = 0
    def show(self, mode, target=""):
        self.mode = str(mode); self.target = str(target or "") if str(mode) == "background" else ""
        self.text = f"SnowFall: {self.mode}" + (f" - {self.target}" if self.target else "")
        self.visible = True; return self
    def update(self, mode, target=""): return self.show(mode, target)
    def dismiss(self):
        self.dismiss_attempts += 1; return False  # non-dismissable while alive
    def teardown(self):
        self.visible = False; self.text = ""
    def to_record(self):
        return {"visible": self.visible, "mode": self.mode, "target": self.target, "text": self.text}

# ---------------------------------------------------------------- dry-run plan document
@dataclass
class PlanDocumentStep:
    number: int; target: str = ""; action: str = ""; verb: str = ""
    expected: str = ""; sensitive: bool = False; dropped: bool = False
    sensitivity: str = ""  # SF-033: '' or one of SENSITIVITY_FLAGS
    def to_record(self):
        return {"number": self.number, "target": self.target, "action": self.action, "verb": self.verb,
                "expected": self.expected, "sensitive": self.sensitive, "sensitivity": self.sensitivity, "dropped": self.dropped}

class DryRunPlanDocument:
    """A numbered, editable plan document (over SF-013 plan steps).
    Approval approves the document only. Expiry: TTL or material
    window change (screen-state hash mismatch)."""
    def __init__(self, steps, plan_id="", screen_hash="", ttl_s=DEFAULT_PLAN_TTL_S, clock=None, task_id=""):
        self.plan_id = str(plan_id or ("plan-doc-" + uuid.uuid4().hex[:12]))
        self.task_id = str(task_id or "")
        self.screen_hash = str(screen_hash or "")
        self.ttl_s = float(ttl_s) if ttl_s else DEFAULT_PLAN_TTL_S
        self._clock = clock or time.monotonic
        self.created_mono = float(self._clock())
        self.steps = []
        for i, s in enumerate(steps or [], start=1):
            if isinstance(s, PlanDocumentStep):
                s.number = i; self.steps.append(s)
            elif isinstance(s, dict):
                _act = str(s.get("action", "")); _verb = str(s.get("verb", ""))
                _sens = str(s.get("sensitivity", "") or "") or classify_sensitivity(_act, _verb)
                if _sens not in SENSITIVITY_FLAGS: _sens = ""
                self.steps.append(PlanDocumentStep(number=i, target=str(s.get("target", "")), action=_act, verb=_verb, expected=str(s.get("expected", "")), sensitive=bool(s.get("sensitive", False)) or bool(_sens), sensitivity=_sens, dropped=bool(s.get("dropped", False))))
            else:  # an SF-013 PlanStep
                verb = str(getattr(s, "verb", "") or "")
                risk = str(getattr(s, "risk", "low") or "low")
                _cmd = str(getattr(s, "command_line", "") or "")
                _sens = classify_sensitivity(_cmd + " " + str(getattr(s, "args", "") or ""), verb)
                self.steps.append(PlanDocumentStep(number=i, target=str(getattr(s, "target_window", "") or ""), action=_cmd, verb=verb, expected=str(getattr(s, "expected", "") or ""), sensitive=(risk != "low" or verb in SENSITIVE_VERBS or bool(_sens)), sensitivity=_sens))
        self.approved = False; self.approval = None
    @classmethod
    def from_sf013_plan(cls, plan, screen_hash="", ttl_s=DEFAULT_PLAN_TTL_S, clock=None):
        return cls(list(getattr(plan, "steps", []) or []), plan_id=str(getattr(plan, "plan_id", "") or ""), screen_hash=screen_hash, ttl_s=ttl_s, clock=clock, task_id=str(getattr(plan, "task_id", "") or ""))
    # -- editing --
    def _step(self, number):
        for s in self.steps:
            if s.number == int(number): return s
        raise KeyError(f"no plan step numbered {number}")
    def edit_step(self, number, action=None, expected=None, target=None, sensitive=None, sensitivity=None):
        s = self._step(number)
        if action is not None: s.action = str(action); s.verb = str(action).strip().split(None, 1)[0].lower() if str(action).strip() else s.verb
        if expected is not None: s.expected = str(expected)
        if target is not None: s.target = str(target)
        if sensitive is not None: s.sensitive = bool(sensitive)
        if sensitivity is not None:
            if str(sensitivity) not in SENSITIVITY_FLAGS + ("",): raise ValueError(f"unknown sensitivity flag: {sensitivity!r}")
            s.sensitivity = str(sensitivity); s.sensitive = bool(s.sensitive or s.sensitivity)
        self.approved = False; self.approval = None  # editing voids a prior approval of the old document
        return s
    def drop_step(self, number):
        s = self._step(number); s.dropped = True
        self.approved = False; self.approval = None
        return s
    def active_steps(self): return [s for s in self.steps if not s.dropped]
    # -- validity / expiry --
    def age_s(self, now=None): return float(self._clock() if now is None else now) - self.created_mono
    def is_expired(self, now=None): return self.age_s(now) > self.ttl_s
    def validity(self, now=None, current_screen_hash=None):
        if self.is_expired(now): return False, "plan_expired"
        if current_screen_hash is not None and str(current_screen_hash) != self.screen_hash: return False, "material_window_change"
        return True, ""
    def is_valid(self, now=None, current_screen_hash=None): return self.validity(now, current_screen_hash)[0]
    # -- approval: the document only --
    def approve(self, by="user", now=None, current_screen_hash=None):
        ok, reason = self.validity(now, current_screen_hash)
        if not ok: return {"approved": False, "executed_steps": 0, "reason": reason, "plan_id": self.plan_id}
        self.approved = True
        self.approval = {"by": str(by), "plan_id": self.plan_id, "screen_hash": self.screen_hash, "steps": len(self.active_steps())}
        return {"approved": True, "executed_steps": 0, "executes": False, "raises_mode": False, "plan_id": self.plan_id, "approval": dict(self.approval)}
    def validate_handoff(self, now=None, current_screen_hash=None):
        """A later hand-off is refused for an expired/changed plan,
        and for a plan that was never approved as a document."""
        ok, reason = self.validity(now, current_screen_hash)
        if not ok: return False, reason
        if not self.approved: return False, "plan_not_approved"
        return True, ""
    def handoff_refusal(self, now=None, current_screen_hash=None):
        """SF-033: hand-off attempt as a record. Refusal states WHY in
        plain words; a valid hand-off transfers the DOCUMENT only -
        it executes nothing and raises no mode (acting on it is a
        separate gate-judged session, SPEC 5.2)."""
        ok, reason = self.validate_handoff(now, current_screen_hash)
        if not ok:
            return {"handed_off": False, "executed_steps": 0, "executes": False, "plan_id": self.plan_id,
                    "reason": reason, "why": HANDOFF_WHY.get(reason, reason)}
        return {"handed_off": True, "executed_steps": 0, "executes": False, "raises_mode": False, "plan_id": self.plan_id,
                "document": self.to_record(), "steps": [s.to_record() for s in self.active_steps()]}
    def to_record(self):
        return {"plan_id": self.plan_id, "task_id": self.task_id, "screen_hash": self.screen_hash, "ttl_s": self.ttl_s, "approved": self.approved, "steps": [s.to_record() for s in self.steps]}

# ---------------------------------------------------------------- mode session / controller
def _confirmation_names(confirmation, new_mode):
    """Explicit user confirmation must NAME the new mode."""
    if confirmation is None: return False
    if isinstance(confirmation, str): return confirmation.strip().lower() == str(new_mode).strip().lower()
    if isinstance(confirmation, dict):
        named = confirmation.get("confirmed_mode") or confirmation.get("named_mode") or confirmation.get("mode") or confirmation.get("new_mode") or ""
        explicit = confirmation.get("explicit", True)
        return bool(explicit) and str(named).strip().lower() == str(new_mode).strip().lower()
    return False

class ModeSession:
    """One session's mode, token, client, indicator and plans."""
    def __init__(self, session_id="", mode="dry-run", target="", config=None, session_manager=None, gatekeeper=None, clock=None):
        self.session_id = str(session_id or ("sess-" + uuid.uuid4().hex[:12]))
        self.config = config; self.session_manager = session_manager
        self.gatekeeper = gatekeeper if gatekeeper is not None else (getattr(session_manager, "gate", None) if session_manager is not None else None)
        self._clock = clock or time.monotonic
        ttl = getattr(config, "mode_plan_ttl_s", None) if config is not None else None
        self.plan_ttl_s = float(ttl) if ttl else DEFAULT_PLAN_TTL_S
        self.instrumentation = []; self.executed = []; self.plans = {}
        self.mode = str(mode or "dry-run").strip().lower()
        if self.mode not in MODE_RANK: raise ValueError(f"unknown SnowFall mode: {mode!r}")
        self.target = str(target or "")
        self.token = issue_token(self.session_id, self.mode, self.target)
        self.client = ClientSession(self.token, self.instrumentation)
        self.indicator = SessionIndicator().show(self.mode, self.target)
        self.torn_down = False
    # -- plans --
    def make_plan_document(self, steps, screen_state=None, screen_hash=None):
        h = str(screen_hash) if screen_hash is not None else screen_state_hash(screen_state)
        doc = DryRunPlanDocument(steps, screen_hash=h, ttl_s=self.plan_ttl_s, clock=self._clock)
        self.plans[doc.plan_id] = doc; return doc
    def plan_from_sf013(self, plan, screen_state=None, screen_hash=None):
        h = str(screen_hash) if screen_hash is not None else screen_state_hash(screen_state)
        doc = DryRunPlanDocument.from_sf013_plan(plan, screen_hash=h, ttl_s=self.plan_ttl_s, clock=self._clock)
        self.plans[doc.plan_id] = doc; return doc
    # -- dispatch: the next step honours the CURRENT mode/token --
    def dispatch_input(self, verb, target="", detail=""):
        res = self.client.dispatch_input(verb, target, detail)
        if res.get("executed"): self.executed.append(res)
        return res
    # -- mode changes --
    def _apply_mode(self, new_mode, target=None):
        old = self.mode; self.mode = new_mode
        if target is not None: self.target = str(target or "")
        if self.token is not None: self.token.revoked = True
        self.token = issue_token(self.session_id, new_mode, self.target)
        self.client.set_token(self.token)
        self.indicator.update(new_mode, self.target)
        if self.session_manager is not None:
            try: self.session_manager.set_mode(new_mode)
            except Exception: pass
        return old
    def lower_mode(self, new_mode, target=None):
        """Always free: no confirmation, no gate. Immediate."""
        m = str(new_mode or "").strip().lower()
        if m not in MODE_RANK: return False
        if mode_rank(m) >= mode_rank(self.mode): return False
        self._apply_mode(m, target); return True
    def set_mode_free(self, new_mode, target=None):
        """Same-or-lower changes are free; raises go through raise_mode."""
        m = str(new_mode or "").strip().lower()
        if m not in MODE_RANK: return False
        if mode_rank(m) <= mode_rank(self.mode):
            if m != self.mode: self._apply_mode(m, target)
            return True
        return False
    def raise_mode(self, new_mode, confirmation=None, target=None):
        m = str(new_mode or "").strip().lower()
        if m not in MODE_RANK: return False, "unknown_mode"
        if mode_rank(m) <= mode_rank(self.mode): return False, "not_a_raise"
        if m == "background" and not str(target if target is not None else self.target or "").strip(): return False, "background_requires_named_target"
        if not _confirmation_names(confirmation, m): return False, "explicit_confirmation_naming_new_mode_required"
        # Decided through Hugr Gate: reuse SF-008's session binding when present.
        ok = False; verdict = None
        if self.session_manager is not None and getattr(self.session_manager, "gate", None) is not None:
            # SF-008 raise_mode_via_gate sets the manager's mode itself on allow.
            before = getattr(self.session_manager, "mode", self.mode)
            ok = bool(self.session_manager.raise_mode_via_gate(m))
            if not ok and self.gatekeeper is not None:
                ok, verdict = self._gate_confirm_path(m)
            if ok:
                # manager already set_mode'd; apply locally without re-setting redundantly harming state
                old = self.mode; self.mode = m
                if target is not None: self.target = str(target or "")
                if self.token is not None: self.token.revoked = True
                self.token = issue_token(self.session_id, m, self.target); self.client.set_token(self.token); self.indicator.update(m, self.target)
                return True, "gate_allow"
            return False, "gate_did_not_allow"
        if self.gatekeeper is None: return False, "gate_unreachable_fail_closed"
        ok, verdict = self._gate_decide(m)
        if not ok: return False, "gate_did_not_allow"
        self._apply_mode(m, target); return True, "gate_allow"
    def _gate_decide(self, m):
        gk = self.gatekeeper
        try: ok, verdict = gk.decide_mode_raise(session_id=self.session_id, current_mode=self.mode, requested_mode=m)
        except Exception: return False, None
        if ok: return True, verdict
        if verdict is not None and str(getattr(verdict, "verdict", "")) == "confirm":
            # The user's explicit confirmation naming the mode approves the gate's pending decision.
            cid = f"decide-mode_raise-{self.mode}-{m}"
            try:
                if gk.approve_pending_decision(cid): return True, verdict
            except Exception: pass
        return False, verdict
    def _gate_confirm_path(self, m): return self._gate_decide(m)
    # -- teardown --
    def teardown(self):
        self.torn_down = True
        if self.token is not None: self.token.revoked = True
        self.client.teardown(); self.indicator.teardown()
    def to_record(self):
        return {"session_id": self.session_id, "mode": self.mode, "target": self.target,
                "token": self.token.to_record() if self.token else None,
                "indicator": self.indicator.to_record(), "torn_down": self.torn_down,
                "executed": len(self.executed)}
