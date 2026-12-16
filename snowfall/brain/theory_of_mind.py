"""Theory of mind (SF-090). Clean-room, original code.
Claim C-221 (docs/ROADMAP.md, Wave 10 addendum IX).
SnowFall models what others likely believe, intend and expect -
false beliefs included - for the founder, collaborators, players
and dialogs, and acts on those models. The doctrine is strict:
- EVERY model of another mind is an INFERENCE, journaled as
  inference, revised on evidence, and NEVER reported as knowledge
  of an inner state. is_knowledge is False on every attribution,
  prediction and report this module produces, by construction.
- NO PROJECTION: an attribution without evidence is refused by
  name. Beliefs, states and motives are never projected onto a
  person from no evidence; uncertainty is a legitimate state and
  a query with no model answers UNKNOWN, never a guess.
- DISTINCTIONS HELD (the campaign doctrine): self/other (SnowFall's
  own recorded beliefs are a separate ledger from its models of
  others, and the two are never conflated), mine/yours (evidence
  and facts carry their source/owner), now/past/future (every
  attribution carries a temporal scope; a revised model keeps its
  history, the old version becoming past, never silently edited),
  actual/merely discussed (an attribution about a merely discussed
  or hypothetical proposition is flagged as such and never drives
  a prediction as if it were actual).
- FALSE BELIEFS ARE FIRST-CLASS: a belief attribution can be
  linked to a world fact; divergence between the believed
  proposition and the evidenced world proposition is COMPUTED and
  named false_belief, and prediction follows the BELIEF (people
  act on what they believe), never the world truth.
- REVISION IS JOURNALED: every attribution and revision appends
  to an append-only journal with a sequence number; confidence
  moves by a stated step on supporting/contradicting evidence and
  the full history stays readable. Nothing is overwritten.
- HEARSAY IS WEAKER: evidence that is only another person's say-so
  (stated_by_other) caps the effective confidence at the
  configured hearsay cap, and the cap is named on the result.
- HONEST LIMITS: no live seat, live dialog or live frame stream
  was driven; models run over supplied evidence records -
  live_proven=False in every result and in state(). Producing
  evidence from real dialogs/frames is the owed live integration.
"""
from __future__ import annotations
from dataclasses import dataclass, field

MECHANISM = "theory_of_mind"

ASSUMPTIONS = [
    "a model of another mind is inference from evidence, never direct knowledge of an inner state",
    "people act on what they believe, so prediction follows the modelled belief even when it is false",
    "evidence has a source and a kind; hearsay (stated_by_other) is weaker than the holder's own statement or an observed action/outcome",
    "confidence is a number in [0,1] attached to an inference; low confidence and UNKNOWN are legitimate, reportable states",
    "revision moves confidence by the configured step and journals the move; history is append-only",
    "a merely discussed or hypothetical proposition is not actual and must not drive predictions as actual",
]

KNOWLEDGE = {
    "belief": {"formula": "a belief model is (holder, proposition, confidence, evidence, temporal scope): what the holder likely takes to be true, inferred only from evidence", "assumptions": ["a belief can be false - truth is judged against evidenced world facts, not against the model", "no evidence, no attribution: the answer is UNKNOWN"]},
    "intention": {"formula": "an intention model is what the holder likely means to do; prediction prefers a modelled intention over a bare belief when both exist", "assumptions": ["intentions are inferred from statements and observed actions, and can change - revision supersedes, never edits"]},
    "expectation": {"formula": "an expectation model is what the holder likely expects to happen or expects of SnowFall; dialogs turn on expectations as much as on beliefs", "assumptions": ["an unmet expectation is evidence: it revises the model that predicted otherwise"]},
    "false_belief": {"formula": "a false belief is a belief attribution whose proposition diverges from an evidenced world fact on the same question; divergence is computed from the two propositions, never asserted by the caller", "assumptions": ["the classic test: the holder last saw the object in place A, the world moved it to B unseen - the holder will look in A"]},
    "evidence": {"formula": "evidence kinds: stated_by_holder, observed_action, observed_outcome, document, own_record (for SnowFall's own ledger), stated_by_other (hearsay, confidence-capped)", "assumptions": ["every evidence item names its source - mine/yours is kept on every record", "hearsay-only support caps effective confidence at mind_hearsay_cap"]},
    "inference_vs_knowledge": {"formula": "every attribution, prediction and divergence report carries is_inference=True and is_knowledge=False; the module has no code path that reports another's inner state as knowledge", "assumptions": ["world facts are also evidence-backed records, held apart from beliefs about them"]},
    "perspective": {"formula": "self/other is structural: SnowFall's own beliefs live in a separate own-ledger (record_own_belief); models of others live in the attribution store; the two never merge and neither is reported as the other", "assumptions": ["attributing to the self-person through the other-model path is refused by name - use the own ledger"]},
    "revision": {"formula": "revise(attribution, evidence, supports|contradicts): confidence += step on support (cap 0.99), -= 2*step on contradiction (floor 0.01); a superseding proposition marks the old attribution superseded (temporal past) and journals both", "assumptions": ["the journal is append-only: attribution and revision entries keep sequence numbers and are never rewritten"]},
    "temporality": {"formula": "every attribution carries temporal scope now|past|future and modality actual|discussed|hypothetical; predictions draw only on now+actual models unless the caller asks otherwise and the result says so", "assumptions": ["a superseded attribution is a past model: queryable as history, excluded from current prediction"]},
}

PERSON_KINDS = ("founder", "collaborator", "player", "dialog", "self", "other")
STATE_KINDS = ("belief", "intention", "expectation", "desire")
EVIDENCE_KINDS = ("stated_by_holder", "observed_action", "observed_outcome", "document", "own_record", "stated_by_other")
TEMPORALS = ("now", "past", "future")
MODALITIES = ("actual", "discussed", "hypothetical")

class MindRefused(Exception):
    """A theory-of-mind operation refused by discipline, naming why."""

@dataclass
class MindConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_persons: int = 64
    max_attributions: int = 4096; max_journal: int = 10000
    max_evidence: int = 32; hearsay_cap: float = 0.6
    revision_step: float = 0.1
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, MindConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "mind_enabled", True)),
            require_proof=bool(getattr(cfg, "mind_require_proof", True)),
            min_confidence=float(getattr(cfg, "mind_min_confidence", 0.5)),
            max_persons=int(getattr(cfg, "mind_max_persons", 64)),
            max_attributions=int(getattr(cfg, "mind_max_attributions", 4096)),
            max_journal=int(getattr(cfg, "mind_max_journal", 10000)),
            max_evidence=int(getattr(cfg, "mind_max_evidence", 32)),
            hearsay_cap=float(getattr(cfg, "mind_hearsay_cap", 0.6)),
            revision_step=float(getattr(cfg, "mind_revision_step", 0.1)))

def _check_evidence(evidence, cfg, allow_own=False):
    if not evidence: raise MindRefused("no evidence supplied - an attribution without evidence is projection and is refused, not guessed")
    if len(evidence) > cfg.max_evidence: raise MindRefused(f"too much evidence: {len(evidence)} > mind_max_evidence {cfg.max_evidence}")
    out = []
    for ev in evidence:
        if not isinstance(ev, dict): raise MindRefused("evidence items must be dicts with kind, detail and source")
        kind = ev.get("kind"); detail = ev.get("detail"); source = ev.get("source")
        if kind not in EVIDENCE_KINDS: raise MindRefused(f"unknown evidence kind {kind!r} - known: {list(EVIDENCE_KINDS)}")
        if not detail or not isinstance(detail, str): raise MindRefused("evidence detail is empty - evidence must say what was seen or said")
        if not source or not isinstance(source, str): raise MindRefused("evidence source is empty - mine/yours: every evidence item names whose it is")
        out.append({"kind": kind, "detail": detail, "source": source})
    return out

class TheoryOfMindEngine:
    def __init__(self, config=None):
        self.config = MindConfig.from_config(config)
        self.persons = {}; self.facts = {}; self.attributions = {}
        self.own_beliefs = {}; self.journal = []; self.events = []
        self._seq = 0; self._attr_seq = 0
    def _require(self):
        if not self.config.enabled: raise MindRefused("theory of mind is disabled by config (mind_enabled=False)")
    def _base(self): return {"assumptions": list(ASSUMPTIONS), "is_inference": True, "is_knowledge": False, "reported_as": "inference", "live_proven": False}
    def _log(self, event, **kw): self.events.append({"event": event, **kw})
    def _journal(self, entry_kind, **kw):
        if len(self.journal) >= self.config.max_journal: raise MindRefused(f"journal full: mind_max_journal {self.config.max_journal} reached - refused rather than overwriting history")
        self._seq += 1
        entry = {"seq": self._seq, "entry": entry_kind, **kw}
        self.journal.append(entry); return entry
    def knowledge(self, topic):
        self._require()
        if topic not in KNOWLEDGE: raise MindRefused(f"unknown theory-of-mind topic {topic!r} - known: {sorted(KNOWLEDGE)}")
        k = KNOWLEDGE[topic]; return {"topic": topic, "formula": k["formula"], "assumptions": list(k["assumptions"]), "live_proven": False}
    def topics(self): return {"topics": sorted(KNOWLEDGE), "live_proven": False}
    # -- persons: self/other is structural --------------------------------
    def register_person(self, person_id, kind, label=None):
        self._require()
        if not person_id or not isinstance(person_id, str): raise MindRefused("person_id is empty - refused, not guessed")
        if kind not in PERSON_KINDS: raise MindRefused(f"unknown person kind {kind!r} - known: {list(PERSON_KINDS)}")
        if person_id in self.persons: raise MindRefused(f"person {person_id!r} is already registered - refused rather than silently redefining who someone is")
        if kind == "self" and any(p["kind"] == "self" for p in self.persons.values()): raise MindRefused("a self person is already registered - self/other: there is exactly one self")
        if len(self.persons) >= self.config.max_persons: raise MindRefused(f"too many persons: mind_max_persons {self.config.max_persons} reached")
        rec = {"person_id": person_id, "kind": kind, "label": label or person_id, "is_self": kind == "self"}
        self.persons[person_id] = rec; self._log("register_person", person_id=person_id, kind=kind)
        return {**rec, **self._base()}
    def _person(self, person_id):
        if person_id not in self.persons: raise MindRefused(f"unknown person {person_id!r} - register the person first; a model of an unregistered person is refused")
        return self.persons[person_id]
    # -- world facts: evidence-backed, held apart from beliefs -----------
    def record_world_fact(self, fact_id, question, proposition, evidence):
        self._require()
        if not fact_id: raise MindRefused("fact_id is empty - refused")
        if fact_id in self.facts: raise MindRefused(f"world fact {fact_id!r} already recorded - facts are revised by a new fact id, never edited in place")
        if not question or not proposition: raise MindRefused("a world fact needs a question and a proposition - refused when either is empty")
        ev = _check_evidence(evidence, self.config)
        rec = {"fact_id": fact_id, "question": question, "proposition": proposition, "evidence": ev, "is_inference": False, "is_knowledge": False, "reported_as": "evidence-backed world record", "live_proven": False}
        self.facts[fact_id] = rec; self._journal("world_fact", fact_id=fact_id, question=question)
        return dict(rec)
    # -- attributions: models of OTHER minds, inference only -------------
    def attribute(self, holder, kind, proposition, confidence, evidence, question=None, fact_id=None, temporal="now", modality="actual"):
        self._require()
        person = self._person(holder)
        if person["is_self"]: raise MindRefused("the holder is the self person - SnowFall's own beliefs go in the own ledger (record_own_belief); self/other is never conflated")
        if kind not in STATE_KINDS: raise MindRefused(f"unknown mental-state kind {kind!r} - known: {list(STATE_KINDS)}")
        if not proposition or not isinstance(proposition, str): raise MindRefused("proposition is empty - refused, not guessed")
        if temporal not in TEMPORALS: raise MindRefused(f"unknown temporal scope {temporal!r} - known: {list(TEMPORALS)}")
        if modality not in MODALITIES: raise MindRefused(f"unknown modality {modality!r} - known: {list(MODALITIES)}")
        try: conf = float(confidence)
        except (TypeError, ValueError): raise MindRefused("confidence must be a number in [0,1]")
        if not (0.0 <= conf <= 1.0): raise MindRefused("confidence out of bounds [0,1]")
        ev = _check_evidence(evidence, self.config)
        if fact_id is not None and fact_id not in self.facts: raise MindRefused(f"unknown world fact {fact_id!r} - link a belief to a recorded fact or to none")
        if len(self.attributions) >= self.config.max_attributions: raise MindRefused(f"too many attributions: mind_max_attributions {self.config.max_attributions} reached")
        notes = []
        eff = conf
        if all(e["kind"] == "stated_by_other" for e in ev) and conf > self.config.hearsay_cap:
            eff = self.config.hearsay_cap; notes.append(f"hearsay-only evidence: effective confidence capped at mind_hearsay_cap {self.config.hearsay_cap}")
        if modality != "actual": notes.append(f"modality is {modality}: this model is of a merely {modality} proposition and must not drive predictions as actual")
        self._attr_seq += 1; aid = f"A-{self._attr_seq:04d}"
        rec = {"attribution_id": aid, "holder": holder, "holder_kind": person["kind"], "kind": kind, "proposition": proposition, "question": question, "fact_id": fact_id, "confidence": eff, "stated_confidence": conf, "evidence": ev, "temporal": temporal, "modality": modality, "status": "active", "notes": notes, **self._base()}
        rec["false_belief"] = self._false_belief(rec)
        self.attributions[aid] = rec
        self._journal("attribution", attribution_id=aid, holder=holder, kind=kind, confidence=eff)
        self._log("attribute", attribution_id=aid, holder=holder, kind=kind)
        return self._view(rec)
    def _false_belief(self, rec):
        if rec["kind"] != "belief" or not rec.get("fact_id"): return None
        fact = self.facts[rec["fact_id"]]
        return rec["proposition"] != fact["proposition"]
    def _view(self, rec):
        out = dict(rec); out["false_belief"] = self._false_belief(rec); return out
    def describe_attribution(self, attribution_id):
        self._require()
        if attribution_id not in self.attributions: raise MindRefused(f"unknown attribution {attribution_id!r}")
        return self._view(self.attributions[attribution_id])
    # -- SnowFall's OWN ledger: separate from models of others -----------
    def record_own_belief(self, proposition, confidence, evidence):
        self._require()
        selves = [p for p in self.persons.values() if p["is_self"]]
        if not selves: raise MindRefused("no self person registered - register SnowFall as kind=self before recording its own beliefs")
        if not proposition: raise MindRefused("proposition is empty - refused")
        try: conf = float(confidence)
        except (TypeError, ValueError): raise MindRefused("confidence must be a number in [0,1]")
        if not (0.0 <= conf <= 1.0): raise MindRefused("confidence out of bounds [0,1]")
        ev = _check_evidence(evidence, self.config, allow_own=True)
        self._attr_seq += 1; bid = f"OWN-{self._attr_seq:04d}"
        rec = {"belief_id": bid, "holder": selves[0]["person_id"], "proposition": proposition, "confidence": conf, "evidence": ev, "ledger": "own", "is_inference": True, "is_knowledge": False, "reported_as": "inference", "live_proven": False}
        self.own_beliefs[bid] = rec; self._journal("own_belief", belief_id=bid)
        return dict(rec)
    def own_beliefs_list(self): return {"beliefs": [dict(b) for b in self.own_beliefs.values()], "count": len(self.own_beliefs), "ledger": "own", "live_proven": False}
    # -- query: UNKNOWN is a legitimate answer ---------------------------
    def query(self, holder, kind=None, include_past=False, include_discussed=False):
        self._require(); self._person(holder)
        if kind is not None and kind not in STATE_KINDS: raise MindRefused(f"unknown mental-state kind {kind!r}")
        out = []
        for rec in self.attributions.values():
            if rec["holder"] != holder: continue
            if kind is not None and rec["kind"] != kind: continue
            if rec["status"] == "superseded" and not include_past: continue
            if rec["modality"] != "actual" and not include_discussed: continue
            out.append(self._view(rec))
        if not out:
            return {"holder": holder, "status": "unknown", "models": [], "note": "no evidence-backed model on record - unknown is the honest answer; nothing is guessed or projected", **self._base()}
        return {"holder": holder, "status": "modelled", "models": out, "count": len(out), **self._base()}
    def divergence(self, holder, fact_id):
        self._require(); self._person(holder)
        if fact_id not in self.facts: raise MindRefused(f"unknown world fact {fact_id!r}")
        fact = self.facts[fact_id]
        cands = [r for r in self.attributions.values() if r["holder"] == holder and r["kind"] == "belief" and r.get("fact_id") == fact_id and r["status"] == "active"]
        if not cands:
            return {"holder": holder, "fact_id": fact_id, "status": "unknown", "diverges": None, "note": "no belief model linked to this fact - divergence is unknown, not assumed", **self._base()}
        rec = cands[-1]
        div = rec["proposition"] != fact["proposition"]
        return {"holder": holder, "fact_id": fact_id, "status": "modelled", "diverges": div, "false_belief": div, "belief_proposition": rec["proposition"], "world_proposition": fact["proposition"], "question": fact["question"], "attribution_id": rec["attribution_id"], **self._base()}
    # -- prediction: follows the MODELLED belief, never world truth ------
    def predict(self, holder):
        self._require(); person = self._person(holder)
        if person["is_self"]: raise MindRefused("prediction models OTHER minds; SnowFall's own next act is its planner's business, not a theory-of-mind prediction")
        active = [r for r in self.attributions.values() if r["holder"] == holder and r["status"] == "active" and r["temporal"] in ("now", "future") and r["modality"] == "actual"]
        if not active:
            return {"holder": holder, "status": "unknown", "predictions": [], "note": "no current actual model - prediction is unknown; nothing is projected", **self._base()}
        preds = []
        for rec in active:
            if rec["kind"] == "intention":
                preds.append({"basis": "intention", "attribution_id": rec["attribution_id"], "predicted": rec["proposition"], "confidence": rec["confidence"], "follows": "modelled intention"})
            elif rec["kind"] == "belief" and rec.get("fact_id"):
                fact = self.facts[rec["fact_id"]]
                preds.append({"basis": "belief", "attribution_id": rec["attribution_id"], "question": fact["question"], "predicted": rec["proposition"], "world_proposition": fact["proposition"], "false_belief": rec["proposition"] != fact["proposition"], "confidence": rec["confidence"], "follows": "modelled belief, not world truth - people act on what they believe"})
            elif rec["kind"] == "expectation":
                preds.append({"basis": "expectation", "attribution_id": rec["attribution_id"], "predicted": f"holder expects: {rec['proposition']}", "confidence": rec["confidence"], "follows": "modelled expectation"})
        return {"holder": holder, "status": "predicted" if preds else "unknown", "predictions": preds, "count": len(preds), **self._base()}
    # -- revision: journaled, history preserved --------------------------
    def revise(self, attribution_id, evidence, verdict, new_proposition=None):
        self._require()
        if attribution_id not in self.attributions: raise MindRefused(f"unknown attribution {attribution_id!r}")
        if verdict not in ("supports", "contradicts"): raise MindRefused("verdict must be supports or contradicts - revision without a stated verdict is refused")
        ev = _check_evidence(evidence, self.config)
        rec = self.attributions[attribution_id]
        if rec["status"] == "superseded": raise MindRefused(f"attribution {attribution_id} is already superseded (a past model) - revise its successor, not history")
        old = rec["confidence"]; step = self.config.revision_step
        if verdict == "supports": new = min(0.99, old + step)
        else: new = max(0.01, old - 2 * step)
        rec["confidence"] = new; rec.setdefault("revision_history", []).append({"verdict": verdict, "from": old, "to": new, "evidence": ev})
        entry = self._journal("revision", attribution_id=attribution_id, verdict=verdict, confidence_from=old, confidence_to=new)
        out = {"attribution_id": attribution_id, "verdict": verdict, "confidence_from": old, "confidence_to": new, "journal_seq": entry["seq"], **self._base()}
        if new_proposition is not None:
            if verdict != "contradicts": raise MindRefused("a superseding proposition belongs to a contradicting revision - supports cannot rewrite what the model says")
            sup = self.attribute(rec["holder"], rec["kind"], new_proposition, max(new, self.config.min_confidence), ev, question=rec.get("question"), fact_id=rec.get("fact_id"), temporal=rec["temporal"], modality=rec["modality"])
            rec["status"] = "superseded"; rec["superseded_by"] = sup["attribution_id"]
            self._journal("supersede", attribution_id=attribution_id, superseded_by=sup["attribution_id"])
            out["superseded_by"] = sup["attribution_id"]; out["status"] = "superseded"
        self._log("revise", attribution_id=attribution_id, verdict=verdict)
        return out
    def journal_entries(self, holder=None):
        rows = [dict(e) for e in self.journal if holder is None or e.get("holder") == holder]
        return {"entries": rows, "count": len(rows), "append_only": True, "live_proven": False}
    # -- proof ------------------------------------------------------------
    def prove_theory_of_mind(self):
        self._require(); sc = []
        def run(name, fn):
            try: ok, detail = fn()
            except Exception as exc: ok, detail = False, f"{type(exc).__name__}: {exc}"
            sc.append({"scenario": name, "status": "PASS" if ok else "FAIL", "detail": detail})
        def s_false_belief():
            e = TheoryOfMindEngine(self.config)
            e.register_person("holder", "player"); e.register_person("mover", "collaborator")
            e.record_world_fact("F1", "where is the marble", "marble in the box", [{"kind": "observed_outcome", "detail": "mover placed the marble in the box while holder was out", "source": "mover"}])
            e.attribute("holder", "belief", "marble in the basket", 0.9, [{"kind": "observed_action", "detail": "holder put the marble in the basket before leaving", "source": "holder"}], question="where is the marble", fact_id="F1")
            d = e.divergence("holder", "F1"); p = e.predict("holder")
            bel = [x for x in p["predictions"] if x["basis"] == "belief"]
            return (d["false_belief"] is True and bel and bel[0]["predicted"] == "marble in the basket" and bel[0]["false_belief"] is True), "holder acts on the believed location (basket), not the world location (box)"
        def s_true_belief():
            e = TheoryOfMindEngine(self.config); e.register_person("holder", "player")
            e.record_world_fact("F1", "where is the key", "key on the hook", [{"kind": "observed_outcome", "detail": "key seen on the hook", "source": "observer"}])
            e.attribute("holder", "belief", "key on the hook", 0.9, [{"kind": "stated_by_holder", "detail": "holder said the key is on the hook", "source": "holder"}], fact_id="F1")
            d = e.divergence("holder", "F1"); return (d["diverges"] is False and d["false_belief"] is False), "matching belief and world: no divergence"
        def s_intention():
            e = TheoryOfMindEngine(self.config); e.register_person("holder", "collaborator")
            e.attribute("holder", "intention", "holder will open the gate next turn", 0.8, [{"kind": "stated_by_holder", "detail": "holder said they will open the gate", "source": "holder"}])
            p = e.predict("holder"); return (p["status"] == "predicted" and p["predictions"][0]["basis"] == "intention"), "intention drives prediction"
        def s_revision():
            e = TheoryOfMindEngine(self.config); e.register_person("holder", "player")
            a = e.attribute("holder", "belief", "door is locked", 0.8, [{"kind": "observed_action", "detail": "holder tried the handle once", "source": "holder"}])
            r = e.revise(a["attribution_id"], [{"kind": "observed_outcome", "detail": "the door was seen swinging open", "source": "observer"}], "contradicts", new_proposition="door is open")
            old = e.describe_attribution(a["attribution_id"]); q = e.query("holder", kind="belief")
            return (r["confidence_to"] < r["confidence_from"] and old["status"] == "superseded" and q["models"][0]["proposition"] == "door is open" and e.journal_entries()["count"] >= 4), "contradiction lowers confidence, supersedes openly, journal keeps history"
        def s_no_projection():
            e = TheoryOfMindEngine(self.config); e.register_person("holder", "founder")
            q = e.query("holder"); refused = False
            try: e.attribute("holder", "belief", "holder is tired", 0.9, [])
            except MindRefused: refused = True
            return (q["status"] == "unknown" and refused), "no evidence: query unknown, attribution refused - nothing projected"
        def s_discussed_not_actual():
            e = TheoryOfMindEngine(self.config); e.register_person("holder", "dialog")
            e.attribute("holder", "intention", "holder will delete the archive", 0.7, [{"kind": "stated_by_holder", "detail": "discussed hypothetically in dialog", "source": "holder"}], modality="discussed")
            p = e.predict("holder"); q = e.query("holder")
            return (p["status"] == "unknown" and q["status"] == "unknown"), "a merely discussed intention drives no prediction and is not a current model"
        def s_hearsay_cap():
            e = TheoryOfMindEngine(self.config); e.register_person("holder", "player"); e.register_person("third", "other")
            a = e.attribute("holder", "belief", "holder trusts the bridge", 0.95, [{"kind": "stated_by_other", "detail": "third party said so", "source": "third"}])
            return (a["confidence"] == e.config.hearsay_cap and a["is_knowledge"] is False), "hearsay-only support is capped and named"
        def s_self_other():
            e = TheoryOfMindEngine(self.config); e.register_person("snowfall", "self"); e.register_person("holder", "founder")
            e.record_own_belief("the gate is reachable", 0.7, [{"kind": "own_record", "detail": "own probe record", "source": "snowfall"}])
            refused = False
            try: e.attribute("snowfall", "belief", "x", 0.5, [{"kind": "own_record", "detail": "d", "source": "snowfall"}])
            except MindRefused: refused = True
            return (refused and e.own_beliefs_list()["count"] == 1 and e.query("holder")["status"] == "unknown"), "own ledger separate; self via the other-path refused"
        for name, fn in (("false_belief", s_false_belief), ("true_belief_control", s_true_belief), ("intention_prediction", s_intention), ("revision_on_evidence", s_revision), ("no_projection_unknown", s_no_projection), ("discussed_not_actual", s_discussed_not_actual), ("hearsay_cap", s_hearsay_cap), ("self_other_separation", s_self_other)): run(name, fn)
        passed = sum(1 for s in sc if s["status"] == "PASS")
        return {"mechanism": MECHANISM, "scenarios": sc, "passed": passed, "total": len(sc), "status": "PASS" if passed == len(sc) else "FAIL", "gaps": ["no live seat, live dialog or live frame stream was driven - models run over supplied evidence records"], "live_proven": False}
    def state(self):
        return {"mechanism": MECHANISM, "person_count": len(self.persons), "persons": sorted(self.persons), "fact_count": len(self.facts), "attribution_count": len(self.attributions), "own_belief_count": len(self.own_beliefs), "journal_count": len(self.journal), "topics": sorted(KNOWLEDGE), "live_proven": False}
