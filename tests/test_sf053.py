"""SF-053 battery: VR profile and Gate classes (Wave 9, VR pack).
Acceptance (docs/ROADMAP.md SF-053 + docs/VR-DESIGN.md):
- The VR profile stands beside desktop/Game: VR action classes
  (move, look, grab, press, teleport, speak, purchase, social, exit)
  map to desktop rulebook classes, dual-classified with the concrete
  payload - the stricter class wins; rulebook hard refusals deny.
- Modes binding: VR under Drive semantics; a Game-flavoured VR
  session under the Game profile's fast lane with the same
  exits-to-Gate rule; dry-run/guide/background refuse VR.
- Fail closed (SF-009): Gate unreachable -> observe/navigate only;
  confirm-floor classes and exit deny gate_unreachable_fail_closed.
- Vince steering: a coordinate action without a semantic predicate
  has semantic_gap=True and logs it; perception evidence NEVER
  clears the gap - evidence is not a predicate.
- The wearing line: present exactly when a VR session is live.
Pure classification/binding/posture tests: no live vrserver, no fake
control server. HONESTY: no VR application is driven here (SF-054);
the Gate profile is proven at the classification/binding layer with
the real SF-010 rulebook and SF-017 token machinery, not against a
live Hugr Gate server - live_proven=False.
"""
import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from snowfall.brain.privacy import SessionPosture
from snowfall.brain.rulebook import RulebookSettings
from snowfall.config import Config, load_config
from snowfall.vr.gate_profile import (GATE_CLASSES, VR_ACTIONS, VRProfile,
                                      bind_vr_session, classify_vr_action,
                                      from_config, judge_vr_action,
                                      vr_profile_for_mode, wearing_line)
from snowfall.vr.profiles import get_profile, load_profiles
from snowfall.vr.session import SessionInfo, VRSession

REPO = Path(__file__).resolve().parent.parent

# action -> (gate class, faculty, policy verdict, countdown, shows)
TABLE = {
    "move": ("navigate", "locomotion", "allow", 0.0, ()),
    "look": ("observe", "gaze", "allow", 0.0, ()),
    "grab": ("navigate", "articulation", "allow", 0.0, ()),
    "press": ("navigate", "articulation", "allow", 0.0, ()),
    "teleport": ("navigate", "locomotion", "allow", 0.0, ()),
    "speak": ("send", "voice", "confirm", 8.0, ("recipient",)),
    "purchase": ("purchase", "transaction", "confirm", 0.0, ("amount", "currency", "payee")),
    "social": ("send", "social", "confirm", 8.0, ("recipient",)),
    "exit": ("send", "exit", "confirm", 8.0, ("recipient",)),
}


class ClassificationTableTests(unittest.TestCase):
    def test_vr_actions_exact(self):
        self.assertEqual(VR_ACTIONS, ("move", "look", "grab", "press", "teleport",
                                      "speak", "purchase", "social", "exit"))
        self.assertEqual(set(GATE_CLASSES), set(VR_ACTIONS))
    def test_full_classification_table(self):
        for action, (gate, faculty, verdict, countdown, shows) in TABLE.items():
            c = classify_vr_action(action)
            self.assertEqual(c.gate_class, gate, action)
            self.assertEqual(c.final_class, gate, action)
            self.assertEqual(c.faculty, faculty, action)
            self.assertEqual(c.verdict, verdict, action)
            self.assertEqual(c.countdown_s, countdown, action)
            self.assertEqual(c.shows, shows, action)
            self.assertFalse(c.hard_refusal, action)
            self.assertFalse(c.semantic_gap, action)
    def test_requires_gate_floor(self):
        for action in ("speak", "purchase", "social", "exit"):
            self.assertTrue(classify_vr_action(action).requires_gate, action)
        for action in ("move", "look", "grab", "press", "teleport"):
            self.assertFalse(classify_vr_action(action).requires_gate, action)
    def test_stricter_wins_credential_payload_on_purchase(self):
        c = classify_vr_action("purchase", {"field": "password", "site": "bank.example"})
        self.assertEqual(c.final_class, "credentials")
        self.assertEqual(c.shows, ("field", "site"))
        d = judge_vr_action("purchase", {"field": "password", "site": "bank.example"})
        self.assertEqual(d.verdict, "confirm"); self.assertTrue(d.requires_confirmation)
    def test_stricter_wins_purchase_payload_on_speak(self):
        c = classify_vr_action("speak", {"amount": 12.5, "currency": "USD", "payee": "Shop"})
        self.assertEqual(c.final_class, "purchase")
        self.assertEqual(c.shows, ("amount", "currency", "payee"))
    def test_stricter_wins_recipient_on_move(self):
        c = classify_vr_action("move", {"recipient": "someone"})
        self.assertEqual(c.final_class, "send"); self.assertEqual(c.verdict, "confirm")
    def test_settings_plumb_through(self):
        settings = RulebookSettings(per_class={"navigate": "confirm"})
        c = classify_vr_action("move", settings=settings)
        self.assertEqual(c.verdict, "confirm")
        # The confirm floor cannot be lowered by settings (SF-010).
        settings2 = RulebookSettings(per_class={"purchase": "allow"})
        self.assertEqual(classify_vr_action("purchase", settings=settings2).verdict, "confirm")


class HardRefusalTests(unittest.TestCase):
    def test_typed_destructive_text_denies(self):
        d = judge_vr_action("press", {"text": "rm -rf /"})
        self.assertEqual(d.verdict, "deny"); self.assertTrue(d.hard_refusal)
        self.assertIn("hard_refusal", d.reason)
        self.assertFalse(d.requires_confirmation)
    def test_credential_site_mismatch_denies(self):
        payload = {"field": "password", "named_site": "bank.example", "target_site": "other.example"}
        d = judge_vr_action("purchase", payload)
        self.assertEqual(d.final_class, "credentials")
        self.assertEqual(d.verdict, "deny"); self.assertTrue(d.hard_refusal)
        self.assertIn("credential_site_mismatch", d.reason)
    def test_unidentified_target_window_denies(self):
        d = judge_vr_action("move", {"target_window_identified": False})
        self.assertEqual(d.verdict, "deny"); self.assertTrue(d.hard_refusal)


class JudgeTests(unittest.TestCase):
    def test_move_and_look_allow(self):
        for action in ("move", "look", "grab", "press"):
            d = judge_vr_action(action)
            self.assertEqual(d.verdict, "allow", action)
            self.assertFalse(d.requires_confirmation, action)
    def test_speak_and_social_confirm_with_countdown(self):
        for action in ("speak", "social"):
            d = judge_vr_action(action, {"recipient": "Debra Woods"})
            self.assertEqual(d.verdict, "confirm", action)
            self.assertTrue(d.requires_confirmation, action)
            self.assertEqual(d.countdown_s, 8.0, action)
            self.assertEqual(d.shows, ("recipient",), action)
    def test_purchase_confirm_shows_amount_currency_payee(self):
        d = judge_vr_action("purchase", {"amount": 9.99, "currency": "USD", "payee": "Store"})
        self.assertEqual(d.verdict, "confirm")
        self.assertEqual(d.shows, ("amount", "currency", "payee"))
        self.assertTrue(d.requires_confirmation)
    def test_teleport_in_environment_allows_but_exit_confirms(self):
        self.assertEqual(judge_vr_action("teleport").verdict, "allow")
        d = judge_vr_action("exit")
        self.assertEqual(d.verdict, "confirm"); self.assertTrue(d.requires_confirmation)
        self.assertIn("exits_to_gate", d.reason)
    def test_unknown_action_denies(self):
        d = judge_vr_action("fly")
        self.assertEqual(d.verdict, "deny"); self.assertIn("unknown_vr_action", d.reason)
        self.assertEqual(classify_vr_action("fly").verdict, "deny")
    def test_decision_record_shape(self):
        rec = judge_vr_action("speak", {"recipient": "x"}).to_record()
        for key in ("vr_action", "final_class", "verdict", "reason", "requires_confirmation",
                    "semantic_gap", "faculty", "fast_lane", "classification"):
            self.assertIn(key, rec)
        self.assertEqual(rec["classification"]["gate_class"], "send")


class GateUnreachableTests(unittest.TestCase):
    def test_local_ceiling_allows_observe_and_navigate(self):
        for action in ("look", "move", "grab", "press", "teleport"):
            d = judge_vr_action(action, gate_available=False)
            self.assertEqual(d.verdict, "allow", action)
            self.assertEqual(d.reason, "gate_unreachable_local_ceiling", action)
    def test_confirm_floor_and_exit_fail_closed(self):
        for action, payload in (("speak", {"recipient": "x"}), ("social", {"recipient": "x"}),
                                ("purchase", {"amount": 1.0}), ("exit", None)):
            d = judge_vr_action(action, payload, gate_available=False)
            self.assertEqual(d.verdict, "deny", action)
            self.assertEqual(d.reason, "gate_unreachable_fail_closed", action)
            self.assertFalse(d.requires_confirmation, action)


class ProfileAndModeBindingTests(unittest.TestCase):
    def test_drive_profile(self):
        p = vr_profile_for_mode("drive")
        self.assertEqual(p.name, "vr"); self.assertEqual(p.base_mode, "drive")
        self.assertFalse(p.fast_lane); self.assertTrue(p.exits_to_gate)
        self.assertFalse(p.live_proven); self.assertEqual(p.gate_classes, GATE_CLASSES)
    def test_game_profile_fast_lane_exits_still_gate(self):
        p = vr_profile_for_mode("game")
        self.assertEqual(p.base_mode, "game"); self.assertTrue(p.fast_lane)
        self.assertTrue(p.exits_to_gate)
        d = judge_vr_action("exit", profile=p)
        self.assertEqual(d.verdict, "confirm"); self.assertTrue(d.fast_lane)
        d2 = judge_vr_action("purchase", {"amount": 3.0}, profile=p)
        self.assertEqual(d2.verdict, "confirm"); self.assertTrue(d2.fast_lane)
        self.assertEqual(judge_vr_action("move", profile=p).verdict, "allow")
    def test_game_flavoured_flag(self):
        p = vr_profile_for_mode("drive", game_flavoured=True)
        self.assertEqual(p.base_mode, "game"); self.assertTrue(p.fast_lane)
    def test_profile_rejects_other_modes(self):
        with self.assertRaises(ValueError): vr_profile_for_mode("guide")
        with self.assertRaises(ValueError): VRProfile(base_mode="guide")
    def test_bind_refusals(self):
        for mode in ("dry-run", "guide"):
            rec = bind_vr_session(mode)
            self.assertFalse(rec["bound"], mode)
            self.assertIn("holds no VR input capability", rec["reason"], mode)
            self.assertIsNone(rec["token"], mode)
        rec = bind_vr_session("background")
        self.assertFalse(rec["bound"])
        self.assertIn("names a desktop target, not a VR environment", rec["reason"])
        rec = bind_vr_session("bogus")
        self.assertFalse(rec["bound"]); self.assertIn("unknown_mode", rec["reason"])
    def test_bind_drive_standard(self):
        rec = bind_vr_session("drive", session_id="sess-53")
        self.assertTrue(rec["bound"]); self.assertEqual(rec["session_id"], "sess-53")
        self.assertFalse(rec["fast_lane"]); self.assertTrue(rec["exits_to_gate"])
        self.assertEqual(rec["profile"].base_mode, "drive")
        self.assertTrue(rec["token"]["has_input_capability"])
        self.assertEqual(rec["token"]["actuator_kind"], "seat")
        self.assertEqual(rec["token"]["input_profile"], "standard")
    def test_bind_game_fast_lane(self):
        rec = bind_vr_session("game")
        self.assertTrue(rec["bound"]); self.assertTrue(rec["fast_lane"])
        self.assertTrue(rec["exits_to_gate"])
        self.assertEqual(rec["profile"].base_mode, "game")
        self.assertEqual(rec["token"]["actuator_kind"], "seat")
        self.assertEqual(rec["token"]["input_profile"], "game")


class SemanticGapTests(unittest.TestCase):
    def test_coordinate_action_without_semantic_gaps_and_logs(self):
        for action, payload in (("move", {"position": [1.0, 1.6, -2.0]}),
                                ("teleport", {"target_coordinates": [0.0, 0.0, -3.0]}),
                                ("grab", {"pose": {"position": [0.1, 1.2, -0.4]}}),
                                ("press", {"coordinates": [0.2, 1.1, -0.5]})):
            c = classify_vr_action(action, payload)
            self.assertTrue(c.semantic_gap, action)
            self.assertTrue(any(r.get("kind") == "semantic_gap" for r in c.log), action)
    def test_perception_evidence_never_clears_the_gap(self):
        c = classify_vr_action("move", {"position": [1.0, 1.6, -2.0]},
                               perception_evidence="excellent")
        self.assertTrue(c.semantic_gap)
        d = judge_vr_action("teleport", {"position": [0.0, 0.0, -1.0]},
                            perception_evidence={"clarity": "perfect", "confidence": 1.0})
        self.assertTrue(d.semantic_gap)
    def test_semantic_predicate_clears_the_gap(self):
        c = classify_vr_action("move", {"position": [1.0, 1.6, -2.0]},
                               semantic="the red door", perception_evidence="excellent")
        self.assertFalse(c.semantic_gap)
        self.assertFalse(any(r.get("kind") == "semantic_gap" for r in c.log))
    def test_no_coordinates_no_gap_and_caller_log(self):
        log = []
        c = classify_vr_action("move", {}, log=log)
        self.assertFalse(c.semantic_gap); self.assertEqual(log, [])
        c2 = classify_vr_action("move", {"position": [0, 0, 0]}, log=log)
        self.assertTrue(c2.semantic_gap)
        self.assertEqual(len(log), 1); self.assertEqual(log[0]["kind"], "semantic_gap")
    def test_non_coordinate_action_no_gap(self):
        c = classify_vr_action("speak", {"position": [1, 2, 3]})
        self.assertFalse(c.semantic_gap)


class WearingLineTests(unittest.TestCase):
    def setUp(self):
        self.quest3 = get_profile(load_profiles(), "quest3")
    def test_exact_line_when_live(self):
        self.assertEqual(wearing_line(self.quest3, live=True),
                         "wearing: Meta Quest 3 (virtual, SteamVR)")
    def test_absent_when_not_live_or_no_profile(self):
        self.assertIsNone(wearing_line(self.quest3, live=False))
        self.assertIsNone(wearing_line(None, live=True))
        self.assertIsNone(wearing_line(None, live=False))
    def test_vr_session_wearing_line_follows_liveness(self):
        with tempfile.TemporaryDirectory() as tmp:
            session = VRSession(Config(vr_enabled=True), state_dir=Path(tmp))
            self.assertIsNone(session.wearing_line())  # not started
            session._process = object()  # a held vrserver process
            session.info = SessionInfo(session_id="t", profile_key="quest3", driver_dir="")
            self.assertEqual(session.wearing_line(),
                             "wearing: Meta Quest 3 (virtual, SteamVR)")
            session._process = None
            self.assertIsNone(session.wearing_line())


class _FakeVRSession:
    def __init__(self, line): self._line = line
    def wearing_line(self): return self._line


class _FakeSession:
    def __init__(self, config): self.config = config


class PostureTests(unittest.TestCase):
    def test_default_render_has_no_wearing_line(self):
        posture = SessionPosture(Config())
        self.assertNotIn("wearing:", posture.render_text())
        plain = SessionPosture.from_session(_FakeSession(Config()))
        self.assertEqual(plain.render_text(), posture.render_text())
    def test_wearing_line_appended_when_live_vr_session_passed(self):
        line = "wearing: Meta Quest 3 (virtual, SteamVR)"
        posture = SessionPosture.from_session(_FakeSession(Config()),
                                              vr_session=_FakeVRSession(line))
        self.assertTrue(posture.render_text().endswith(line))
        quiet = SessionPosture.from_session(_FakeSession(Config()),
                                            vr_session=_FakeVRSession(None))
        self.assertNotIn("wearing:", quiet.render_text())
    def test_direct_param(self):
        posture = SessionPosture(Config(), vr_wearing_line="wearing: Valve Index (virtual, SteamVR)")
        self.assertIn("wearing: Valve Index (virtual, SteamVR)", posture.render_text())


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        cfg = load_config(REPO / "config.example.toml")
        self.assertFalse(cfg.vr_game_flavoured)
        self.assertEqual(from_config(cfg).base_mode, "drive")
    def test_toml_game_flavoured(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"; path.write_text("[vr]\ngame_flavoured = true\n", encoding="utf-8")
            cfg = load_config(path)
            self.assertTrue(cfg.vr_game_flavoured)
            p = from_config(cfg)
            self.assertEqual(p.base_mode, "game"); self.assertTrue(p.fast_lane)
            self.assertTrue(p.exits_to_gate)
    def test_env_game_flavoured(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.toml"; path.write_text("[vr]\ngame_flavoured = false\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"SNOWFALL_VR_GAME_FLAVOURED": "true"}):
                cfg = load_config(path)
            self.assertTrue(cfg.vr_game_flavoured)
            with mock.patch.dict(os.environ, {"SNOWFALL_VR_GAME_FLAVOURED": "false"}):
                self.assertFalse(load_config(path).vr_game_flavoured)


if __name__ == "__main__":
    unittest.main()


class TestGeminiSandboxAuditFixes(unittest.TestCase):
    """Gemini's SF-053 sandbox audit (2026-12-15) found two defects:
    a mode-refusal bypass in vr_profile_for_mode and a silently dropped
    game_flavoured flag in bind_vr_session. Both are pinned here."""

    def test_profile_refuses_invalid_mode_even_when_game_flavoured(self):
        for bad in ("dry-run", "guide", "background", "bogus"):
            with self.assertRaises(ValueError):
                vr_profile_for_mode(bad, game_flavoured=True)

    def test_bind_forwards_game_flavoured(self):
        rec = bind_vr_session("drive", game_flavoured=True,
                                           session_id="audit-fix-1")
        self.assertTrue(rec["bound"])
        self.assertTrue(rec["profile"].game_flavoured)
        self.assertTrue(rec["fast_lane"])
