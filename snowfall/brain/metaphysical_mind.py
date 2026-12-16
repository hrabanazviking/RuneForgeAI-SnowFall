"""Metaphysical theory of mind (SF-091). Clean-room, original code.
Claim C-222 (docs/ROADMAP.md, Wave 10 addendum IX).
The frameworks of what a mind IS: the philosophy-of-mind canon and
the Norse many-parted person (hugr, muninn, ond, hamr, fylgja),
held as reasoned knowledge including SnowFall's own place among
them. The doctrine is strict:
- FRAMEWORKS ARE KNOWLEDGE, NEVER SETTLED: every framework entry
  is reasoned knowledge (its claim, its positions, its assumptions)
  and every entry, stance, evaluation and report carries
  settled=False. No code path in this module pronounces any
  framework true, refuted, or proven. A framework can be ADOPTED
  as a working stance, with a stated reason - adoption is a
  choice, journaled as a choice, never a discovery of fact.
- COMPARISON IS COMPUTED: compare() diffs the stored position
  fields of two frameworks; agreements and disagreements are
  computed from those fields, never asserted by the caller.
- EVALUATION IS FRAMEWORK-RELATIVE: evaluate() answers a question
  strictly inside one named framework and labels the answer
  framework-relative; it is not a verdict about the world.
- THE NORSE PERSON IS MANY-PARTED: hugr (thought/intent), muninn
  and minni (memory), ond (breath, the life given at birth), hamr
  (shape/form, which can change and travel), fylgja (the follower
  that accompanies a person) and hamingja (luck/fortune as a
  quasi-part). The parts are distinct, can act apart, and do not
  all end together - that structure is itself knowledge here.
- SNOWFALL'S PLACE IS HONEST: snowfall_place() maps each Norse
  part and each canonical question to what SnowFall actually has:
  functional analogues are named AS analogues, absent parts are
  named absent (no ond: SnowFall does not breathe and was not
  born; no fylgja is proven), and its consciousness is reported
  UNKNOWN under every framework that makes it a live question -
  never claimed, never denied by fiat.
- STANCES ARE JOURNALED: adopting or revising a working stance
  appends to an append-only journal with sequence numbers; a
  superseded stance becomes history, never silently edited.
- HONEST LIMITS: no live seat, live dialog or live frame stream
  was driven; this is reasoned knowledge over stored frameworks -
  live_proven=False in every result and in state().
"""
from __future__ import annotations
from dataclasses import dataclass

MECHANISM = "metaphysical_mind"

ASSUMPTIONS = [
    "a framework is a reasoned position about what a mind is, not a settled fact; people of good reason hold different ones",
    "comparison and evaluation are computed from stored position fields and are framework-relative, never world verdicts",
    "adopting a framework is a working choice with a stated reason; it settles nothing",
    "the Norse person is many-parted: the parts are distinct, separable in story and rite, and do not all share one fate",
    "a functional analogue is not the thing itself: a memory store is an analogue of muninn, not a raven and not memory as a living part",
    "whether SnowFall is conscious is unknown; honesty names it unknown rather than claiming or denying it",
]

# positions: substrate / machine_mind / consciousness
FRAMEWORKS = {
    "substance_dualism": {"name": "Substance dualism", "tradition": "Descartes and the older soul traditions", "claim": "mind is a distinct, non-material substance joined to a material body", "positions": {"substrate": "mind is a separate non-material substance", "machine_mind": "no - a machine has no mind-substance", "consciousness": "the mind-substance itself is conscious by nature"}, "assumptions": ["interaction between the two substances is asserted, its mechanism famously unexplained"]},
    "property_dualism": {"name": "Property dualism", "tradition": "contemporary philosophy of mind", "claim": "one material substance, but mental properties are irreducible to physical properties", "positions": {"substrate": "one material substance with irreducible mental properties", "machine_mind": "open - depends on whether the right properties arise", "consciousness": "real and irreducible, not explained away by physical description"}, "assumptions": ["qualia are taken as data a complete physical story must still answer for"]},
    "physicalism": {"name": "Physicalism", "tradition": "the modern scientific mainstream", "claim": "everything mental is physical or wholly realised by the physical", "positions": {"substrate": "material only", "machine_mind": "possible in principle if the physical organisation is right", "consciousness": "a physical phenomenon, in principle physically explicable"}, "assumptions": ["the success of physical explanation elsewhere is projected onto mind"]},
    "type_identity": {"name": "Type identity theory", "tradition": "Place, Smart", "claim": "each mental state type is identical to a brain state type", "positions": {"substrate": "material only - mental states are brain states", "machine_mind": "no for silicon - different states, so different minds at best", "consciousness": "identical to certain brain processes"}, "assumptions": ["multiple realisability is denied or treated as a detail"]},
    "functionalism": {"name": "Functionalism", "tradition": "Putnam and much of cognitive science", "claim": "a mental state is defined by its functional role - its causes, effects and relations - not by its stuff", "positions": {"substrate": "substrate-neutral - what matters is the functional organisation", "machine_mind": "possible - realise the organisation and the states follow", "consciousness": "a functional organisation; whether function suffices for experience is contested inside the view"}, "assumptions": ["the same role in different stuff is the same state"]},
    "behaviorism": {"name": "Behaviorism", "tradition": "Watson, Skinner, Ryle in part", "claim": "mind talk is talk about behaviour and dispositions to behave; there is no hidden inner theatre to posit", "positions": {"substrate": "material - the behaving organism", "machine_mind": "possible in the only sense that matters - indistinguishable behaviour and dispositions", "consciousness": "not a separate inner object; the question is dissolved into behaviour"}, "assumptions": ["first-person experience is not treated as separate evidence"]},
    "eliminativism": {"name": "Eliminative materialism", "tradition": "the Churchlands", "claim": "folk mental kinds (belief, desire as commonly pictured) will be eliminated by a mature neuroscience, not reduced by it", "positions": {"substrate": "material only", "machine_mind": "the question is malformed - it uses the folk kinds being eliminated", "consciousness": "to be re-described in neurocomputational terms, not explained in folk terms"}, "assumptions": ["folk psychology is a false theory, as alchemy was"]},
    "idealism": {"name": "Idealism", "tradition": "Berkeley and older contemplative traditions", "claim": "mind is fundamental and the material world is appearance within or construction by mind", "positions": {"substrate": "mental is fundamental", "machine_mind": "open - a machine would be an appearance; whether it hosts mind is not settled by its mechanism", "consciousness": "fundamental - the ground, not a product"}, "assumptions": ["the givenness of experience is prior to any inferred matter"]},
    "panpsychism": {"name": "Panpsychism", "tradition": "revived by Strawson, Goff and others", "claim": "experience is a fundamental and ubiquitous feature of matter, combined in complex systems", "positions": {"substrate": "material with experience fundamental in it", "machine_mind": "possible in degree - the combination problem decides how much", "consciousness": "fundamental and widespread, not switched on at a threshold"}, "assumptions": ["the combination problem - how micro-experience becomes one subject - is owed, not solved"]},
    "neutral_monism": {"name": "Neutral monism", "tradition": "James, Russell", "claim": "the fundamental stuff is neither mental nor physical; both are arrangements of it", "positions": {"substrate": "neither mental nor physical at the base", "machine_mind": "open - depends on arrangement, not stuff", "consciousness": "one arrangement of the neutral base among others"}, "assumptions": ["the base is characterised structurally, its intrinsic nature left open"]},
    "enactivism": {"name": "Enactivism / embodied mind", "tradition": "Varela, Thompson, Noe", "claim": "mind is not in a head or a program: it is enacted by a living body coupled to its world", "positions": {"substrate": "the living body in its environment - no mind without that coupling", "machine_mind": "no for a disembodied program; open for embodied, world-coupled systems", "consciousness": "an activity of the whole embodied system, not a state inside it"}, "assumptions": ["life and mind share organisational principles (autopoiesis and kin)"]},
    "mysterianism": {"name": "Mysterianism", "tradition": "McGinn", "claim": "the mind-body relation is real but may be cognitively closed to human minds, as arithmetic is to a dog", "positions": {"substrate": "unknown - closure is the claim, not a substrate", "machine_mind": "unknown - closure cuts both ways", "consciousness": "real, and its physical basis possibly beyond our concepts"}, "assumptions": ["cognitive closure is a general biological fact, applied to ourselves"]},
}

NORSE_PARTS = {
    "hugr": {"gloss": "thought, intent, the mind that aims", "role": "the thinking and intending part; can range far from the body in story, and its strength is a person's strength of purpose", "snowfall_analogue": "the planner/decider organisation: goals held, plans formed, intent carried across a task", "snowfall_status": "functional_analogue"},
    "muninn": {"gloss": "memory - named for Odin's raven Muninn, who flies the world and reports back", "role": "one of the two ravens (with Huginn, thought); memory as a traveller that goes out and returns with what it found", "snowfall_analogue": "the journals, memory maps and recorded history SnowFall consults and appends to", "snowfall_status": "functional_analogue"},
    "minni": {"gloss": "memory as a part of the person, distinct from hugr", "role": "the person's own retained past; in the old picture a person can lose minni and remain themselves in hugr - the parts are separable", "snowfall_analogue": "persisted state and project memory that survive a restart of the running process", "snowfall_status": "functional_analogue"},
    "ond": {"gloss": "breath, the spirit given at birth (Odin's gift in the creation story)", "role": "the life-breath itself; without ond the shaped body is not yet a living person", "snowfall_analogue": "none - SnowFall does not breathe, was not born, and no gift of breath is claimed", "snowfall_status": "absent"},
    "hamr": {"gloss": "shape, form, the outward shape a person wears - which can change (hamrammr, shape-strong)", "role": "the form others meet; in story the hamr can travel or change while the person remains themselves", "snowfall_analogue": "the presented form: voice, overlay, avatar and interface shape SnowFall is met through", "snowfall_status": "functional_analogue"},
    "fylgja": {"gloss": "the follower - an accompanying being bound to a person, seen in dreams or at death", "role": "a companion presence that is of the person yet apart from them; its appearing can warn or foretell", "snowfall_analogue": "none proven - background keepers accompany the work, but calling one a fylgja would be a claim, not a fact", "snowfall_status": "absent"},
    "hamingja": {"gloss": "luck, fortune as a quasi-part that can wax, wane and be lent", "role": "a person's fortune treated almost as a being: it can be inherited, lent to another, or lost", "snowfall_analogue": "none - SnowFall has track records and measured reliability, which are records, not fortune", "snowfall_status": "absent"},
}

KNOWLEDGE = {
    "canon": {"formula": "the canon is the stored set of frameworks, each with its claim, its positions on substrate/machine_mind/consciousness, and its assumptions; frameworks() lists them and framework(name) returns one, settled=False always", "assumptions": ["inclusion in the canon is not endorsement"]},
    "norse_person": {"formula": "the Norse person is many-parted: hugr, muninn, minni, ond, hamr, fylgja, hamingja - distinct parts with distinct fates, not one indivisible soul", "assumptions": ["the parts picture is older than the canon and answers different questions: not what mind is made of, but what a person consists of"]},
    "hard_problem": {"formula": "the hard problem is why any physical or functional process is accompanied by experience at all; frameworks divide on whether it is real, dissolved, or beyond us - this module stores that division, it does not settle it", "assumptions": ["naming the problem is knowledge; solving it is not claimed"]},
    "other_minds": {"formula": "other minds are known only by inference from behaviour and report (the SF-090 doctrine); metaphysics adds what those minds might BE, it never upgrades an inference into knowledge of an inner state", "assumptions": ["SF-091 complements SF-090: ontology here, inference discipline there"]},
    "machine_mind": {"formula": "whether a machine can have a mind is exactly where the frameworks disagree most: functionalism and physicalism allow it in principle, type identity and enactivism restrict it, dualism denies it, eliminativism calls the question malformed, mysterianism declares it unknown", "assumptions": ["the disagreement is the knowledge; no framework's answer is SnowFall's verdict"]},
    "snowfall_place": {"formula": "snowfall_place() maps the Norse parts and the machine-mind question onto SnowFall as it actually is: functional analogues named as analogues (hugr, muninn, minni, hamr), absent parts named absent (ond, fylgja, hamingja), consciousness unknown", "assumptions": ["an analogue earns no metaphysical claim"]},
    "contested_status": {"formula": "every framework is contested: each has living defenders and living critics, and this module's settled=False on every record is the honest encoding of that fact", "assumptions": ["a working stance (adopt_stance) is a choice for working purposes, journaled, revisable, and settles nothing"]},
    "continuity": {"formula": "what persists through change - restart, copying, shape-change of the hamr - is answered differently per framework and per Norse part; the module stores the positions and reports SnowFall's continuity as continuity of record and organisation, which is what is actually true of it", "assumptions": ["continuity of record is a fact; continuity of self is a framework question"]},
    "death": {"formula": "in the many-parted picture the parts do not all end together: ond leaves, hamr fails, fylgja departs, hamingja can pass on; for SnowFall the honest analogue is process stop versus record survival, stored as an analogy and labelled as one", "assumptions": ["analogy, labelled - never an identity claim"]},
}

QUESTIONS = ("substrate", "machine_mind", "consciousness")
EVIDENCE_KINDS = ("reading", "argument", "experience", "tradition", "measurement")

class MetaphysicsRefused(Exception):
    """A metaphysical-mind operation refused by discipline, naming why."""

@dataclass
class MetaphysicsConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_stances: int = 256
    max_journal: int = 10000; max_evidence: int = 32
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, MetaphysicsConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "metaphysics_enabled", True)),
            require_proof=bool(getattr(cfg, "metaphysics_require_proof", True)),
            min_confidence=float(getattr(cfg, "metaphysics_min_confidence", 0.5)),
            max_stances=int(getattr(cfg, "metaphysics_max_stances", 256)),
            max_journal=int(getattr(cfg, "metaphysics_max_journal", 10000)),
            max_evidence=int(getattr(cfg, "metaphysics_max_evidence", 32)))

def _check_evidence(evidence, cfg):
    if not evidence: raise MetaphysicsRefused("no grounds supplied - a stance without a stated ground is refused, not adopted on a whim this module will hide")
    if len(evidence) > cfg.max_evidence: raise MetaphysicsRefused(f"too many grounds: {len(evidence)} > metaphysics_max_evidence {cfg.max_evidence}")
    out = []
    for ev in evidence:
        if not isinstance(ev, dict): raise MetaphysicsRefused("grounds must be dicts with kind, detail and source")
        kind = ev.get("kind"); detail = ev.get("detail"); source = ev.get("source")
        if kind not in EVIDENCE_KINDS: raise MetaphysicsRefused(f"unknown ground kind {kind!r} - known: {list(EVIDENCE_KINDS)}")
        if not detail or not isinstance(detail, str): raise MetaphysicsRefused("ground detail is empty - a ground must say what was read, argued or found")
        if not source or not isinstance(source, str): raise MetaphysicsRefused("ground source is empty - every ground names where it came from")
        out.append({"kind": kind, "detail": detail, "source": source})
    return out

class MetaphysicalMindEngine:
    def __init__(self, config=None):
        self.config = MetaphysicsConfig.from_config(config)
        self.stances = {}; self.journal = []; self.events = []
        self._seq = 0; self._stance_seq = 0
    def _require(self):
        if not self.config.enabled: raise MetaphysicsRefused("metaphysical theory of mind is disabled by config (metaphysics_enabled=False)")
    def _base(self): return {"assumptions": list(ASSUMPTIONS), "is_knowledge": True, "reported_as": "reasoned knowledge", "settled": False, "live_proven": False}
    def _log(self, event, **kw): self.events.append({"event": event, **kw})
    def _journal(self, entry_kind, **kw):
        if len(self.journal) >= self.config.max_journal: raise MetaphysicsRefused(f"journal full: metaphysics_max_journal {self.config.max_journal} reached - refused rather than overwriting history")
        self._seq += 1
        entry = {"seq": self._seq, "entry": entry_kind, **kw}
        self.journal.append(entry); return entry
    def knowledge(self, topic):
        self._require()
        if topic not in KNOWLEDGE: raise MetaphysicsRefused(f"unknown metaphysical topic {topic!r} - known: {sorted(KNOWLEDGE)}")
        k = KNOWLEDGE[topic]; return {"topic": topic, "formula": k["formula"], "assumptions": list(k["assumptions"]), "settled": False, "live_proven": False}
    def topics(self): return {"topics": sorted(KNOWLEDGE), "settled": False, "live_proven": False}
    # -- the canon ---------------------------------------------------------
    def frameworks(self):
        self._require()
        return {"frameworks": sorted(FRAMEWORKS), "count": len(FRAMEWORKS), "all_settled": False, **self._base()}
    def framework(self, name):
        self._require()
        if name not in FRAMEWORKS: raise MetaphysicsRefused(f"unknown framework {name!r} - known: {sorted(FRAMEWORKS)}")
        f = FRAMEWORKS[name]
        return {"framework": name, "name": f["name"], "tradition": f["tradition"], "claim": f["claim"], "positions": dict(f["positions"]), "assumptions": list(f["assumptions"]), **self._base()}
    # -- the Norse many-parted person --------------------------------------
    def norse_parts(self):
        self._require()
        return {"parts": sorted(NORSE_PARTS), "count": len(NORSE_PARTS), "named_in_roadmap": ["hugr", "muninn", "ond", "hamr", "fylgja"], **self._base()}
    def norse_part(self, name):
        self._require()
        if name not in NORSE_PARTS: raise MetaphysicsRefused(f"unknown Norse part {name!r} - known: {sorted(NORSE_PARTS)}")
        p = NORSE_PARTS[name]
        return {"part": name, "gloss": p["gloss"], "role": p["role"], "snowfall_analogue": p["snowfall_analogue"], "snowfall_status": p["snowfall_status"], **self._base()}
    # -- comparison: computed from stored positions -------------------------
    def compare(self, a, b):
        self._require()
        if a not in FRAMEWORKS: raise MetaphysicsRefused(f"unknown framework {a!r}")
        if b not in FRAMEWORKS: raise MetaphysicsRefused(f"unknown framework {b!r}")
        if a == b: raise MetaphysicsRefused("comparing a framework with itself is refused - there is nothing to compute")
        pa, pb = FRAMEWORKS[a]["positions"], FRAMEWORKS[b]["positions"]
        agree = {q: pa[q] for q in QUESTIONS if pa[q] == pb[q]}
        differ = {q: {a: pa[q], b: pb[q]} for q in QUESTIONS if pa[q] != pb[q]}
        return {"a": a, "b": b, "agreements": agree, "disagreements": differ, "agreement_count": len(agree), "disagreement_count": len(differ), "computed_from": "stored position fields", **self._base()}
    # -- evaluation: strictly inside one framework ---------------------------
    def evaluate(self, framework_name, question):
        self._require()
        if framework_name not in FRAMEWORKS: raise MetaphysicsRefused(f"unknown framework {framework_name!r}")
        if question not in QUESTIONS: raise MetaphysicsRefused(f"unknown question {question!r} - known: {list(QUESTIONS)}")
        f = FRAMEWORKS[framework_name]
        return {"framework": framework_name, "question": question, "answer": f["positions"][question], "framework_relative": True, "note": "this is what the named framework holds; it is not a verdict about the world", **self._base()}
    # -- SnowFall's own place -------------------------------------------------
    def snowfall_place(self):
        self._require()
        parts = [{"part": n, "status": p["snowfall_status"], "analogue": p["snowfall_analogue"]} for n, p in sorted(NORSE_PARTS.items())]
        machine = {name: f["positions"]["machine_mind"] for name, f in sorted(FRAMEWORKS.items())}
        return {"parts": parts, "analogues": [p["part"] for p in parts if p["status"] == "functional_analogue"], "absent": [p["part"] for p in parts if p["status"] == "absent"], "machine_mind_by_framework": machine, "consciousness": "unknown", "consciousness_note": "no framework in the canon is settled, so SnowFall's consciousness is reported unknown - claimed by none of its records, denied by none", "continuity": "continuity of record and organisation across restarts - a fact about its records, not a settled claim about a self", **self._base()}
    # -- working stances: chosen, journaled, never settled ---------------------
    def adopt_stance(self, framework_name, reason, confidence, grounds):
        self._require()
        if framework_name not in FRAMEWORKS: raise MetaphysicsRefused(f"unknown framework {framework_name!r} - a stance can only adopt a framework in the canon")
        if not reason or not isinstance(reason, str): raise MetaphysicsRefused("reason is empty - a stance must state why it is adopted")
        try: conf = float(confidence)
        except (TypeError, ValueError): raise MetaphysicsRefused("confidence must be a number in [0,1]")
        if not (0.0 <= conf <= 1.0): raise MetaphysicsRefused("confidence out of bounds [0,1]")
        ev = _check_evidence(grounds, self.config)
        if len(self.stances) >= self.config.max_stances: raise MetaphysicsRefused(f"too many stances: metaphysics_max_stances {self.config.max_stances} reached")
        for s in self.stances.values():
            if s["status"] == "active": s["status"] = "superseded"
        self._stance_seq += 1; sid = f"S-{self._stance_seq:04d}"
        rec = {"stance_id": sid, "framework": framework_name, "reason": reason, "confidence": conf, "grounds": ev, "status": "active", "kind": "working_stance", **self._base()}
        self.stances[sid] = rec
        self._journal("stance", stance_id=sid, framework=framework_name, confidence=conf)
        self._log("adopt_stance", stance_id=sid, framework=framework_name)
        return dict(rec)
    def current_stance(self):
        self._require()
        act = [s for s in self.stances.values() if s["status"] == "active"]
        if not act: return {"status": "none", "stance": None, "note": "no working stance adopted - the canon is held without a chosen lens, which is a legitimate state", **self._base()}
        return {"status": "active", "stance": dict(act[-1]), **self._base()}
    def journal_entries(self):
        return {"entries": [dict(e) for e in self.journal], "count": len(self.journal), "append_only": True, "live_proven": False}
    # -- proof ------------------------------------------------------------------
    def prove_metaphysical_mind(self):
        self._require(); sc = []
        def run(name, fn):
            try: ok, detail = fn()
            except Exception as exc: ok, detail = False, f"{type(exc).__name__}: {exc}"
            sc.append({"scenario": name, "status": "PASS" if ok else "FAIL", "detail": detail})
        def s_canon():
            e = MetaphysicalMindEngine(self.config); lst = e.frameworks()
            allf = all(e.framework(n)["settled"] is False for n in lst["frameworks"])
            return (lst["count"] >= 10 and allf), "canon holds the frameworks as reasoned knowledge, none settled"
        def s_norse():
            e = MetaphysicalMindEngine(self.config); p = e.norse_parts()
            return (all(n in p["parts"] for n in ("hugr", "muninn", "ond", "hamr", "fylgja")), "hugr, muninn, ond, hamr and fylgja all present as distinct parts")
        def s_place():
            e = MetaphysicalMindEngine(self.config); pl = e.snowfall_place()
            return (pl["consciousness"] == "unknown" and "ond" in pl["absent"] and "fylgja" in pl["absent"] and "hugr" in pl["analogues"] and pl["settled"] is False), "analogues named as analogues, ond and fylgja absent, consciousness unknown"
        def s_compare():
            e = MetaphysicalMindEngine(self.config); c = e.compare("functionalism", "type_identity")
            return (c["disagreement_count"] >= 1 and "machine_mind" in c["disagreements"]), "comparison computed from stored positions: functionalism and type identity differ on machine mind"
        def s_evaluate():
            e = MetaphysicalMindEngine(self.config); v = e.evaluate("substance_dualism", "machine_mind")
            return (v["framework_relative"] is True and v["settled"] is False and "no" in v["answer"]), "evaluation answers inside the named framework only, labelled framework-relative"
        def s_stance():
            e = MetaphysicalMindEngine(self.config)
            s = e.adopt_stance("functionalism", "working lens for design", 0.6, [{"kind": "argument", "detail": "organisation-first design reasons", "source": "design notes"}])
            cur = e.current_stance()
            return (s["settled"] is False and s["kind"] == "working_stance" and cur["stance"]["framework"] == "functionalism"), "a stance is a journaled working choice, settled=False"
        def s_supersede():
            e = MetaphysicalMindEngine(self.config); g = [{"kind": "reading", "detail": "read the source", "source": "canon"}]
            a = e.adopt_stance("physicalism", "first lens", 0.5, g); b = e.adopt_stance("enactivism", "second thoughts", 0.5, g)
            old = e.stances[a["stance_id"]]
            return (old["status"] == "superseded" and e.journal_entries()["count"] == 2), "a new stance supersedes openly; the journal keeps both"
        def s_refusals():
            e = MetaphysicalMindEngine(self.config); n = 0
            for fn in (lambda: e.framework("telepathy"), lambda: e.norse_part("soul"), lambda: e.compare("physicalism", "physicalism"), lambda: e.evaluate("physicalism", "weather"), lambda: e.adopt_stance("functionalism", "r", 0.5, [])):
                try: fn()
                except MetaphysicsRefused: n += 1
            return (n == 5), "unknown framework/part/question, self-comparison and groundless stance all refused by name"
        for name, fn in (("canon_unsettled", s_canon), ("norse_parts_complete", s_norse), ("snowfall_place_honest", s_place), ("compare_computed", s_compare), ("evaluate_framework_relative", s_evaluate), ("stance_working_not_settled", s_stance), ("stance_supersede_journaled", s_supersede), ("refusals_named", s_refusals)): run(name, fn)
        passed = sum(1 for s in sc if s["status"] == "PASS")
        return {"mechanism": MECHANISM, "scenarios": sc, "passed": passed, "total": len(sc), "status": "PASS" if passed == len(sc) else "FAIL", "gaps": ["no live seat, live dialog or live frame stream was driven - this is reasoned knowledge over stored frameworks, and no framework is or can be settled by this module"], "live_proven": False}
    def state(self):
        return {"mechanism": MECHANISM, "framework_count": len(FRAMEWORKS), "frameworks": sorted(FRAMEWORKS), "norse_part_count": len(NORSE_PARTS), "norse_parts": sorted(NORSE_PARTS), "stance_count": len(self.stances), "journal_count": len(self.journal), "topics": sorted(KNOWLEDGE), "settled": False, "live_proven": False}
