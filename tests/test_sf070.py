"""SF-070 battery: Overlay fluency (C-201). Real code paths only:
overlays (Steam, Discord, GPU, recording, SnowFall's own) perceived
as their own surfaces - presence, input focus, stacking order;
opened/navigated/dismissed deliberately; overlay chrome never
mistaken for the application; a mid-action overlay is a perception
event (pause the intention, address the overlay, return). Fixture
world; live_proven=False throughout."""
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.client.overlays import (OVERLAY_KINDS, MemoryOverlayBackend,
    OverlayConfig, OverlayEscalation, OverlayService, OverlaySurface,
    OverlaysRefused, kind_info, overlay_kinds)
from snowfall.config import load_config

class FakeClock:
    def __init__(self): self.now = 1000.0; self.sleeps = []
    def __call__(self): return self.now
    def sleep(self, ms): self.sleeps.append(ms); self.now += ms / 1000.0

APP = {"play": (100.0, 100.0, 80.0, 40.0), "settings": (100.0, 200.0, 80.0, 40.0),
       "quit": (100.0, 300.0, 80.0, 40.0)}
# 'play' centre (140,120) sits inside the default overlay rect
# (340,150,...) ? no - overlay rect below covers settings/quit area.
OVERLAY_RECT = (80.0, 180.0, 400.0, 300.0)  # covers settings + quit centres

def surface(kind, oid=None, rect=OVERLAY_RECT, focus=True):
    info = OVERLAY_KINDS[kind]
    elements = {lbl: (rect[0] + 20.0 + 60.0 * i, rect[1] + 20.0, 50.0, 30.0)
                for i, lbl in enumerate(info["chrome"])}
    return OverlaySurface(oid or kind + "-x", kind, tuple(rect), elements, focus)

def make_service(**cfgkw):
    clock = FakeClock()
    backend = MemoryOverlayBackend(app_elements=APP)
    svc = OverlayService(backend, config=OverlayConfig(**cfgkw), clock=clock, sleeper=clock.sleep)
    return svc, backend, clock

class KindDataTests(unittest.TestCase):
    def test_all_kinds_are_named_data(self):
        self.assertEqual(set(overlay_kinds()), {"steam", "discord", "gpu", "recording", "snowfall_own", "unknown"})
        for k in ("steam", "discord", "gpu", "recording"):
            self.assertTrue(kind_info(k)["chrome"], k); self.assertTrue(kind_info(k)["dismiss"], k)
    def test_unknown_kind_name_refused(self):
        with self.assertRaises(OverlaysRefused): kind_info("twitch")
        svc, _, _ = make_service()
        with self.assertRaises(OverlaysRefused): svc.open_overlay("twitch")
    def test_disabled_by_config_refused(self):
        svc, _, _ = make_service(enabled=False)
        with self.assertRaises(OverlaysRefused): svc.perceive()
        with self.assertRaises(OverlaysRefused): svc.open_overlay("steam")

class PerceptionTests(unittest.TestCase):
    def test_empty_world_perceives_application_only(self):
        svc, _, _ = make_service(); r = svc.perceive()
        self.assertEqual(r.present, ()); self.assertIsNone(r.topmost)
        self.assertEqual(r.focus_owner, "application"); self.assertFalse(r.own_present)
        self.assertTrue(r.proven); self.assertFalse(r.live_proven)
    def test_presence_stacking_and_focus(self):
        svc, backend, _ = make_service()
        backend.push_overlay(surface("steam", "steam-1"))
        backend.push_overlay(surface("discord", "discord-1"))
        r = svc.perceive()
        self.assertEqual(r.present, ("steam-1", "discord-1"))  # bottom to top
        self.assertEqual(r.kinds, ("steam", "discord")); self.assertEqual(r.topmost, "discord-1")
        self.assertEqual(r.focus_owner, "discord-1")
    def test_chrome_never_mistaken_for_application(self):
        svc, backend, _ = make_service()
        backend.push_overlay(surface("steam", "steam-1"))
        self.assertEqual(svc.classify_element("steam_close"), "steam-1")
        self.assertEqual(svc.classify_element("play"), "application")
        self.assertIsNone(svc.classify_element("no_such_thing"))
    def test_point_classification_follows_stacking(self):
        svc, backend, _ = make_service()
        self.assertEqual(svc.classify_point(140.0, 220.0), "application")
        backend.push_overlay(surface("steam", "steam-1"))
        self.assertEqual(svc.classify_point(140.0, 220.0), "steam-1")
        self.assertEqual(svc.classify_point(140.0, 120.0), "application")  # play, uncovered
    def test_covered_app_element_is_occluded_not_actionable(self):
        svc, backend, _ = make_service()
        self.assertFalse(svc.is_occluded("settings"))
        backend.push_overlay(surface("steam", "steam-1"))
        self.assertTrue(svc.is_occluded("settings")); self.assertTrue(svc.is_occluded("quit"))
        self.assertFalse(svc.is_occluded("play"))
        with self.assertRaises(OverlaysRefused): svc.is_occluded("ghost")
    def test_own_overlay_present_but_never_focus_owner(self):
        svc, backend, _ = make_service()
        backend.push_overlay(surface("snowfall_own", "own-1"))
        r = svc.perceive()
        self.assertTrue(r.own_present); self.assertIsNone(r.topmost)
        self.assertEqual(r.focus_owner, "application")
        self.assertFalse(svc.is_occluded("settings"))  # own overlay never occludes

class OpenNavigateDismissTests(unittest.TestCase):
    def test_open_each_foreign_kind_deliberately(self):
        for kind in ("steam", "discord", "gpu", "recording"):
            svc, backend, _ = make_service()
            r = svc.open_overlay(kind)
            self.assertTrue(r.proven, (kind, r.reasons)); self.assertEqual(r.kind, kind)
            self.assertEqual(r.focus_owner, r.overlay_id); self.assertFalse(r.live_proven)
            self.assertEqual(backend.read_back()["kinds"][r.overlay_id], kind)
    def test_open_own_or_triggerless_refused(self):
        svc, _, _ = make_service()
        with self.assertRaises(OverlaysRefused): svc.open_overlay("snowfall_own")
        with self.assertRaises(OverlaysRefused): svc.open_overlay("unknown")
    def test_navigate_cycles_within_overlay_only(self):
        svc, backend, _ = make_service(); r = svc.open_overlay("steam")
        first = r.focused_element; self.assertEqual(first, "steam_close")
        n = svc.navigate(r.overlay_id)
        self.assertTrue(n.proven, n.reasons); self.assertEqual(n.focused_element, "steam_friends")
        n = svc.navigate(r.overlay_id, steps=2)  # wraps: friends -> screenshot -> close
        self.assertEqual(n.focused_element, "steam_close")
        self.assertEqual(backend.read_back()["focus_owner"], r.overlay_id)
    def test_navigate_absent_or_own_refused(self):
        svc, backend, _ = make_service()
        with self.assertRaises(OverlaysRefused): svc.navigate("ghost")
        backend.push_overlay(surface("snowfall_own", "own-1"))
        with self.assertRaises(OverlaysRefused): svc.navigate("own-1")
    def test_dismiss_by_close_button_returns_focus(self):
        svc, backend, _ = make_service(); r = svc.open_overlay("steam")
        d = svc.dismiss(r.overlay_id, method="close_button")
        self.assertTrue(d.proven, d.reasons); self.assertEqual(d.focus_owner, "application")
        self.assertEqual(backend.read_back()["stack"], ())
    def test_dismiss_by_escape_where_kind_allows(self):
        svc, _, _ = make_service(); r = svc.open_overlay("steam")
        self.assertTrue(svc.dismiss(r.overlay_id, method="escape").proven)
    def test_wrong_dismiss_method_refused_by_name(self):
        svc, _, _ = make_service(); r = svc.open_overlay("discord")  # no escape in its methods
        with self.assertRaises(OverlaysRefused): svc.dismiss(r.overlay_id, method="escape")
        self.assertTrue(svc.dismiss(r.overlay_id, method="close_button").proven)
    def test_dismiss_absent_refused(self):
        svc, _, _ = make_service()
        with self.assertRaises(OverlaysRefused): svc.dismiss("ghost")
    def test_stack_dismisses_top_first_revealing_beneath(self):
        svc, backend, _ = make_service()
        a = svc.open_overlay("steam"); b = svc.open_overlay("discord")
        self.assertEqual(svc.perceive().topmost, b.overlay_id)
        svc.dismiss(b.overlay_id)
        r = svc.perceive(); self.assertEqual(r.topmost, a.overlay_id); self.assertEqual(r.focus_owner, a.overlay_id)
        svc.dismiss(a.overlay_id); self.assertEqual(svc.perceive().focus_owner, "application")
    def test_unknown_overlay_escalates_never_dismissed_blindly(self):
        svc, backend, _ = make_service()
        backend.push_overlay(OverlaySurface("mystery-1", "unknown", OVERLAY_RECT, {}, True))
        with self.assertRaises(OverlayEscalation): svc.dismiss("mystery-1", method="close_button")
        self.assertIn("mystery-1", backend.read_back()["stack"])  # still there, honestly

class BlockedActionTests(unittest.TestCase):
    def test_app_action_blocked_under_overlay_never_lands(self):
        svc, backend, _ = make_service(); svc.open_overlay("steam")
        r = svc.act_on_app("play")
        self.assertFalse(r.proven); self.assertTrue(r.reasons)
        self.assertEqual(backend.read_back()["app_actions"], [])
        self.assertEqual(len(backend.read_back()["blocked_actions"]), 1)
    def test_app_action_lands_when_no_overlay(self):
        svc, backend, _ = make_service()
        r = svc.act_on_app("play")
        self.assertTrue(r.proven); self.assertEqual(len(backend.read_back()["app_actions"]), 1)
        with self.assertRaises(OverlaysRefused): svc.act_on_app("ghost")

class MidActionEventTests(unittest.TestCase):
    def test_mid_action_overlay_pauses_addresses_returns(self):
        svc, backend, _ = make_service()
        r = svc.run_intention("open_settings", ["play", "settings", "quit"],
                              appear_at=1, appear=surface("steam", "steam-mid"))
        self.assertTrue(r.proven, r.reasons); self.assertTrue(r.paused); self.assertTrue(r.resumed)
        self.assertEqual(r.completed_steps, ("play", "settings", "quit")); self.assertEqual(r.blocked, ())
        self.assertEqual(len(r.events), 1); self.assertEqual(r.events[0]["overlay_kind"], "steam")
        self.assertEqual(r.addressed, (("steam-mid", "close_button"),))
        self.assertEqual(backend.read_back()["stack"], ()); self.assertFalse(r.live_proven)
        self.assertEqual(len(backend.read_back()["app_actions"]), 3)
    def test_mid_action_left_overlay_blocks_the_rest_honestly(self):
        svc, backend, _ = make_service()
        r = svc.run_intention("open_settings", ["play", "settings"],
                              appear_at=1, appear=surface("steam", "steam-mid"), address="leave")
        self.assertFalse(r.proven); self.assertTrue(r.paused); self.assertFalse(r.resumed)
        self.assertEqual(r.completed_steps, ("play",)); self.assertEqual(r.blocked, ("settings",))
        self.assertIn("steam-mid", backend.read_back()["stack"])
    def test_mid_action_unknown_overlay_escalates(self):
        svc, backend, _ = make_service()
        with self.assertRaises(OverlayEscalation):
            svc.run_intention("x", ["play", "settings"], appear_at=1,
                              appear=OverlaySurface("mystery-1", "unknown", OVERLAY_RECT, {}, True))
    def test_intention_without_overlay_runs_straight(self):
        svc, _, _ = make_service()
        r = svc.run_intention("plain", ["play", "quit"])
        self.assertTrue(r.proven, r.reasons); self.assertFalse(r.paused); self.assertEqual(r.events, ())
    def test_intention_unknown_element_refused(self):
        svc, _, _ = make_service()
        with self.assertRaises(OverlaysRefused): svc.run_intention("x", ["ghost"])
    def test_own_overlay_appearing_mid_action_never_pauses(self):
        svc, backend, _ = make_service()
        backend.push_overlay(surface("snowfall_own", "own-1"))
        r = svc.run_intention("plain", ["play", "settings"])
        self.assertTrue(r.proven, r.reasons); self.assertFalse(r.paused)

class ConfigTests(unittest.TestCase):
    def test_example_toml_carries_overlays_section(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        self.assertTrue(c.overlays_enabled); self.assertTrue(c.overlays_require_proof)
        self.assertEqual(c.overlays_focus_settle_ms, 30.0); self.assertEqual(c.overlays_unknown_policy, "escalate")
        self.assertTrue(c.overlays_pause_on_overlay)
    def test_env_override(self):
        os.environ["SNOWFALL_OVERLAYS_FOCUS_SETTLE_MS"] = "12.5"
        try: c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        finally: del os.environ["SNOWFALL_OVERLAYS_FOCUS_SETTLE_MS"]
        self.assertEqual(c.overlays_focus_settle_ms, 12.5)
    def test_service_from_global_config(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        svc = OverlayService(MemoryOverlayBackend(app_elements=APP), config=c,
                             clock=FakeClock(), sleeper=FakeClock().sleep)
        self.assertEqual(svc.config.focus_settle_ms, 30.0); self.assertEqual(svc.config.unknown_policy, "escalate")

if __name__ == "__main__": unittest.main()
