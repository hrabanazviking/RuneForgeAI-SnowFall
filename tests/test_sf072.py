"""SF-072 battery: The Atlas (C-203). Real code paths only:
entries carry provenance+confidence; Steam-first seeding from
real appmanifest files in a fixture dir; stale marking on version
drift; learning write-back per program (bindings/menus/patterns/
workflows) with evidence; no cross-program assumption; secrets
refused; versioned JSON persistence at a config-only location;
SF-071 catalog ingest. Fixture world; live_proven=False."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.atlas import (Atlas, AtlasConfig, AtlasEntry,
    AtlasMiss, AtlasRefused)
from snowfall.client.escapes import CombinationCatalog
from snowfall.config import load_config

ACF = '"AppState"\n{\n\t"appid"\t\t"1234"\n\t"name"\t\t"Fixture Game"\n\t"buildid"\t\t"42"\n\t"installdir"\t\t"FixtureGame"\n}\n'

def make(**kw): return Atlas(config=AtlasConfig(**kw))

class SeedTests(unittest.TestCase):
    def test_library_seed_carries_provenance_and_confidence(self):
        a = make(); added = a.seed_library([{"app_id": "game1", "title": "Game One", "kind": "game", "genre": "rpg"}])
        e = added[0]; self.assertEqual(e.provenance, "library"); self.assertEqual(e.confidence, 0.9)
        self.assertEqual(e.genre, "rpg"); self.assertFalse(e.stale)
    def test_public_seed_lower_default_confidence_and_source(self):
        a = make(); e = a.seed_public([{"app_id": "app1", "title": "App", "source": "steam store page"}])[0]
        self.assertEqual(e.provenance, "public"); self.assertEqual(e.confidence, 0.6); self.assertIn("steam store page", e.evidence)
    def test_steam_seed_from_real_manifest_files(self):
        a = make()
        with tempfile.TemporaryDirectory() as d:
            Path(d, "appmanifest_1234.acf").write_text(ACF)
            Path(d, "other.txt").write_text("ignored")
            added = a.seed_steam_library([d])
        self.assertEqual(len(added), 1); e = added[0]
        self.assertEqual(e.app_id, "steam:1234"); self.assertEqual(e.title, "Fixture Game")
        self.assertEqual(e.version, "42"); self.assertEqual(e.provenance, "library"); self.assertEqual(e.kind, "game")
    def test_steam_seed_missing_dir_and_disabled(self):
        a = make(); self.assertEqual(a.seed_steam_library(["/nonexistent-dir-xyz"]), ())
        with self.assertRaises(AtlasRefused): make(steam_seed_enabled=False).seed_steam_library([])
    def test_invalid_provenance_kind_confidence_refused(self):
        a = make()
        with self.assertRaises(AtlasRefused): a.add_entry(AtlasEntry(app_id="x", provenance="rumour"))
        with self.assertRaises(AtlasRefused): a.add_entry(AtlasEntry(app_id="x", kind="widget"))
        with self.assertRaises(AtlasRefused): a.add_entry(AtlasEntry(app_id="x", confidence=1.5))
        with self.assertRaises(AtlasRefused): a.add_entry(AtlasEntry(app_id=" "))
    def test_max_entries_refused(self):
        a = make(max_entries=1); a.seed_library([{"app_id": "a", "title": "A"}])
        with self.assertRaises(AtlasRefused): a.seed_library([{"app_id": "b", "title": "B"}])

class LookupTests(unittest.TestCase):
    def stocked(self):
        a = make(); a.seed_library([{"app_id": "game1", "title": "Game One", "kind": "game", "genre": "rpg"}])
        a.learn("game1", "session 1", bindings={"save": "Control+s"}); return a
    def test_lookup_binding_exact_program(self):
        self.assertEqual(self.stocked().lookup_binding("game1", "save"), "Control+s")
    def test_no_cross_program_assumption(self):
        a = self.stocked(); a.seed_library([{"app_id": "game2", "title": "Game Two"}])
        with self.assertRaises(AtlasMiss): a.lookup_binding("game2", "save")
        with self.assertRaises(AtlasMiss): a.get("never-seen")
        self.assertIn(("game2", "binding:save"), a.misses); self.assertIn(("never-seen", "entry"), a.misses)
    def test_search_filters(self):
        a = self.stocked()
        self.assertEqual([e.app_id for e in a.search("game")], ["game1"])
        self.assertEqual([e.app_id for e in a.search(kind="game", genre="rpg")], ["game1"])
        self.assertEqual(a.search(genre="fps"), ())
    def test_disabled_refused(self):
        with self.assertRaises(AtlasRefused): make(enabled=False).get("x")

class StaleTests(unittest.TestCase):
    def test_version_drift_marks_stale_refresh_clears(self):
        a = make(); a.seed_library([{"app_id": "g", "title": "G", "version": "1.0"}])
        self.assertFalse(a.note_version("g", "1.0").stale)
        e = a.note_version("g", "2.0"); self.assertTrue(e.stale)
        self.assertEqual(e.events[-1]["event"], "marked_stale")
        e2 = a.refresh_version("g", "2.0"); self.assertFalse(e2.stale); self.assertEqual(e2.version, "2.0")

class LearnTests(unittest.TestCase):
    def test_learn_writes_back_all_fields_with_evidence(self):
        a = make(); a.seed_library([{"app_id": "g", "title": "G"}])
        r = a.learn("g", "session 7 observation", bindings={"jump": "Space"}, menus={"main": ["New Game", "Quit"]},
                    patterns=["wasd-movement"], overlays={"steam": "Shift+Tab"}, workflows=["speedrun-start"], quirks=["alt-tab loses audio"])
        self.assertTrue(r.proven, r.reasons); self.assertFalse(r.live_proven)
        e = a.get("g"); self.assertEqual(e.bindings["jump"], "Space"); self.assertEqual(e.patterns, ["wasd-movement"])
        self.assertEqual(e.workflows, ["speedrun-start"]); self.assertIn("session 7 observation", e.evidence)
        self.assertEqual(e.events[-1]["event"], "learned")
    def test_learn_creates_learned_entry_and_dedupes(self):
        a = make(); a.learn("newapp", "first use", patterns=["p1"]); a.learn("newapp", "second use", patterns=["p1"])
        e = a.get("newapp"); self.assertEqual(e.provenance, "learned"); self.assertEqual(e.patterns, ["p1"])
    def test_learn_requires_evidence(self):
        with self.assertRaises(AtlasRefused): make().learn("g", "  ", bindings={"a": "b"})
    def test_learn_is_per_program_only(self):
        a = make(); a.learn("a-prog", "ev", bindings={"save": "Control+s"}); a.seed_library([{"app_id": "b-prog", "title": "B"}])
        self.assertEqual(a.get("b-prog").bindings, {})
    def test_secrets_refused_everywhere(self):
        a = make()
        with self.assertRaises(AtlasRefused): a.learn("g", "ev", bindings={"password": "hunter2"})
        with self.assertRaises(AtlasRefused): a.add_entry(AtlasEntry(app_id="g", bindings={"api_token": "x"}))
        with self.assertRaises(AtlasRefused): a.seed_public([{"app_id": "g", "bindings": {"secret_key": "x"}}])

class PersistenceTests(unittest.TestCase):
    def test_save_load_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "atlas.json")
            a = make(store_location=path); a.seed_library([{"app_id": "g", "title": "G", "version": "1"}])
            a.learn("g", "ev", bindings={"jump": "Space"}); a.save()
            b = Atlas.load(config=AtlasConfig(store_location=path))
            e = b.get("g"); self.assertEqual(e.bindings, {"jump": "Space"}); self.assertEqual(e.provenance, "library")
            self.assertFalse(b.state()["live_proven"])
    def test_save_without_location_refused_and_bad_version_refused(self):
        with self.assertRaises(AtlasRefused): make().save()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "bad.json"); Path(path).write_text('{"version": 99, "entries": []}')
            with self.assertRaises(AtlasRefused): Atlas.load(path)
    def test_ingest_sf071_catalog_as_bindings(self):
        cat = CombinationCatalog(); cat.discover("editor", {"save": "Control+s"}, source="help_menu")
        a = make(); e = a.ingest_combinations(cat, "editor")
        self.assertEqual(a.lookup_binding("editor", "save"), "Control+s"); self.assertEqual(e.events[-1]["event"], "combinations_ingested")
        with self.assertRaises(AtlasMiss): a.ingest_combinations(cat, "other")

class ConfigTests(unittest.TestCase):
    def test_example_toml_carries_atlas_section(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        self.assertTrue(c.atlas_enabled); self.assertTrue(c.atlas_steam_seed_enabled)
        self.assertEqual(c.atlas_max_entries, 4096); self.assertEqual(c.atlas_cross_program_policy, "never_assume")
        self.assertEqual(c.atlas_store_location, "")
    def test_env_override(self):
        os.environ["SNOWFALL_ATLAS_MAX_ENTRIES"] = "11"
        try: c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        finally: del os.environ["SNOWFALL_ATLAS_MAX_ENTRIES"]
        self.assertEqual(c.atlas_max_entries, 11)
    def test_bad_cross_program_policy_fails_closed(self):
        os.environ["SNOWFALL_ATLAS_CROSS_PROGRAM_POLICY"] = "assume_freely"
        try:
            with self.assertRaises(ValueError): load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        finally: del os.environ["SNOWFALL_ATLAS_CROSS_PROGRAM_POLICY"]
    def test_service_from_global_config(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        a = Atlas(config=c); self.assertEqual(a.config.max_entries, 4096); self.assertEqual(a.config.cross_program_policy, "never_assume")

if __name__ == "__main__": unittest.main()
