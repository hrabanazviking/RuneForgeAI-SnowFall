"""SF-075 battery: challenges and puzzles (C-206). Real code
paths: classification by kind from the percept's own evidence;
solving with the house eyes/hands fixtures (tiles by label and
confidence, OCR text typed, slider dragged, checkbox ticked,
pattern worked openly - arithmetic/geometric, never guessed);
grading ONLY by the door opening (actions with a closed door
are failed attempts); every attempt journaled; per-kind solve
rates in the Atlas book (unknown kinds report None); every
solve judged by Hugr Gate BEFORE any hand moves (deny /
escalate / unreachable / unconfirmed-confirm all act on
nothing); attestation-demanding challenges escalate to the
human with zero actions and nothing faked; config via TOML/env
only with require_gate and escalate_on_attestation locked on.
Fixture world; live_proven=False."""
import os, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.gate import Gatekeeper, HugrGateClient, Verdict
from snowfall.brain.challenges import (ChallengeConfig, ChallengePercept,
    ChallengeRefused, ChallengeSolver, Element, FixtureDoor, FixtureHands,
    SolveRateBook, classify)
from snowfall.config import load_config

class StubGateClient:
    def __init__(self, verdict): self.verdict = verdict; self.configured = True; self.judged = []
    def health(self): return True
    def judge(self, proposal):
        self.judged.append(proposal)
        return Verdict(verdict=self.verdict, final_class="navigate", reason="stub gate",
            command_id=proposal.command_id, payload_fingerprint=proposal.fingerprint,
            expires_in_s=60.0, summary="solve challenge", risk_reason="navigate class", issued_mono=time.monotonic())

def solver(verdict="allow", **cfgkw):
    gate = Gatekeeper(client=StubGateClient(verdict))
    return ChallengeSolver(gatekeeper=gate, config=ChallengeConfig(**cfgkw)), gate

TILES = ChallengePercept(prompt="Select all images with bicycles", target_concept="bicycle", site="example.test", elements=[
    Element("t1", "tile", "bicycle on road", 0.9), Element("t2", "tile", "car", 0.95),
    Element("t3", "tile", "bicycle bell", 0.8), Element("t4", "tile", "bicycle faded", 0.2),
    Element("v", "button", "verify", 1.0)])
TEXT = ChallengePercept(ocr_text="xK 9 qZ", site="example.test", elements=[Element("in", "textbox", "answer", 1.0)])
SLIDER = ChallengePercept(slider_target=0.75, elements=[Element("s", "slider", "slide to verify", 1.0)])
CHECK = ChallengePercept(prompt="I'm not a robot", elements=[Element("cb", "checkbox", "not a robot", 1.0)])
LOGIC = ChallengePercept(prompt="What comes next in the sequence?", sequence=[2, 4, 8, 16], options=["24", "32", "20"],
    elements=[Element("o1", "option", "24"), Element("o2", "option", "32"), Element("o3", "option", "20")])

class ClassifyTests(unittest.TestCase):
    def test_each_kind_classified(self):
        self.assertEqual(classify(TILES)[0], "image_selection")
        self.assertEqual(classify(TEXT)[0], "distorted_text")
        self.assertEqual(classify(SLIDER)[0], "slider")
        self.assertEqual(classify(CHECK)[0], "checkbox")
        self.assertEqual(classify(LOGIC)[0], "logic_pattern")
    def test_unknown_and_attestation(self):
        self.assertEqual(classify(ChallengePercept())[0], "unknown")
        self.assertEqual(classify(ChallengePercept(attestation_required=True))[0], "attestation")

class SolveTests(unittest.TestCase):
    def test_image_selection_clicks_only_confident_matches(self):
        svc, gate = solver(); hands = FixtureHands()
        rep = svc.solve(TILES, hands=hands, door=FixtureDoor(1))
        self.assertEqual(rep.status, "solved"); self.assertTrue(rep.door_open); self.assertFalse(rep.live_proven)
        clicked = [a["target"] for a in hands.actions if a["action"] == "click"]
        self.assertEqual(clicked, ["t1", "t3", "v"])  # low-confidence t4 and the car untouched
    def test_distorted_text_typed_from_ocr(self):
        svc, gate = solver(); hands = FixtureHands()
        rep = svc.solve(TEXT, hands=hands, door=FixtureDoor(1))
        self.assertEqual(rep.status, "solved")
        self.assertEqual(hands.actions, [{"action": "type", "target": "in", "text_len": 5}])
    def test_slider_and_checkbox(self):
        svc, gate = solver(); hands = FixtureHands()
        self.assertEqual(svc.solve(SLIDER, hands=hands, door=FixtureDoor(1)).status, "solved")
        self.assertEqual(hands.actions[0], {"action": "drag", "target": "s", "to": 0.75})
        svc2, _ = solver(); hands2 = FixtureHands()
        self.assertEqual(svc2.solve(CHECK, hands=hands2, door=FixtureDoor(1)).status, "solved")
        self.assertEqual(hands2.actions, [{"action": "click", "target": "cb"}])
    def test_logic_pattern_worked_not_guessed(self):
        svc, gate = solver(); hands = FixtureHands()
        rep = svc.solve(LOGIC, hands=hands, door=FixtureDoor(1))
        self.assertEqual(rep.status, "solved"); self.assertEqual(hands.actions, [{"action": "click", "target": "o2"}])
        svc2, _ = solver(); hands2 = FixtureHands()
        hard = ChallengePercept(sequence=[1, 7, 3, 9], options=["5"], elements=[Element("x", "option", "5")])
        rep2 = svc2.solve(hard, hands=hands2, door=FixtureDoor(1))
        self.assertEqual(rep2.status, "unresolved"); self.assertEqual(hands2.actions, [])  # no guess
    def test_door_closed_is_failure_and_retried_to_max(self):
        svc, gate = solver(max_attempts=2); hands = FixtureHands()
        rep = svc.solve(CHECK, hands=hands, door=FixtureDoor(99))
        self.assertEqual(rep.status, "failed"); self.assertFalse(rep.door_open); self.assertEqual(rep.attempts, 2)
        self.assertEqual(svc.rates.rate("checkbox"), 0.0)
    def test_door_opens_on_second_attempt(self):
        svc, gate = solver(max_attempts=2)
        rep = svc.solve(CHECK, door=FixtureDoor(2))
        self.assertEqual(rep.status, "solved"); self.assertEqual(rep.attempts, 2)
        self.assertEqual(svc.rates.rate("checkbox"), 0.5)
    def test_attempts_journaled_and_rates_per_kind(self):
        svc, gate = solver()
        svc.solve(TILES, door=FixtureDoor(1)); svc.solve(CHECK, door=FixtureDoor(99))
        kinds = [e["kind"] for e in svc.log]
        self.assertIn("challenge_attempt", kinds); self.assertIn("challenge_done", kinds)
        snap = svc.rates_snapshot()
        self.assertEqual(snap["image_selection"]["rate"], 1.0); self.assertEqual(snap["checkbox"]["rate"], 0.0)
        self.assertIsNone(SolveRateBook().rate("slider"))  # no attempts = unknown, not fabricated
    def test_no_matching_tile_unresolved_no_actions(self):
        svc, gate = solver(); hands = FixtureHands()
        rep = svc.solve(ChallengePercept(target_concept="spaceship", elements=[Element("t", "tile", "car", 0.9)]), hands=hands, door=FixtureDoor(1))
        self.assertEqual(rep.status, "unresolved"); self.assertEqual(hands.actions, [])

class GateAndAttestationTests(unittest.TestCase):
    def test_gate_deny_acts_on_nothing(self):
        svc, gate = solver(verdict="deny"); hands = FixtureHands()
        rep = svc.solve(CHECK, hands=hands, door=FixtureDoor(1))
        self.assertEqual(rep.status, "denied"); self.assertEqual(hands.actions, []); self.assertEqual(svc.rates_snapshot(), {})
    def test_gate_escalate_acts_on_nothing(self):
        svc, gate = solver(verdict="escalate"); hands = FixtureHands()
        rep = svc.solve(CHECK, hands=hands, door=FixtureDoor(1))
        self.assertEqual(rep.status, "escalated"); self.assertEqual(hands.actions, [])
    def test_unreachable_gate_fails_closed(self):
        gate = Gatekeeper(client=HugrGateClient(""))
        svc = ChallengeSolver(gatekeeper=gate); hands = FixtureHands()
        rep = svc.solve(CHECK, hands=hands, door=FixtureDoor(1))
        self.assertEqual(rep.status, "denied"); self.assertIn("fail_closed", rep.reason); self.assertEqual(hands.actions, [])
    def test_no_gate_no_solve(self):
        svc = ChallengeSolver(gatekeeper=None)
        with self.assertRaises(ChallengeRefused): svc.solve(CHECK, door=FixtureDoor(1))
    def test_confirm_flow_acts_only_after_approval(self):
        svc, gate = solver(verdict="confirm"); hands = FixtureHands()
        rep = svc.solve(CHECK, hands=hands, door=FixtureDoor(1))
        self.assertEqual(rep.status, "confirm_pending"); self.assertEqual(hands.actions, [])
        denied = svc.confirm_and_solve(rep.command_id)
        self.assertEqual(denied.status, "denied"); self.assertEqual(hands.actions, [])
        proposal = svc._pending[rep.command_id][0]
        self.assertTrue(gate.approve(rep.command_id, proposal))
        rep2 = svc.confirm_and_solve(rep.command_id)
        self.assertEqual(rep2.status, "solved"); self.assertEqual(len(hands.actions), 1)
    def test_attestation_escalates_with_zero_actions(self):
        svc, gate = solver(); hands = FixtureHands()
        rep = svc.solve(ChallengePercept(attestation_required=True, elements=[Element("cb", "checkbox", "attest", 1.0)]), hands=hands, door=FixtureDoor(1))
        self.assertEqual(rep.status, "escalated"); self.assertEqual(rep.attempts, 0); self.assertEqual(hands.actions, [])
        self.assertEqual(gate.client.judged, [])  # escalation precedes any solving proposal
        self.assertEqual(svc.rates_snapshot(), {})  # never recorded as an attempt, never faked
    def test_attestation_escalation_cannot_be_disabled(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "c.toml"); p.write_text("[challenges]\nescalate_on_attestation = false\n")
            with self.assertRaises(ValueError): load_config(p)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "c.toml"); p.write_text("[challenges]\nrequire_gate = false\n")
            with self.assertRaises(ValueError): load_config(p)

class ConfigTests(unittest.TestCase):
    def test_defaults_env_toml(self):
        c = load_config(); self.assertTrue(c.challenges_enabled); self.assertTrue(c.challenges_require_gate)
        self.assertEqual(c.challenges_max_attempts, 2); self.assertTrue(c.challenges_escalate_on_attestation)
        os.environ["SNOWFALL_CHALLENGES_MAX_ATTEMPTS"] = "3"
        try: self.assertEqual(load_config().challenges_max_attempts, 3)
        finally: del os.environ["SNOWFALL_CHALLENGES_MAX_ATTEMPTS"]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "c.toml"); p.write_text("[challenges]\nmin_confidence = 0.7\n")
            self.assertEqual(load_config(p).challenges_min_confidence, 0.7)
    def test_state_honest(self):
        svc, _ = solver(); s = svc.state(); self.assertFalse(s["live_proven"]); self.assertTrue(s["require_gate"])

if __name__ == "__main__": unittest.main()
