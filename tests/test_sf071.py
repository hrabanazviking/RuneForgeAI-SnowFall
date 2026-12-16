"""SF-071 battery: Combination and escape mastery (C-202). Real code
paths only: escape as the layered universal unwind (one press, one
layer, effect known before pressing via preview; double-Esc at the
base is SnowFall's own stop); per-program combination catalogs
discovered and kept - meaning looked up, never guessed where an
entry exists; a catalog miss recorded as a miss. Fixture world;
live_proven=False throughout."""
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.client.escapes import (CatalogMiss, CombinationCatalog,
    EscapesConfig, EscapesRefused, EscapeService, MemoryEscapeBackend,
    combination_label, parse_combination)
from snowfall.config import load_config

class FakeClock:
    def __init__(self): self.now = 1000.0; self.sleeps = []
    def __call__(self): return self.now
    def sleep(self, ms): self.sleeps.append(ms); self.now += ms / 1000.0
    def advance(self, s): self.now += s

def make_service(clock=None, **cfgkw):
    clock = clock or FakeClock()
    svc = EscapeService(MemoryEscapeBackend(), CombinationCatalog(),
                        config=EscapesConfig(**cfgkw), clock=clock, sleeper=clock.sleep)
    return svc, clock

def stack3(svc):
    svc.open_layer("mode", "exit the mode"); svc.open_layer("dialog", "close the dialog"); svc.open_layer("menu", "close the menu")

class ParseTests(unittest.TestCase):
    def test_kinds_and_canonical_labels(self):
        self.assertEqual(parse_combination("escape"), ("key", ("Escape",)))
        k, labels = parse_combination("Control+s"); self.assertEqual(k, "chord")
        self.assertEqual(combination_label("Control+x Control+s"), "Control+x Control+s")
        self.assertEqual(parse_combination("g g")[0], "sequence")
    def test_empty_combination_refused(self):
        with self.assertRaises(EscapesRefused): parse_combination("  ")

class UnwindTests(unittest.TestCase):
    def test_preview_knows_every_press_before_pressing(self):
        svc, _ = make_service(); stack3(svc)
        p = svc.preview_unwind()
        self.assertEqual(p.depth, 3); self.assertTrue(p.proven); self.assertFalse(p.live_proven)
        self.assertEqual([s.closes_layer for s in p.steps[:3]], ["menu", "dialog", "mode"])
        self.assertIn("snowfall_stop", p.steps[4].effect)
        self.assertEqual(svc.depth(), 3)  # preview pressed nothing
    def test_one_press_closes_exactly_the_top_layer(self):
        svc, _ = make_service(); stack3(svc)
        expected = svc.next_escape_effect().closes_layer
        r = svc.press_escape()
        self.assertEqual(expected, "menu"); self.assertEqual(r.closed_layer, "menu")
        self.assertTrue(r.proven); self.assertEqual(r.remaining, ("mode", "dialog"))
        self.assertFalse(r.stopped); self.assertFalse(r.live_proven)
    def test_unwind_all_stops_at_base_never_stops_snowfall(self):
        svc, _ = make_service(); stack3(svc)
        self.assertEqual(svc.unwind_all(), ("menu", "dialog", "mode"))
        self.assertEqual(svc.depth(), 0); self.assertFalse(svc.state()["stopped"])
    def test_unwind_to_depth(self):
        svc, _ = make_service(); stack3(svc)
        self.assertEqual(svc.unwind_to(1), ("menu", "dialog"))
        self.assertEqual(svc.depth(), 1)
        with self.assertRaises(EscapesRefused): svc.unwind_to(5)
    def test_double_escape_at_base_is_the_house_stop(self):
        svc, _ = make_service()
        r1 = svc.press_escape(); self.assertTrue(r1.at_base); self.assertFalse(r1.stopped); self.assertTrue(r1.proven)
        r2 = svc.press_escape(); self.assertTrue(r2.stopped); self.assertTrue(svc.state()["stopped"])
    def test_second_escape_after_window_is_not_a_stop(self):
        svc, clock = make_service(); svc.press_escape(); clock.advance(2.0)
        self.assertFalse(svc.press_escape().stopped)
    def test_layer_opening_resets_base_count(self):
        svc, _ = make_service(); svc.press_escape()
        svc.open_layer("menu", "close the menu"); svc.press_escape()
        self.assertFalse(svc.press_escape().stopped)  # first at base again
        self.assertTrue(svc.press_escape().stopped)
    def test_discovered_escape_stack_uses_programs_own_layers(self):
        svc, _ = make_service()
        added = svc.discover_escape_stack("game", [("pause_menu", "leave pause"), ("inventory", "close inventory")])
        self.assertEqual([l.name for l in added], ["pause_menu", "inventory"])
        self.assertEqual(svc.preview_unwind().steps[0].closes_layer, "inventory")
        self.assertEqual(svc.discover_escape_stack("game", []), ())
    def test_max_layers_and_nameless_layer_refused(self):
        svc, _ = make_service(max_layers=1); svc.open_layer("menu")
        with self.assertRaises(EscapesRefused): svc.open_layer("dialog")
        with self.assertRaises(EscapesRefused): svc.open_layer(" ")
    def test_disabled_refused(self):
        svc, _ = make_service(enabled=False)
        with self.assertRaises(EscapesRefused): svc.preview_unwind()
        with self.assertRaises(EscapesRefused): svc.press_escape()

class CatalogTests(unittest.TestCase):
    MAP = {"save": "Control+s", "quit_to_menu": "Escape", "combo_attack": "g g"}
    EFF = {"save": ("invoke", "write the file"), "quit_to_menu": ("unwind", "leave to the menu"), "combo_attack": ("invoke", "two-step attack")}
    def stocked(self):
        svc, _ = make_service(); svc.catalog.discover("editor", self.MAP, source="help_menu", effects=self.EFF); return svc
    def test_discovery_carries_provenance_and_semantics(self):
        svc = self.stocked(); e = svc.resolve("editor", "save")
        self.assertEqual(e.combination, "Control+s"); self.assertEqual(e.kind, "chord")
        self.assertEqual(e.effect_kind, "invoke"); self.assertEqual(e.effect, "write the file"); self.assertEqual(e.source, "help_menu")
        self.assertEqual(svc.resolve("editor", "combo_attack").kind, "sequence")
        self.assertEqual(svc.catalog.apps(), ("editor",))
    def test_meaning_of_combination_from_catalog_only(self):
        svc = self.stocked(); e = svc.meaning_of("editor", "control+s")
        self.assertEqual(e.action, "save")
    def test_empty_discovery_invents_nothing(self):
        svc, _ = make_service(); self.assertEqual(svc.catalog.discover("ghost", {}), [])
        self.assertFalse(svc.catalog.has_catalog("ghost"))
        with self.assertRaises(CatalogMiss): svc.resolve("ghost", "save")
    def test_miss_is_recorded_never_guessed(self):
        svc = self.stocked()
        with self.assertRaises(CatalogMiss): svc.resolve("editor", "teleport")
        with self.assertRaises(CatalogMiss): svc.meaning_of("editor", "Control+z")
        self.assertEqual(svc.misses(), (("editor", "teleport"), ("editor", "Control+z")))
    def test_conflicted_combination_refused(self):
        svc, _ = make_service()
        svc.catalog.discover("app", {"copy": "Control+c", "cut_alias": "Control+c"})
        self.assertTrue(all(e.conflict for e in svc.catalog.entries("app")))
        with self.assertRaises(EscapesRefused): svc.meaning_of("app", "Control+c")
        with self.assertRaises(EscapesRefused): svc.use("app", "copy")
    def test_unknown_effect_kind_refused_at_discovery(self):
        svc, _ = make_service()
        with self.assertRaises(EscapesRefused): svc.catalog.discover("app", {"x": "Control+x"}, effects={"x": ("explode", "")})
    def test_catalogs_are_per_program_never_cross_assumed(self):
        svc = self.stocked()
        with self.assertRaises(CatalogMiss): svc.resolve("other_program", "save")
    def test_use_performs_and_grades_on_readback(self):
        svc = self.stocked(); r = svc.use("editor", "save")
        self.assertTrue(r.proven, r.reasons); self.assertEqual(r.combination, "Control+s"); self.assertFalse(r.live_proven)
        self.assertEqual(svc.state()["uses"], [{"app_id": "editor", "combination": "Control+s", "action": "save"}])
    def test_use_unwind_combination_presses_one_escape(self):
        svc = self.stocked(); stack3(svc)
        r = svc.use("editor", "quit_to_menu")
        self.assertTrue(r.proven); self.assertEqual(r.effect_kind, "unwind"); self.assertEqual(svc.depth(), 2)

class ConfigTests(unittest.TestCase):
    def test_example_toml_carries_escapes_section(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        self.assertTrue(c.escapes_enabled); self.assertTrue(c.escapes_require_proof)
        self.assertEqual(c.escapes_esc_window_ms, 500.0); self.assertEqual(c.escapes_max_layers, 32)
        self.assertEqual(c.escapes_miss_policy, "record_and_refuse")
    def test_env_override(self):
        os.environ["SNOWFALL_ESCAPES_MAX_LAYERS"] = "7"
        try: c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        finally: del os.environ["SNOWFALL_ESCAPES_MAX_LAYERS"]
        self.assertEqual(c.escapes_max_layers, 7)
    def test_bad_miss_policy_fails_closed(self):
        os.environ["SNOWFALL_ESCAPES_MISS_POLICY"] = "guess_anyway"
        try:
            with self.assertRaises(ValueError): load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        finally: del os.environ["SNOWFALL_ESCAPES_MISS_POLICY"]
    def test_service_from_global_config(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        svc = EscapeService(MemoryEscapeBackend(), CombinationCatalog(), config=c, clock=FakeClock(), sleeper=FakeClock().sleep)
        self.assertEqual(svc.config.esc_window_ms, 500.0); self.assertEqual(svc.config.miss_policy, "record_and_refuse")

if __name__ == "__main__": unittest.main()
