"""The movement and action journal (SF-092). Clean-room, original code.
Claim C-225 (docs/ROADMAP.md, Wave 10 addendum X).
The SF-008 session journal deepened into a CONSULTED faculty:
every movement and action is logged with spatial and temporal
context and its outcome, and the journal is actively recalled
before acting. The doctrine is strict:
- EVERY ACT IS LOGGED WITH CONTEXT AND OUTCOME: a recorded entry
  carries its kind, its target, spatial context (where: surface,
  region, coordinates or pose), temporal context (when, and how
  long) and its outcome. An act without an outcome is not a
  memory yet - it is an intention (see below).
- PAST vs POTENTIAL: an act remembered is PAST, an act intended
  is POTENTIAL. record_intent() writes a potential entry with no
  outcome; only complete_intent() (or record() with an outcome)
  makes a past entry. Recall separates the two by default: an
  intention is never returned as something that happened.
- RECALLED BEFORE ACTING: recall_before_act() consults the
  recorded history for the same kind and target and computes the
  picture from the entries - counts, success rate, the last
  outcome - never asserted by the caller. No history answers
  status=unknown: absence of memory is reported, not filled in.
- THE JOURNAL GOVERNS: verify_claim() compares a claimed memory
  field by field against the journal entry it names. A claim
  either matches, or the journal's values govern the difference -
  the claim never edits the journal. Verification itself is
  audit-journaled.
- APPEND-ONLY: entries are never edited or deleted in place; an
  intention completed keeps its original sequence number and its
  history (intended, then completed) in the audit journal. A full
  journal refuses new entries rather than overwriting the past.
- NO SECRETS, NO MEDIA: entries carry text, numbers and outcomes
  only. A payload naming a secret-bearing field (password, token,
  key, credential value) is refused by name - the SF-008/SF-074
  discipline: secrets never touch the journal.
- SUBSTRATE: workflow_trace() serves SF-058 (a session's acts in
  order, as trace steps), motor_history() serves SF-060 (the
  outcome history of one pattern/target, rates computed), and
  continuity_summary() serves SF-091 (the steady self: counts,
  span and rates over the whole journal, computed).
- HONEST LIMITS: no live seat, live frame stream or live input
  device was driven; entries run over supplied act records -
  live_proven=False in every result and in state().
"""
from __future__ import annotations
from dataclasses import dataclass

MECHANISM = "action_journal"

ASSUMPTIONS = [
    "an act remembered is past and an act intended is potential; the journal is where that line is kept, and the two are never merged",
    "a claimed memory is a claim: it is checked against the journal, and where the two differ the journal governs",
    "recall is computed from the entries - counts, rates and last outcomes are arithmetic over the record, never impressions",
    "absence of history is a reportable state (unknown), never a licence to invent a past",
    "the journal holds text, numbers and outcomes only - no images, no audio, no secrets, ever",
    "append-only means the past is not revised: corrections are new entries and audit records, not edits",
]

MOVEMENT_KINDS = ("move", "drag", "scroll", "hover", "gesture", "locomotion")
ACTION_KINDS = ("click", "key", "hotkey", "type", "paste", "invoke", "navigate", "wait")
KINDS = MOVEMENT_KINDS + ACTION_KINDS
OUTCOMES = ("succeeded", "failed", "aborted", "partial")
FORBIDDEN_KEYS = ("password", "passwd", "secret", "token", "api_key", "apikey", "credential", "credentials", "private_key", "key_value")
SPATIAL_KEYS = ("surface", "region", "x", "y", "pose", "window", "display")

KNOWLEDGE = {
    "journal": {"formula": "the movement and action journal is the SF-008 session journal deepened: where SF-008 logged session transitions, capabilities and mode changes, SF-092 logs every movement and action itself, with context and outcome, as an append-only record that is consulted, not merely kept", "assumptions": ["a journal that is never consulted is an archive, not a faculty; recall_before_act is the consultation"]},
    "spatial_context": {"formula": "every entry carries where the act happened: surface or window, region, coordinates or pose - enough to return to the place and to tell two acts on the same target in different places apart", "assumptions": ["coordinates are recorded as supplied by the acting layer; this module validates their shape, not the desktop"]},
    "temporal_context": {"formula": "every entry carries when the act happened (its timestamp) and how long it took (duration_ms where known), ordered by an append-only sequence number that no clock skew can reorder", "assumptions": ["sequence order is the journal's own order of record; timestamps are the acting layer's clock, kept as supplied"]},
    "outcome": {"formula": "every past entry carries its outcome - succeeded, failed, aborted or partial. An act with no outcome is not past: it is an intention, held as potential until it completes or is abandoned", "assumptions": ["the outcome is reported by the acting layer and recorded as reported; the journal does not re-grade it"]},
    "recall_before_acting": {"formula": "before acting, recall_before_act(kind, target) consults the recorded past for that kind and target and computes counts, success rate and the last outcome; no history answers unknown, and the computation is over past entries only - intentions never inflate it", "assumptions": ["recall informs the act; it does not gate it - gating is Hugr Gate's office, not the journal's"]},
    "claim_governance": {"formula": "a claimed memory must match the journal: verify_claim compares the claim's kind, target, outcome and status against the named entry field by field; on any difference the verdict is mismatch and the journal's values are returned as governing - the claim never edits the record", "assumptions": ["governance is about the record of what happened, not about whose recollection is sincere"]},
    "past_vs_potential": {"formula": "an act remembered is past, an act intended is potential, and the journal is where that line is kept: intentions are recorded as intentions (status=intended, outcome=None), and only completion moves an entry across the line - with the crossing itself audit-journaled", "assumptions": ["an intention later abandoned is completed with outcome=aborted, so the potential does not linger as a false maybe"]},
    "workflow_substrate": {"formula": "workflow_trace(session) returns one session's past acts in sequence order as trace steps (kind, target, outcome) - the raw material SF-058 generalises into workflows; the journal keeps the acts, SF-058 keeps the generalisations", "assumptions": ["a trace built from anything but journaled acts would be a story, not a trace"]},
    "motor_and_self_substrate": {"formula": "motor_history(pattern) computes one pattern's outcome history and success rate for SF-060's refinement, and continuity_summary() computes the whole journal's counts, span and rates for SF-091's steady self - the self that persists is, in record, exactly this journal", "assumptions": ["continuity of the self is continuity of this record (the SF-091 doctrine), computed here, asserted nowhere"]},
}

class ActionJournalRefused(Exception):
    """An action-journal operation refused by discipline, naming why."""

@dataclass
class ActionJournalConfig:
    enabled: bool = True; require_proof: bool = True
    max_entries: int = 100000; max_audit: int = 10000; recent_window: int = 20
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, ActionJournalConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "actionjournal_enabled", True)),
            require_proof=bool(getattr(cfg, "actionjournal_require_proof", True)),
            max_entries=int(getattr(cfg, "actionjournal_max_entries", 100000)),
            max_audit=int(getattr(cfg, "actionjournal_max_audit", 10000)),
            recent_window=int(getattr(cfg, "actionjournal_recent_window", 20)))

def _check_no_secrets(payload, where):
    if not isinstance(payload, dict): raise ActionJournalRefused(f"{where} must be a dict")
    for k in payload:
        if str(k).lower() in FORBIDDEN_KEYS: raise ActionJournalRefused(f"{where} names a secret-bearing field {k!r} - secrets never touch the journal (SF-074 discipline)")

def _check_spatial(spatial):
    _check_no_secrets(spatial, "spatial context")
    if not spatial: raise ActionJournalRefused("spatial context is empty - every act is logged with where it happened")
    unknown = [k for k in spatial if k not in SPATIAL_KEYS]
    if unknown: raise ActionJournalRefused(f"unknown spatial keys {unknown} - known: {list(SPATIAL_KEYS)}")
    for k in ("x", "y"):
        if k in spatial and not isinstance(spatial[k], (int, float)): raise ActionJournalRefused(f"spatial {k} must be a number")
    return dict(spatial)

def _check_temporal(temporal):
    _check_no_secrets(temporal, "temporal context")
    if not isinstance(temporal, dict) or "at" not in temporal: raise ActionJournalRefused("temporal context must carry 'at' - every act is logged with when it happened")
    if not isinstance(temporal["at"], (int, float, str)) or temporal["at"] == "": raise ActionJournalRefused("temporal 'at' must be a timestamp (number or non-empty string)")
    out = dict(temporal)
    if "duration_ms" in out and not isinstance(out["duration_ms"], (int, float)): raise ActionJournalRefused("temporal duration_ms must be a number")
    return out

class ActionJournalEngine:
    def __init__(self, config=None):
        self.config = ActionJournalConfig.from_config(config)
        self.entries = {}; self.audit = []; self.events = []
        self._seq = 0; self._audit_seq = 0
    def _require(self):
        if not self.config.enabled: raise ActionJournalRefused("the movement and action journal is disabled by config (actionjournal_enabled=False)")
    def _base(self): return {"assumptions": list(ASSUMPTIONS), "journal_governs": True, "live_proven": False}
    def _log(self, event, **kw): self.events.append({"event": event, **kw})
    def _audit(self, entry_kind, **kw):
        if len(self.audit) >= self.config.max_audit: raise ActionJournalRefused(f"audit full: actionjournal_max_audit {self.config.max_audit} reached - refused rather than overwriting history")
        self._audit_seq += 1
        e = {"seq": self._audit_seq, "entry": entry_kind, **kw}; self.audit.append(e); return e
    def knowledge(self, topic):
        self._require()
        if topic not in KNOWLEDGE: raise ActionJournalRefused(f"unknown action-journal topic {topic!r} - known: {sorted(KNOWLEDGE)}")
        k = KNOWLEDGE[topic]; return {"topic": topic, "formula": k["formula"], "assumptions": list(k["assumptions"]), "live_proven": False}
    def topics(self): return {"topics": sorted(KNOWLEDGE), "live_proven": False}
    # -- recording: past and potential --------------------------------------
    def _new_entry(self, kind, target, spatial, temporal, session, detail):
        if len(self.entries) >= self.config.max_entries: raise ActionJournalRefused(f"journal full: actionjournal_max_entries {self.config.max_entries} reached - refused rather than overwriting the past")
        self._seq += 1; eid = f"A-{self._seq:06d}"
        return {"entry_id": eid, "seq": self._seq, "kind": kind, "target": target, "spatial": spatial, "temporal": temporal, "session": session or "", "detail": detail or ""}
    def _validate_act(self, kind, target, spatial, temporal, detail):
        if kind not in KINDS: raise ActionJournalRefused(f"unknown act kind {kind!r} - known: {list(KINDS)}")
        if not target or not isinstance(target, str): raise ActionJournalRefused("target is empty - every act names what it acted on")
        if detail: _check_no_secrets({"detail": detail}, "detail") if not isinstance(detail, str) else None
        return _check_spatial(spatial), _check_temporal(temporal)
    def record(self, kind, target, spatial, temporal, outcome, session="", detail=""):
        self._require()
        sp, te = self._validate_act(kind, target, spatial, temporal, detail)
        if outcome not in OUTCOMES: raise ActionJournalRefused(f"unknown outcome {outcome!r} - known: {list(OUTCOMES)}; an act without an outcome is an intention: use record_intent")
        rec = self._new_entry(kind, target, sp, te, session, detail)
        rec.update({"status": "past", "outcome": outcome})
        self.entries[rec["entry_id"]] = rec
        self._audit("record", entry_id=rec["entry_id"], kind=kind, outcome=outcome)
        self._log("record", entry_id=rec["entry_id"], kind=kind)
        return dict(rec)
    def record_intent(self, kind, target, spatial, temporal, session="", detail=""):
        self._require()
        sp, te = self._validate_act(kind, target, spatial, temporal, detail)
        rec = self._new_entry(kind, target, sp, te, session, detail)
        rec.update({"status": "intended", "outcome": None})
        self.entries[rec["entry_id"]] = rec
        self._audit("intent", entry_id=rec["entry_id"], kind=kind)
        self._log("record_intent", entry_id=rec["entry_id"], kind=kind)
        return dict(rec)
    def complete_intent(self, entry_id, outcome):
        self._require()
        if entry_id not in self.entries: raise ActionJournalRefused(f"unknown entry {entry_id!r} - an intention can only be completed against the journal")
        if outcome not in OUTCOMES: raise ActionJournalRefused(f"unknown outcome {outcome!r} - known: {list(OUTCOMES)}")
        rec = self.entries[entry_id]
        if rec["status"] != "intended": raise ActionJournalRefused(f"entry {entry_id} is already past - the past is not re-completed or edited")
        rec["status"] = "past"; rec["outcome"] = outcome
        self._audit("complete", entry_id=entry_id, outcome=outcome)
        self._log("complete_intent", entry_id=entry_id, outcome=outcome)
        return dict(rec)
    def get(self, entry_id):
        self._require()
        if entry_id not in self.entries: raise ActionJournalRefused(f"unknown entry {entry_id!r}")
        return dict(self.entries[entry_id])
    # -- recall: the consulted faculty ---------------------------------------
    def recall(self, kind=None, target=None, session=None, status="past", limit=None):
        self._require()
        if kind is not None and kind not in KINDS: raise ActionJournalRefused(f"unknown act kind {kind!r}")
        if status not in ("past", "intended", "all"): raise ActionJournalRefused(f"unknown recall status {status!r} - known: past, intended, all")
        out = [dict(e) for e in self.entries.values()
               if (status == "all" or e["status"] == status)
               and (kind is None or e["kind"] == kind)
               and (target is None or e["target"] == target)
               and (session is None or e["session"] == session)]
        out.sort(key=lambda e: e["seq"])
        total = len(out)
        if limit is not None: out = out[-int(limit):]
        return {"entries": out, "count": len(out), "total_matching": total, "status_filter": status, **self._base()}
    def recall_before_act(self, kind, target):
        self._require()
        if kind not in KINDS: raise ActionJournalRefused(f"unknown act kind {kind!r}")
        if not target: raise ActionJournalRefused("target is empty - recall is for a named intended act")
        hist = [e for e in self.entries.values() if e["status"] == "past" and e["kind"] == kind and e["target"] == target]
        hist.sort(key=lambda e: e["seq"])
        self._audit("recall_before_act", kind=kind, target=target, found=len(hist))
        if not hist:
            return {"kind": kind, "target": target, "status": "unknown", "count": 0, "note": "no recorded history for this act - absence of memory is reported, not filled in", **self._base()}
        succ = sum(1 for e in hist if e["outcome"] == "succeeded")
        recent = hist[-self.config.recent_window:]
        rsucc = sum(1 for e in recent if e["outcome"] == "succeeded")
        return {"kind": kind, "target": target, "status": "known", "count": len(hist), "succeeded": succ, "failed": sum(1 for e in hist if e["outcome"] == "failed"), "aborted": sum(1 for e in hist if e["outcome"] == "aborted"), "partial": sum(1 for e in hist if e["outcome"] == "partial"), "success_rate": succ / len(hist), "recent_window": len(recent), "recent_success_rate": rsucc / len(recent), "last_outcome": hist[-1]["outcome"], "last_entry_id": hist[-1]["entry_id"], "computed_from": "recorded past entries only", **self._base()}
    # -- claims: the journal governs ------------------------------------------
    def verify_claim(self, claim):
        self._require()
        if not isinstance(claim, dict) or not claim.get("entry_id"): raise ActionJournalRefused("a claim must name the journal entry it claims to remember (entry_id)")
        eid = claim["entry_id"]
        if eid not in self.entries: raise ActionJournalRefused(f"claimed entry {eid!r} is not in the journal - a memory of an act the journal never recorded is refused, and the journal governs")
        rec = self.entries[eid]
        fields = {}
        for f in ("kind", "target", "outcome", "status"):
            if f in claim: fields[f] = {"claimed": claim[f], "journal": rec[f], "match": claim[f] == rec[f]}
        if not fields: raise ActionJournalRefused("the claim names no field to check - a claim must claim something (kind, target, outcome or status)")
        verdict = "match" if all(v["match"] for v in fields.values()) else "mismatch"
        self._audit("verify_claim", entry_id=eid, verdict=verdict)
        return {"entry_id": eid, "verdict": verdict, "fields": fields, "governing": dict(rec) if verdict == "mismatch" else None, "note": "the journal governs any difference; the claim never edits the journal" if verdict == "mismatch" else "the claimed memory matches the journal", **self._base()}
    # -- substrate views: SF-058, SF-060, SF-091 --------------------------------
    def workflow_trace(self, session):
        self._require()
        if not session: raise ActionJournalRefused("session is empty - a workflow trace is one session's acts")
        steps = [dict(e) for e in self.entries.values() if e["session"] == session and e["status"] == "past"]
        steps.sort(key=lambda e: e["seq"])
        return {"session": session, "steps": [{"seq": s["seq"], "kind": s["kind"], "target": s["target"], "outcome": s["outcome"]} for s in steps], "step_count": len(steps), "source": "journaled past acts only", **self._base()}
    def motor_history(self, target, kind=None):
        self._require()
        if not target: raise ActionJournalRefused("target is empty - motor history is for a named pattern or target")
        hist = [e for e in self.entries.values() if e["status"] == "past" and e["target"] == target and (kind is None or e["kind"] == kind)]
        hist.sort(key=lambda e: e["seq"])
        if not hist: return {"target": target, "status": "unknown", "count": 0, "note": "no recorded history for this pattern", **self._base()}
        succ = sum(1 for e in hist if e["outcome"] == "succeeded")
        return {"target": target, "status": "known", "count": len(hist), "outcomes": [e["outcome"] for e in hist], "success_rate": succ / len(hist), "computed_from": "recorded past entries only", **self._base()}
    def continuity_summary(self):
        self._require()
        past = [e for e in self.entries.values() if e["status"] == "past"]
        intended = [e for e in self.entries.values() if e["status"] == "intended"]
        succ = sum(1 for e in past if e["outcome"] == "succeeded")
        sessions = sorted({e["session"] for e in self.entries.values() if e["session"]})
        return {"past_count": len(past), "intended_count": len(intended), "total": len(self.entries), "sessions": sessions, "session_count": len(sessions), "success_rate": (succ / len(past)) if past else None, "first_seq": min((e["seq"] for e in self.entries.values()), default=None), "last_seq": max((e["seq"] for e in self.entries.values()), default=None), "continuity": "continuity of this journal record across sessions - computed from the entries, asserted nowhere", **self._base()}
    def audit_entries(self):
        return {"entries": [dict(e) for e in self.audit], "count": len(self.audit), "append_only": True, "live_proven": False}
    # -- proof --------------------------------------------------------------------
    def prove_action_journal(self):
        self._require(); sc = []
        def run(name, fn):
            try: ok, detail = fn()
            except Exception as exc: ok, detail = False, f"{type(exc).__name__}: {exc}"
            sc.append({"scenario": name, "status": "PASS" if ok else "FAIL", "detail": detail})
        SP = {"surface": "desktop", "region": "main", "x": 10, "y": 20}; TE = {"at": 1000.0, "duration_ms": 12}
        def s_logging():
            e = ActionJournalEngine(self.config); r = e.record("click", "ok-button", SP, TE, "succeeded", session="s1")
            return (r["status"] == "past" and r["spatial"]["x"] == 10 and r["temporal"]["at"] == 1000.0 and r["outcome"] == "succeeded"), "every act logged with spatial context, temporal context and outcome"
        def s_recall():
            e = ActionJournalEngine(self.config)
            e.record("click", "ok-button", SP, TE, "succeeded", session="s1"); e.record("click", "ok-button", SP, TE, "failed", session="s1")
            r = e.recall_before_act("click", "ok-button")
            return (r["status"] == "known" and r["count"] == 2 and r["success_rate"] == 0.5 and r["last_outcome"] == "failed"), "recall before acting is computed from the recorded past"
        def s_no_history():
            e = ActionJournalEngine(self.config); r = e.recall_before_act("click", "never-touched")
            return (r["status"] == "unknown" and r["count"] == 0), "no history answers unknown - absence reported, never filled in"
        def s_claim_match():
            e = ActionJournalEngine(self.config); r = e.record("move", "panel", SP, TE, "succeeded")
            v = e.verify_claim({"entry_id": r["entry_id"], "kind": "move", "outcome": "succeeded", "status": "past"})
            return (v["verdict"] == "match" and v["governing"] is None), "a claimed memory that matches the journal verifies as match"
        def s_claim_governs():
            e = ActionJournalEngine(self.config); r = e.record("move", "panel", SP, TE, "failed")
            v = e.verify_claim({"entry_id": r["entry_id"], "outcome": "succeeded"})
            after = e.get(r["entry_id"])
            return (v["verdict"] == "mismatch" and v["governing"]["outcome"] == "failed" and after["outcome"] == "failed" and v["journal_governs"] is True), "on difference the journal governs and the claim never edits it"
        def s_past_potential():
            e = ActionJournalEngine(self.config); i = e.record_intent("drag", "file", SP, TE, session="s1")
            before = e.recall_before_act("drag", "file"); done = e.complete_intent(i["entry_id"], "succeeded"); after = e.recall_before_act("drag", "file")
            return (i["status"] == "intended" and i["outcome"] is None and before["status"] == "unknown" and done["status"] == "past" and after["count"] == 1), "an intended act is potential, not memory, until it completes - the line is kept"
        def s_substrate():
            e = ActionJournalEngine(self.config)
            e.record("click", "ok-button", SP, TE, "succeeded", session="s1"); e.record("type", "field", SP, TE, "succeeded", session="s1"); e.record("click", "ok-button", SP, TE, "failed", session="s2")
            t = e.workflow_trace("s1"); m = e.motor_history("ok-button"); c = e.continuity_summary()
            return (t["step_count"] == 2 and m["success_rate"] == 0.5 and c["past_count"] == 3 and c["session_count"] == 2), "workflow trace (SF-058), motor history (SF-060) and continuity (SF-091) all computed from the one journal"
        def s_refusals():
            e = ActionJournalEngine(self.config); n = 0
            bad = (lambda: e.record("teleport", "x", SP, TE, "succeeded"), lambda: e.record("click", "x", SP, TE, "vanished"), lambda: e.record("click", "x", {}, TE, "succeeded"), lambda: e.record("click", "x", SP, {}, "succeeded"), lambda: e.record("click", "x", {"surface": "s", "password": "p"}, TE, "succeeded"), lambda: e.verify_claim({"entry_id": "A-999999", "outcome": "succeeded"}))
            for fn in bad:
                try: fn()
                except ActionJournalRefused: n += 1
            return (n == 6), "unknown kind/outcome, missing spatial or temporal context, a secret-bearing field and a claim on an unrecorded act all refused by name"
        for name, fn in (("complete_logging", s_logging), ("recall_before_act_computed", s_recall), ("no_history_unknown", s_no_history), ("claim_match", s_claim_match), ("claim_mismatch_journal_governs", s_claim_governs), ("past_vs_potential", s_past_potential), ("substrate_views", s_substrate), ("refusals_named", s_refusals)): run(name, fn)
        passed = sum(1 for s in sc if s["status"] == "PASS")
        return {"mechanism": MECHANISM, "scenarios": sc, "passed": passed, "total": len(sc), "status": "PASS" if passed == len(sc) else "FAIL", "gaps": ["no live seat, live frame stream or live input device was driven - entries run over supplied act records, and wiring real actuation to record into this journal is the owed live integration"], "live_proven": False}
    def state(self):
        past = sum(1 for e in self.entries.values() if e["status"] == "past"); intended = sum(1 for e in self.entries.values() if e["status"] == "intended")
        return {"mechanism": MECHANISM, "entry_count": len(self.entries), "past_count": past, "intended_count": intended, "audit_count": len(self.audit), "kinds": list(KINDS), "outcomes": list(OUTCOMES), "topics": sorted(KNOWLEDGE), "journal_governs": True, "live_proven": False}
