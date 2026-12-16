"""Colour and art theory, visual art knowledge (SF-080).
Clean-room, original code. Claim C-211 (docs/ROADMAP.md).
The deep library under SF-079's aesthetic faculty:
- COLOUR THEORY WHOLE: harmonies as wheel geometry (a scheme
  is a set of hue offsets, computed not asserted), colour
  interaction (simultaneous contrast, afterimage, assimilation,
  vibration - a colour is read in its surround, never alone),
  colour in culture (meanings carried per tradition, and a
  meaning outside the carried traditions is UNKNOWN, never
  universalised), and contrast as craft (relative luminance
  and value contrast computed from the colours themselves).
- ART THEORY: composition, perspective, light and shadow,
  and visual narrative carried as working principles in the
  craft's vocabulary, each with guidance and failure signs.
- VISUAL ART KNOWLEDGE: media (how a work was MADE - binder,
  support, marks, layering) and movements/traditions (when,
  where, and in what visual language). recognise_work() reads
  observed traits and names the medium and the tradition by
  evidence scoring; a reading below the confidence floor is
  UNKNOWN and near-tied traditions are named AMBIGUOUS with
  all candidates - perception recognises, it never guesses.
- PROOF: prove_knowledge() checks every carried entry has
  its full record; a failed check is a named GAP.
- HONEST LIMITS: no live seat, screen or image was read;
  recognition runs over supplied trait descriptions -
  live_proven=False in every result/state.
"""
from __future__ import annotations
import colorsys
from dataclasses import dataclass, field as dc_field

MECHANISM = "art_library"
THEORY_AREAS = ("composition", "perspective", "light_shadow", "visual_narrative")

class ArtLibraryRefused(Exception):
    """An art-library operation refused by discipline."""

# scheme -> (hue offsets in degrees, guidance, failure signs)
HARMONIES = {
 "complementary": ((0, 180), "Opposites on the wheel: maximum hue tension; let one dominate and the other accent.", ("equal_opposites_fighting",)),
 "analogous": ((0, 30, 60), "Neighbours on the wheel: serene, unified fields; contrast must come from value.", ("muddy_without_value_contrast",)),
 "triadic": ((0, 120, 240), "Three hues evenly spaced: vivid balance; keep two quieter than the lead.", ("three_way_shouting",)),
 "split_complementary": ((0, 150, 210), "A hue plus the two flanking its opposite: strong contrast with less tension than a direct complement.", ("accent_drift",)),
 "tetradic": ((0, 60, 180, 240), "Two complementary pairs (rectangle): rich but easy to unbalance; one family must lead.", ("no_lead_family",)),
 "square": ((0, 90, 180, 270), "Four hues evenly spaced: even tension all round; warmth and coolness must be balanced deliberately.", ("temperature_imbalance",)),
 "monochromatic": ((0,), "One hue varied in value and saturation: unity by construction; interest comes from value structure.", ("flat_value_structure",)),
 "achromatic": ((), "No hue at all: black, white and greys; the whole craft is value and texture.", ("grey_mush",)),
}
# effect -> (what happens, guidance)
COLOUR_INTERACTIONS = {
 "simultaneous_contrast": ("A colour shifts away from its surround: grey on red reads greenish; the surround tints the judged colour.", "Judge a colour only in its final surround, never on a neutral swatch alone."),
 "successive_contrast_afterimage": ("Staring at a saturated colour then looking at white shows its complement: the eye fatigues toward the opposite.", "Expect afterimages in high-saturation sequences; do not chase them as defects in the work."),
 "assimilation_bezold": ("Thin lines or small marks of a colour spread into their ground (the Bezold effect): fine pattern reads as a mix.", "Fine pattern mixes optically; check the reading at viewing distance, not at the pixel."),
 "vibration": ("Two saturated complements at equal value shimmer at their shared edge: the boundary will not sit still.", "Separate vibrating pairs by a value step or a neutral edge unless the shimmer is the intent."),
 "optical_mixing": ("Separate small touches of colour fuse in the eye into a more luminous mix than the same pigments stirred on the palette.", "Broken colour keeps luminosity; palette-mixed equivalents read duller at the same value."),
}
# colour -> culture/tradition -> (meaning, note)
CULTURE_MEANINGS = {
 "red": {"western_european": ("danger, passion, celebration", "Also the colour of sale signs and stop signals."), "east_asian": ("luck, prosperity, joy", "The bridal and New Year colour in Chinese tradition."), "south_asian": ("purity, fertility, bridal joy", "The bridal colour in much of India."), "ancient_roman": ("war and Mars", "The colour of the war god and of military cloaks.")},
 "white": {"western_european": ("purity, bridal innocence, cleanliness", "A 19th-century bridal convention, not an ancient one."), "east_asian": ("mourning and death", "White is worn at funerals in Chinese and Korean tradition."), "south_asian": ("mourning and widowhood", "White is the mourning colour in Hindu tradition.")},
 "black": {"western_european": ("mourning, formality, elegance", "Mourning black consolidated in the Victorian era."), "ancient_egyptian": ("fertility and rebirth", "Kemet, the black land: the colour of Nile silt and renewal."), "east_asian": ("formality, the unknown, water", "Also a colour of experience and authority.")},
 "yellow": {"east_asian": ("imperial authority, sacredness", "Reserved to the emperor in imperial China."), "western_european": ("caution, cowardice in idiom", "Also hazard signage; the idiom and the signal differ."), "ancient_egyptian": ("the eternal, gold of the gods", "Gold-toned yellows stood for the imperishable.")},
 "blue": {"western_european": ("calm, trust, melancholy in idiom", "Corporate trust-blue is a modern use of an older calm."), "middle_eastern": ("protection against the evil eye", "Blue amulets and tiles carry the protective reading."), "south_asian": ("the divine - Krishna and the infinite", "Blue skin marks the god as beyond the human.")},
 "green": {"middle_eastern": ("paradise, the Prophet's colour, renewal", "Sacred in Islamic tradition."), "western_european": ("nature, envy in idiom, permission in signals", "Readings split by context: leaf, idiom, or traffic light."), "east_asian": ("youth, spring, vitality", "Also, in one narrow idiom, a green hat means a cuckold - context decides.")},
 "purple": {"western_european": ("royalty, luxury, penitence", "Tyrian purple cost more than gold; the reading is price remembered."), "east_asian": ("nobility and spirituality", "A high-status colour in Japanese court ranking."), "ancient_roman": ("imperial rank, legally restricted", "Wearing it unentitled was a crime, not a fashion error.")},
 "gold": {"ancient_egyptian": ("flesh of the gods, eternity", "Gold does not tarnish, so it stood for the undying."), "east_asian": ("wealth, prosperity, the sacred", "Paired with red for New Year fortune."), "western_european": ("wealth, triumph, sacred light", "Gold ground in icons is light itself, not a background.")},
}
# area -> principle -> (vocabulary, guidance, failure signs)
ART_THEORY = {
 "composition": {
  "rule_of_thirds": (("rule of thirds", "power points"), "Place the subject on a third-line or power point so the frame holds tension between subject and field.", ("dead_centre_without_intent", "subject_crowded_to_edge")),
  "golden_ratio": (("golden ratio", "phi", "spiral"), "Proportions near 1:1.618 give a division the eye accepts as grown rather than measured; a scaffold, not a law.", ("ratio_claimed_without_structure",)),
  "leading_lines": (("leading lines", "eye path"), "Roads, edges and gestures should carry the eye to the subject; a line that exits the frame leaks attention.", ("line_leaks_out_of_frame",)),
  "framing_within_frame": (("frame within a frame", "threshold"), "Doorways, arches and shadows inside the frame deepen space and mark the subject as found, not placed.", ("frame_competes_with_subject",)),
  "symmetry_and_break": (("symmetry", "the break"), "Strict symmetry promises order; one deliberate break in it becomes the subject.", ("accidental_near_symmetry",)),
  "figure_ground": (("figure-ground", "silhouette"), "The subject must separate from its ground in value or hue; where figure and ground swap, the image reads as pattern.", ("figure_merges_with_ground",)),
 },
 "perspective": {
  "one_point": (("one-point perspective", "vanishing point"), "Parallel edges converge to a single vanishing point on the horizon; the viewer stands square to the scene.", ("vanishing_point_off_horizon",)),
  "two_point": (("two-point perspective", "corner view"), "Two vanishing points on one shared horizon; the corner faces the viewer and both sides recede.", ("two_horizons",)),
  "three_point": (("three-point perspective", "worm's eye", "bird's eye"), "A third vanishing point above or below gives towering or plunging height; verticals converge too.", ("verticals_converge_without_intent",)),
  "atmospheric": (("atmospheric perspective", "aerial perspective"), "Distance lightens, cools and softens: far hills go blue-grey and lose contrast and detail.", ("distant_detail_as_sharp_as_near",)),
  "foreshortening": (("foreshortening", "compression"), "Forms pointing at the viewer compress: a reaching hand is mostly hand, the arm nearly vanishes.", ("uncompressed_pointing_form",)),
  "isometric": (("isometric", "parallel projection"), "No convergence at all: parallels stay parallel and scale is uniform - a diagram's honest space.", ("mixed_projection_without_intent",)),
 },
 "light_shadow": {
  "chiaroscuro": (("chiaroscuro", "light-dark modelling"), "Form is modelled by a graded passage from light to shadow; the turning point, not the outline, makes the volume.", ("outline_without_modelling",)),
  "tenebrism": (("tenebrism", "spotlit darkness"), "Most of the scene drowns in darkness and one lit passage carries the drama - Caravaggio's stage.", ("even_light_claiming_drama",)),
  "sfumato": (("sfumato", "smoke edges"), "Edges dissolve like smoke: no hard contour where tones meet, so form breathes - Leonardo's softness.", ("hard_contour_everywhere",)),
  "value_scale": (("value scale", "notan"), "Plan the picture as a few big value masses first (its notan); detail cannot rescue a broken value structure.", ("detail_over_broken_values",)),
  "rim_light": (("rim light", "edge light"), "A light behind the subject rims its silhouette and lifts it off a dark ground.", ("rim_without_source_logic",)),
  "three_point_lighting": (("key", "fill", "back light"), "Key sets the modelling, fill sets the shadow depth, back light separates: three jobs, three lights.", ("fill_killing_the_key",)),
 },
 "visual_narrative": {
  "pregnant_moment": (("pregnant moment", "the chosen instant"), "Choose the instant that implies what came before and what comes next; the story lives in the implication.", ("dead_instant_nothing_implied",)),
  "sequential_narrative": (("sequence", "panels", "continuous narrative"), "A story told across frames or repeated figures in one field; reading order must be unmistakable.", ("ambiguous_reading_order",)),
  "implied_narrative": (("implication", "traces", "the empty chair"), "Objects and traces tell of absent people: the viewer completes the story from evidence.", ("traces_without_story",)),
  "gesture_and_gaze": (("gesture", "gaze lines", "exchange of looks"), "Where figures look and reach, the viewer follows: gaze lines are the picture's arrows.", ("gazes_leading_nowhere",)),
  "symbol_and_allegory": (("symbol", "allegory", "attribute"), "A carried object names its bearer (keys for Peter, wheel for Catherine); symbols must be legible to their audience.", ("private_symbol_claiming_allegory",)),
 },
}
THEORY_COUNT = sum(len(v) for v in ART_THEORY.values())
# medium -> (how made, trait vocabulary)
MEDIA = {
 "oil_paint": ("Pigment in drying oil on panel or canvas; slow drying allows blending and layered glazes.", ("oil binder", "glazes", "impasto", "canvas weave", "slow blending", "pentimenti")),
 "tempera": ("Pigment in egg yolk on gessoed panel; dries fast, built in fine hatched strokes, matte and precise.", ("egg binder", "gesso panel", "fine hatching", "matte surface", "gold ground")),
 "fresco": ("Pigment in wet lime plaster; the paint becomes the wall as it dries, in day-sized sections (giornate).", ("wet plaster", "giornate seams", "matte wall surface", "earth pigments")),
 "watercolour": ("Transparent pigment in gum arabic on paper; the white of the paper is the light, worked light to dark.", ("transparent washes", "paper white reserved", "wet into wet", "granulation", "paper support")),
 "gouache": ("Opaque watercolour with white filler; matte, flat, reworkable, worked dark to light as well.", ("opaque washes", "matte flat colour", "chalky surface")),
 "ink_wash": ("Carbon or dye ink diluted on paper or silk; value carried by dilution, one stroke unrepeatable.", ("ink dilution", "dry brush", "calligraphic stroke", "absorbent paper", "monochrome values")),
 "pastel": ("Nearly pure pigment sticks on toothed paper; colour laid as powder, luminous and fragile.", ("powdery pigment", "toothed paper", "no binder sheen", "stumped blending")),
 "charcoal": ("Burnt wood on paper; deep matte blacks, erasable by hand, the drawing medium of first thoughts.", ("matte black", "smudged tones", "kneaded eraser lights", "rough paper")),
 "woodcut": ("Image cut in a wood block, the raised surface inked and printed; bold black shapes, white cut lines.", ("cut white lines", "bold black shapes", "wood grain", "relief print")),
 "etching": ("Lines bitten by acid into a metal plate, ink held in the grooves; fine, free, tonal lines.", ("bitten lines", "plate tone", "fine cross hatching", "intaglio print")),
 "lithograph": ("Drawn with grease on stone or plate, printed by water-oil repulsion; crayon textures survive.", ("crayon texture", "flat tonal areas", "planographic print")),
 "screenprint": ("Ink forced through a stencil mesh; flat unmodulated colour areas with hard edges, layer per colour.", ("flat colour areas", "hard stencil edges", "layered colours", "registration marks")),
 "photograph": ("Light recorded by lens and sensor or emulsion; continuous tone, depth of field, a frozen exposure.", ("depth of field", "continuous tone", "lens perspective", "frozen motion", "grain or sensor noise")),
 "digital_paint": ("Paint simulated or constructed on a computer; layers, undo, any brush - and no physical surface.", ("layer stack", "perfect gradients", "no physical texture", "brush simulation")),
}
# movement/tradition -> (period/region note, trait vocabulary)
MOVEMENTS = {
 "byzantine_icon": ("Byzantine and Orthodox tradition, c. 500-1453 and continuing.", ("gold ground", "inverse perspective", "hieratic scale", "stylised drapery", "tempera panel")),
 "gothic_panel": ("Northern and Italian Gothic, c. 1200-1500.", ("gold ground", "elongated figures", "patterned textiles", "tempera panel", "pointed arch settings")),
 "early_renaissance": ("Italy, c. 1400-1500: perspective and anatomy newly systematic.", ("one point perspective", "measured anatomy", "clear even light", "tempera panel", "classical architecture")),
 "high_renaissance": ("Italy, c. 1495-1527: balance, sfumato, ideal form.", ("sfumato", "pyramidal composition", "idealised anatomy", "oil glazes", "balanced composition")),
 "baroque": ("Europe, c. 1600-1750: drama, movement, tenebrism and spectacle.", ("tenebrism", "diagonal movement", "dramatic gesture", "oil impasto", "deep shadow")),
 "dutch_golden_age": ("Netherlands, c. 1600-1680: observed domestic life, still life, landscape.", ("window light", "domestic interior", "still life detail", "oil on panel", "observed texture")),
 "ukiyo_e": ("Japan, Edo period c. 1600-1868: woodblock prints of the floating world.", ("cut white lines", "flat colour areas", "wood grain", "bold black shapes", "asymmetric cropping", "layered colours")),
 "romanticism": ("Europe, c. 1800-1850: sublime nature, feeling over reason.", ("sublime landscape", "storm light", "tiny figure in vast nature", "expressive sky")),
 "impressionism": ("France, c. 1860-1900: broken colour and optical mixing, painted outdoors.", ("broken colour", "optical mixing", "coloured shadows", "high key palette", "visible separate touches")),
 "post_impressionism": ("France and beyond, c. 1880-1910: structure and expression built on broken colour.", ("broken colour", "structural brushwork", "arbitrary colour", "expressive contour")),
 "cubism": ("Paris, c. 1907-1920: form fractured into geometric facets, several viewpoints at once.", ("geometric facets", "multiple viewpoints", "muted palette", "flattened space")),
 "surrealism": ("Europe, c. 1920-1960: dream logic, precise rendering of impossible scenes.", ("dream juxtaposition", "precise rendering", "impossible scale", "empty horizon")),
 "abstract_expressionism": ("New York, c. 1940-1960: gesture and scale as the subject itself.", ("gestural marks", "all over composition", "large scale", "no focal point", "dripped paint")),
 "pop_art": ("Britain and America, c. 1950-1970: mass-media imagery, screenprint flatness, repetition.", ("flat colour areas", "hard stencil edges", "repeated image", "advertising imagery", "layered colours")),
}

@dataclass
class ArtLibraryConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_results: int = 64
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, ArtLibraryConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "art_library_enabled", True)),
            require_proof=bool(getattr(cfg, "art_library_require_proof", True)),
            min_confidence=float(getattr(cfg, "art_library_min_confidence", 0.5)),
            max_results=int(getattr(cfg, "art_library_max_results", 64)))

def _norm_traits(traits):
    return [str(t).strip().lower().replace("-", "_").replace(" ", "_") for t in (traits or []) if str(t).strip()]

def hue_offsets(hues):
    """Sorted offsets of a hue set from its smallest hue."""
    hs = sorted(float(h) % 360.0 for h in hues)
    if not hs: return ()
    return tuple(round((h - hs[0]) % 360.0, 3) for h in hs)

def relative_luminance(rgb):
    """WCAG relative luminance of an (r,g,b) triple in 0..255."""
    def lin(c):
        c = float(c) / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)

def hex_to_rgb(value):
    s = str(value or "").strip().lstrip("#")
    if len(s) == 3: s = "".join(c * 2 for c in s)
    if len(s) != 6: raise ArtLibraryRefused(f"not a hex colour: {value!r}")
    try: return tuple(int(s[i:i+2], 16) for i in (0, 2, 4))
    except ValueError: raise ArtLibraryRefused(f"not a hex colour: {value!r}")

class KnowledgeBook:
    def __init__(self): self.entries = {}
    def put(self, e): self.entries[e["name"]] = e; return e
    def gaps(self): return [n for n, e in self.entries.items() if e["status"] == "GAP"]

class ArtLibraryEngine:
    def __init__(self, config=None, journal=None):
        self.config = ArtLibraryConfig.from_config(config)
        self.journal = journal; self.log = []; self.book = KnowledgeBook()
        self.readings = []
    def _require(self):
        if not self.config.enabled: raise ArtLibraryRefused("art library is disabled - refusing rather than guessing (fail closed)")
        if not (0.0 <= float(self.config.min_confidence) <= 1.0): raise ArtLibraryRefused("min_confidence out of [0,1]")
        if not (1 <= int(self.config.max_results) <= 10000): raise ArtLibraryRefused("max_results out of bounds")
    def _log(self, kind, **kw):
        row = {"kind": kind, "mechanism": MECHANISM, **kw}; self.log.append(row)
        if self.journal is not None:
            try: self.journal.append(row)
            except Exception: pass
        return row
    # --- colour theory: harmonies as computed wheel geometry ---
    def harmony(self, base_hue, scheme):
        self._require(); s = str(scheme or "").strip().lower()
        if s not in HARMONIES: raise ArtLibraryRefused(f"unknown harmony scheme {scheme!r}")
        offsets, guidance, failures = HARMONIES[s]
        base = float(base_hue) % 360.0
        hues = [round((base + o) % 360.0, 3) for o in offsets] if offsets else []
        return {"scheme": s, "base_hue": base, "hues": hues, "offsets": list(offsets),
            "guidance": guidance, "failure_signs": list(failures),
            "record_type": "colour_theory", "is_measurement": True, "live_proven": False}
    def classify_harmony(self, hues, tolerance=15.0):
        self._require(); hs = [float(h) for h in (hues or [])]
        if len(hs) < 1: raise ArtLibraryRefused("classifying a harmony needs at least one hue")
        got = hue_offsets(hs)
        if len(got) == 1:
            return {"scheme": "monochromatic", "offsets": list(got), "matched": True, "live_proven": False}
        best, best_err = None, None
        for name, (offsets, _g, _f) in HARMONIES.items():
            if len(offsets) != len(got) or not offsets: continue
            err = max(abs(a - b) for a, b in zip(got, offsets))
            # also allow the set rotated so any member is the base
            for k in range(len(got)):
                rot = tuple(sorted(round((x - got[k]) % 360.0, 3) for x in got))
                err = min(err, max(abs(a - b) for a, b in zip(rot, offsets)))
            if best_err is None or err < best_err: best, best_err = name, err
        if best is not None and best_err <= float(tolerance):
            return {"scheme": best, "offsets": list(got), "max_error_deg": round(best_err, 3), "matched": True, "live_proven": False}
        return {"scheme": "UNKNOWN", "offsets": list(got), "max_error_deg": round(best_err, 3) if best_err is not None else None,
            "matched": False, "note": "no carried scheme fits this hue set within tolerance - named, never forced", "live_proven": False}
    # --- colour interaction ---
    def interaction(self, effect):
        self._require(); e = str(effect or "").strip().lower()
        if e not in COLOUR_INTERACTIONS: raise ArtLibraryRefused(f"unknown colour interaction {effect!r}")
        what, guidance = COLOUR_INTERACTIONS[e]
        return {"effect": e, "what_happens": what, "guidance": guidance, "live_proven": False}
    # --- colour in culture: per tradition, never universalised ---
    def culture_meaning(self, colour, culture):
        self._require(); c = str(colour or "").strip().lower(); t = str(culture or "").strip().lower()
        book = CULTURE_MEANINGS.get(c)
        if book is None:
            return {"colour": c, "culture": t, "status": "UNKNOWN", "meaning": None,
                "note": "this colour is not in the carried culture book - unknown, never invented", "live_proven": False}
        if t not in book:
            return {"colour": c, "culture": t, "status": "UNKNOWN", "meaning": None,
                "known_cultures": sorted(book),
                "note": "meanings are carried per tradition and never universalised: this tradition is not carried for this colour", "live_proven": False}
        meaning, note = book[t]
        return {"colour": c, "culture": t, "status": "KNOWN", "meaning": meaning, "note": note, "live_proven": False}
    # --- contrast as craft: computed from the colours ---
    def contrast(self, foreground_hex, background_hex):
        self._require()
        lf = relative_luminance(hex_to_rgb(foreground_hex)); lb = relative_luminance(hex_to_rgb(background_hex))
        hi, lo = max(lf, lb), min(lf, lb)
        ratio = round((hi + 0.05) / (lo + 0.05), 4)
        grade = "strong" if ratio >= 7.0 else "adequate" if ratio >= 4.5 else "thin" if ratio >= 3.0 else "weak"
        craft = {"strong": "Value contrast carries the pair at any size.", "adequate": "Value contrast carries body text; large display type has room to spare.",
                 "thin": "Thin contrast: large type only, and the eye will tire.", "weak": "The pair sinks: separate them by value, not by hue alone."}[grade]
        return {"foreground": str(foreground_hex), "background": str(background_hex), "ratio": ratio,
            "grade": grade, "craft_reading": craft, "record_type": "measurement", "is_measurement": True, "live_proven": False}
    def value_of(self, hex_colour):
        self._require(); r, g, b = hex_to_rgb(hex_colour)
        _h, _s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        return {"colour": str(hex_colour), "value": round(v, 4), "luminance": round(relative_luminance((r, g, b)), 4), "live_proven": False}
    # --- art theory ---
    def principle(self, area, name):
        self._require()
        try: vocab, guidance, failures = ART_THEORY[area][name]
        except KeyError: raise ArtLibraryRefused(f"unknown art-theory principle {area}/{name}")
        return {"area": area, "principle": name, "vocabulary": list(vocab), "guidance": guidance, "failure_signs": list(failures)}
    def vocabulary(self, area=None):
        out = {}
        for a, ps in ART_THEORY.items():
            if area and a != area: continue
            out[a] = sorted({t for v, _g, _f in ps.values() for t in v})
        return out
    # --- media and movements ---
    def medium(self, name):
        self._require(); n = str(name or "").strip().lower()
        if n not in MEDIA: raise ArtLibraryRefused(f"unknown medium {name!r}")
        how, traits = MEDIA[n]
        return {"medium": n, "how_made": how, "traits": list(traits), "live_proven": False}
    def movement(self, name):
        self._require(); n = str(name or "").strip().lower()
        if n not in MOVEMENTS: raise ArtLibraryRefused(f"unknown movement/tradition {name!r}")
        note, traits = MOVEMENTS[n]
        return {"movement": n, "period_region": note, "traits": list(traits), "live_proven": False}
    def _score_book(self, book_traits, observed):
        """Score each book entry: proportion of the OBSERVED traits
        that are relevant to (explained by) the entry, weighted by
        how much of the entry the evidence touches."""
        obs = set(observed); scored = []
        for name, traits in book_traits.items():
            tset = {t.lower().replace("-", "_").replace(" ", "_") for t in traits}
            matched = sorted(obs & tset)
            if not matched: continue
            precision = len(matched) / max(1, len(obs))
            coverage = len(matched) / len(tset)
            score = round(precision * (0.5 + 0.5 * coverage), 4)
            scored.append({"name": name, "score": score, "matched_traits": matched,
                           "coverage": round(coverage, 4)})
        scored.sort(key=lambda r: (-r["score"], r["name"]))
        return scored
    def recognise_work(self, work_id, traits=()):
        """Read observed traits: how was this made (medium) and in
        what tradition (movement)? Below the floor: UNKNOWN. Near
        tie at the top: AMBIGUOUS with all candidates named."""
        self._require(); wid = str(work_id or "").strip()
        if not wid: raise ArtLibraryRefused("a recognition needs a work_id")
        obs = _norm_traits(traits)
        if not obs: raise ArtLibraryRefused("a recognition needs observed traits - refusing to recognise from nothing")
        media_scores = self._score_book({k: v[1] for k, v in MEDIA.items()}, obs)
        move_scores = self._score_book({k: v[1] for k, v in MOVEMENTS.items()}, obs)
        floor = float(self.config.min_confidence)
        def verdict(scores):
            if not scores or scores[0]["score"] < floor:
                return {"status": "UNKNOWN", "name": None, "score": scores[0]["score"] if scores else 0.0,
                        "candidates": [s["name"] for s in scores[:3]]}
            top = scores[0]
            tied = [s for s in scores if top["score"] - s["score"] <= 0.05 and s["score"] >= floor]
            if len(tied) > 1:
                return {"status": "AMBIGUOUS", "name": None, "score": top["score"],
                        "candidates": [s["name"] for s in tied], "matched_traits": top["matched_traits"]}
            return {"status": "RECOGNISED", "name": top["name"], "score": top["score"],
                    "matched_traits": top["matched_traits"], "candidates": [top["name"]]}
        med, mov = verdict(media_scores), verdict(move_scores)
        known = set()
        for book in (MEDIA, MOVEMENTS):
            for _how, tr in book.values(): known |= {t.lower().replace("-", "_").replace(" ", "_") for t in tr}
        for ps in ART_THEORY.values():
            for v, _g, _f in ps.values(): known |= {t.lower().replace(" ", "_") for t in v}
        rec = {"work_id": wid, "observed_traits": obs, "medium": med, "movement": mov,
            "unknown_traits": sorted(set(obs) - known),
            "record_type": "recognition", "is_measurement": False,
            "confidence_floor": floor, "live_proven": False}
        if len(self.readings) >= int(self.config.max_results): raise ArtLibraryRefused("reading count exceeds configured max_results")
        self.readings.append(rec); self._log("recognition", work_id=wid, medium=med["status"], movement=mov["status"])
        return rec
    # --- proof ---
    def prove_knowledge(self):
        self._require(); recs = []
        for name, (offsets, guidance, failures) in sorted(HARMONIES.items()):
            gaps = tuple(g for g, bad in (("guidance", not guidance), ("failure_signs", not failures)) if bad)
            recs.append(self.book.put({"name": f"harmony:{name}", "kind": "harmony", "status": "PASS" if not gaps else "GAP", "gaps": [f"missing {g}" for g in gaps], "live_proven": False}))
        for name, (what, guidance) in sorted(COLOUR_INTERACTIONS.items()):
            gaps = tuple(g for g, bad in (("what_happens", not what), ("guidance", not guidance)) if bad)
            recs.append(self.book.put({"name": f"interaction:{name}", "kind": "interaction", "status": "PASS" if not gaps else "GAP", "gaps": [f"missing {g}" for g in gaps], "live_proven": False}))
        for colour, book in sorted(CULTURE_MEANINGS.items()):
            for culture, (meaning, note) in sorted(book.items()):
                gaps = tuple(g for g, bad in (("meaning", not meaning), ("note", not note)) if bad)
                recs.append(self.book.put({"name": f"culture:{colour}@{culture}", "kind": "culture", "status": "PASS" if not gaps else "GAP", "gaps": [f"missing {g}" for g in gaps], "live_proven": False}))
        for area, ps in sorted(ART_THEORY.items()):
            for name, (vocab, guidance, failures) in sorted(ps.items()):
                gaps = tuple(g for g, bad in (("vocabulary", not vocab), ("guidance", not guidance), ("failure_signs", not failures)) if bad)
                recs.append(self.book.put({"name": f"theory:{area}:{name}", "kind": "theory", "status": "PASS" if not gaps else "GAP", "gaps": [f"missing {g}" for g in gaps], "live_proven": False}))
        for name, (how, traits) in sorted(MEDIA.items()):
            gaps = tuple(g for g, bad in (("how_made", not how), ("traits", not traits)) if bad)
            recs.append(self.book.put({"name": f"medium:{name}", "kind": "medium", "status": "PASS" if not gaps else "GAP", "gaps": [f"missing {g}" for g in gaps], "live_proven": False}))
        for name, (note, traits) in sorted(MOVEMENTS.items()):
            gaps = tuple(g for g, bad in (("period_region", not note), ("traits", not traits)) if bad)
            recs.append(self.book.put({"name": f"movement:{name}", "kind": "movement", "status": "PASS" if not gaps else "GAP", "gaps": [f"missing {g}" for g in gaps], "live_proven": False}))
        self._log("knowledge_proved", entries=len(recs), gaps=self.book.gaps())
        return recs
    def state(self):
        return {"mechanism": MECHANISM, "harmonies": len(HARMONIES), "interactions": len(COLOUR_INTERACTIONS),
            "culture_colours": len(CULTURE_MEANINGS), "theory_areas": list(THEORY_AREAS),
            "theory_principles": THEORY_COUNT, "media": len(MEDIA), "movements": len(MOVEMENTS),
            "book_entries": len(self.book.entries), "gap_entries": self.book.gaps(),
            "readings": len(self.readings), "min_confidence": float(self.config.min_confidence), "live_proven": False}
