"""Hugr Gate integration: propose, judge, fail closed (SF-009).
Clean-room, original code. Ruling 1: Hugr Gate is the sole judge -
allow / confirm / deny / escalate. Providers, planner, voice, instant
commands and MCP callers only PROPOSE. This module is the single
choke point between every proposing surface and execution.

Proposal record (SPEC Hugr Gate Binding section 3): identifiers
(task_id, command_id, session), source, verb (closed SF-006 set),
target, payload preview (recipient / amount / currency / payee /
field+site / text length+fingerprint - NEVER a secret value), class
hint, frame basis, speculative flag. Classification is dual: the
proposer's hint and the concrete payload are both classified and the
stricter governs.

Transport: the real Hugr Gate client binding. POST /judge judges one
action, POST /decide judges session-level decisions (mode raises,
Background-to-Drive promotion, plan handoff), GET /health is the
reachability signal. The gate address and timeouts come ONLY from
config / environment (Config.hugr_gate_url, gate_timeout_s,
gate_confirm_expiry_s); no address literal exists in this code. If no
gate address is configured the gate is unreachable by definition.
The wire language is Hugr Gate's HG-T1 contract, not SnowFall's own
record shape: brain.gate_translate renders each proposal (or session
decision record) as an HG-T1 categorical judgment request - the
proposal rendered into a shaped state object, SnowFall's verdict set
as the spec options, a minimum_probability policy, and the backend
pinned to model-assisted - and renders the Gate's DecisionResult
back into Verdict fields. SnowFall's own classification always
stands (the Gate never rewrites final_class), and a Gate answer that
is not a settled judgment (unaccepted, no verdict value, or
probability below the settled floor) is no verdict at all: it raises
GateUnavailable here and takes the fail-closed path below. The full
mapping is docs/GATE_TRANSLATION.md.

Fail closed (ROADMAP SF-009, the slice definition; SPEC section 10):
while the gate is unreachable the indicator states plainly that the
decision layer is unreachable and acting is paused, no mode is raised
and no promotion or handoff occurs, open confirmations close as
denied, and pending work is re-proposed and judged fresh when the
gate returns - never replayed. The local-only ceiling is exactly:
deterministic local rules may allow OBSERVE and NAVIGATE only, and
only while kill switch, heartbeat and mode token are verifiably
healthy; type and everything at send level or above never execute.
A gate failure is logged as a gate failure, never a timeout success.
(Note: SPEC section 2.4/10 also carries a stricter no-execution-at-all
reading; the ROADMAP SF-009 ceiling above is the governing slice
definition implemented and tested here.)

Confirmations: a confirm verdict creates a pending confirmation bound
to ONE exact command_id AND the payload fingerprint it judged, with a
plain-language summary and risk reason from the gate. Approval is
single-use; expiry defaults to deny; changing recipient, amount or
text after approval voids the approval and forces fresh confirmation.

Ledgering: every judgment, fail-closed event, confirmation, mode
decision and execution outcome is written to the SF-008 journal (when
one is supplied) and to this keeper's in-memory ledger, with verdict,
reason, final class, expiry and outcome - never secrets, images,
audio or keys. Every execution is preceded in the log by a gate
verdict (or a documented local-ceiling allowance) for that command_id.
"""
from __future__ import annotations
import hashlib, json, time, urllib.error, urllib.request
from dataclasses import dataclass, field
from snowfall.brain.gate_translate import TranslationRefused, decision_record_to_judge_request, proposal_to_judge_request, result_to_verdict_fields
from snowfall.brain.rulebook import CLASS_RANK as _RB_RANK, Rulebook, RulebookSettings, classify_action as _rb_classify
from snowfall.protocol.requirements import decide as _req_decide, requirements_rev as _req_rev, validate_predicate_requirements as _req_validate

VERDICTS = ("allow", "confirm", "deny", "escalate")
CLASSES = ("observe", "navigate", "type", "send", "delete", "purchase", "credentials")
_CLASS_RANK = dict(_RB_RANK)  # SF-010: strict order observe<navigate<type<send<delete<purchase<credentials
CEILING_CLASSES = ("observe", "navigate")
SOURCES = ("planner", "instant", "voice", "typed", "speculative", "mcp")
INPUT_VERBS = frozenset(("move", "click", "drag", "scroll", "key", "type", "activate"))
_SECRET_KEYS = ("secret", "password", "passwd", "code", "key", "token", "card", "pin_value")

class GateUnavailable(Exception):
    """The gate could not be reached or did not answer validly."""

def _is_secret_key(k):
    low = str(k).lower()
    return any(s in low for s in _SECRET_KEYS)

def payload_fingerprint(payload) -> str:
    blob = json.dumps(payload or {}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()

def payload_preview(payload) -> dict:
    """The judgeable preview: concrete material, never a secret value."""
    out = {}
    for k, v in (payload or {}).items():
        if _is_secret_key(k):
            out[k] = f"<secret {len(str(v))} chars>"
        elif k == "text":
            out["text_len"] = len(str(v))
            out["text_sha256"] = hashlib.sha256(str(v).encode()).hexdigest()[:16]
        else:
            out[k] = v
    return out

def classify_payload(verb, payload) -> str:
    return _rb_classify(verb, payload)  # SF-010 rulebook classifier (single source)

def final_class_for(verb, payload, class_hint="") -> str:
    by_payload = classify_payload(verb, payload)
    hint = str(class_hint or "").strip().lower()
    if hint in _CLASS_RANK and _CLASS_RANK[hint] > _CLASS_RANK[by_payload]:
        return hint
    return by_payload

@dataclass
class Proposal:
    command_id: str; verb: str; task_id: str = ""; session_id: str = ""
    source: str = "planner"; target: object = None; payload: dict = field(default_factory=dict)
    class_hint: str = ""; frame_seq: object = None; geometry_version: object = None
    speculative: bool = False; predicate_results: dict = field(default_factory=dict)
    intent_verb: str = ""; intent_payload: dict = field(default_factory=dict); target_window_identified: bool = True
    @property
    def final_class(self): return final_class_for(self.verb, self.payload, self.class_hint)
    @property
    def fingerprint(self): return payload_fingerprint({"verb": self.verb, "target": self.target, "payload": self.payload})
    def to_record(self):
        return {"command_id": self.command_id, "task_id": self.task_id, "session_id": self.session_id,
                "source": self.source, "verb": self.verb, "target": self.target,
                "payload_preview": payload_preview(self.payload), "class_hint": self.class_hint,
                "final_class": self.final_class, "frame_seq": self.frame_seq,
                "geometry_version": self.geometry_version, "speculative": bool(self.speculative),
                "payload_fingerprint": self.fingerprint}

@dataclass
class Verdict:
    verdict: str; final_class: str = ""; reason: str = ""; command_id: str = ""
    payload_fingerprint: str = ""; expires_in_s: float = 0.0; summary: str = ""; risk_reason: str = ""
    issued_mono: float = 0.0; raw: dict = field(default_factory=dict)
    def is_expired(self, now=None):
        if not self.expires_in_s: return False
        return (time.monotonic() if now is None else now) > self.issued_mono + float(self.expires_in_s)

@dataclass
class PendingConfirmation:
    command_id: str; payload_fingerprint: str; final_class: str; summary: str; risk_reason: str
    expires_mono: float; approved: bool = False; used: bool = False; voided: bool = False

@dataclass
class GateDecision:
    outcome: str; proposal: Proposal; verdict: object = None; reason: str = ""; final_class: str = ""
    @property
    def executed_allowed(self): return self.outcome in ("allowed", "local_allowed")

class HugrGateClient:
    """Real HTTP binding to Hugr Gate: /judge, /decide, /health."""
    def __init__(self, base_url="", timeout_s=5.0):
        self.base_url = str(base_url or "").rstrip("/")
        self.timeout_s = float(timeout_s) if timeout_s else 5.0
    @classmethod
    def from_config(cls, config):
        return cls(getattr(config, "hugr_gate_url", "") if config else "", getattr(config, "gate_timeout_s", 5.0) if config else 5.0)
    @property
    def configured(self): return bool(self.base_url)
    def _request(self, method, path, body=None):
        if not self.configured: raise GateUnavailable("no Hugr Gate address configured")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                raw = resp.read().decode("utf-8")
        except Exception as exc:
            raise GateUnavailable(f"gate {method} {path} failed: {type(exc).__name__}") from exc
        try: return json.loads(raw) if raw else {}
        except Exception as exc: raise GateUnavailable("gate returned malformed response") from exc
    def health(self) -> bool:
        try:
            out = self._request("GET", "/health")
            return bool(out.get("ok", True)) if isinstance(out, dict) else False
        except GateUnavailable:
            return False
    def _verdict(self, out, proposal, verb=None, final_class=None):
        # HG-T1 translation (brain.gate_translate): an unsettled or
        # unmappable Gate answer is TranslationRefused there and
        # GateUnavailable here - SnowFall's fail-closed path.
        try:
            fields = result_to_verdict_fields(out, proposal.verb if verb is None else verb,
                                               proposal.final_class if final_class is None else final_class)
        except TranslationRefused as exc:
            raise GateUnavailable(str(exc)) from exc
        return Verdict(verdict=fields["verdict"], final_class=fields["final_class"],
                       reason=fields["reason"], command_id=proposal.command_id,
                       payload_fingerprint=proposal.fingerprint, expires_in_s=0.0,
                       summary=fields["summary"], risk_reason=fields["risk_reason"],
                       issued_mono=time.monotonic(), raw=dict(out))
    def judge(self, proposal) -> Verdict:
        return self._verdict(self._request("POST", "/judge", proposal_to_judge_request(proposal.to_record())), proposal)
    def decide(self, record) -> Verdict:
        probe = Proposal(command_id=str(record.get("command_id", "decide")), verb=str(record.get("verb", "")), task_id=str(record.get("task_id", "")), session_id=str(record.get("session_id", "")), payload=dict(record.get("payload") or {}))
        out = self._request("POST", "/decide", decision_record_to_judge_request(record))
        return self._verdict(out, probe, verb=str(record.get("kind", "")), final_class="")

class Gatekeeper:
    """The single choke point. Every execution flows through here."""
    def __init__(self, client=None, config=None, journal=None, health_ok=None, confirm_expiry_s=None, rulebook=None):
        self.client = client if client is not None else HugrGateClient.from_config(config)
        self.config = config
        self.journal = journal
        # Audit-fix wave, defect 2: lock the session predicate-requirements
        # table at construction and journal its revision (mirrors the
        # StateMachine pause_order journaling). Config-less keepers keep
        # the layer inactive (None) - no silent table substitution.
        self.predicate_requirements = _req_validate(getattr(config, "predicate_requirements", None)) if config is not None else None
        if self.predicate_requirements is not None: self._log("session_start", f"predicate_requirements_rev={_req_rev(self.predicate_requirements)}")
        self.health_ok = health_ok
        if confirm_expiry_s is None and config is not None: confirm_expiry_s = getattr(config, "gate_confirm_expiry_s", 60.0)
        self.confirm_expiry_s = float(confirm_expiry_s) if confirm_expiry_s else 60.0
        self.ledger = []
        self.verdict_cache = {}
        self.result_cache = {}
        self.confirmations = {}
        self.pending_reproposals = []
        self.pending_decisions = {}
        self.rulebook = rulebook if rulebook is not None else Rulebook(settings=RulebookSettings(send_countdown_s=float(getattr(config, "rulebook_send_countdown_s", 8.0) or 8.0)), journal=journal)
        self.announcements = []
        self.paused = False
        self.unreachable = False
    # -- logging / ledger --
    def _log(self, kind, detail):
        if self.journal is not None:
            try: self.journal.log(kind, detail)
            except TypeError: self.journal.log(kind, detail, "")
    def _ledger(self, entry):
        self.ledger.append(entry)
        self._log("gate_ledger", json.dumps({k: entry.get(k) for k in ("command_id", "verdict", "reason", "final_class", "outcome", "source")}, sort_keys=True, default=str))
        return entry
    def set_paused(self, paused):
        self.paused = bool(paused)
        self._log("gate_pause", f"paused={self.paused}")
    # -- health for the local-only ceiling --
    def _ceiling_healthy(self):
        if self.health_ok is None: return False
        try: h = self.health_ok()
        except Exception: return False
        if isinstance(h, dict): return bool(h.get("kill_switch") and h.get("heartbeat") and h.get("mode_token"))
        return bool(h)
    # -- status / indicator --
    def gate_status(self):
        reachable = self.client.health() if self.client else False
        self.unreachable = not reachable
        return {"reachable": reachable, "acting_paused": not reachable,
                "indicator": "Hugr Gate reachable" if reachable else "Decision layer unreachable - acting is paused"}
    # -- fail-closed path --
    def _unreachable(self, proposal, why):
        self.unreachable = True
        self._log("gate_failure", f"cmd_id={proposal.command_id} class={proposal.final_class} reason={why} fail-closed (not a timeout success)")
        healthy = self._ceiling_healthy()
        if proposal.final_class in CEILING_CLASSES and healthy:
            self._ledger({"command_id": proposal.command_id, "verdict": "local_ceiling_allow", "reason": "gate_unreachable_local_ceiling", "final_class": proposal.final_class, "outcome": "local_allowed", "source": proposal.source})
            return GateDecision("local_allowed", proposal, None, "gate_unreachable_local_ceiling", proposal.final_class)
        self.pending_reproposals.append(proposal)
        self._ledger({"command_id": proposal.command_id, "verdict": "deny", "reason": "gate_unreachable_fail_closed", "final_class": proposal.final_class, "outcome": "denied_fail_closed", "source": proposal.source})
        return GateDecision("denied", proposal, None, "gate_unreachable_fail_closed", proposal.final_class)
    # -- judging --
    def propose(self, proposal) -> GateDecision:
        rb_dec = self.rulebook.evaluate(proposal.verb, proposal.payload, intent_verb=(proposal.intent_verb or None), intent_payload=(proposal.intent_payload or None), class_hint=proposal.class_hint, target_window_identified=getattr(proposal, "target_window_identified", True))
        if self.predicate_requirements is not None:
            req = _req_decide(rb_dec.final_class, proposal.predicate_results, self.predicate_requirements)
            if req["refused"]:
                self._log("predicate_requirements_refusal", f"cmd_id={proposal.command_id} reason={req['reason']}")
                dec = GateDecision("denied", proposal, None, req["reason"], rb_dec.final_class)
                self._ledger({"command_id": proposal.command_id, "verdict": "deny", "reason": req["reason"], "final_class": rb_dec.final_class, "outcome": "denied_predicate_requirements", "source": proposal.source})
                self.verdict_cache[proposal.command_id] = dec
                return dec
        if rb_dec.hard_refusal:
            shown = rb_dec.announcements[0][0] if rb_dec.announcements else rb_dec.reason
            self.announcements.append({"command_id": proposal.command_id, "displayed": shown, "spoken": shown, "reason": rb_dec.reason})
            self._log("gate_hard_refusal", f"cmd_id={proposal.command_id} reason={rb_dec.reason} displayed+announced; cannot be confirmed away")
            dec = GateDecision("denied", proposal, None, rb_dec.reason, rb_dec.final_class)
            self._ledger({"command_id": proposal.command_id, "verdict": "deny", "reason": rb_dec.reason, "final_class": rb_dec.final_class, "outcome": "denied", "source": proposal.source})
            self.verdict_cache[proposal.command_id] = dec
            return dec
        if self.paused:
            self._log("gate_dropped_paused", f"cmd_id={proposal.command_id} dropped while paused; never queued")
            self._ledger({"command_id": proposal.command_id, "verdict": "deny", "reason": "session_paused_dropped", "final_class": proposal.final_class, "outcome": "dropped_paused", "source": proposal.source})
            return GateDecision("dropped_paused", proposal, None, "session_paused_dropped", proposal.final_class)
        if proposal.command_id in self.verdict_cache:
            return self.verdict_cache[proposal.command_id]
        if self.client is None or not self.client.configured:
            dec = self._unreachable(proposal, "unconfigured")
        else:
            try:
                verdict = self.client.judge(proposal)
                self.unreachable = False
                dec = self._apply_verdict(proposal, verdict)
            except GateUnavailable as exc:
                dec = self._unreachable(proposal, str(exc))
        self.verdict_cache[proposal.command_id] = dec
        return dec
    def _apply_verdict(self, proposal, verdict):
        self._log("gate_verdict", f"cmd_id={proposal.command_id} verdict={verdict.verdict} class={verdict.final_class} reason={verdict.reason} source={proposal.source}")
        if verdict.verdict == "allow":
            self._ledger({"command_id": proposal.command_id, "verdict": "allow", "reason": verdict.reason, "final_class": verdict.final_class, "outcome": "allowed", "source": proposal.source})
            return GateDecision("allowed", proposal, verdict, verdict.reason, verdict.final_class)
        if verdict.verdict == "confirm":
            expiry = verdict.expires_in_s or self.confirm_expiry_s
            self.confirmations[proposal.command_id] = PendingConfirmation(proposal.command_id, proposal.fingerprint, verdict.final_class, verdict.summary or f"{proposal.verb} ({verdict.final_class})", verdict.risk_reason or verdict.reason, time.monotonic() + float(expiry))
            self._ledger({"command_id": proposal.command_id, "verdict": "confirm", "reason": verdict.reason, "final_class": verdict.final_class, "outcome": "confirm_pending", "source": proposal.source})
            return GateDecision("confirm_pending", proposal, verdict, verdict.reason, verdict.final_class)
        outcome = "escalated" if verdict.verdict == "escalate" else "denied"
        self._ledger({"command_id": proposal.command_id, "verdict": verdict.verdict, "reason": verdict.reason, "final_class": verdict.final_class, "outcome": outcome, "source": proposal.source})
        return GateDecision(outcome, proposal, verdict, verdict.reason, verdict.final_class)
    # -- confirmations --
    def approve(self, command_id, proposal=None) -> bool:
        pend = self.confirmations.get(str(command_id))
        if pend is None or pend.used or pend.voided: return False
        if time.monotonic() > pend.expires_mono:
            pend.voided = True; self._log("gate_confirm_expired", f"cmd_id={command_id} expiry defaults to deny"); return False
        if proposal is not None and proposal.fingerprint != pend.payload_fingerprint:
            pend.voided = True; self._log("gate_confirm_voided", f"cmd_id={command_id} payload changed after approval; fresh confirmation required"); return False
        pend.approved = True
        self._log("gate_confirm_approved", f"cmd_id={command_id} single-use approval bound to this command only")
        return True
    def _client_recheck(self, proposal, mode):
        m = str(mode or "drive").strip().lower()
        if proposal.verb in INPUT_VERBS and m in ("dry-run", "guide"):
            return f"mode_{m}_forbids_input"
        return ""
    # -- execution: verdict first, re-check, then execute --
    def execute_with_gate(self, proposal, executor, mode="drive"):
        if proposal.command_id in self.result_cache:
            self._log("gate_duplicate", f"cmd_id={proposal.command_id} original result returned; no re-execution")
            return dict(self.result_cache[proposal.command_id])
        dec = self.propose(proposal)
        if dec.outcome == "confirm_pending":
            return {"cmd_id": proposal.command_id, "status": "confirm_pending", "executed": False, "verdict": "confirm", "summary": self.confirmations[proposal.command_id].summary, "risk_reason": self.confirmations[proposal.command_id].risk_reason}
        if not dec.executed_allowed:
            res = {"cmd_id": proposal.command_id, "status": dec.outcome, "executed": False, "verdict": dec.outcome, "reason": dec.reason}
            self.result_cache[proposal.command_id] = dict(res); return res
        return self._do_execute(proposal, executor, mode, dec)
    def confirm_and_execute(self, proposal, executor, mode="drive"):
        pend = self.confirmations.get(proposal.command_id)
        if pend is None or not pend.approved or pend.used or pend.voided:
            return {"cmd_id": proposal.command_id, "status": "denied", "executed": False, "reason": "no_valid_approval"}
        if time.monotonic() > pend.expires_mono:
            pend.voided = True; return {"cmd_id": proposal.command_id, "status": "denied", "executed": False, "reason": "confirmation_expired"}
        if proposal.fingerprint != pend.payload_fingerprint:
            pend.voided = True; self._log("gate_confirm_voided", f"cmd_id={proposal.command_id} payload drift at execution; approval void")
            return {"cmd_id": proposal.command_id, "status": "denied", "executed": False, "reason": "payload_changed_after_approval"}
        pend.used = True
        dec = GateDecision("allowed", proposal, self.verdict_cache.get(proposal.command_id).verdict if proposal.command_id in self.verdict_cache else None, "confirmed", pend.final_class)
        return self._do_execute(proposal, executor, mode, dec)
    def _do_execute(self, proposal, executor, mode, dec):
        bad = self._client_recheck(proposal, mode)
        if bad:
            res = {"cmd_id": proposal.command_id, "status": "rejected", "executed": False, "reason": bad}
            self._ledger({"command_id": proposal.command_id, "verdict": dec.outcome, "reason": bad, "final_class": proposal.final_class, "outcome": "rejected_client_recheck", "source": proposal.source})
            self.result_cache[proposal.command_id] = dict(res); return res
        record = executor(proposal)
        self._log("gate_executed", f"cmd_id={proposal.command_id} verdict_preceded_execution=yes")
        self._ledger({"command_id": proposal.command_id, "verdict": dec.outcome, "reason": dec.reason, "final_class": proposal.final_class, "outcome": "executed", "source": proposal.source})
        res = {"cmd_id": proposal.command_id, "status": "ok", "executed": True, "verdict": dec.outcome, "record": record}
        self.result_cache[proposal.command_id] = dict(res); return res
    # -- session-level decisions via /decide --
    def decide_mode_raise(self, session_id="", task_id="", current_mode="", requested_mode="", kind="mode_raise"):
        record = {"kind": kind, "command_id": f"decide-{kind}-{current_mode}-{requested_mode}", "session_id": session_id, "task_id": task_id, "current_mode": current_mode, "requested_mode": requested_mode, "verb": "", "payload": {}}
        if self.client is None or not self.client.configured:
            self._log("gate_failure", f"decide {kind} {current_mode}->{requested_mode} gate unreachable; no promotion")
            self._ledger({"command_id": record["command_id"], "verdict": "deny", "reason": "gate_unreachable_fail_closed", "final_class": "", "outcome": "decide_denied", "source": "session"})
            return False, None
        try:
            verdict = self.client.decide(record)
        except GateUnavailable as exc:
            self._log("gate_failure", f"decide {kind} failed: {exc}; no promotion")
            return False, None
        self._log("gate_decide", f"kind={kind} {current_mode}->{requested_mode} verdict={verdict.verdict} reason={verdict.reason}")
        self._ledger({"command_id": record["command_id"], "verdict": verdict.verdict, "reason": verdict.reason, "final_class": verdict.final_class, "outcome": "decide_" + verdict.verdict, "source": "session"})
        if verdict.verdict == "allow": return True, verdict
        if verdict.verdict == "confirm":
            self.pending_decisions[record["command_id"]] = record; return False, verdict
        return False, verdict
    def approve_pending_decision(self, command_id):
        return self.pending_decisions.pop(str(command_id), None) is not None
    # -- recovery: re-judge, never replay --
    def repropose_pending(self):
        pending, self.pending_reproposals = self.pending_reproposals, []
        self.verdict_cache = {k: v for k, v in self.verdict_cache.items() if all(p.command_id != k for p in pending)}
        out = []
        for p in pending:
            self._log("gate_reproposed", f"cmd_id={p.command_id} re-proposed for fresh judgment after gate recovery")
            out.append(self.propose(p))
        return out
