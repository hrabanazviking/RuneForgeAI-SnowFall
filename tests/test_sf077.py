"""SF-077 battery: full Unicode (C-208). Real code paths:
per-block round-trip proof over the shipped lanes (SF-064
compose rendered back, SF-063 clipboard bytes, meaning
read-back, JSON journal) - a block passes only when its
sample survives every lane codepoint-exactly; grapheme
segmentation holds ZWJ sequences, skin tones, flags,
keycaps, variation selectors and combining marks together;
emoji grammar is named per sequence; RTL direction and
logical order are preserved; combining sequences survive
exactly (codepoint road, never silent normalisation);
mojibake is flagged with a candidate repair that is never
applied in silence; the Private Use Area is a named GAP in
the Atlas book, not a pass and not mojibake; config via
TOML/env only with bounds failing closed at load.
Fixture lanes; live_proven=False."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.unicode_support import (BLOCKS, UnicodeConfig, UnicodeEngine,
    UnicodeRefused, detect_mojibake, direction_of, emoji_grammar, meaning_for, segment_graphemes)
from snowfall.config import load_config

def eng(**kw): return UnicodeEngine(UnicodeConfig(**kw))

class BlockProofTests(unittest.TestCase):
    def test_all_blocks_proved_and_gap_named(self):
        e = eng(); recs = e.prove_all_blocks()
        self.assertEqual(len(recs), len(BLOCKS))
        gaps = [r.block for r in recs if r.status == "GAP"]
        self.assertEqual(gaps, ["Private Use Area"])
        gap = e.book.get("Private Use Area")
        self.assertTrue(gap.gaps); self.assertFalse(gap.lanes["read"])
        st = e.state(); self.assertEqual(st["blocks_proved"], len(BLOCKS))
        self.assertEqual(st["gap_blocks"], ["Private Use Area"]); self.assertFalse(st["live_proven"])
    def test_representative_blocks_pass_all_lanes(self):
        e = eng()
        for name in ("Basic Latin", "Arabic", "CJK Unified Ideographs", "Emoticons", "Braille Patterns", "Mathematical Operators"):
            r = e.prove_block(name); self.assertEqual(r.status, "PASS", name)
            self.assertTrue(all(r.lanes.values()))
    def test_unknown_block_refused(self):
        with self.assertRaises(UnicodeRefused): eng().prove_block("No Such Block")

class GraphemeTests(unittest.TestCase):
    def test_zwj_family_is_one_grapheme(self):
        fam = "\U0001F468\u200d\U0001F469\u200d\U0001F467"
        self.assertEqual(segment_graphemes(fam), (fam,))
        self.assertIn("zwj_sequence", emoji_grammar(fam))
    def test_flag_skin_tone_keycap(self):
        flag = "\U0001F1FA\U0001F1F8"; self.assertEqual(segment_graphemes(flag), (flag,))
        self.assertIn("flag", emoji_grammar(flag)); self.assertIn("US", meaning_for(flag))
        tone = "\U0001F44B\U0001F3FD"; self.assertEqual(segment_graphemes(tone), (tone,))
        self.assertIn("skin_tone_modifier", emoji_grammar(tone))
        key = "1\ufe0f\u20e3"; self.assertEqual(segment_graphemes(key), (key,))
        self.assertIn("keycap", emoji_grammar(key)); self.assertEqual(meaning_for(key), "keycap: 1")
    def test_combining_marks_stay_with_base(self):
        self.assertEqual(segment_graphemes("e\u0301x"), ("e\u0301", "x"))
        a = eng().analyze("e\u0301"); self.assertEqual(a["graphemes"][0]["combining"], 1)
    def test_variation_selector_heart(self):
        heart = "\u2764\ufe0f"; self.assertEqual(segment_graphemes(heart), (heart,))
        self.assertIn("variation_selector", emoji_grammar(heart))
        self.assertTrue(meaning_for(heart))
    def test_hangul_jamo_join_one_grapheme(self):
        # UAX #29 GB6-GB8: decomposed Hangul is ONE cluster -
        # L x V, LV x T, LVT x T. Regression: the pre-fix
        # segmenter split every jamo into its own cluster, so
        # grapheme counts and per-grapheme readings were wrong
        # even though the text round-tripped byte for byte.
        # Validated against the official GraphemeBreakTest
        # corpus (Unicode 15.0.0): 602/602.
        self.assertEqual(segment_graphemes("\u1100\u1161"), ("\u1100\u1161",))
        self.assertEqual(segment_graphemes("\u1100\u1161\u11a8"), ("\u1100\u1161\u11a8",))
        self.assertEqual(segment_graphemes("\uac01\u11a8"), ("\uac01\u11a8",))
        self.assertEqual(segment_graphemes("\ua960\ud7b0\ud7fb"), ("\ua960\ud7b0\ud7fb",))
        a = eng().analyze("\u1100\u1161\u11a8"); self.assertEqual(a["grapheme_count"], 1)
        self.assertEqual(a["codepoints"], 3)  # codepoints unchanged, never composed
    def test_tr29_control_and_ri_rules(self):
        self.assertEqual(segment_graphemes("a\r\nb"), ("a", "\r\n", "b"))  # GB3/GB4/GB5
        ri3 = "\U0001F1FA\U0001F1F8\U0001F1E6"  # GB12/13: pair + single
        self.assertEqual(segment_graphemes(ri3), ("\U0001F1FA\U0001F1F8", "\U0001F1E6"))
    def test_prepend_1193f_and_language_tag_control(self):
        # C-246 (Saga scan, 2026-12-18): two GCB values in the
        # hand tables contradicted GraphemeBreakProperty-
        # 15.0.0.txt, the segmenter's own stated basis.
        # U+1193F DIVES AKURU PREFIXED NASAL SIGN is Prepend:
        # GB9b glues it FORWARD to the next codepoint, and a
        # break still falls before it (GB999).
        self.assertEqual(segment_graphemes("\U0001193Fa"), ("\U0001193Fa",))
        self.assertEqual(segment_graphemes("a\U0001193Fb"), ("a", "\U0001193Fb"))
        # U+E0001 LANGUAGE TAG is Control, not Extend: GB4/GB5
        # break on both sides of it.
        self.assertEqual(segment_graphemes("a\U000E0001b"), ("a", "\U000E0001", "b"))
        # The tag characters proper (U+E0020..U+E007F) stay
        # Extend (GB9): the fix must not sweep them up.
        self.assertEqual(segment_graphemes("a\U000E0020"), ("a\U000E0020",))
        self.assertEqual(segment_graphemes("a\U000E007F"), ("a\U000E007F",))

class RoundTripTests(unittest.TestCase):
    def test_mixed_text_round_trips_exactly(self):
        s = "caf\u00e9 \u6f22\u5b57 \U0001F600 \u2014 \u2211x \u05e9\u05dc\u05d5\u05dd"
        r = eng().round_trip(s); self.assertTrue(r.passed, r.gaps); self.assertTrue(all(r.meanings))
    def test_combining_sequence_exact_not_normalised(self):
        s = "e\u0301"  # NFD form: two codepoints
        e = eng(); plan = e.production_plan(s)
        self.assertTrue(plan.exact); self.assertEqual(plan.rendered, s); self.assertEqual(len(plan.rendered), 2)
        self.assertFalse(e.analyze(s)["is_nfc"])
    def test_codepoint_road_for_uncomposable(self):
        plan = eng().production_plan("\u6f22")
        self.assertTrue(plan.exact); self.assertTrue(plan.roads[0].startswith("codepoint:"))
    def test_compose_road_used_where_exact(self):
        plan = eng().production_plan("\u00e9")
        self.assertTrue(plan.exact)
    def test_private_use_is_named_gap_not_corruption(self):
        r = eng().round_trip("\ue000")
        self.assertFalse(r.passed); self.assertTrue(any("gap" in g for g in r.gaps))
        self.assertNotIn("\ufffd", str(r.gaps))
    def test_replacement_char_named(self):
        r = eng().round_trip("bad \ufffd text")
        self.assertFalse(r.passed); self.assertTrue(any("mojibake" in g for g in r.gaps))

class MeaningAndDirectionTests(unittest.TestCase):
    def test_symbols_read_as_meaning(self):
        self.assertIn("heart", meaning_for("\u2764"))
        self.assertIn("check", meaning_for("\u2713"))
        self.assertEqual(meaning_for("\ue000"), "")
    def test_rtl_direction_and_logical_order(self):
        s = "\u05e9\u05dc\u05d5\u05dd"
        self.assertEqual(direction_of(s), "rtl"); self.assertEqual(direction_of("hello"), "ltr")
        r = eng().round_trip(s); self.assertTrue(r.passed)
        plan = eng().production_plan(s); self.assertEqual(plan.rendered, s)  # logical order preserved
    def test_mojibake_flagged_never_applied(self):
        bad = "caf\u00c3\u00a9"; mj = detect_mojibake(bad)
        self.assertTrue(mj["suspected"]); self.assertEqual(mj["candidate_repair"], "caf\u00e9")
        self.assertFalse(mj["applied"])
        self.assertFalse(detect_mojibake("caf\u00e9")["suspected"])
    def test_journal_entries_recorded(self):
        e = eng(); e.round_trip("hi \U0001F600")
        self.assertTrue(any(x["kind"] == "unicode_round_trip" and x["mechanism"] == "unicode_support" for x in e.log))

class ConfigTests(unittest.TestCase):
    def _load(self, toml="", env=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.toml"; p.write_text(toml)
            old = dict(os.environ)
            try:
                if env: os.environ.update(env)
                return load_config(p)
            finally: os.environ.clear(); os.environ.update(old)
    def test_toml_and_env(self):
        cfg = self._load("[unicode]\nmax_text_chars = 500\n")
        self.assertEqual(cfg.unicode_max_text_chars, 500)
        cfg2 = self._load("", {"SNOWFALL_UNICODE_MAX_TEXT_CHARS": "42"}); self.assertEqual(cfg2.unicode_max_text_chars, 42)
        e = UnicodeEngine(cfg); self.assertEqual(e.config.max_text_chars, 500)
    def test_bounds_fail_closed_and_disabled_refused(self):
        with self.assertRaises(ValueError): self._load("[unicode]\nmax_text_chars = 0\n")
        with self.assertRaises(UnicodeRefused): eng(enabled=False).round_trip("x")
        with self.assertRaises(UnicodeRefused): eng(max_text_chars=2).analyze("toolong")

if __name__ == "__main__": unittest.main()
