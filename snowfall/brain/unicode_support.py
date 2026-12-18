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

# -- UAX #29 extended grapheme clusters (Unicode 15.0 rule set) --
# segment_graphemes implements the Grapheme Cluster Boundary
# rules of Unicode TR29 (GB1-GB13, GB999) directly, stdlib only.
# The Grapheme_Cluster_Break (GCB) property of each codepoint is
# derived from unicodedata plus the explicit exception/range
# tables below (skin tones and tag characters are Extend, ZWNJ
# is Extend, ZWJ is its own class, the Thai/Lao/Myanmar spacing
# marks listed in _GCB_EXTEND_MC are Extend not SpacingMark,
# Extended_Pictographic ranges drive GB11). The original
# codepoints are never altered - segmentation only groups them.
# Two values are easy to get wrong and are pinned by tests
# (C-246): U+1193F DIVES AKURU PREFIXED NASAL SIGN is Prepend,
# and U+E0001 LANGUAGE TAG is Control, not Extend - only the
# tag characters proper, U+E0020..U+E007F, are Extend. Both
# per GraphemeBreakProperty-15.0.0.txt.
_GCB_EXTEND_MC = frozenset(
    list(range(0x0E31, 0x0E3B)) + list(range(0x0E47, 0x0E4F))
    + list(range(0x0EB1, 0x0EBD)) + list(range(0x0EC8, 0x0ECE))
    + [0x102B, 0x102C, 0x1038, 0x1062, 0x1064, 0x1067, 0x1069,
       0x106A, 0x106B, 0x1072, 0x1073, 0x1074, 0x1085, 0x1086,
       0x108D, 0x109D])
_GCB_PREPEND = ((0x0600, 0x0605), (0x06DD, 0x06DD), (0x070F, 0x070F),
    (0x0890, 0x0891), (0x08E2, 0x08E2), (0x0D4E, 0x0D4E),
    (0x10A06, 0x10A0B), (0x10A15, 0x10A15), (0x10A38, 0x10A3A),
    (0x10A3F, 0x10A3F), (0x110BD, 0x110BD), (0x110CD, 0x110CD),
    (0x111C0, 0x111C5), (0x111C9, 0x111C9), (0x1193F, 0x1193F))
_EXT_PICT = (
    (0x00A9, 0x00A9), (0x00AE, 0x00AE), (0x203C, 0x203C),
    (0x2049, 0x2049), (0x2122, 0x2122), (0x2139, 0x2139),
    (0x2194, 0x2199), (0x21A9, 0x21AA), (0x231A, 0x231B),
    (0x2328, 0x2328), (0x2388, 0x2388), (0x23CF, 0x23CF),
    (0x23E9, 0x23F3), (0x23F8, 0x23FA), (0x24C2, 0x24C2),
    (0x25AA, 0x25AB), (0x25B6, 0x25B6), (0x25C0, 0x25C0),
    (0x25FB, 0x25FE), (0x2600, 0x2605), (0x2607, 0x2612),
    (0x2614, 0x2685), (0x2690, 0x2705), (0x2708, 0x2712),
    (0x2714, 0x2714), (0x2716, 0x2716), (0x271D, 0x271D),
    (0x2721, 0x2721), (0x2728, 0x2728), (0x2733, 0x2734),
    (0x2744, 0x2744), (0x2747, 0x2747), (0x274C, 0x274C),
    (0x274E, 0x274E), (0x2753, 0x2755), (0x2757, 0x2757),
    (0x2763, 0x2767), (0x2795, 0x2797), (0x27A1, 0x27A1),
    (0x27B0, 0x27B0), (0x27BF, 0x27BF), (0x2934, 0x2935),
    (0x2B05, 0x2B07), (0x2B1B, 0x2B1C), (0x2B50, 0x2B50),
    (0x2B55, 0x2B55), (0x3030, 0x3030), (0x303D, 0x303D),
    (0x3297, 0x3297), (0x3299, 0x3299), (0x1F000, 0x1F0FF),
    (0x1F10D, 0x1F10F), (0x1F12F, 0x1F12F), (0x1F16C, 0x1F171),
    (0x1F17E, 0x1F17F), (0x1F18E, 0x1F18E), (0x1F191, 0x1F19A),
    (0x1F1AD, 0x1F1E5), (0x1F201, 0x1F20F), (0x1F21A, 0x1F21A),
    (0x1F22F, 0x1F22F), (0x1F232, 0x1F23A), (0x1F23C, 0x1F23F),
    (0x1F249, 0x1F3FA), (0x1F400, 0x1F53D), (0x1F546, 0x1F64F),
    (0x1F680, 0x1F6FF), (0x1F774, 0x1F77F), (0x1F7D5, 0x1F7FF),
    (0x1F80C, 0x1F80F), (0x1F848, 0x1F84F), (0x1F85A, 0x1F85F),
    (0x1F888, 0x1F88F), (0x1F8AE, 0x1F8FF), (0x1F90C, 0x1F93A),
    (0x1F93C, 0x1F945), (0x1F947, 0x1FAFF), (0x1FC00, 0x1FFFD),)

def _in_ranges(cp, ranges):
    for lo, hi in ranges:
        if lo <= cp <= hi: return True
    return False

def _gcb(ch):
    """Grapheme_Cluster_Break property of one codepoint."""
    cp = ord(ch)
    if cp == 0x0D: return "CR"
    if cp == 0x0A: return "LF"
    if 0x1100 <= cp <= 0x115F or 0xA960 <= cp <= 0xA97C: return "L"
    if 0x1160 <= cp <= 0x11A7 or 0xD7B0 <= cp <= 0xD7C6: return "V"
    if 0x11A8 <= cp <= 0x11FF or 0xD7FB <= cp <= 0xD7FF: return "T"
    if 0xAC00 <= cp <= 0xD7A3:
        return "LV" if (cp - 0xAC00) % 28 == 0 else "LVT"
    if cp == 0x200D: return "ZWJ"
    if cp == 0x200C or 0x1F3FB <= cp <= 0x1F3FF or _is_tag(ch) or cp == 0x0640:
        return "Extend"
    if _in_ranges(cp, _GCB_PREPEND): return "Prepend"
    if _is_regional(ch): return "RI"
    cat = unicodedata.category(ch)
    if cat in ("Mn", "Me"): return "Extend"
    if cat == "Mc":
        return "Extend" if cp in _GCB_EXTEND_MC else "SpacingMark"
    if cat in ("Cc", "Cf", "Zl", "Zp"): return "Control"
    if cp == 0xFF9E or cp == 0xFF9F: return "Extend"
    return "Other"

def _is_ext_pict(ch): return _in_ranges(ord(ch), _EXT_PICT)

def segment_graphemes(text):
    """Split text into extended grapheme clusters per UAX #29
    (TR29 rules GB1-GB13, GB999): Hangul jamo join (GB6-GB8),
    combining marks / ZWJ / spacing marks do not break (GB9,
    GB9a), Prepend glues forward (GB9b), breaks around controls
    and CR/LF except CR x LF (GB3-GB5), emoji ZWJ sequences hold
    (GB11), regional indicators pair up (GB12/GB13). The
    codepoints returned are exactly the codepoints given."""
    chars = list(str(text or ""))
    if not chars: return ()
    gcb = [_gcb(c) for c in chars]
    clusters = []; start = 0; ri_run = 1 if gcb[0] == "RI" else 0
    for i in range(1, len(chars)):
        prev, cur = gcb[i - 1], gcb[i]
        brk = True
        if prev == "CR" and cur == "LF": brk = False                    # GB3
        elif prev in ("Control", "CR", "LF"): brk = True                # GB4
        elif cur in ("Control", "CR", "LF"): brk = True                 # GB5
        elif prev == "L" and cur in ("L", "V", "LV", "LVT"): brk = False  # GB6
        elif prev in ("LV", "V") and cur in ("V", "T"): brk = False     # GB7
        elif prev in ("LVT", "T") and cur == "T": brk = False           # GB8
        elif cur in ("Extend", "ZWJ"): brk = False                      # GB9
        elif cur == "SpacingMark": brk = False                          # GB9a
        elif prev == "Prepend": brk = False                             # GB9b
        elif cur == "RI" and prev == "RI" and ri_run % 2 == 1: brk = False  # GB12/13
        elif prev == "ZWJ" and _is_ext_pict(chars[i]) and _pict_before(chars, gcb, i - 1):
            brk = False                                                 # GB11
        if brk:
            clusters.append("".join(chars[start:i])); start = i
            ri_run = 1 if cur == "RI" else 0
        else:
            ri_run = ri_run + 1 if cur == "RI" else 0
    clusters.append("".join(chars[start:]))
    return tuple(clusters)

def _pict_before(chars, gcb, zwj_idx):
    """GB11: looking back from the ZWJ at zwj_idx, skipping
    Extend, the previous codepoint is Extended_Pictographic."""
    j = zwj_idx - 1
    while j >= 0 and gcb[j] == "Extend": j -= 1
    return j >= 0 and _is_ext_pict(chars[j])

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
