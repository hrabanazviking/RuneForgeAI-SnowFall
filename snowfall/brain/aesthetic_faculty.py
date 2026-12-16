"""Design knowledge and the aesthetic faculty (SF-079).
Clean-room, original code. Claim C-210 (docs/ROADMAP.md).
- WORKING KNOWLEDGE: composition, colour, typography and
  spacing carried as principles in the craft's own vocabulary
  (focal point, visual hierarchy, harmony, leading, measure,
  rhythm, negative space), each with guidance and the failure
  signs a working eye looks for - knowledge to USE, not trivia.
- AESTHETIC ASSESSMENT: a screen, layout or image described by
  observed features is assessed principle by principle. Every
  finding gives a verdict in craft vocabulary AND the reason,
  tied to the observed evidence that prompted it.
- ASSESSMENTS ARE ASSESSMENTS: every record is stamped
  record_type='assessment', is_measurement=False. An aesthetic
  verdict is a judgement, never a measurement or a fact about
  the world, and the faculty refuses to relabel one as such.
- APPLIED IN CREATIVE WORK: suggest_revisions() turns weak
  findings into concrete revision directions in craft terms,
  ordered by governing taste when a profile governs.
- FOUNDER TASTE AS GOVERNING PROFILE: the founder's taste is
  LEARNED from founder-labelled examples (liked / disliked,
  with the traits present) into a TasteProfile of trait
  weights. The shipped profile is EMPTY - no taste is
  hardcoded. A learned profile GOVERNS: it re-orders which
  findings lead an assessment and which revisions are
  proposed first, and the assessment records that it governed
  and at what profile version. Learning from too few examples
  is named as thin evidence, never dressed as settled taste.
- PROOF: prove_knowledge() checks every principle carries
  vocabulary, guidance and failure signs; gaps are named.
- HONEST LIMITS: no live seat, screen or image was assessed;
  assessments run over supplied feature descriptions -
  live_proven=False in every result/state.
"""
from __future__ import annotations
from dataclasses import dataclass, field as dc_field

MECHANISM = "aesthetic_faculty"
DOMAINS = ("composition", "colour", "typography", "spacing")
VERDICTS = ("strong", "adequate", "weak")

class AestheticRefused(Exception):
    """An aesthetic-faculty operation refused by discipline."""

# domain -> principle -> (vocabulary terms, guidance, failure signs)
PRINCIPLES = {
 "composition": {
  "focal_point": (("focal point", "eye entry"), "Give the eye one clear place to land first; everything else supports it.", ("no_focal_point", "competing_focal_points")),
  "visual_hierarchy": (("hierarchy", "weight", "emphasis"), "Order elements by importance through size, weight, colour and position so the reading order is the intended order.", ("flat_hierarchy", "inverted_hierarchy")),
  "balance": (("balance", "visual weight", "symmetry", "asymmetry"), "Distribute visual weight so the whole feels settled; deliberate asymmetry is balanced by counterweight, not accident.", ("lopsided_weight", "accidental_asymmetry")),
  "negative_space": (("negative space", "breathing room", "whitespace"), "Empty space is a working element: it separates, calms and points.", ("cramped", "void_without_purpose")),
  "alignment_grid": (("alignment", "grid", "baseline"), "Edges that nearly align read as mistakes; align deliberately or separate clearly.", ("near_miss_alignment", "no_grid")),
  "grouping": (("proximity", "grouping", "gestalt"), "Things close together read as one group; group by meaning, separate by space.", ("ambiguous_grouping", "false_grouping")),
 },
 "colour": {
  "harmony": (("harmony", "palette", "colour scheme"), "Choose colours by a named relationship - analogous, complementary, triadic, monochromatic - not by accumulation.", ("clashing_palette", "unrelated_colours")),
  "contrast": (("contrast", "value contrast", "legibility"), "Text and key elements must stand from their ground in value, not hue alone.", ("low_value_contrast", "hue_only_contrast")),
  "temperature": (("temperature", "warm", "cool"), "Warm advances and cool recedes; use temperature to support depth and mood deliberately.", ("temperature_conflict",)),
  "saturation_balance": (("saturation", "chroma", "restraint"), "Spend saturation like emphasis: a mostly quiet field makes one saturated accent sing.", ("everything_loud", "muddy_saturation")),
  "palette_cohesion": (("cohesion", "accent", "dominant"), "One dominant family, supporting tones, one accent at most - a palette is a small cast, not a crowd.", ("too_many_accents", "no_dominant")),
 },
 "typography": {
  "type_hierarchy": (("scale", "type hierarchy", "weight"), "Distinguish levels by a clear scale step in size or weight; adjacent levels must not be confusable.", ("confusable_levels", "too_many_levels")),
  "measure": (("measure", "line length", "rag"), "Keep the measure comfortable - roughly 45-75 characters for body text - so the eye returns without hunting.", ("measure_too_long", "measure_too_short")),
  "leading": (("leading", "line height", "line spacing"), "Give lines air in proportion to their size; cramped leading tires, loose leading disconnects.", ("leading_too_tight", "leading_too_loose")),
  "pairing": (("pairing", "contrast of kind", "family"), "Pair faces that contrast in kind or stay in one family; near-identical faces together read as an error.", ("clashing_pairing", "near_duplicate_faces")),
 },
 "spacing": {
  "spacing_rhythm": (("rhythm", "spacing scale", "consistency"), "Draw gaps from one spacing scale so the page keeps a beat; one-off gaps read as noise.", ("inconsistent_gaps", "no_scale")),
  "breathing_room": (("breathing room", "padding", "margins"), "Keep working margins around groups and at edges; content pressed to an edge reads as unfinished.", ("edge_pressed", "uneven_margins")),
  "proximity_spacing": (("proximity", "within vs between", "separation"), "Space within a group must be visibly smaller than space between groups, or grouping lies.", ("between_not_greater",)),
 },
}
PRINCIPLE_COUNT = sum(len(v) for v in PRINCIPLES.values())

@dataclass
class AestheticConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_findings: int = 64
    min_taste_examples: int = 3
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, AestheticConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "aesthetic_enabled", True)),
            require_proof=bool(getattr(cfg, "aesthetic_require_proof", True)),
            min_confidence=float(getattr(cfg, "aesthetic_min_confidence", 0.5)),
            max_findings=int(getattr(cfg, "aesthetic_max_findings", 64)),
            min_taste_examples=int(getattr(cfg, "aesthetic_min_taste_examples", 3)))

@dataclass
class Finding:
    domain: str = ""; principle: str = ""; verdict: str = "adequate"
    reason: str = ""; evidence: str = ""; vocabulary: tuple = ()
    def to_dict(self):
        return {"domain": self.domain, "principle": self.principle, "verdict": self.verdict,
            "reason": self.reason, "evidence": self.evidence, "vocabulary": list(self.vocabulary),
            "record_type": "assessment", "is_measurement": False, "live_proven": False}

@dataclass
class TasteProfile:
    """Learned founder taste: trait -> weight in [-1, 1].
    Ships EMPTY. Weights exist only from founder examples."""
    weights: dict = dc_field(default_factory=dict)
    examples: int = 0; version: int = 0
    def to_dict(self):
        return {"weights": dict(self.weights), "examples": self.examples, "version": self.version,
            "record_type": "learned_profile", "is_measurement": False, "live_proven": False}
    @classmethod
    def from_dict(cls, d):
        d = dict(d or {}); return cls(weights={str(k): float(v) for k, v in dict(d.get("weights") or {}).items()},
            examples=int(d.get("examples") or 0), version=int(d.get("version") or 0))

class KnowledgeBook:
    def __init__(self): self.entries = {}
    def put(self, e): self.entries[e["name"]] = e; return e
    def gaps(self): return [n for n, e in self.entries.items() if e["status"] == "GAP"]

class AestheticEngine:
    def __init__(self, config=None, journal=None, taste=None):
        self.config = AestheticConfig.from_config(config)
        self.journal = journal; self.log = []; self.book = KnowledgeBook()
        self.taste = taste if isinstance(taste, TasteProfile) else TasteProfile.from_dict(taste) if taste else TasteProfile()
        self.assessments = []
    def _require(self):
        if not self.config.enabled: raise AestheticRefused("aesthetic faculty is disabled - refusing rather than guessing (fail closed)")
        if not (0.0 <= float(self.config.min_confidence) <= 1.0): raise AestheticRefused("min_confidence out of [0,1]")
        if not (1 <= int(self.config.max_findings) <= 10000): raise AestheticRefused("max_findings out of bounds")
        if not (1 <= int(self.config.min_taste_examples) <= 1000): raise AestheticRefused("min_taste_examples out of bounds")
    def _log(self, kind, **kw):
        row = {"kind": kind, "mechanism": MECHANISM, **kw}; self.log.append(row)
        if self.journal is not None:
            try: self.journal.append(row)
            except Exception: pass
        return row
    # --- working knowledge ---
    def principle(self, domain, name):
        try: vocab, guidance, failures = PRINCIPLES[domain][name]
        except KeyError: raise AestheticRefused(f"unknown principle {domain}/{name}")
        return {"domain": domain, "principle": name, "vocabulary": list(vocab),
            "guidance": guidance, "failure_signs": list(failures)}
    def vocabulary(self, domain=None):
        out = {}
        for d, ps in PRINCIPLES.items():
            if domain and d != domain: continue
            out[d] = sorted({t for v, _g, _f in ps.values() for t in v})
        return out
    def prove_knowledge(self):
        self._require(); recs = []
        for d, ps in sorted(PRINCIPLES.items()):
            for name, (vocab, guidance, failures) in sorted(ps.items()):
                gaps = tuple(g for g, bad in (("vocabulary", not vocab), ("guidance", not guidance), ("failure_signs", not failures)) if bad)
                e = {"name": f"{d}:{name}", "kind": "principle", "domain": d,
                    "status": "PASS" if not gaps else "GAP", "gaps": [f"missing {g}" for g in gaps], "live_proven": False}
                recs.append(self.book.put(e))
        self._log("knowledge_proved", entries=len(recs), gaps=self.book.gaps())
        return recs
    # --- assessment (recorded AS assessment, never measurement) ---
    def _finding(self, domain, name, verdict, reason, evidence):
        vocab, _g, _f = PRINCIPLES[domain][name]
        return Finding(domain=domain, principle=name, verdict=verdict, reason=reason, evidence=str(evidence), vocabulary=tuple(vocab))
    def assess(self, subject_id, kind="screen", features=None):
        self._require(); sid = str(subject_id or "").strip()
        if not sid: raise AestheticRefused("an assessment needs a subject_id")
        if kind not in ("screen", "layout", "image"): raise AestheticRefused(f"unknown subject kind {kind!r}")
        f = dict(features or {})
        if not f: raise AestheticRefused("an assessment needs observed features - refusing to judge from nothing")
        out = []
        # composition
        fp = f.get("focal_points")
        if fp is not None:
            v, r = (("strong", "One focal point: the eye has a clear entry and the rest can support it.") if int(fp) == 1 else ("weak", "No focal point: the eye wanders with nowhere to land first.") if int(fp) == 0 else ("weak", "Competing focal points: several elements claim first attention and none wins cleanly."))
            out.append(self._finding("composition", "focal_point", v, r, f"focal_points={fp}"))
        hier = f.get("hierarchy_levels")
        if hier is not None:
            v, r = (("strong", "A readable hierarchy: levels are few and clearly stepped.") if 2 <= int(hier) <= 4 else ("weak", "Flat or crowded hierarchy: too few levels to order reading, or so many the steps blur."))
            out.append(self._finding("composition", "visual_hierarchy", v, r, f"hierarchy_levels={hier}"))
        if f.get("aligned_to_grid") is not None:
            v, r = (("strong", "Alignment holds to a grid: edges agree and the order reads as deliberate.") if f["aligned_to_grid"] else ("weak", "Near-miss alignment: edges almost agree, which reads as a mistake rather than a choice."))
            out.append(self._finding("composition", "alignment_grid", v, r, f"aligned_to_grid={f['aligned_to_grid']}"))
        ws = f.get("whitespace_ratio")
        if ws is not None:
            w = float(ws); v, r = (("strong", "Negative space is working: enough breathing room to separate and calm.") if 0.15 <= w <= 0.6 else ("weak", "Cramped: too little negative space for the elements to separate.") if w < 0.15 else ("weak", "A void without purpose: space dominates and the content loses presence."))
            out.append(self._finding("composition", "negative_space", v, r, f"whitespace_ratio={ws}"))
        # colour
        scheme = f.get("colour_scheme")
        if scheme:
            ok = str(scheme) in ("analogous", "complementary", "triadic", "monochromatic", "split_complementary")
            v, r = (("strong", f"A named harmony ({scheme}): the palette holds together by relationship.") if ok else ("weak", f"No named harmony ({scheme}): colours accumulate rather than relate."))
            out.append(self._finding("colour", "harmony", v, r, f"colour_scheme={scheme}"))
        cr = f.get("min_text_contrast")
        if cr is not None:
            c = float(cr); v, r = (("strong", "Value contrast carries legibility: text stands from its ground.") if c >= 4.5 else ("adequate", "Contrast is passable but thin: legibility will tire the eye over time.") if c >= 3.0 else ("weak", "Low value contrast: text sinks into its ground and legibility fails."))
            out.append(self._finding("colour", "contrast", v, r, f"min_text_contrast={cr}"))
        acc = f.get("accent_count")
        if acc is not None:
            v, r = (("strong", "Saturation is spent with restraint: accents are few enough to mean emphasis.") if int(acc) <= 1 else ("adequate", "Several accents compete a little; emphasis still reads.") if int(acc) <= 3 else ("weak", "Everything is loud: too many saturated accents and emphasis means nothing."))
            out.append(self._finding("colour", "saturation_balance", v, r, f"accent_count={acc}"))
            v2, r2 = (("strong", "A cohesive palette: a dominant family with at most one accent.") if int(acc) <= 1 else ("weak", "No clear dominant: too many accents for the palette to cohere."))
            out.append(self._finding("colour", "palette_cohesion", v2, r2, f"accent_count={acc}"))
        # typography
        ml = f.get("measure_chars")
        if ml is not None:
            m = int(ml); v, r = (("strong", "A comfortable measure: line length lets the eye return without hunting.") if 45 <= m <= 75 else ("weak", "The measure is too long: the returning eye hunts for the next line.") if m > 75 else ("weak", "The measure is too short: lines break so often the text stutters."))
            out.append(self._finding("typography", "measure", v, r, f"measure_chars={ml}"))
        lh = f.get("leading_ratio")
        if lh is not None:
            x = float(lh); v, r = (("strong", "Leading is proportioned: lines have air matched to their size.") if 1.2 <= x <= 1.6 else ("weak", "Leading too tight: lines crowd and the text tires.") if x < 1.2 else ("weak", "Leading too loose: lines disconnect and paragraphs fall apart."))
            out.append(self._finding("typography", "leading", v, r, f"leading_ratio={lh}"))
        tl = f.get("type_levels")
        if tl is not None:
            v, r = (("strong", "Type hierarchy is clear: levels are stepped so none is confusable with its neighbour.") if 2 <= int(tl) <= 5 else ("weak", "Type levels confuse: too few to order, or so many that adjacent levels blur."))
            out.append(self._finding("typography", "type_hierarchy", v, r, f"type_levels={tl}"))
        # spacing
        gaps = f.get("spacing_values")
        if gaps:
            vals = [float(x) for x in gaps]; uniq = sorted(set(vals))
            on_scale = all(any(abs(v - b * (2 ** k)) < 0.01 for b in uniq[:1] for k in range(0, 6)) or v in uniq for v in vals) if vals else False
            consistent = len(uniq) <= max(2, len(vals) // 2 + 1)
            v, r = (("strong", "A spacing rhythm: gaps come from a small consistent scale, so the page keeps a beat.") if consistent else ("weak", "Inconsistent gaps: many one-off spacing values and the rhythm dissolves into noise."))
            out.append(self._finding("spacing", "spacing_rhythm", v, r, f"spacing_values={vals}"))
        wb = f.get("within_gap"); bb = f.get("between_gap")
        if wb is not None and bb is not None:
            v, r = (("strong", "Proximity tells the truth: within-group space is visibly smaller than between-group space.") if float(wb) < float(bb) else ("weak", "Grouping lies: within-group space is not smaller than between-group space, so groups blur."))
            out.append(self._finding("spacing", "proximity_spacing", v, r, f"within_gap={wb}, between_gap={bb}"))
        if len(out) > int(self.config.max_findings): raise AestheticRefused("finding count exceeds configured max_findings")
        if not out: raise AestheticRefused("no assessable features supplied - refusing to invent an assessment")
        # founder taste governs ORDER (which findings lead), never verdicts
        governed = self.taste.examples >= int(self.config.min_taste_examples) and bool(self.taste.weights)
        def _rank(fd):
            sev = {"weak": 0, "adequate": 1, "strong": 2}[fd.verdict]
            tw = self.taste.weights.get(fd.principle, 0.0) if governed else 0.0
            return (sev, -abs(tw))
        ordered = sorted(out, key=_rank)
        weak = [x.principle for x in ordered if x.verdict == "weak"]
        conf = round(min(1.0, 0.4 + 0.1 * len(ordered)), 4)
        rec = {"subject_id": sid, "kind": kind, "record_type": "assessment", "is_measurement": False,
            "presented_as": "assessment", "findings": [x.to_dict() for x in ordered],
            "leading_concerns": weak, "confidence": conf,
            "confidence_below_floor": conf < float(self.config.min_confidence),
            "taste_governed": governed, "taste_profile_version": self.taste.version if governed else 0,
            "taste_evidence": "thin" if self.taste.examples < int(self.config.min_taste_examples) else "learned",
            "live_proven": False}
        self.assessments.append(rec); self._log("assessment", subject_id=sid, findings=len(ordered), taste_governed=governed)
        return rec
    # --- founder taste: learned, governing, never hardcoded ---
    def learn_taste_example(self, example_id, liked, traits=()):
        self._require(); ex = str(example_id or "").strip()
        if not ex: raise AestheticRefused("a taste example needs an example_id")
        if not isinstance(liked, bool): raise AestheticRefused("taste examples are founder-labelled liked/disliked (bool)")
        ts = [str(t).strip().lower().replace(' ', '_') for t in (traits or []) if str(t).strip()]
        if not ts: raise AestheticRefused("a taste example needs the traits present in the example")
        known = {p for ps in PRINCIPLES.values() for p in ps}
        delta = 0.25 if liked else -0.25
        for t in ts:
            if t in known:
                self.taste.weights[t] = round(max(-1.0, min(1.0, self.taste.weights.get(t, 0.0) + delta)), 4)
        self.taste.examples += 1; self.taste.version += 1
        self._log("taste_example", example_id=ex, liked=liked, traits=ts, version=self.taste.version)
        return {"example_id": ex, "profile": self.taste.to_dict(),
            "evidence": "thin" if self.taste.examples < int(self.config.min_taste_examples) else "learned",
            "record_type": "learned_profile", "is_measurement": False, "live_proven": False}
    def taste_preference(self, principle):
        """Signed learned preference, or None when unlearned/thin."""
        if self.taste.examples < int(self.config.min_taste_examples): return None
        return self.taste.weights.get(str(principle or ""))
    # --- applied in creative work ---
    def suggest_revisions(self, assessment):
        self._require(); rec = dict(assessment or {})
        if rec.get("record_type") != "assessment": raise AestheticRefused("revisions need an assessment record - refusing to revise from a non-assessment")
        revs = []
        for fd in rec.get("findings") or []:
            if fd.get("verdict") == "weak":
                _v, guidance, _f = PRINCIPLES[fd["domain"]][fd["principle"]]
                revs.append({"principle": fd["principle"], "domain": fd["domain"],
                    "direction": guidance, "because": fd.get("reason", ""),
                    "record_type": "suggestion", "is_measurement": False, "live_proven": False})
        governed = bool(rec.get("taste_governed"))
        if governed:
            revs.sort(key=lambda r: -abs(self.taste.weights.get(r["principle"], 0.0)))
        self._log("revisions", subject_id=rec.get("subject_id", ""), count=len(revs), taste_governed=governed)
        return {"subject_id": rec.get("subject_id", ""), "revisions": revs, "taste_governed": governed,
            "record_type": "suggestion", "is_measurement": False, "live_proven": False}
    def relabel_as_measurement(self, assessment):
        raise AestheticRefused("an aesthetic assessment is an assessment - it is never relabelled as a measurement or fact")
    def state(self):
        return {"mechanism": MECHANISM, "domains": list(DOMAINS), "principles": PRINCIPLE_COUNT,
            "book_entries": len(self.book.entries), "gap_entries": self.book.gaps(),
            "assessments": len(self.assessments), "taste": self.taste.to_dict(),
            "min_confidence": float(self.config.min_confidence), "live_proven": False}
