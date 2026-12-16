"""Challenges and puzzles: the solving faculty (SF-075).
Clean-room, original code. Claim C-206 (docs/ROADMAP.md).
- CHALLENGES ARE PERCEPTION-AND-MOTOR PROBLEMS. A captcha or
  kin puzzle is classified by kind - image_selection,
  distorted_text, slider, checkbox, logic_pattern - from what
  the house eyes report (OCR text C-186, visual elements
  C-187), and solved by the house hands (precision mouse
  C-199, typing): select the matching tiles, read and type
  the distorted text, drag the slider, tick the checkbox,
  work the pattern. No separate solver service, no answer
  database, no third-party solving farm.
- GRADED BY THE DOOR OPENING. An attempt counts as solved
  only when the post-action observation says the door
  actually opened (the challenge cleared / the page
  advanced). Actions taken with a closed door are a failed
  attempt, recorded as failed - never rounded up to success.
- EVERY ATTEMPT IS JOURNALED, AND PER-KIND SOLVE RATES ARE
  KEPT IN THE ATLAS BOOK. Each attempt (kind, actions taken,
  door outcome, duration class) is journaled here and to any
  supplied journal; SolveRateBook keeps attempts/solved per
  kind so the Atlas carries measured per-kind rates, not
  impressions. Rates with no attempts report None (unknown),
  never a fabricated number.
- ATTESTATION ESCALATES, NEVER FAKED. A challenge that
  demands human attestation (a "prove you are human"
  attestation step, a signed human assertion, a kind the
  percept itself flags attestation_required) is escalated
  to the human untouched: no actions are taken, no box is
  ticked on the human's behalf, no attestation is simulated.
  Escalation is a first-class outcome, not a failure.
- GATE-JUDGED BEFORE ANY HAND MOVES. Every solve is proposed
  to Hugr Gate (SF-009) as verb solve_challenge with a
  payload of kind + target only. Deny, escalate and gate-
  unreachable fail closed with no action taken; a confirm
  verdict spends its single-use approval through
  confirm_and_solve(). Ruling 1: the Gate decides.
- HONEST LIMITS: eyes/hands here are fixture bindings of the
  C-186/C-187/C-199 faculties and the door is a fixture
  observer; no live captcha, live site or live seat was
  driven, live_proven=False in every report.
"""
from __future__ import annotations
import re, time
from dataclasses import dataclass, field as dc_field

KINDS = ("image_selection", "distorted_text", "slider", "checkbox", "logic_pattern")

class ChallengeRefused(Exception):
    """A challenge operation refused by discipline (fail closed)."""

@dataclass
class ChallengeConfig:
    enabled: bool = True; require_gate: bool = True
    max_attempts: int = 2; min_confidence: float = 0.5
    escalate_on_attestation: bool = True
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, ChallengeConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "challenges_enabled", True)),
            require_gate=bool(getattr(cfg, "challenges_require_gate", True)),
            max_attempts=int(getattr(cfg, "challenges_max_attempts", 2)),
            min_confidence=float(getattr(cfg, "challenges_min_confidence", 0.5)),
            escalate_on_attestation=bool(getattr(cfg, "challenges_escalate_on_attestation", True)))

@dataclass
class Element:
    element_id: str = ""; role: str = ""; label: str = ""
    confidence: float = 1.0; value: object = None
    def to_dict(self):
        return {"element_id": str(self.element_id), "role": str(self.role),
            "label": str(self.label), "confidence": float(self.confidence), "value": self.value}

@dataclass
class ChallengePercept:
    """What the house eyes report about one challenge."""
    kind_hint: str = ""; prompt: str = ""; elements: list = dc_field(default_factory=list)
    ocr_text: str = ""; target_concept: str = ""; slider_target: object = None
    sequence: list = dc_field(default_factory=list); options: list = dc_field(default_factory=list)
    attestation_required: bool = False; site: str = ""; app: str = ""
    def els(self):
        return [e if isinstance(e, Element) else Element(**e) for e in (self.elements or [])]

def classify(percept):
    """Deterministic classification from the percept's own
    evidence. Returns (kind, confidence, reasons). An
    attestation demand outranks every solving kind."""
    if isinstance(percept, dict): percept = ChallengePercept(**percept)
    if percept.attestation_required or str(percept.kind_hint).strip().lower() == "attestation":
        return ("attestation", 1.0, ("percept demands human attestation",))
    hint = str(percept.kind_hint or "").strip().lower()
    if hint in KINDS: return (hint, 0.95, (f"kind hint {hint!r}",))
    els = percept.els(); roles = [e.role.strip().lower() for e in els]
    prompt = str(percept.prompt or "").lower()
    if "checkbox" in roles or "i'm not a robot" in prompt or "i am not a robot" in prompt:
        return ("checkbox", 0.9, ("checkbox control present",))
    if "slider" in roles or percept.slider_target is not None:
        return ("slider", 0.9, ("slider control present",))
    if percept.sequence or (percept.options and ("next" in prompt or "pattern" in prompt or "sequence" in prompt)):
        return ("logic_pattern", 0.85, ("sequence/pattern material present",))
    tiles = [e for e in els if e.role.strip().lower() in ("tile", "image", "cell")]
    if tiles and (percept.target_concept or "select" in prompt):
        return ("image_selection", 0.85, (f"{len(tiles)} selectable image tiles",))
    if percept.ocr_text and any(e.role.strip().lower() in ("textbox", "input", "entry") for e in els):
        return ("distorted_text", 0.8, ("OCR text plus an answer input",))
    return ("unknown", 0.0, ("no kind's evidence present",))

class SolveRateBook:
    """The Atlas book of per-kind solve rates (measured)."""
    def __init__(self): self._rows = {}
    def record(self, kind, solved):
        row = self._rows.setdefault(str(kind), {"attempts": 0, "solved": 0})
        row["attempts"] += 1; row["solved"] += 1 if solved else 0
    def rate(self, kind):
        row = self._rows.get(str(kind))
        if not row or not row["attempts"]: return None
        return row["solved"] / row["attempts"]
    def to_dict(self):
        return {k: {"attempts": v["attempts"], "solved": v["solved"],
            "rate": (v["solved"] / v["attempts"] if v["attempts"] else None)}
            for k, v in sorted(self._rows.items())}

class FixtureEyes:
    """The house eyes, fixture binding: OCR (C-186) and visual
    elements (C-187) supplied as a percept; matching is by the
    elements' own labels and confidences."""
    def __init__(self, percept): self.percept = percept if isinstance(percept, ChallengePercept) else ChallengePercept(**percept)
    def matching_tiles(self, concept, min_confidence):
        c = str(concept or "").strip().lower()
        return [e for e in self.percept.els() if e.role.strip().lower() in ("tile", "image", "cell")
            and c and c in str(e.label).strip().lower() and float(e.confidence) >= min_confidence]
    def read_text(self): return str(self.percept.ocr_text or "").strip()

class FixtureHands:
    """The house hands, fixture binding: every action recorded
    in order (click / type / drag) - the motor trace of a solve."""
    def __init__(self): self.actions = []
    def click(self, element_id): self.actions.append({"action": "click", "target": str(element_id)}); return True
    def type_text(self, element_id, text): self.actions.append({"action": "type", "target": str(element_id), "text_len": len(str(text))}); return True
    def drag(self, element_id, to_value): self.actions.append({"action": "drag", "target": str(element_id), "to": to_value}); return True

class FixtureDoor:
    """The door observer: solved is graded ONLY by this opening."""
    def __init__(self, opens_after=1): self.opens_after = int(opens_after); self.checks = 0
    def door_open(self):
        self.checks += 1; return self.checks >= self.opens_after

def _next_in_sequence(seq):
    """Work a numeric pattern openly: arithmetic or geometric
    progression, else None (unworked - never guessed)."""
    nums = []
    for v in seq or []:
        try: nums.append(float(v))
        except (TypeError, ValueError): return None
    if len(nums) < 3: return None
    diffs = [b - a for a, b in zip(nums, nums[1:])]
    if all(abs(d - diffs[0]) < 1e-9 for d in diffs):
        nxt = nums[-1] + diffs[0]; return int(nxt) if float(nxt).is_integer() else nxt
    if nums[0] != 0:
        ratios = [b / a for a, b in zip(nums, nums[1:]) if a != 0]
        if len(ratios) == len(diffs) and all(abs(r - ratios[0]) < 1e-9 for r in ratios):
            nxt = nums[-1] * ratios[0]; return int(nxt) if float(nxt).is_integer() else nxt
    return None

@dataclass
class SolveReport:
    command_id: str = ""; kind: str = ""; status: str = ""; reason: str = ""
    attempts: int = 0; actions: tuple = (); door_open: bool = False
    classification_confidence: float = 0.0; final_class: str = "navigate"; live_proven: bool = False
    def to_dict(self):
        return {"command_id": self.command_id, "kind": self.kind, "status": self.status,
            "reason": self.reason, "attempts": int(self.attempts), "actions": [dict(a) for a in self.actions],
            "door_open": bool(self.door_open), "classification_confidence": float(self.classification_confidence),
            "final_class": self.final_class, "live_proven": False}

class ChallengeSolver:
    """Gate-first challenge solving with the house eyes/hands."""
    _counter = 0
    def __init__(self, gatekeeper=None, config=None, journal=None, rate_book=None):
        self.config = ChallengeConfig.from_config(config)
        self.gatekeeper = gatekeeper; self.journal = journal
        self.rates = rate_book if rate_book is not None else SolveRateBook()
        self.log = []; self._pending = {}
    def _record(self, kind, detail):
        self.log.append({"kind": kind, "detail": detail})
        if self.journal is not None:
            try: self.journal.log(kind, detail)
            except TypeError: self.journal.log(kind, detail, "")
            except Exception: pass
    def _next_id(self):
        type(self)._counter += 1; return f"challenge-{type(self)._counter}"
    # -- one attempt: act with eyes/hands, grade by the door --
    def _attempt(self, percept, kind, eyes, hands, door):
        els = percept.els()
        if kind == "image_selection":
            tiles = eyes.matching_tiles(percept.target_concept, self.config.min_confidence)
            if not tiles: return ("unresolved", "no tile matched the target concept at the confidence floor")
            for t in tiles: hands.click(t.element_id)
            for e in els:
                if e.role.strip().lower() in ("button", "verify"): hands.click(e.element_id); break
        elif kind == "distorted_text":
            text = eyes.read_text()
            box = next((e for e in els if e.role.strip().lower() in ("textbox", "input", "entry")), None)
            if not text or box is None: return ("unresolved", "OCR text or answer input missing")
            hands.type_text(box.element_id, re.sub(r"\s+", "", text))
        elif kind == "slider":
            s = next((e for e in els if e.role.strip().lower() == "slider"), None)
            if s is None or percept.slider_target is None: return ("unresolved", "slider or its target position missing")
            hands.drag(s.element_id, percept.slider_target)
        elif kind == "checkbox":
            box = next((e for e in els if e.role.strip().lower() == "checkbox"), None)
            if box is None: return ("unresolved", "checkbox control missing")
            hands.click(box.element_id)
        elif kind == "logic_pattern":
            nxt = _next_in_sequence(percept.sequence)
            if nxt is None: return ("unresolved", "pattern not worked - no guess made")
            opt = next((o for o in (percept.options or []) if str(o).strip() == str(nxt)), None)
            if opt is None: return ("unresolved", f"worked next value {nxt!r} is not among the options")
            target = next((e for e in els if str(e.label).strip() == str(opt)), None)
            hands.click(target.element_id if target is not None else f"option:{opt}")
        else:
            return ("unresolved", f"no solver for kind {kind!r}")
        return ("solved" if door.door_open() else "failed", "" if door.door_open() else "actions taken but the door stayed closed")
    def _run_attempts(self, percept, kind, eyes, hands, door):
        attempts = 0; status, reason = "failed", ""
        while attempts < max(1, int(self.config.max_attempts)):
            attempts += 1
            before = len(hands.actions)
            status, reason = self._attempt(percept, kind, eyes, hands, door)
            opened = status == "solved"
            self.rates.record(kind, opened)
            self._record("challenge_attempt", f"kind={kind} attempt={attempts} status={status} actions={len(hands.actions) - before} door_open={opened}")
            if status in ("solved", "unresolved"): break
        return status, reason, attempts, tuple(hands.actions), status == "solved"
    # -- the gate-judged solve --
    def solve(self, percept, eyes=None, hands=None, door=None, source="planner", command_id=""):
        if not self.config.enabled: raise ChallengeRefused("challenge solving disabled by config")
        if isinstance(percept, dict): percept = ChallengePercept(**percept)
        kind, conf, _reasons = classify(percept)
        cid = str(command_id or self._next_id())
        if kind == "attestation":
            if not self.config.escalate_on_attestation: raise ChallengeRefused("attestation escalation is disabled by config - attestation is never faked, so this challenge cannot proceed")
            self._record("challenge_escalated", f"{cid} kind=attestation escalated to the human; no actions taken, nothing faked")
            return SolveReport(cid, "attestation", "escalated", "challenge demands human attestation - escalated to the human, never faked", 0, (), False, conf)
        if kind == "unknown":
            self._record("challenge_unresolved", f"{cid} kind=unknown - classification found no kind's evidence")
            return SolveReport(cid, "unknown", "unresolved", "could not classify the challenge from the percept", 0, (), False, conf)
        if self.config.require_gate and self.gatekeeper is None:
            raise ChallengeRefused("no Hugr Gate keeper supplied - challenge solving is gate-judged or not at all")
        eyes = eyes if eyes is not None else FixtureEyes(percept)
        hands = hands if hands is not None else FixtureHands()
        door = door if door is not None else FixtureDoor()
        from snowfall.brain.gate import Proposal
        proposal = Proposal(command_id=cid, verb="solve_challenge", source=str(source or "planner"),
            target={"app": str(percept.app), "site": str(percept.site)},
            payload={"kind": kind, "site": str(percept.site), "attempts_allowed": int(self.config.max_attempts)},
            class_hint="navigate", target_window_identified=True)
        holder = {}
        def executor(_p):
            holder["out"] = self._run_attempts(percept, kind, eyes, hands, door); return {"kind": kind, "status": holder["out"][0]}
        try: res = self.gatekeeper.execute_with_gate(proposal, executor, mode="drive")
        except Exception as exc:
            self._record("challenge_failed", f"{cid} kind={kind} gate path failed: {type(exc).__name__}")
            return SolveReport(cid, kind, "failed", f"gate path failed: {type(exc).__name__}", 0, (), False, conf)
        status = str(res.get("status", ""))
        if status == "confirm_pending":
            self._pending[cid] = (proposal, percept, eyes, hands, door)
            self._record("challenge_confirm_pending", f"{cid} kind={kind} awaiting confirmation; no actions taken")
            return SolveReport(cid, kind, "confirm_pending", str(res.get("summary", "confirmation required")), 0, (), False, conf)
        if res.get("executed"):
            st, reason, attempts, actions, opened = holder.get("out") or ("failed", "", 0, (), False)
            self._record("challenge_done", f"{cid} kind={kind} status={st} attempts={attempts} door_open={opened}")
            return SolveReport(cid, kind, st, reason, attempts, actions, opened, conf)
        reason = str(res.get("reason") or status or "not executed")
        self._record("challenge_refused", f"{cid} kind={kind} {status}: {reason}; no actions taken")
        return SolveReport(cid, kind, status or "denied", reason, 0, (), False, conf)
    def confirm_and_solve(self, command_id):
        entry = self._pending.get(str(command_id))
        if entry is None: raise ChallengeRefused(f"no pending challenge solve for {command_id!r}")
        proposal, percept, eyes, hands, door = entry
        kind, conf, _r = classify(percept)
        holder = {}
        def executor(_p):
            holder["out"] = self._run_attempts(percept, kind, eyes, hands, door); return {"kind": kind, "status": holder["out"][0]}
        res = self.gatekeeper.confirm_and_execute(proposal, executor, mode="drive")
        if res.get("executed"):
            self._pending.pop(str(command_id), None)
            st, reason, attempts, actions, opened = holder.get("out") or ("failed", "", 0, (), False)
            return SolveReport(str(command_id), kind, st, reason, attempts, actions, opened, conf)
        return SolveReport(str(command_id), kind, str(res.get("status", "denied")), str(res.get("reason", "")), 0, (), False, conf)
    def rates_snapshot(self): return self.rates.to_dict()
    def state(self):
        return {"enabled": bool(self.config.enabled), "require_gate": bool(self.config.require_gate),
            "max_attempts": int(self.config.max_attempts), "pending": len(self._pending),
            "rates": self.rates.to_dict(), "log": len(self.log), "live_proven": False}
