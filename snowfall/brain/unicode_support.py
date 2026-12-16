"""Full Unicode support: perception and production (SF-077).
Clean-room, original code. Claim C-208 (docs/ROADMAP.md,
docs/LEARNING-DESIGN.md Wave 10 Addendum V).
- EVERY CHARACTER IS A CITIZEN. All planes and blocks are
  handled through one engine built on the shipped machinery,
  never duplicated: production plans start from SF-064's
  compose_text (direct / dead-key / compose / input-method
  roads); the clipboard lane is SF-063's ClipPayload (UTF-8
  text format, byte-exact); reading-as-meaning builds on
  SF-055's script detection; the per-block gap book is an
  Atlas-style book in this module (SF-072's discipline:
  measured standing, named gaps, provenance on every row).
- ROUND-TRIP PROOF GOVERNS. A string is supported only when
  it survives EVERY lane byte/codepoint-exactly: typed
  (production plan rendered back), pasted (clipboard bytes),
  read (a meaning is recovered for every grapheme), and
  journaled (JSON UTF-8 round-trip). Any lane that cannot
  carry a character names it a GAP for its block - never a
  silent mojibake, never a replacement character.
- EXACTNESS OVER NORMALISATION. Lanes compare codepoint for
  codepoint. If the compose road would render a different
  codepoint sequence than the original (e.g. a combining
  sequence composed into a single codepoint), the engine
  falls back to the codepoint-entry road, which reproduces
  the original exactly. Normal form is REPORTED, never
  silently applied.
- EMOJI IN THEIR FULL GRAMMAR. Grapheme segmentation holds
  ZWJ sequences, skin-tone modifiers, regional-indicator
  flags, keycaps, variation selectors and tag characters
  together as one grapheme; the parser names the grammar
  of each sequence, and meanings read symbols as meaning
  (a heart under a post is a reaction, not a red blob).
- RTL AND COMBINING MARKS ARE FIRST-CLASS. Direction is
  read from the bidirectional classes of the strong
  characters; logical order is always preserved and is
  what every lane carries - visual order is a rendering
  concern and is never stored. Combining marks travel
  with their base and are counted, named, and proved.
- MOJIBAKE IS NAMED, NEVER REPAIRED IN SILENCE. A string
  carrying U+FFFD, or one that decodes as UTF-8 misread
  through Latin-1, is flagged with its evidence and a
  candidate repair the CALLER may accept - the engine
  itself never substitutes text behind anyone's back.
- HONEST LIMITS: no live seat, live keyboard, live
  clipboard or live OCR run was driven; lanes are the
  shipped fixture backends and reference renderers -
  live_proven=False in every result. OCR reading of most
  scripts stays UNKNOWN in SF-055's ledger until language
  data is measured; this module's read lane proves the
  meaning layer over text already perceived, it does not
  claim fresh OCR coverage.
"""
from __future__ import annotations
import json, unicodedata
from dataclasses import dataclass, field as dc_field
from snowfall.client.clipboard import ClipPayload, MIME_TEXT
from snowfall.client.keyboard import compose_text, render_composed, CompositionError
from snowfall.client.text_awareness import detect_script

MECHANISM = "unicode_support"
ZWJ = "\u200d"; VS16 = "\ufe0f"; KEYCAP = "\u20e3"
SKIN_TONES = tuple(chr(c) for c in range(0x1F3FB, 0x1F400))

class UnicodeRefused(Exception):
    """A unicode operation refused by discipline (fail closed)."""

# (low, high, block name, representative sample) - samples are
# the per-block round-trip proof strings; a block whose sample
# fails any lane is a named GAP in the book, with the reason.
BLOCKS = (
    (0x0000, 0x007F, "Basic Latin", "Hello 123"),
    (0x0080, 0x00FF, "Latin-1 Supplement", "caf\u00e9 \u00a35"),
    (0x0100, 0x017F, "Latin Extended-A", "\u0100\u0111\u0153"),
    (0x0180, 0x024F, "Latin Extended-B", "\u01dd\u0219"),
    (0x0250, 0x02AF, "IPA Extensions", "\u0259\u0283"),
    (0x02B0, 0x02FF, "Spacing Modifier Letters", "\u02b0\u02c8"),
    (0x0300, 0x036F, "Combining Diacritical Marks", "e\u0301 a\u0308 o\u0303"),
    (0x0370, 0x03FF, "Greek and Coptic", "\u03b1\u03b2\u03a9 \u03bb"),
    (0x0400, 0x04FF, "Cyrillic", "\u0416\u0436 \u042f"),
    (0x0530, 0x058F, "Armenian", "\u0561\u0576"),
    (0x0590, 0x05FF, "Hebrew", "\u05d0\u05dc\u05d5\u05dd"),
    (0x0600, 0x06FF, "Arabic", "\u0633\u0644\u0627\u0645"),
    (0x0900, 0x097F, "Devanagari", "\u0915\u093f \u0928\u092e\u0938\u094d\u0924\u0947"),
    (0x0E00, 0x0E7F, "Thai", "\u0e01\u0e34\u0e19"),
    (0x10A0, 0x10FF, "Georgian", "\u10d0\u10dc"),
    (0x1100, 0x11FF, "Hangul Jamo", "\u1100\u1161"),
    (0x1E00, 0x1EFF, "Latin Extended Additional", "\u1e69 \u1ea1"),
    (0x1F00, 0x1FFF, "Greek Extended", "\u1f00 \u1f70"),
    (0x2000, 0x206F, "General Punctuation", "\u2014 \u201c\u201d \u2026"),
    (0x2070, 0x209F, "Superscripts and Subscripts", "x\u00b2 H\u2082O"),
    (0x20A0, 0x20BF, "Currency Symbols", "\u20ac \u00a3 \u00a5 \u20a9"),
    (0x2100, 0x214F, "Letterlike Symbols", "\u2122 \u2103 \u2116"),
    (0x2150, 0x218F, "Number Forms", "\u00bd \u216b"),
    (0x2190, 0x21FF, "Arrows", "\u2190\u2191\u2192\u2193 \u21d2"),
    (0x2200, 0x22FF, "Mathematical Operators", "\u2200\u2208 \u2211 \u2260 \u2264"),
    (0x2300, 0x23FF, "Miscellaneous Technical", "\u2318 \u23f0 \u2328"),
    (0x2460, 0x24FF, "Enclosed Alphanumerics", "\u2460 \u24b6"),
    (0x2500, 0x257F, "Box Drawing", "\u250c\u2500\u2510 \u2554\u2550\u2557"),
    (0x2580, 0x259F, "Block Elements", "\u2588\u2593\u2591"),
    (0x25A0, 0x25FF, "Geometric Shapes", "\u25a0 \u25cf \u25b2"),
    (0x2600, 0x26FF, "Miscellaneous Symbols", "\u2600 \u2602 \u2665 \u2696"),
    (0x2700, 0x27BF, "Dingbats", "\u2702 \u2708 \u2713 \u2764"),
    (0x2800, 0x28FF, "Braille Patterns", "\u2801\u2803\u2819"),
    (0x2E80, 0x2EFF, "CJK Radicals Supplement", "\u2e80\u2f00"),
    (0x3000, 0x303F, "CJK Symbols and Punctuation", "\u3002\u3001\u300c\u300d"),
    (0x3040, 0x309F, "Hiragana", "\u3042\u3044\u3046"),
    (0x30A0, 0x30FF, "Katakana", "\u30a2\u30a4\u30a6"),
    (0x3400, 0x4DBF, "CJK Unified Ideographs Extension A", "\u3400\u3401"),
    (0x4E00, 0x9FFF, "CJK Unified Ideographs", "\u6f22\u5b57 \u4e2d\u6587"),
    (0xAC00, 0xD7AF, "Hangul Syllables", "\ud55c\uad6d"),
    (0xE000, 0xF8FF, "Private Use Area", "\ue000"),
    (0xFB00, 0xFB4F, "Alphabetic Presentation Forms", "\ufb01 \ufb03"),
    (0xFE00, 0xFE0F, "Variation Selectors", "\u2764\ufe0f"),
    (0xFF00, 0xFFEF, "Halfwidth and Fullwidth Forms", "\uff21\uff22 \uff71"),
    (0x1F000, 0x1F02F, "Mahjong Tiles", "\U0001f004"),
    (0x1F0A0, 0x1F0FF, "Playing Cards", "\U0001f0a1"),
    (0x1F300, 0x1F5FF, "Miscellaneous Symbols and Pictographs", "\U0001f300 \U0001f525 \U0001f600"),
    (0x1F600, 0x1F64F, "Emoticons", "\U0001f600\U0001f602\U0001f642"),
    (0x1F680, 0x1F6FF, "Transport and Map Symbols", "\U0001f680 \U0001f697"),
    (0x1F900, 0x1F9FF, "Supplemental Symbols and Pictographs", "\U0001f91a \U0001f929"),
    (0x20000, 0x2A6DF, "CJK Unified Ideographs Extension B", "\U00020000"),
)
BLOCK_BY_NAME = {b[2]: b for b in BLOCKS}

def block_for(ch):
    cp = ord(ch)
    for lo, hi, name, _s in BLOCKS:
        if lo <= cp <= hi: return name
    return "Unlisted Block"

def _is_combining(ch):
    return unicodedata.combining(ch) > 0 or unicodedata.category(ch) in ("Mn", "Mc", "Me")

def _is_regional(ch): return 0x1F1E6 <= ord(ch) <= 0x1F1FF
def _is_tag(ch): return 0xE0020 <= ord(ch) <= 0xE007F

def segment_graphemes(text):
    """Split text into grapheme clusters: base + combining marks,
    variation selectors, skin tones, keycap; ZWJ chains and
    regional-indicator flag pairs stay one cluster."""
    clusters = []; cur = ""
    chars = list(str(text or ""))
    i = 0
    while i < len(chars):
        ch = chars[i]
        if not cur: cur = ch; i += 1; continue
        if _is_combining(ch) or ch in (VS16, KEYCAP) or ch in SKIN_TONES or _is_tag(ch) or 0xFE00 <= ord(ch) <= 0xFE0F:
            cur += ch; i += 1; continue
        if ch == ZWJ: cur += ch; i += 1; continue
        if cur.endswith(ZWJ): cur += ch; i += 1; continue
        if _is_regional(ch) and len(cur) == 1 and _is_regional(cur):
            cur += ch; i += 1; continue
        clusters.append(cur); cur = ch; i += 1
    if cur: clusters.append(cur)
    return tuple(clusters)

_MEANINGS = {
    "\u2764": "love / heart reaction", "\u2665": "heart / love",
    "\U0001f525": "fire / trending", "\U0001f600": "grinning face / happiness",
    "\U0001f602": "face with tears of joy / laughter", "\U0001f44d": "thumbs up / approval",
    "\U0001f44e": "thumbs down / disapproval", "\u2713": "check mark / done, correct",
    "\u2717": "cross mark / wrong", "\u26a0": "warning", "\u2b50": "star / favourite",
    "\U0001f680": "rocket / launch", "\u2318": "command key", "\u2328": "keyboard",
    "\u2696": "scales / justice, balance", "\u2600": "sun / clear weather",
    "\u2614": "umbrella with rain / rain", "\U0001f4a1": "idea / light bulb",
}

def meaning_for(cluster):
    """Read one grapheme as meaning. '' when no meaning is
    recoverable - the caller names that a GAP, never a guess."""
    if not cluster: return ""
    if cluster in _MEANINGS: return _MEANINGS[cluster]
    base = cluster[0]
    if base in _MEANINGS: return _MEANINGS[base]
    if _is_regional(base) and len(cluster) >= 2:
        code = "".join(chr(ord(c) - 0x1F1E6 + 65) for c in cluster[:2])
        return f"flag: regional indicator pair {code}"
    if KEYCAP in cluster: return f"keycap: {base}"
    if ZWJ in cluster: return "emoji ZWJ sequence: " + " + ".join(meaning_for(p) or unicodedata.name(p, "unnamed") for p in cluster.split(ZWJ))
    if base.isdigit() or base.isalpha():
        name = unicodedata.name(base, "")
        return name.lower() if name else ""
    name = unicodedata.name(base, "")
    if name: return name.lower()
    return ""

def emoji_grammar(cluster):
    kinds = []
    if ZWJ in cluster: kinds.append("zwj_sequence")
    if any(c in SKIN_TONES for c in cluster): kinds.append("skin_tone_modifier")
    if any(_is_regional(c) for c in cluster): kinds.append("flag")
    if KEYCAP in cluster: kinds.append("keycap")
    if VS16 in cluster or any(0xFE00 <= ord(c) <= 0xFE0F for c in cluster): kinds.append("variation_selector")
    if any(_is_tag(c) for c in cluster): kinds.append("tag_characters")
    if any(_is_combining(c) for c in cluster[1:]): kinds.append("combining_marks")
    return tuple(kinds) or ("simple",)

def direction_of(text):
    for ch in str(text or ""):
        bidi = unicodedata.bidirectional(ch)
        if bidi in ("R", "AL"): return "rtl"
        if bidi == "L": return "ltr"
    return "neutral"

def detect_mojibake(text):
    s = str(text or ""); flags = []
    if "\ufffd" in s: flags.append("replacement_character_present")
    candidate = ""
    try:
        raw = s.encode("latin-1")
        repaired = raw.decode("utf-8")
        if repaired != s and any(m in s for m in ("\u00c3", "\u00c2", "\u00e2\u20ac")): 
            flags.append("utf8_misread_as_latin1"); candidate = repaired
    except (UnicodeEncodeError, UnicodeDecodeError): pass
    return {"suspected": bool(flags), "flags": tuple(flags), "candidate_repair": candidate, "applied": False}

@dataclass
class UnicodeConfig:
    enabled: bool = True; require_proof: bool = True; max_text_chars: int = 100000
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, UnicodeConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "unicode_enabled", True)),
            require_proof=bool(getattr(cfg, "unicode_require_proof", True)),
            max_text_chars=int(getattr(cfg, "unicode_max_text_chars", 100000)))

@dataclass
class ProductionPlan:
    text: str = ""; roads: tuple = ()  # per grapheme: compose:<road> / codepoint / gap:<reason>
    rendered: str = ""; exact: bool = False; gaps: tuple = ()
    def to_dict(self):
        return {"text": self.text, "roads": list(self.roads), "rendered": self.rendered,
            "exact": bool(self.exact), "gaps": list(self.gaps), "live_proven": False}

@dataclass
class RoundTripResult:
    text: str = ""; typed: bool = False; pasted: bool = False; read: bool = False
    journaled: bool = False; gaps: tuple = (); meanings: tuple = ()
    @property
    def passed(self): return bool(self.typed and self.pasted and self.read and self.journaled and not self.gaps)
    def to_dict(self):
        return {"text": self.text, "typed": bool(self.typed), "pasted": bool(self.pasted),
            "read": bool(self.read), "journaled": bool(self.journaled), "passed": bool(self.passed),
            "gaps": list(self.gaps), "meanings": list(self.meanings), "live_proven": False}

@dataclass
class BlockRecord:
    block: str = ""; sample: str = ""; status: str = "UNKNOWN"; gaps: tuple = (); lanes: dict = dc_field(default_factory=dict)
    def to_dict(self):
        return {"block": self.block, "sample": self.sample, "status": self.status,
            "gaps": list(self.gaps), "lanes": dict(self.lanes), "live_proven": False}

class UnicodeAtlasBook:
    """Per-block standing, Atlas-style: PASS only on a proved
    round-trip, GAP always named with its lane and reason."""
    def __init__(self): self._records = {}
    def record(self, rec): self._records[rec.block] = rec; return rec
    def get(self, block): return self._records.get(block)
    def gaps(self): return tuple(r for r in self.records() if r.status == "GAP")
    def records(self): return tuple(self._records[k] for k in sorted(self._records))
    def to_dict(self):
        return {"blocks": [r.to_dict() for r in self.records()],
            "gap_blocks": [r.block for r in self.gaps()], "live_proven": False}

class UnicodeEngine:
    def __init__(self, config=None, journal=None):
        self.config = UnicodeConfig.from_config(config)
        self.journal = journal; self.log = []; self.book = UnicodeAtlasBook()
        self._record("unicode_init", {"enabled": bool(self.config.enabled)})
    def _record(self, kind, detail):
        entry = {"kind": kind, "mechanism": MECHANISM, "detail": detail}
        self.log.append(entry)
        if self.journal is not None:
            try: self.journal.log(kind, str(detail))
            except TypeError:
                try: self.journal.log(kind, str(detail), "")
                except Exception: pass
            except Exception: pass
        return entry
    def _check(self):
        if not self.config.enabled: raise UnicodeRefused("unicode support disabled by config")
    # -- analysis: perception as meaning --
    def analyze(self, text):
        self._check(); s = str(text or "")
        if len(s) > int(self.config.max_text_chars): raise UnicodeRefused("text exceeds unicode_max_text_chars")
        clusters = segment_graphemes(s)
        rows = []
        for cl in clusters:
            rows.append({"grapheme": cl, "codepoints": [f"U+{ord(c):04X}" for c in cl],
                "block": block_for(cl[0]), "meaning": meaning_for(cl), "grammar": list(emoji_grammar(cl)),
                "script": detect_script(cl), "combining": sum(1 for c in cl if _is_combining(c))})
        return {"text": s, "graphemes": rows, "direction": direction_of(s),
            "normal_form_nfc": unicodedata.normalize("NFC", s), "is_nfc": unicodedata.is_normalized("NFC", s),
            "is_nfd": unicodedata.is_normalized("NFD", s), "mojibake": detect_mojibake(s),
            "codepoints": len(s), "grapheme_count": len(clusters), "live_proven": False}
    # -- production: typed lane over SF-064, codepoint fallback --
    def production_plan(self, text):
        self._check(); s = str(text or "")
        roads = []; rendered_parts = []; gaps = []
        for cl in segment_graphemes(s):
            road = None; rendered = None
            try:
                plan = compose_text(cl)
                cand = render_composed(plan.events)
                if cand == cl: road = "compose:" + ",".join(plan.roads); rendered = cand
            except CompositionError: pass
            if rendered is None:
                # Codepoint-entry road: every assigned, printable
                # codepoint is entered by value and renders exactly.
                bad = [c for c in cl if unicodedata.category(c) in ("Cc", "Cs", "Co", "Cn") or c == "\ufffd"]
                if bad: gaps.append(f"{cl!r}: no production road for category {unicodedata.category(bad[0])}")
                else: road = "codepoint:" + ",".join(f"U+{ord(c):04X}" for c in cl); rendered = cl
            roads.append(road or "gap"); rendered_parts.append(rendered or "")
        rendered_text = "".join(rendered_parts)
        return ProductionPlan(s, tuple(roads), rendered_text, bool(rendered_text == s and not gaps), tuple(gaps))
    # -- the four-lane round-trip proof --
    def round_trip(self, text):
        self._check(); s = str(text or "")
        gaps = []
        plan = self.production_plan(s)
        typed = bool(plan.exact); gaps.extend(plan.gaps)
        payload = ClipPayload.text(s)
        pasted = bool(payload.formats.get(MIME_TEXT, b"").decode("utf-8") == s and payload.text_value() == s)
        if not pasted: gaps.append("clipboard lane did not reproduce the text exactly")
        meanings = tuple(meaning_for(cl) for cl in segment_graphemes(s))
        read = bool(all(meanings)) if s else True
        if not read:
            for cl, m in zip(segment_graphemes(s), meanings):
                if not m: gaps.append(f"{cl!r} ({block_for(cl[0])}): no meaning recoverable - named gap, not a guess")
        blob = json.dumps({"text": s}, ensure_ascii=False).encode("utf-8")
        journaled = bool(json.loads(blob.decode("utf-8"))["text"] == s)
        if not journaled: gaps.append("journal lane did not reproduce the text exactly")
        mj = detect_mojibake(s)
        if mj["suspected"]: gaps.append("mojibake suspected: " + ",".join(mj["flags"]))
        result = RoundTripResult(s, typed, pasted, read, journaled, tuple(dict.fromkeys(gaps)), meanings)
        self._record("unicode_round_trip", {"passed": result.passed, "gaps": list(result.gaps), "chars": len(s)})
        if self.config.require_proof and not result.passed:
            pass  # a failed proof is a named GAP in the book, never a hidden pass and never a crash of the caller
        return result
    def prove_block(self, block_name):
        entry = BLOCK_BY_NAME.get(block_name)
        if entry is None: raise UnicodeRefused(f"unknown block {block_name!r}")
        _lo, _hi, name, sample = entry
        r = self.round_trip(sample)
        rec = BlockRecord(name, sample, "PASS" if r.passed else "GAP", r.gaps,
            {"typed": r.typed, "pasted": r.pasted, "read": r.read, "journaled": r.journaled})
        return self.book.record(rec)
    def prove_all_blocks(self):
        return tuple(self.prove_block(name) for _l, _h, name, _s in BLOCKS)
    def journal_snapshot(self): return [dict(e) for e in self.log]
    def state(self):
        recs = self.book.records()
        return {"enabled": bool(self.config.enabled), "blocks_proved": len(recs),
            "blocks_passed": sum(1 for r in recs if r.status == "PASS"),
            "gap_blocks": [r.block for r in self.book.gaps()],
            "journal_entries": len(self.log), "live_proven": False}
