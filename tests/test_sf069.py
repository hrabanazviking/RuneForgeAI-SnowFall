"""SF-069 battery: Mouse buttons and wheel (C-200). Real code
paths only: every button (left/right/middle/side back/side
forward) as an individual skill, click timing as distinct
intentions (single/double/triple graded on the counts the world
produced; two slow clicks are two singles, honestly), chords,
click-during-drag, and the wheel in discrete ticks and smooth
scroll plus horizontal - all graded by produced movement, with
scroll-end clamping reported, never proven. Fixture world;
live_proven=False throughout."""
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.client.buttons import (BUTTONS, ButtonConfig, ButtonService,
    ButtonsRefused, MemoryButtonBackend, StuckButtonError, button_names,
    button_number)
from snowfall.config import load_config

class FakeClock:
    def __init__(self): self.now = 1000.0; self.sleeps = []
    def __call__(self): return self.now
    def sleep(self, ms): self.sleeps.append(ms); self.now += ms / 1000.0

CLICKABLES = {"ok": (100.0, 100.0, 80.0, 40.0)}
CARDS = {"card": (300.0, 100.0, 40.0, 30.0)}
SCROLLS = {"pane": {"rect": (0.0, 300.0, 400.0, 200.0), "max_x": 240.0, "max_y": 480.0}}
OK_CENTRE = (140.0, 120.0); PANE_POINT = (200.0, 400.0)

def make_service(**cfgkw):
    clock = FakeClock()
    backend = MemoryButtonBackend(clickables=CLICKABLES, cards=CARDS, scrolls=SCROLLS)
    svc = ButtonService(backend, config=ButtonConfig(**cfgkw), clock=clock, sleeper=clock.sleep)
    return svc, backend, clock

class ButtonDataTests(unittest.TestCase):
    def test_all_five_buttons_are_named_skills(self):
        self.assertEqual(set(button_names()), {"left", "middle", "right", "side_back", "side_forward"})
        self.assertEqual(button_number("left"), 1); self.assertEqual(button_number("middle"), 2)
        self.assertEqual(button_number("right"), 3); self.assertEqual(button_number("side_back"), 8)
        self.assertEqual(button_number("side_forward"), 9)
    def test_unknown_button_refused_by_name(self):
        with self.assertRaises(ButtonsRefused): button_number("thumb")
        svc, _, _ = make_service()
        with self.assertRaises(ButtonsRefused): svc.press("thumb")
    def test_disabled_by_config_refused(self):
        svc, _, _ = make_service(enabled=False)
        with self.assertRaises(ButtonsRefused): svc.click("left")
        with self.assertRaises(ButtonsRefused): svc.wheel_ticks(1)

class ClickTests(unittest.TestCase):
    def test_each_button_clicks_as_its_own_skill(self):
        for name in button_names():
            svc, backend, _ = make_service(); svc.place(*OK_CENTRE)
            r = svc.click(name)
            self.assertTrue(r.proven, (name, r.reasons)); self.assertEqual(r.element, "ok")
            self.assertEqual(r.produced_counts, (1,)); self.assertFalse(r.live_proven)
            self.assertEqual(backend.read_back()["clicks"][-1]["button"], name)
    def test_single_double_triple_are_distinct_intentions(self):
        for n in (1, 2, 3):
            svc, _, _ = make_service(); svc.place(*OK_CENTRE)
            r = svc.click("left", count=n)
            self.assertTrue(r.proven, (n, r.produced_counts, r.reasons))
            self.assertEqual(r.produced_counts, tuple(range(1, n + 1)))
            self.assertEqual(r.intended_count, n)
    def test_two_slow_clicks_are_not_a_double(self):
        svc, _, _ = make_service(); svc.place(*OK_CENTRE)
        r = svc.click("left", count=2, gap_ms=600.0)  # past the 400 ms window
        self.assertEqual(r.produced_counts, (1, 1)); self.assertFalse(r.proven); self.assertTrue(r.reasons)
    def test_click_on_no_element_is_not_proven(self):
        svc, _, _ = make_service(); svc.place(900.0, 700.0)
        r = svc.click("left")
        self.assertIsNone(r.element); self.assertFalse(r.proven)
    def test_click_count_out_of_range_refused(self):
        svc, _, _ = make_service(); svc.place(*OK_CENTRE)
        with self.assertRaises(ButtonsRefused): svc.click("left", count=0)
        with self.assertRaises(ButtonsRefused): svc.click("left", count=4)
    def test_press_and_release_round_trip(self):
        svc, backend, _ = make_service(); svc.place(*OK_CENTRE)
        svc.press("right"); self.assertEqual(backend.read_back()["pressed"], ("right",))
        svc.release("right"); self.assertEqual(backend.read_back()["pressed"], ())
    def test_stuck_button_is_named_defect(self):
        svc, backend, _ = make_service(); backend.stick_buttons.add("left")
        svc.place(*OK_CENTRE); svc.press("left")
        with self.assertRaises(StuckButtonError): svc.release("left")
        with self.assertRaises(StuckButtonError): svc.click("left")

class ChordTests(unittest.TestCase):
    def test_chord_holds_all_buttons_at_once(self):
        svc, backend, _ = make_service(); svc.place(900.0, 700.0)
        r = svc.chord(("left", "right"))
        self.assertTrue(r.proven, r.reasons); self.assertEqual(r.peak_pressed, ("left", "right"))
        self.assertEqual(backend.read_back()["pressed"], ())
    def test_three_button_chord_with_side_button(self):
        svc, _, _ = make_service(); svc.place(900.0, 700.0)
        r = svc.chord(("left", "middle", "side_back"))
        self.assertTrue(r.proven, r.reasons); self.assertEqual(set(r.peak_pressed), {"left", "middle", "side_back"})
    def test_chord_needs_two_distinct_known_buttons(self):
        svc, _, _ = make_service()
        with self.assertRaises(ButtonsRefused): svc.chord(("left",))
        with self.assertRaises(ButtonsRefused): svc.chord(("left", "left"))
        with self.assertRaises(ButtonsRefused): svc.chord(("left", "thumb"))

class DragClickTests(unittest.TestCase):
    def test_click_during_drag_lands_and_records(self):
        svc, backend, _ = make_service()
        r = svc.click_during_drag("card", (600.0, 400.0), mid_button="right")
        self.assertTrue(r.proven, r.reasons); self.assertTrue(r.held_throughout)
        self.assertLessEqual(r.error, svc.config.click_tolerance_px)
        self.assertEqual(r.end_centre, (600.0, 400.0))
        self.assertEqual(r.mid_click["button"], "right")
        self.assertIn("left", r.mid_click["held_others"])
        self.assertIsNone(backend.read_back()["held_card"])
        self.assertEqual(backend.read_back()["pressed"], ())
        self.assertFalse(r.live_proven)
    def test_mid_drag_click_with_middle_button(self):
        svc, _, _ = make_service()
        r = svc.click_during_drag("card", (500.0, 300.0), mid_button="middle")
        self.assertTrue(r.proven, r.reasons); self.assertEqual(r.mid_click["button"], "middle")
    def test_drag_click_refusals(self):
        svc, _, _ = make_service()
        with self.assertRaises(ButtonsRefused): svc.click_during_drag("card", (600.0, 400.0), mid_button="left")
        with self.assertRaises(ButtonsRefused): svc.click_during_drag("ghost", (600.0, 400.0))

class WheelTests(unittest.TestCase):
    def test_ticks_produce_discrete_movement(self):
        svc, backend, _ = make_service(); svc.place(*PANE_POINT)
        r = svc.wheel_ticks(3)
        self.assertTrue(r.proven, r.reasons); self.assertEqual(r.requested_px, 144.0)
        self.assertEqual(r.produced_px, 144.0); self.assertEqual(r.events, 3); self.assertEqual(r.target, "pane")
        self.assertEqual(backend.read_back()["scrolls"]["pane"], (0.0, 144.0)); self.assertFalse(r.live_proven)
    def test_negative_ticks_scroll_back_up(self):
        svc, backend, _ = make_service(); svc.place(*PANE_POINT)
        svc.wheel_ticks(3); r = svc.wheel_ticks(-2)
        self.assertTrue(r.proven, r.reasons); self.assertEqual(r.produced_px, -96.0)
        self.assertEqual(backend.read_back()["scrolls"]["pane"], (0.0, 48.0))
    def test_wheel_at_scroll_start_clamps_honestly(self):
        svc, _, _ = make_service(); svc.place(*PANE_POINT)
        r = svc.wheel_ticks(-1)
        self.assertEqual(r.produced_px, 0.0); self.assertTrue(r.clamped); self.assertFalse(r.proven); self.assertTrue(r.reasons)
    def test_wheel_at_scroll_end_clamps_honestly(self):
        svc, backend, _ = make_service(); svc.place(*PANE_POINT)
        r = svc.wheel_ticks(20)  # 960 px requested, pane holds 480
        self.assertEqual(r.requested_px, 960.0); self.assertEqual(r.produced_px, 480.0)
        self.assertTrue(r.clamped); self.assertFalse(r.proven)
        self.assertEqual(backend.read_back()["scrolls"]["pane"], (0.0, 480.0))
    def test_horizontal_wheel_scrolls_sideways(self):
        svc, backend, _ = make_service(); svc.place(*PANE_POINT)
        r = svc.wheel_ticks(2, axis="horizontal")
        self.assertTrue(r.proven, r.reasons); self.assertEqual(r.produced_px, 96.0)
        self.assertEqual(backend.read_back()["scrolls"]["pane"], (96.0, 0.0))
    def test_wheel_over_no_scroll_region_moves_nothing(self):
        svc, _, _ = make_service(); svc.place(900.0, 700.0)
        r = svc.wheel_ticks(2)
        self.assertEqual(r.produced_px, 0.0); self.assertIsNone(r.target); self.assertFalse(r.proven)
    def test_wheel_refusals(self):
        svc, _, _ = make_service(); svc.place(*PANE_POINT)
        with self.assertRaises(ButtonsRefused): svc.wheel_ticks(0)
        with self.assertRaises(ButtonsRefused): svc.wheel_ticks(1, axis="diagonal")
    def test_smooth_scroll_produces_the_distance(self):
        svc, backend, _ = make_service(); svc.place(*PANE_POINT)
        r = svc.smooth_scroll(200.0, duration_ms=480.0)
        self.assertTrue(r.proven, r.reasons); self.assertAlmostEqual(r.produced_px, 200.0, delta=1.0)
        self.assertGreaterEqual(r.events, 10); self.assertEqual(r.kind, "smooth")
        kinds = {e["wheel_kind"] for e in backend.events if e["kind"] == "wheel"}
        self.assertEqual(kinds, {"smooth"})
        produced = [e["produced"][1] for e in backend.events if e["kind"] == "wheel"]
        self.assertTrue(all(p >= 0.0 for p in produced))  # one direction, no backtracking
        self.assertTrue(any(0.0 < p < 48.0 for p in produced))  # fractional steps, not ticks
    def test_smooth_scroll_clamps_at_the_end_honestly(self):
        svc, _, _ = make_service(); svc.place(*PANE_POINT)
        r = svc.smooth_scroll(9999.0, duration_ms=480.0)
        self.assertEqual(r.produced_px, 480.0); self.assertTrue(r.clamped); self.assertFalse(r.proven)
    def test_smooth_scroll_horizontal(self):
        svc, backend, _ = make_service(); svc.place(*PANE_POINT)
        r = svc.smooth_scroll(120.0, duration_ms=320.0, axis="horizontal")
        self.assertTrue(r.proven, r.reasons); self.assertAlmostEqual(r.produced_px, 120.0, delta=1.0)
        self.assertEqual(backend.read_back()["scrolls"]["pane"][1], 0.0)
    def test_smooth_scroll_refusals(self):
        svc, _, _ = make_service(); svc.place(*PANE_POINT)
        with self.assertRaises(ButtonsRefused): svc.smooth_scroll(0.0)
        with self.assertRaises(ButtonsRefused): svc.smooth_scroll(100.0, duration_ms=0.0)
    def test_tick_and_smooth_event_streams_are_distinct(self):
        svc, backend, _ = make_service(); svc.place(*PANE_POINT)
        svc.wheel_ticks(2); svc.smooth_scroll(96.0, duration_ms=320.0)
        kinds = [e["wheel_kind"] for e in backend.events if e["kind"] == "wheel"]
        self.assertEqual(kinds[:2], ["tick", "tick"]); self.assertTrue(all(k == "smooth" for k in kinds[2:]))
    def test_grade_wheel_battery_by_produced_movement(self):
        svc, _, _ = make_service(); svc.place(*PANE_POINT)
        rep = svc.grade_wheel([1, 2, 3])
        self.assertTrue(rep.proven); self.assertEqual(rep.requested_total, 288.0)
        self.assertEqual(rep.produced_total, 288.0); self.assertFalse(rep.live_proven)

class ConfigTests(unittest.TestCase):
    def test_example_toml_carries_buttons_section(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        self.assertTrue(c.buttons_enabled); self.assertEqual(c.buttons_wheel_tick_px, 48.0)
        self.assertEqual(c.buttons_double_click_ms, 400.0); self.assertTrue(c.buttons_require_proof)
    def test_env_override(self):
        os.environ["SNOWFALL_BUTTONS_WHEEL_TICK_PX"] = "24.0"
        try: c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        finally: del os.environ["SNOWFALL_BUTTONS_WHEEL_TICK_PX"]
        self.assertEqual(c.buttons_wheel_tick_px, 24.0)
    def test_service_from_global_config(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        svc = ButtonService(MemoryButtonBackend(clickables=CLICKABLES, cards=CARDS, scrolls=SCROLLS),
                            config=c, clock=FakeClock(), sleeper=FakeClock().sleep)
        self.assertEqual(svc.config.wheel_tick_px, 48.0); self.assertEqual(svc.config.double_click_ms, 400.0)

if __name__ == "__main__": unittest.main()
