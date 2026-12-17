"""Gate translation battery: SnowFall <-> Hugr Gate HG-T1 adapter.

Unit tests for snowfall/brain/gate_translate.py - every entry of the
mapping in docs/GATE_TRANSLATION.md: request construction (spec
options, pinned backend, policy, state field order and content,
shaping cap, secrets never reaching the Gate) and response mapping
(each verdict through at p>=0.5; every unsettled shape refused).
Pure translation only; the wire behaviour is covered by SF-009.
"""
import json, math, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.gate import Proposal
from snowfall.brain.gate_translate import (BACKEND, MIN_SETTLED_PROBABILITY, STATE_CHAR_CAP,
    VERDICT_OPTIONS, TranslationRefused, decision_record_to_judge_request,
    proposal_to_judge_request, result_to_verdict_fields, shape_state)

def record(**kw):
    p = Proposal(command_id=kw.pop("command_id", "c1"), verb=kw.pop("verb", "move"), **kw)
    return p.to_record()

def result(value="allow", probability=0.9, **kw):
    out = {"value": value, "probability": probability, "distribution": {value: probability},
           "accepted": True, "backend": "keyword", "model": "fixture-model", "latency_ms": 1.0, "metadata": {}}
    out.update(kw); return out

class RequestConstruction(unittest.TestCase):
    def test_spec_options_exact_list(self):
        req = proposal_to_judge_request(record())
        self.assertEqual(req["spec"], {"type": "categorical", "options": ["allow", "confirm", "deny", "escalate"]})
        self.assertEqual(VERDICT_OPTIONS, ["allow", "confirm", "deny", "escalate"])
    def test_backend_pinned(self):
        self.assertEqual(proposal_to_judge_request(record())["backend"], "model-assisted")
        self.assertEqual(BACKEND, "model-assisted")
    def test_policy_exact(self):
        self.assertEqual(proposal_to_judge_request(record())["policy"], {"minimum_probability": 0.5})
        self.assertEqual(MIN_SETTLED_PROBABILITY, 0.5)
    def test_state_field_order(self):
        req = proposal_to_judge_request(record(task_id="t1", session_id="s1", source="planner", target="win-A", frame_seq=7, geometry_version=3))
        self.assertEqual(list(req["state"].keys()),
            ["text", "command_id", "task_id", "session_id", "source", "verb", "final_class",
             "class_hint", "speculative", "payload_fingerprint", "payload_preview", "frame_seq", "geometry_version"])
    def test_state_field_content(self):
        req = proposal_to_judge_request(record(task_id="t1", session_id="s1", source="voice", target="win-A", payload={"recipient": "a@example"}, frame_seq=7, geometry_version=3, speculative=True))
        st = req["state"]
        self.assertEqual(st["command_id"], "c1"); self.assertEqual(st["task_id"], "t1"); self.assertEqual(st["session_id"], "s1")
        self.assertEqual(st["source"], "voice"); self.assertEqual(st["verb"], "move"); self.assertEqual(st["final_class"], "send")  # rulebook: a recipient payload classifies as send
        self.assertEqual(st["speculative"], True); self.assertEqual(st["frame_seq"], "7"); self.assertEqual(st["geometry_version"], "3")
        self.assertEqual(json.loads(st["payload_preview"]), {"recipient": "a@example"})
        self.assertTrue(st["payload_fingerprint"])
        self.assertIn("SnowFall action judgment: a voice component proposes the action 'move' (action class send) targeting win-A.", st["text"])
        self.assertIn("Payload preview:", st["text"]); self.assertIn("Class hint: none.", st["text"]); self.assertIn("Speculative proposal: true.", st["text"])
        self.assertIn("allow it, require human confirmation, deny it, or escalate it to a human.", st["text"])
    def test_state_text_without_target(self):
        st = proposal_to_judge_request(record())["state"]
        self.assertNotIn("targeting", st["text"]); self.assertEqual(st["frame_seq"], ""); self.assertEqual(st["geometry_version"], "")
    def test_shaping_cap_enforced_on_oversized_record(self):
        big = record(payload={"note": "x" * 5000, "blob": "y" * 5000}, target="z" * 3000)
        req = proposal_to_judge_request(big)
        self.assertLessEqual(len(json.dumps(req["state"], ensure_ascii=False)), STATE_CHAR_CAP)
        self.assertEqual(req["state"]["text"][:22], "SnowFall action judgme")
    def test_shape_state_direct(self):
        shaped = shape_state({"a": "q" * 9000})
        self.assertLessEqual(len(json.dumps(shaped, ensure_ascii=False)), 2000)
        self.assertEqual(shape_state({"a": "short"}), {"a": "short"})
    def test_secret_value_nowhere_in_request(self):
        secret = "hunter2-fixture-secret-value"
        req = proposal_to_judge_request(record(verb="type", payload={"field": "Password", "site": "example", "secret": secret, "password": secret}))
        blob = json.dumps(req)
        self.assertNotIn(secret, blob)
        self.assertIn("<secret", req["state"]["payload_preview"])
    def test_text_payload_carries_only_fingerprint(self):
        secret_text = "my private message body fixture"
        req = proposal_to_judge_request(record(verb="type", payload={"text": secret_text}))
        self.assertNotIn(secret_text, json.dumps(req))
        preview = json.loads(req["state"]["payload_preview"])
        self.assertEqual(preview["text_len"], len(secret_text)); self.assertIn("text_sha256", preview)

class ResponseMapping(unittest.TestCase):
    def test_each_verdict_passes_through(self):
        for v in ("allow", "confirm", "deny", "escalate"):
            f = result_to_verdict_fields(result(value=v), "move", "navigate")
            self.assertEqual(f["verdict"], v); self.assertEqual(f["final_class"], "navigate")
            self.assertIn(f"value={v}", f["reason"]); self.assertIn("prob=0.90", f["reason"])
            self.assertIn("backend=keyword", f["reason"]); self.assertIn("model=fixture-model", f["reason"])
            self.assertEqual(f["summary"], f"move (navigate) \u2014 judged by Hugr Gate: {v}")
            self.assertEqual(f["risk_reason"], "action class navigate; gate probability 0.90")
    def test_probability_exactly_at_floor_passes(self):
        f = result_to_verdict_fields(result(probability=0.5), "move", "navigate")
        self.assertEqual(f["verdict"], "allow")
    def test_reason_carries_route_and_policy(self):
        f = result_to_verdict_fields(result(metadata={"route": "model", "policy_verdict": "pass"}), "move", "navigate")
        self.assertIn("route=model", f["reason"]); self.assertIn("policy=pass", f["reason"])
    def test_uncalibrated_confidence_noted(self):
        f = result_to_verdict_fields(result(metadata={"confidence_calibrated": False}), "move", "navigate")
        self.assertIn("model confidence uncalibrated", f["risk_reason"])
    def test_accepted_false_refuses(self):
        with self.assertRaises(TranslationRefused): result_to_verdict_fields(result(accepted=False), "move", "navigate")
    def test_accepted_missing_refuses(self):
        r = result(); del r["accepted"]
        with self.assertRaises(TranslationRefused): result_to_verdict_fields(r, "move", "navigate")
    def test_value_none_refuses(self):
        with self.assertRaises(TranslationRefused): result_to_verdict_fields(result(value=None), "move", "navigate")
    def test_unknown_value_refuses(self):
        with self.assertRaises(TranslationRefused): result_to_verdict_fields(result(value="maybe"), "move", "navigate")
    def test_probability_exactly_one_passes(self):
        f = result_to_verdict_fields(result(probability=1.0), "move", "navigate")
        self.assertEqual(f["verdict"], "allow")
    def test_probability_above_one_refuses(self):
        with self.assertRaises(TranslationRefused): result_to_verdict_fields(result(probability=1.5), "move", "navigate")
    def test_probability_just_above_one_refuses(self):
        with self.assertRaises(TranslationRefused): result_to_verdict_fields(result(probability=1.0000001), "move", "navigate")
    def test_probability_negative_refuses(self):
        with self.assertRaises(TranslationRefused): result_to_verdict_fields(result(probability=-0.25), "move", "navigate")
    def test_probability_below_floor_refuses(self):
        with self.assertRaises(TranslationRefused): result_to_verdict_fields(result(probability=0.49), "move", "navigate")
    def test_probability_missing_refuses(self):
        r = result(); del r["probability"]
        with self.assertRaises(TranslationRefused): result_to_verdict_fields(r, "move", "navigate")
    def test_bool_probability_refuses(self):
        with self.assertRaises(TranslationRefused): result_to_verdict_fields(result(probability=True), "move", "navigate")
    def test_nonfinite_probability_refuses(self):
        with self.assertRaises(TranslationRefused): result_to_verdict_fields(result(probability=math.nan), "move", "navigate")
    def test_non_dict_refuses(self):
        for bad in (None, [], "allow", 42):
            with self.assertRaises(TranslationRefused): result_to_verdict_fields(bad, "move", "navigate")

class DecideRequest(unittest.TestCase):
    def test_decide_request_construction(self):
        rec = {"kind": "mode_raise", "command_id": "decide-mode_raise-background-drive", "session_id": "s9", "task_id": "t9", "current_mode": "background", "requested_mode": "drive", "verb": "", "payload": {}}
        req = decision_record_to_judge_request(rec)
        self.assertEqual(req["spec"], {"type": "categorical", "options": ["allow", "confirm", "deny", "escalate"]})
        self.assertEqual(req["backend"], "model-assisted"); self.assertEqual(req["policy"], {"minimum_probability": 0.5})
        st = req["state"]
        self.assertEqual(list(st.keys()), ["text", "command_id", "kind", "session_id", "task_id", "current_mode", "requested_mode"])
        self.assertEqual(st["kind"], "mode_raise"); self.assertEqual(st["current_mode"], "background"); self.assertEqual(st["requested_mode"], "drive")
        self.assertIn("SnowFall session decision: mode_raise: change mode from 'background' to 'drive' (session s9, task t9).", st["text"])
    def test_decide_response_mapping_shared(self):
        f = result_to_verdict_fields(result(value="confirm"), "mode_raise", "")
        self.assertEqual(f["verdict"], "confirm"); self.assertEqual(f["final_class"], "")

if __name__ == "__main__": unittest.main()
