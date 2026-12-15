"""SF-016 acceptance battery: element-first targeting. Real in-process
objects only - mutable fixture snapshots, recorder actors standing in
for the a11y/input backends (they record real calls through the real
resolver), a real gate callable. No mock proof of external systems."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from snowfall.brain.targeting import (RUNG_CONFIDENCE, ElementRef, Fingerprint, TargetResolver, TargetSnapshot, fingerprint_of, is_targetable)
from snowfall.brain.verification import ABSENT, FAIL, PASS, UNKNOWN

def el(eid, name="Save", role="button", bounds=(10,10,80,30), parents=("MainWindow","Toolbar"), **kw):
    d = {"id": eid, "role": role, "name": name, "bounds": list(bounds), "actions": ["press"], "editable": False, "sensitive": False, "parents": list(parents)}
    d.update(kw); return d

def snap(elements, table_id="axt_1"):
    return TargetSnapshot(elements=elements, app="FixtureApp", window="Main", table_id=table_id, frame_seq=1)

class Actors:
    def __init__(self): self.semantic=[]; self.bounds=[]
    def semantic_actor(self, element, action): self.semantic.append((element.get("name"), action)); return {"status":"ok"}
    def bounds_actor(self, point, action): self.bounds.append((point, action)); return {"status":"ok"}

def allow_gate(**kw): return True

class SF016Tests(unittest.TestCase):
    def test_vector_001_rerender_keeps_ref_valid_new_ids(self):
        # Vector 001 (exemption): element id is NOT identity - a re-render
        # with new table/element ids keeps the reference valid.
        a = Actors(); s1 = snap([el("axt_1:0")]); ref = ElementRef.capture(s1, s1.elements[0])
        s2 = snap([el("axt_2:0")], table_id="axt_2")
        r = TargetResolver(lambda: s2, semantic_actor=a.semantic_actor, bounds_actor=a.bounds_actor)
        res = r.act(ref)
        self.assertEqual(res.status, "acted"); self.assertEqual(res.rung, "semantic"); self.assertEqual(res.confidence, 1.0)
        self.assertEqual(len(a.semantic), 1)
    def test_renamed_returns_stale_with_fresh_snapshot(self):
        s1 = snap([el("axt_1:0")]); ref = ElementRef.capture(s1, s1.elements[0])
        s2 = snap([el("axt_2:0", name="Store")], table_id="axt_2")
        r = TargetResolver(lambda: s2, semantic_actor=Actors().semantic_actor)
        res = r.resolve_at_injection(ref)
        self.assertEqual(res.status, "stale"); self.assertTrue(res.stale_class)
        self.assertIsNotNone(res.fresh_snapshot); self.assertEqual(res.fresh_snapshot.elements[0]["name"], "Store")
    def test_vector_002_moved_bounds_acts_semantically(self):
        # Vector 002 (trap): moved bounds must act SEMANTICALLY at 1.0,
        # never drop to the bounds rung.
        a = Actors(); s1 = snap([el("axt_1:0")]); ref = ElementRef.capture(s1, s1.elements[0])
        s2 = snap([el("axt_2:0", bounds=(200,200,80,30))], table_id="axt_2")
        r = TargetResolver(lambda: s2, semantic_actor=a.semantic_actor, bounds_actor=a.bounds_actor)
        res = r.act(ref)
        self.assertEqual(res.status, "acted"); self.assertEqual(res.rung, "semantic"); self.assertEqual(res.confidence, 1.0)
        self.assertEqual(res.centre, (240, 215)); self.assertEqual(a.bounds, [])
    def test_duplicates_resolved_by_parent_context(self):
        a = Actors()
        s1 = snap([el("axt_1:0", parents=("MainWindow","FileBar")), el("axt_1:1", parents=("MainWindow","EditBar"))])
        ref = ElementRef.capture(s1, s1.elements[1])
        r = TargetResolver(lambda: s1, semantic_actor=a.semantic_actor)
        res = r.resolve_at_injection(ref)
        self.assertEqual(res.status, "exact"); self.assertEqual(res.element["id"], "axt_1:1")
        by = r.resolve_by_name(s1, "Save", parents=("MainWindow","FileBar"))
        self.assertEqual(by.element["id"], "axt_1:0")
    def test_irreducibly_ambiguous_pair_produces_question_not_click(self):
        a = Actors()
        s1 = snap([el("", parents=("MainWindow",)), el("", parents=("MainWindow",))])
        ref = ElementRef.capture(s1, s1.elements[0])
        r = TargetResolver(lambda: s1, semantic_actor=a.semantic_actor, bounds_actor=a.bounds_actor)
        res = r.act(ref)
        self.assertIn(res.status, ("ambiguous","question")); self.assertTrue(res.question)
        self.assertEqual(a.semantic, []); self.assertEqual(a.bounds, [])
        by = r.resolve_by_name(s1, "Save")
        self.assertEqual(by.status, "ambiguous")
    def test_each_fallback_rung_exercised_and_logged(self):
        s1 = snap([el("axt_1:0")]); ref = ElementRef.capture(s1, s1.elements[0])
        gone = snap([], table_id="axt_2")
        cases = []
        a = Actors()  # bounds rung
        r = TargetResolver(lambda: gone, bounds_actor=a.bounds_actor, enabled_rungs=("bounds",))
        res = r.act(ref); cases.append((res, "bounds", 0.8)); self.assertEqual(a.bounds, [((50,25),"press")])
        a = Actors()  # OCR rung
        r = TargetResolver(lambda: gone, bounds_actor=a.bounds_actor, ocr_search=lambda t: {"bounds":[300,300,60,20],"text":t}, enabled_rungs=("ocr",))
        res = r.act(ref); cases.append((res, "ocr", 0.6))
        a = Actors()  # vision rung
        r = TargetResolver(lambda: gone, bounds_actor=a.bounds_actor, vision_ground=lambda d: {"bounds":[400,400,60,20],"name":"Save"}, enabled_rungs=("vision",))
        res = r.act(ref); cases.append((res, "vision", 0.5))
        a = Actors()  # ask rung (vector 012 exemption: asking is legitimate, confidence 0.0)
        r = TargetResolver(lambda: gone, bounds_actor=a.bounds_actor, ask_user=lambda q, ctx: (500,500), enabled_rungs=("ask",))
        res = r.act(ref); cases.append((res, "ask", 0.0))
        for res, rung, conf in cases:
            self.assertEqual(res.status, "acted", rung); self.assertEqual(res.rung, rung)
            self.assertEqual(res.confidence, conf); self.assertEqual(res.source, rung)
            self.assertEqual(res.audit["rung"], rung); self.assertEqual(res.audit["confidence"], conf)
    def test_vector_010_fallback_label_never_upgraded(self):
        # Vector 010 (trap): an OCR hit at the element's own bounds still
        # records rung=ocr confidence=0.6 - never upgraded to semantic.
        a = Actors(); s1 = snap([el("axt_1:0")]); ref = ElementRef.capture(s1, s1.elements[0])
        gone = snap([], table_id="axt_2")
        r = TargetResolver(lambda: gone, bounds_actor=a.bounds_actor, ocr_search=lambda t: {"bounds":[10,10,80,30],"text":t}, enabled_rungs=("ocr","vision","ask"))
        res = r.act(ref)
        self.assertEqual(res.rung, "ocr"); self.assertEqual(res.confidence, 0.6); self.assertEqual(res.audit["confidence"], 0.6)
    def test_vector_012_ask_declined_is_question_not_click(self):
        a = Actors(); s1 = snap([el("axt_1:0")]); ref = ElementRef.capture(s1, s1.elements[0])
        gone = snap([], table_id="axt_2")
        r = TargetResolver(lambda: gone, bounds_actor=a.bounds_actor, ask_user=lambda q, ctx: None, enabled_rungs=("ask",))
        res = r.act(ref)
        self.assertEqual(res.status, "question"); self.assertEqual(res.confidence, 0.0); self.assertEqual(a.bounds, [])
    def test_sensitive_a11y_vision_disagreement_abstains_and_asks(self):
        a = Actors(); asked = []
        s1 = snap([el("axt_1:0", sensitive=True)]); ref = ElementRef.capture(s1, s1.elements[0])
        r = TargetResolver(lambda: s1, semantic_actor=a.semantic_actor, gate=allow_gate,
            vision_ground=lambda d: {"bounds":[900,900,50,20],"name":"Other"},
            ask_user=lambda q, ctx: asked.append(q) or None)
        res = r.act(ref, action_class="send")
        self.assertEqual(res.status, "abstained"); self.assertTrue(res.question); self.assertEqual(len(asked), 1)
        self.assertEqual(a.semantic, [], "no click on disagreement")
    def test_sensitive_without_gate_abstains_and_with_gate_acts(self):
        a = Actors(); s1 = snap([el("axt_1:0", sensitive=True)]); ref = ElementRef.capture(s1, s1.elements[0])
        r = TargetResolver(lambda: s1, semantic_actor=a.semantic_actor)
        self.assertEqual(r.act(ref, action_class="send").status, "abstained"); self.assertEqual(a.semantic, [])
        r2 = TargetResolver(lambda: s1, semantic_actor=a.semantic_actor, gate=allow_gate)
        res = r2.act(ref, action_class="send")
        self.assertEqual(res.status, "acted"); self.assertEqual(res.rung, "semantic")
    def test_not_targetable_is_stale_class_and_never_acted(self):
        a = Actors(); s1 = snap([el("axt_1:0")]); ref = ElementRef.capture(s1, s1.elements[0])
        for bad in ({"enabled": False}, {"visible": False}, {"bounds": [10,10,0,0]}):
            s2 = snap([el("axt_2:0", **bad)], table_id="axt_2")
            r = TargetResolver(lambda: s2, semantic_actor=a.semantic_actor, bounds_actor=a.bounds_actor)
            res = r.act(ref)
            self.assertEqual(res.status, "not_targetable", bad); self.assertTrue(res.stale_class)
        self.assertEqual(a.semantic, []); self.assertEqual(a.bounds, [])
        self.assertFalse(is_targetable(el("x", bounds=(0,0,0,10))))
    def test_fingerprint_excludes_id_and_bounds(self):
        f1 = fingerprint_of(el("axt_1:0", bounds=(0,0,10,10)))
        f2 = fingerprint_of(el("axt_9:7", bounds=(500,500,99,99)))
        self.assertEqual(f1.identity(), f2.identity())
    def test_semantic_states_identity_vs_meaning(self):
        # Veyrunn doctrine + Vince lane: identity and meaning verify
        # independently; UNKNOWN != ABSENT; UNKNOWN is a gate report.
        a = Actors(); s1 = snap([el("axt_1:0")]); ref = ElementRef.capture(s1, s1.elements[0], expected="Save")
        r = TargetResolver(lambda: s1, semantic_actor=a.semantic_actor, gate=allow_gate)
        res = r.act(ref, action_class="send")
        self.assertEqual(res.status, "acted"); self.assertEqual(r.context.semantic, PASS)
        ref_fail = ElementRef.capture(s1, s1.elements[0], expected="Never Present")
        res = r.act(ref_fail, action_class="navigate")
        self.assertEqual(res.status, "abstained"); self.assertEqual(res.semantic, FAIL)
        s_unk = snap([el("axt_1:0", _evidence_insufficient=True)])
        r2 = TargetResolver(lambda: s_unk, semantic_actor=a.semantic_actor, gate=allow_gate)
        res = r2.act(ref, action_class="send")
        self.assertEqual(res.status, "abstained"); self.assertEqual(res.semantic, UNKNOWN); self.assertTrue(res.gate_reported)
        self.assertTrue(any(rec.get("kind")=="semantic_unknown_report" for rec in r2.audit_records))
        res = r2.act(ref, action_class="navigate")  # UNKNOWN acts for observe/navigate, still reported
        self.assertEqual(res.status, "acted"); self.assertEqual(res.semantic, UNKNOWN)
        ref_none = ElementRef.capture(s1, s1.elements[0])  # no predicate -> ABSENT, distinct from UNKNOWN
        r3 = TargetResolver(lambda: s1, semantic_actor=a.semantic_actor)
        r3.resolve_at_injection(ref_none); self.assertEqual(r3.context.semantic, ABSENT)
    def test_rung_confidences_frozen(self):
        self.assertEqual(RUNG_CONFIDENCE, {"semantic":1.0,"bounds":0.8,"ocr":0.6,"vision":0.5,"ask":0.0})

if __name__ == "__main__": unittest.main()
