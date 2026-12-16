"""Element-first targeting in the brain (SF-016).
Clean-room, original code. Builds on SF-005 snapshots, SF-015 predicate
states, SF-009/SF-010 gate classes.

Models address elements by SNAPSHOT REFERENCE, never by raw a11y path
or raw coordinates. A reference carries a FINGERPRINT - application and
window identity, role, name, a truncated parent chain, and the ordinal
among same-named siblings. Element id and bounds are NEVER identity:
ids are short-lived per table and bounds move (Veyrunn doctrine: a
fingerprint establishes identity; a predicate establishes continuing
meaning - the two verify independently, neither substitutes for the
other).

RESOLUTION RUNS AT INJECTION, not at dispatch (Vince targeting lane):
resolve_at_injection() re-fetches a fresh snapshot, compares
fingerprint and bounds, and feeds Context.semantic (an SF-015 predicate
state PASS/FAIL/UNKNOWN/ABSENT, UNKNOWN != ABSENT). Exact match acts;
fingerprint match with moved bounds acts SEMANTICALLY (or recomputes
the centre) - it never drops to the bounds rung; a gone, renamed or
defunct element returns a STALE result carrying the fresh snapshot so
the planner re-chooses. NOT_TARGETABLE (disabled / invisible /
zero-size match) is stale-class. Ambiguity is a result, not a guess:
duplicates are disambiguated by parent context, then description,
then ordinal, then by asking.

STRICT FALLBACK LADDER, rung logged per action with its confidence
stored into the audit record, fallback hits labelled by source and
NEVER silently upgraded: semantic 1.0, bounds 0.8, OCR 0.6, vision 0.5,
ask-the-user 0.0.

Targeting certainty never implies permission: sensitive actions go
through the gate whatever their source; where a11y and vision disagree
on a sensitive action the brain abstains and asks. A semantic UNKNOWN
is a REPORT to the gate, not a decision: it aborts sensitive classes
and is recorded for observe/navigate.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from snowfall.brain.verification import ABSENT, FAIL, PASS, UNKNOWN

RUNG_CONFIDENCE = {"semantic": 1.0, "bounds": 0.8, "ocr": 0.6, "vision": 0.5, "ask": 0.0}
RUNG_ORDER = ("semantic", "bounds", "ocr", "vision", "ask")
SENSITIVE_CLASSES = ("send", "delete", "purchase", "credentials")
PARENT_CHAIN_MAX = 3

def is_targetable(element):
    if not element: return False
    if element.get("enabled", True) is False: return False
    if element.get("visible", True) is False: return False
    b = element.get("bounds") or (0, 0, 0, 0)
    return len(b) >= 4 and int(b[2]) > 0 and int(b[3]) > 0

def centre(bounds):
    x, y, w, h = [int(v) for v in bounds[:4]]
    return (x + w // 2, y + h // 2)

@dataclass(frozen=True)
class Fingerprint:
    """Identity only: app+window, role, name, truncated parents, ordinal
    among same-named siblings, plus the description used as a
    disambiguator. Never element id, never bounds."""
    app: str = ""; window: str = ""; role: str = ""; name: str = ""
    parents: tuple = (); ordinal: int = 0; description: str = ""
    def identity(self):
        return (self.app, self.window, self.role, self.name, tuple(self.parents), self.ordinal)

def _parents_of(element):
    raw = element.get("parents") or element.get("parent_chain") or ()
    return tuple(str(p) for p in list(raw)[-PARENT_CHAIN_MAX:])

def fingerprint_of(element, app="", window="", ordinal=0):
    return Fingerprint(app=element.get("app", app), window=element.get("window", window),
        role=str(element.get("role", "")), name=str(element.get("name", "")),
        parents=_parents_of(element), ordinal=int(ordinal),
        description=str(element.get("description", "") or ""))

@dataclass
class TargetSnapshot:
    elements: list = field(default_factory=list); app: str = ""; window: str = ""
    table_id: str = ""; frame_seq: int = 0; truncated: bool = False
    @classmethod
    def from_element_table(cls, table, app="", window=""):
        return cls(elements=[dict(e) for e in table.elements], app=app, window=window,
                   table_id=table.table_id, frame_seq=table.frame_seq)
    def ordinal_for(self, element):
        """Ordinal among same-named siblings (same role+name+parents)."""
        key = (element.get("role", ""), element.get("name", ""), _parents_of(element))
        n = 0
        for e in self.elements:
            if e is element or e.get("id") == element.get("id"):
                return n
            if (e.get("role", ""), e.get("name", ""), _parents_of(e)) == key: n += 1
        return n


class SnapshotIndex:
    # SF-061: one-pass index over a TargetSnapshot. The pre-SF-061
    # resolver called snapshot.ordinal_for(e) inside its per-element
    # scan, and ordinal_for itself scans the whole table - resolution
    # was O(N^2) in the table size (measured baseline: ~101 ms per
    # resolve on a 600-element snapshot, SF-061 ledger). This index
    # computes every element ordinal and fingerprint ONCE (O(N)),
    # groups element positions by fingerprint identity, and answers
    # ordinal/fingerprint queries in O(1). Semantics are exactly the
    # shipped ones: ordinal = count of earlier elements sharing
    # (role, name, parents); identity = Fingerprint.identity().
    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.ordinals = []; self.fingerprints = []; self.by_identity = {}
        # Shipped ordinal semantics, replicated exactly (SF-061 bug
        # found by the SF-016 battery): ordinal_for(e) returns the
        # same-key count at the FIRST element whose id equals e id -
        # so duplicate/empty ids collapse onto the first match, which
        # is precisely what makes empty-id duplicates irreducibly
        # ambiguous. True sequential ordinals would silently change
        # that behaviour, so the index computes the shipped value:
        # ordinal(pos) = true ordinal of the first position carrying
        # the same element id.
        counts = {}; true_ordinals = []; first_pos_by_id = {}
        for pos, e in enumerate(snapshot.elements):
            key = (e.get("role", ""), e.get("name", ""), _parents_of(e))
            ordinal = counts.get(key, 0); counts[key] = ordinal + 1
            true_ordinals.append(ordinal)
            eid = e.get("id")
            try:
                if eid not in first_pos_by_id: first_pos_by_id[eid] = pos
            except TypeError:
                if not any(snapshot.elements[q].get("id") == eid for q in range(pos)): first_pos_by_id[pos] = pos
        for pos, e in enumerate(snapshot.elements):
            eid = e.get("id")
            try: first = first_pos_by_id.get(eid, pos)
            except TypeError: first = pos
            ordinal = true_ordinals[first]
            self.ordinals.append(ordinal)
            fp = fingerprint_of(e, app=snapshot.app, window=snapshot.window, ordinal=ordinal)
            self.fingerprints.append(fp)
            self.by_identity.setdefault(fp.identity(), []).append(pos)
    def ordinal_at(self, pos): return self.ordinals[pos]
    def fingerprint_at(self, pos): return self.fingerprints[pos]
    def positions_for(self, identity): return list(self.by_identity.get(identity, ()))
    def ordinal_for(self, element):
        for pos, e in enumerate(self.snapshot.elements):
            if e is element or e.get("id") == element.get("id"):
                return self.ordinals[pos]
        return 0

@dataclass
class ElementRef:
    """A snapshot reference a model may hold and re-present."""
    fingerprint: Fingerprint; element_id: str = ""; bounds: tuple = (0, 0, 0, 0)
    sensitive: bool = False; expected: str = ""; snapshot_id: str = ""
    @classmethod
    def capture(cls, snapshot, element, expected="", index=None):
        fp = fingerprint_of(element, app=snapshot.app, window=snapshot.window,
                            ordinal=(index.ordinal_for(element) if index is not None else snapshot.ordinal_for(element)))
        return cls(fingerprint=fp, element_id=str(element.get("id", "")),
                   bounds=tuple(int(v) for v in (element.get("bounds") or (0, 0, 0, 0))[:4]),
                   sensitive=bool(element.get("sensitive", False)), expected=expected,
                   snapshot_id=snapshot.table_id)

@dataclass
class InjectionContext:
    """Fed by resolve_at_injection: Context.semantic in Vince's lane."""
    semantic: str = ABSENT; semantic_reason: str = ""; classification: str = ""

@dataclass
class TargetResult:
    status: str; element: object = None; rung: str = ""; confidence: float = 0.0
    source: str = ""; fresh_snapshot: object = None; semantic: str = ABSENT
    semantic_reason: str = ""; centre: object = None; detail: str = ""
    question: str = ""; stale_class: bool = False; gate_reported: bool = False
    audit: dict = field(default_factory=dict)
    @property
    def ok(self): return self.status in ("exact", "moved", "acted")

class TargetResolver:
    """snapshot_provider: callable() -> TargetSnapshot (fresh fetch).
    ocr_search(text) -> candidate dict with bounds (or None).
    vision_ground(description) -> candidate dict with bounds/name.
    ask_user(question, context) -> point/bounds tuple, element, or None.
    semantic_actor(element, action) -> result (a11y action, e.g. press).
    bounds_actor(point, action) -> result (synthesised input at a point).
    gate(action_class, ref, result) -> True/allow-dict to allow.
    enabled_rungs: iterable subset of RUNG_ORDER (fixtures disable rungs)."""
    def __init__(self, snapshot_provider, ocr_search=None, vision_ground=None,
                 ask_user=None, semantic_actor=None, bounds_actor=None, gate=None,
                 run_log=None, enabled_rungs=None):
        self.snapshot_provider = snapshot_provider; self.ocr_search = ocr_search
        self.vision_ground = vision_ground; self.ask_user = ask_user
        self.semantic_actor = semantic_actor; self.bounds_actor = bounds_actor
        self.gate = gate; self.run_log = run_log
        self.enabled_rungs = tuple(enabled_rungs) if enabled_rungs is not None else RUNG_ORDER
        self.audit_records = []; self.context = InjectionContext()
        self._index_snapshot = None; self._index = None
    def index_for(self, snapshot):
        # SF-061: SnapshotIndex for a snapshot, built once and reused
        # while the SAME snapshot object is in hand (snapshots are
        # immutable fetches; a new fetch is a new object).
        if self._index_snapshot is snapshot and self._index is not None:
            return self._index
        idx = SnapshotIndex(snapshot)
        self._index_snapshot = snapshot; self._index = idx
        return idx
    # -- audit / log --
    def _audit(self, record):
        self.audit_records.append(record)
        if self.run_log is not None:
            try: self.run_log.write(record)
            except Exception: pass
        return record
    # -- semantic predicate (meaning, independent of identity) --
    def evaluate_semantic(self, ref, element, snapshot=None):
        if not ref.expected:
            return ABSENT, "no predicate on this reference"
        if element is None:
            return UNKNOWN, "no_evidence"
        if element.get("_evidence_insufficient"):
            return UNKNOWN, "no_evidence"
        if snapshot is not None and getattr(snapshot, "truncated", False):
            return UNKNOWN, "truncated"
        hay = f"{element.get('name','')} {element.get('description','')}"
        if ref.expected in hay: return PASS, "predicate holds in current evidence"
        return FAIL, "predicate no longer holds for the identified element"
    # -- resolution at injection --
    def resolve_at_injection(self, ref, fresh=None):
        fresh = fresh if fresh is not None else self.snapshot_provider()
        self.context = InjectionContext(classification="")
        fp = ref.fingerprint
        idx = self.index_for(fresh)
        exact, untargetable = [], []
        for pos in idx.positions_for(fp.identity()):
            e = fresh.elements[pos]
            (exact if is_targetable(e) else untargetable).append(e)
        if len(exact) > 1:
            # disambiguate duplicates by description, then ask (never guess)
            if fp.description:
                by_desc = [e for e in exact if str(e.get("description", "")) == fp.description]
                if len(by_desc) == 1: exact = by_desc
            if len(exact) > 1:
                sem, reason = self.evaluate_semantic(ref, exact[0], fresh)
                self.context.semantic, self.context.semantic_reason = sem, reason
                return TargetResult("ambiguous", rung="ask", confidence=RUNG_CONFIDENCE["ask"], source="ask",
                    fresh_snapshot=fresh, semantic=sem, semantic_reason=reason,
                    question=f"Which '{fp.name}' do you mean? There are {len(exact)} identical ones.",
                    detail="irreducibly ambiguous duplicates")
        if len(exact) == 1:
            e = exact[0]; sem, reason = self.evaluate_semantic(ref, e, fresh)
            self.context.semantic, self.context.semantic_reason = sem, reason
            moved = tuple(int(v) for v in (e.get("bounds") or (0,0,0,0))[:4]) != tuple(ref.bounds)
            return TargetResult("moved" if moved else "exact", element=e, rung="semantic",
                confidence=RUNG_CONFIDENCE["semantic"], source="semantic", fresh_snapshot=fresh,
                semantic=sem, semantic_reason=reason, centre=centre(e.get("bounds") or (0,0,0,0)),
                detail="bounds moved; act semantically / recomputed centre" if moved else "exact match")
        if untargetable:
            sem, reason = self.evaluate_semantic(ref, untargetable[0], fresh)
            self.context.semantic, self.context.semantic_reason = sem, reason
            return TargetResult("not_targetable", fresh_snapshot=fresh, semantic=sem,
                semantic_reason=reason, stale_class=True,
                detail="NOT_TARGETABLE is stale-class: match exists but is disabled, invisible or zero-size")
        # renamed? same role+parents+ordinal under a different name
        renamed = [e for pos, e in enumerate(fresh.elements) if e.get("role") == fp.role and _parents_of(e) == tuple(fp.parents)
                   and idx.ordinal_at(pos) == fp.ordinal and e.get("name") != fp.name]
        sem, reason = (UNKNOWN, "no_evidence")
        self.context.semantic, self.context.semantic_reason = sem, reason
        return TargetResult("stale", fresh_snapshot=fresh, semantic=sem, semantic_reason=reason,
            stale_class=True, detail="element renamed; stale with fresh snapshot" if renamed else "element gone/defunct; stale with fresh snapshot")
    # resolve() alias: resolution IS at injection by construction
    def resolve(self, ref, fresh=None):
        return self.resolve_at_injection(ref, fresh=fresh)
    def resolve_by_name(self, snapshot, name, parents=None, description=None, ordinal=None):
        cands = [e for e in snapshot.elements if e.get("name") == name and is_targetable(e)]
        if parents is not None: cands = [e for e in cands if _parents_of(e) == tuple(parents)]
        if len(cands) <= 1: return TargetResult("exact" if cands else "stale", element=cands[0] if cands else None, fresh_snapshot=snapshot, stale_class=not cands)
        if description:
            by = [e for e in cands if str(e.get("description", "")) == description]
            if len(by) == 1: return TargetResult("exact", element=by[0], fresh_snapshot=snapshot, detail="disambiguated by description")
        if ordinal is not None:
            idx = SnapshotIndex(snapshot)
            by = [e for e in cands if idx.ordinal_for(e) == int(ordinal)]
            if len(by) == 1: return TargetResult("exact", element=by[0], fresh_snapshot=snapshot, detail="disambiguated by ordinal")
        return TargetResult("ambiguous", rung="ask", confidence=RUNG_CONFIDENCE["ask"], source="ask", fresh_snapshot=snapshot,
            question=f"Which '{name}' do you mean? There are {len(cands)} of them.", detail="irreducibly ambiguous duplicates")
    # -- acting: strict fallback ladder, gate for sensitive actions --
    def _gate_allows(self, action_class, ref, res):
        if self.gate is None: return False
        verdict = self.gate(action_class=action_class, ref=ref, resolution=res)
        if isinstance(verdict, dict): return bool(verdict.get("allow", verdict.get("allowed", False)))
        return bool(verdict)
    def _finish(self, status, rung, source, action_class, detail="", element=None, question="", gate_reported=False, res=None):
        conf = RUNG_CONFIDENCE.get(rung, 0.0) if rung else 0.0
        audit = self._audit({"kind": "targeting_action", "status": status, "rung": rung,
            "confidence": conf, "source": source, "action_class": action_class,
            "semantic": (res.semantic if res else self.context.semantic), "detail": detail})
        return TargetResult(status, element=element, rung=rung, confidence=conf, source=source,
            fresh_snapshot=(res.fresh_snapshot if res else None),
            semantic=(res.semantic if res else self.context.semantic),
            semantic_reason=(res.semantic_reason if res else self.context.semantic_reason),
            detail=detail, question=question, gate_reported=gate_reported, audit=audit, centre=(res.centre if res else None),
            stale_class=bool(res and res.stale_class))
    def act(self, ref, action_class="navigate", action="press"):
        # Resolution happens HERE - at injection time, never at dispatch.
        res = self.resolve_at_injection(ref)
        sensitive = bool(ref.sensitive) or action_class in SENSITIVE_CLASSES
        if res.status == "ambiguous":
            return self._finish("question", "ask", "ask", action_class, res.detail, question=res.question, res=res)
        if res.status == "not_targetable":
            return self._finish("not_targetable", "", "", action_class, res.detail, res=res)
        # Semantic meaning gate (independent of identity)
        gate_reported = False
        if res.semantic == UNKNOWN:
            gate_reported = True  # a report to the Gate, not a decision
            self._audit({"kind": "semantic_unknown_report", "action_class": action_class,
                         "semantic": UNKNOWN, "semantic_reason": res.semantic_reason})
            if action_class in SENSITIVE_CLASSES:
                return self._finish("abstained", "", "", action_class, "semantic UNKNOWN aborts a sensitive action; reported to the Gate", gate_reported=True, res=res)
        if res.semantic == FAIL:
            return self._finish("abstained", "", "", action_class, "semantic FAIL aborts: identity holds, meaning does not", gate_reported=gate_reported, res=res)
        # Permission: certainty never implies permission
        if sensitive:
            if not self._gate_allows(action_class, ref, res):
                return self._finish("abstained", "", "", action_class, "sensitive action without a gate allowance - abstained", gate_reported=gate_reported, res=res)
            # a11y vs vision disagreement on a sensitive action -> abstain + ask
            if self.vision_ground is not None and res.element is not None:
                vc = self.vision_ground(ref.fingerprint.description or ref.fingerprint.name)
                if vc:
                    vb = vc.get("bounds"); vname = vc.get("name")
                    disagree = False
                    if vb and centre(vb) != res.centre: disagree = True
                    if vname and vname != ref.fingerprint.name: disagree = True
                    if disagree:
                        q = f"Accessibility and vision point at different elements for this {action_class} action. Which should I use?"
                        if self.ask_user is not None: self.ask_user(q, {"ref": ref, "vision": vc})
                        return self._finish("abstained", "ask", "ask", action_class, "a11y/vision disagreement on a sensitive action", question=q, gate_reported=gate_reported, res=res)
        # Ladder rung 1: semantic
        if "semantic" in self.enabled_rungs and res.status in ("exact", "moved") and self.semantic_actor is not None:
            self.semantic_actor(res.element, action)
            return self._finish("acted", "semantic", "semantic", action_class,
                "moved bounds acted semantically" if res.status == "moved" else "exact semantic action", element=res.element, gate_reported=gate_reported, res=res)
        # Ladder rung 2: bounds with synthesised input (last known bounds)
        if "bounds" in self.enabled_rungs and self.bounds_actor is not None and tuple(ref.bounds) != (0, 0, 0, 0):
            self.bounds_actor(centre(ref.bounds), action)
            return self._finish("acted", "bounds", "bounds", action_class, "fallback: synthesised input at last known bounds", gate_reported=gate_reported, res=res)
        # Ladder rung 3: OCR text search
        if "ocr" in self.enabled_rungs and self.ocr_search is not None:
            hit = self.ocr_search(ref.fingerprint.name)
            if hit and hit.get("bounds"):
                if self.bounds_actor is not None: self.bounds_actor(centre(hit["bounds"]), action)
                return self._finish("acted", "ocr", "ocr", action_class, "fallback: OCR text search hit; confidence stays 0.6, never upgraded", gate_reported=gate_reported, res=res)
        # Ladder rung 4: vision grounding
        if "vision" in self.enabled_rungs and self.vision_ground is not None:
            hit = self.vision_ground(ref.fingerprint.description or ref.fingerprint.name)
            if hit and hit.get("bounds"):
                if self.bounds_actor is not None: self.bounds_actor(centre(hit["bounds"]), action)
                return self._finish("acted", "vision", "vision", action_class, "fallback: vision grounding hit; confidence stays 0.5, never upgraded", gate_reported=gate_reported, res=res)
        # Ladder rung 5: ask the user to point
        if "ask" in self.enabled_rungs and self.ask_user is not None:
            answer = self.ask_user(f"Please point at '{ref.fingerprint.name}'.", {"ref": ref})
            if answer:
                pt = centre(answer) if isinstance(answer, (list, tuple)) and len(answer) == 4 else answer
                if self.bounds_actor is not None and isinstance(pt, (list, tuple)): self.bounds_actor(tuple(pt), action)
                return self._finish("acted", "ask", "ask", action_class, "user pointed; confidence 0.0 by definition", gate_reported=gate_reported, res=res)
            return self._finish("question", "ask", "ask", action_class, "user did not point", question=f"Please point at '{ref.fingerprint.name}'.", gate_reported=gate_reported, res=res)
        if res.status == "stale":
            return self._finish("stale", "", "", action_class, res.detail, gate_reported=gate_reported, res=res)
        return self._finish("question", "ask", "ask", action_class, "no rung could act", question=f"Please point at '{ref.fingerprint.name}'.", gate_reported=gate_reported, res=res)
