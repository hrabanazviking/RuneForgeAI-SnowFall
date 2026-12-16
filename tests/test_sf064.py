"""SF-064 battery: keyboard fluency (C-195). Real code paths only:
chords/sequences with proven timing and no stuck keys, shortcut
discovery from exposed binding maps only (conflicts flagged, never
guessed), keyboard-only navigation over an exposed focus graph,
focus proven before action, foreign-text composition graded by the
reference renderer's read-back, and config discipline. Fixture
backend; live_proven=False."""
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.client.keyboard import (CompositionError, FocusNavigator, FocusNode,
    FocusSurface, KeyboardRefused, KeyboardService, KeyChord, KeySequence,
    MemoryKeyboardBackend, ShortcutCatalog, StuckKeyError, compose_text, render_composed)
from snowfall.config import load_config

class FakeClock:
    def __init__(self): self.now = 1000.0; self.sleeps = []
    def __call__(self): return self.now
    def sleep(self, ms): self.sleeps.append(ms); self.now += ms / 1000.0

def make_service(focus="editor", **kw):
    clock = FakeClock(); backend = MemoryKeyboardBackend()
    svc = KeyboardService(backend, clock=clock, sleeper=clock.sleep,
                          focus_probe=(lambda: focus), **kw)
    return svc, backend, clock

class ChordTimingTests(unittest.TestCase):
    def test_chord_press_order_and_reverse_release(self):
        svc, backend, _ = make_service()
        r = svc.play_chord("Control+Shift+S")
        presses = [e["key"] for e in backend.events if e["pressed"]]
        releases = [e["key"] for e in backend.events if not e["pressed"]]
        self.assertEqual(presses, ["Control", "Shift", "S"])
        self.assertEqual(releases, ["S", "Shift", "Control"])
        self.assertEqual(backend.read_back()["held"], []); self.assertFalse(r.live_proven)
    def test_chord_timing_uses_hold_and_timestamps_advance(self):
        svc, backend, clock = make_service()
        svc.play_chord(KeyChord.parse("Control+S", hold_ms=120.0))
        self.assertEqual(clock.sleeps, [120.0])
        ts = [e["ts"] for e in backend.events]
        self.assertEqual(ts, sorted(ts)); self.assertGreater(ts[-1], ts[0])
    def test_sequence_delays_between_steps(self):
        svc, _, clock = make_service()
        svc.play_sequence(KeySequence.of("a", "b", "c", name="abc"))
        # default per-step delay 40ms from config, none after last step; holds 30ms each
        self.assertEqual(clock.sleeps, [30.0, 40.0, 30.0, 40.0, 30.0])
    def test_bad_chord_refused(self):
        with self.assertRaises(KeyboardRefused): KeyChord.parse("Control+Banana+X")
        with self.assertRaises(KeyboardRefused): KeyChord.parse("")
    def test_oversize_sequence_refused(self):
        svc, _, _ = make_service(); svc.config.max_sequence_keys = 2
        with self.assertRaises(KeyboardRefused): svc.play_sequence(KeySequence.of("a", "b", "c"))
    def test_stuck_key_is_named_defect(self):
        class LeakyBackend(MemoryKeyboardBackend):
            def send(self, key, pressed, ts):
                if not pressed and key == "Control": return  # release dropped
                super().send(key, pressed, ts)
        clock = FakeClock(); svc = KeyboardService(LeakyBackend(), clock=clock, sleeper=clock.sleep, focus_probe=lambda: "x")
        with self.assertRaises(StuckKeyError): svc.play_chord("Control+S")

class FocusProofTests(unittest.TestCase):
    def test_focus_mismatch_refuses_and_plays_nothing(self):
        svc, backend, _ = make_service(focus="browser")
        with self.assertRaises(KeyboardRefused): svc.play_chord("Control+S", expected_focus="editor")
        self.assertEqual(backend.events, [])
    def test_unknown_focus_refuses(self):
        svc, backend, _ = make_service(focus="")
        with self.assertRaises(KeyboardRefused): svc.play_chord("a")
        self.assertEqual(backend.events, [])
    def test_no_probe_refuses_when_proof_required(self):
        clock = FakeClock(); svc = KeyboardService(MemoryKeyboardBackend(), clock=clock, sleeper=clock.sleep)
        with self.assertRaises(KeyboardRefused): svc.play_chord("a")
    def test_proof_can_be_disabled_by_config(self):
        svc, backend, _ = make_service(focus="")
        svc.config.require_focus_proof = False
        self.assertEqual(svc.play_chord("a").focus_proven, "")
        self.assertEqual(len(backend.events), 2)
    def test_result_carries_proven_focus(self):
        svc, _, _ = make_service(focus="editor")
        self.assertEqual(svc.play_chord("a", expected_focus="editor").focus_proven, "editor")

class ShortcutDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.cat = ShortcutCatalog()
        self.added = self.cat.discover("editor", {"save": "Control+S", "open": "Control+O", "save_as": "Control+S"}, source="editor.bindings")
    def test_discovery_only_from_exposed_map(self):
        self.assertEqual(len(self.added), 3)
        self.assertTrue(all(e.source == "editor.bindings" for e in self.added))
        self.assertEqual(self.cat.entries("unknown-app"), [])
        self.assertIsNone(self.cat.lookup("editor", "quit"))
    def test_conflicting_chord_flagged_and_refused(self):
        owners = self.cat.chord_owner("editor", "Control+S")
        self.assertEqual(len(owners), 2); self.assertTrue(all(e.conflict for e in owners))
        svc, _, _ = make_service()
        with self.assertRaises(KeyboardRefused): svc.play_shortcut(self.cat, "editor", "save")
    def test_clean_shortcut_plays_and_carries_class(self):
        svc, backend, _ = make_service()
        _, entry = svc.play_shortcut(self.cat, "editor", "open")
        self.assertEqual(entry.chord, "Control+O"); self.assertFalse(entry.conflict)
        self.assertEqual([e["key"] for e in backend.events if e["pressed"]], ["Control", "O"])
    def test_undiscovered_shortcut_refused_never_guessed(self):
        svc, _, _ = make_service()
        with self.assertRaises(KeyboardRefused): svc.play_shortcut(self.cat, "editor", "quit")

def dialog_surface():
    nodes = [FocusNode("name", "ok", "cancel", {"down": "ok"}, "n"),
             FocusNode("ok", "cancel", "name", {}, "o"),
             FocusNode("cancel", "name", "ok", {"up": "name"}, "c")]
    return FocusSurface(nodes, "name")

class NavigationTests(unittest.TestCase):
    def test_tab_cycle_and_shift_tab(self):
        nav = FocusNavigator(dialog_surface())
        self.assertEqual(nav.tab(), "ok"); self.assertEqual(nav.tab(), "cancel")
        self.assertEqual(nav.tab(shift=True), "ok"); self.assertEqual(nav.tab(), "cancel"); self.assertEqual(nav.tab(), "name")
    def test_arrows_and_mnemonic(self):
        nav = FocusNavigator(dialog_surface())
        self.assertEqual(nav.arrow("down"), "ok"); self.assertEqual(nav.mnemonic("c"), "cancel")
        with self.assertRaises(KeyboardRefused): nav.mnemonic("z")
        with self.assertRaises(KeyboardRefused): nav.arrow("left")
    def test_path_to_target_over_exposed_edges(self):
        nav = FocusNavigator(dialog_surface())
        # BFS returns the SHORTEST exposed path: Shift+Tab wraps name->cancel in one step.
        self.assertEqual(nav.path_to("cancel"), ["Shift+Tab"]); self.assertEqual(nav.path_to("ok"), ["Tab"])
        orphan = FocusSurface([FocusNode("a"), FocusNode("b")], "a")
        with self.assertRaises(KeyboardRefused): FocusNavigator(orphan).path_to("b")

class CompositionTests(unittest.TestCase):
    def test_dead_key_and_compose_roundtrip_by_readback(self):
        text = "caf\u00e9 \u00f1 \u0153 \u00df \u00e0"
        plan = compose_text(text)
        self.assertEqual(render_composed(plan.events), text)
        self.assertIn("dead:dead_acute", plan.roads); self.assertIn("compose", plan.roads)
    def test_input_method_road_from_caller_data(self):
        plan = compose_text("\u00fe", input_methods={"\u00fe": "th"})
        self.assertEqual(plan.roads, ("input_method",))
    def test_uncomposable_char_named_never_dropped(self):
        with self.assertRaises(CompositionError) as cm: compose_text("a\u00feb")
        self.assertIn("\u00fe", str(cm.exception))
    def test_type_text_plays_plan_and_proves_focus(self):
        svc, backend, _ = make_service(focus="editor")
        result, plan = svc.type_text("caf\u00e9", expected_focus="editor")
        played = tuple((e["key"], e["pressed"]) for e in backend.events)
        self.assertEqual(played, plan.events); self.assertEqual(result.focus_proven, "editor")
        self.assertEqual(backend.read_back()["held"], [])

class ConfigTests(unittest.TestCase):
    def test_example_config_keyboard_keys(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        self.assertTrue(c.keyboard_enabled); self.assertEqual(c.keyboard_chord_hold_ms, 30.0)
        self.assertEqual(c.keyboard_sequence_delay_ms, 40.0); self.assertEqual(c.keyboard_max_sequence_keys, 256)
        self.assertTrue(c.keyboard_require_focus_proof)
    def test_disabled_service_refuses(self):
        svc, _, _ = make_service(); svc.config.enabled = False
        with self.assertRaises(KeyboardRefused): svc.play_chord("a")

if __name__ == "__main__": unittest.main()
