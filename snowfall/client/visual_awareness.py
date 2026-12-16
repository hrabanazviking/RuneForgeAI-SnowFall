"""Icon and visual element awareness (SF-056).
Clean-room, original code. Builds on SF-005 (accessibility element tables:
frame-relative bounds, ids bound to their frame), SF-015 (predicate states
PASS / FAIL / UNKNOWN / ABSENT, UNKNOWN != ABSENT), SF-016 (targeting:
fingerprint discipline - identity is app/window, role, name, parents,
ordinal, NEVER bounds or element id; the vision rung sits at confidence
0.5 and is never silently upgraded), SF-055 (text awareness: two
cross-checked legs, two-witness fusion with the tree, per-class coverage
measured against known fixtures), and SF-012 (providers only propose;
endpoints come from configuration only).

WHAT THIS SLICE SHIPS (Claim C-187, docs/LEARNING-DESIGN.md):
- On surfaces the accessibility tree cannot see (tree-blind surfaces:
  canvas, game, remote, custom-drawn), icons, buttons, menus and fields
  are detected VISUALLY. Every candidate enters the perception model as
  an element carrying frame-relative bounds, a class (button / menu /
  icon / field / unknown-widget), a confidence, its source leg, and a
  four-state class verdict: PASS when a known class is held at or above
  the configured confidence floor, UNKNOWN when the shape is seen but
  cannot be honestly classified. A detection is a claim, and claims
  carry their evidence.
- TWO LEGS, CROSS-CHECKED. The local leg is a real detector over the
  captured pixels (contrast segmentation + connected components +
  geometry classification) that runs entirely on this machine. The
  second leg is a vision provider reached over HTTP at an endpoint that
  comes ONLY from configuration; with no endpoint configured that leg
  is honestly unavailable. Agreeing detections compound; conflicting
  detections BOTH survive with the conflict journaled.
- FUSION WITH THE TREE AS TWO WITNESSES. Accessibility elements
  (SF-005) and visual elements are two witnesses to the same screen.
  Overlap + a compatible role/class (or matching name) compounds
  confidence and records both witnesses; overlap with an incompatible
  reading is a journaled disagreement and both readings survive.
- TARGETING ONLY VIA FINGERPRINT DISCIPLINE. A visual element becomes
  targetable only by capturing an SF-016 ElementRef (fingerprint:
  app/window, role=class, name=label, parents, ordinal) over a snapshot
  of the fused elements, and resolution runs at injection against a
  fresh snapshot exactly as for tree elements. Raw bounds are never an
  identity and never a target by themselves; the vision rung confidence
  (0.5) is carried as rung_confidence and never upgraded here.
  visual_search / vision_ground are the SF-016 seams: PASS (found),
  ABSENT (a perception ran and the thing is not there), or UNKNOWN (no
  perception has run, or no leg was available) - never a fabricated hit.
- COVERAGE IS MEASURED, PER CLASS. A VisualCoverageLedger measures a
  detector against known-scene fixtures and records, per class, PASS at
  or above the configured threshold, FAIL below it, ABSENT when a class
  was expected nowhere and detected nowhere, UNKNOWN when the class was
  never measured or the engine was unavailable.
- HONEST UNAVAILABILITY. No detector leg available, no vision endpoint
  configured: each reports UNKNOWN / unavailable with its reason. No
  fallback shape, no invented detection, no mock mode in this module.
"""
from __future__ import annotations
import json, urllib.request
from dataclasses import dataclass, field
from snowfall.brain.verification import ABSENT, FAIL, PASS, UNKNOWN
from snowfall.brain.targeting import RUNG_CONFIDENCE, ElementRef, TargetSnapshot, fingerprint_of
from snowfall.client.text_awareness import _iou, _text_similarity, image_to_grey, image_to_png_b64

VISION_RUNG_CONFIDENCE = RUNG_CONFIDENCE["vision"]  # 0.5, SF-016: never upgraded
VISUAL_CLASSES = ("button", "menu", "icon", "field", "unknown-widget")
KNOWN_CLASSES = ("button", "menu", "icon", "field")
SOURCES = ("local", "vision")
ROLE_TO_CLASS = {
    "button": "button", "push button": "button", "toggle button": "button",
    "radio button": "button", "check box": "button", "checkbox": "button",
    "menu": "menu", "menu bar": "menu", "menu item": "menu", "popup menu": "menu",
    "text field": "field", "entry": "field", "text entry": "field",
    "combo box": "field", "spin button": "field", "search field": "field",
    "image": "icon", "icon": "icon", "graphic": "icon", "picture": "icon",
}

def class_state_for(cls, confidence, floor=0.5):
    """Four-state verdict for one detection's class claim."""
    if cls in KNOWN_CLASSES and float(confidence) >= float(floor):
        return PASS
    return UNKNOWN

@dataclass
class VisualCandidate:
    cls: str; bounds: tuple = (0, 0, 0, 0); confidence: float = 0.0
    label: str = ""; source: str = "local"
    def __post_init__(self):
        self.cls = str(self.cls or "unknown-widget").strip().lower()
        if self.cls not in VISUAL_CLASSES: self.cls = "unknown-widget"
        self.bounds = tuple(int(v) for v in list(self.bounds)[:4]) if self.bounds else (0, 0, 0, 0)
        self.confidence = max(0.0, min(1.0, float(self.confidence)))
    def to_dict(self):
        return {"cls": self.cls, "bounds": list(self.bounds), "confidence": round(float(self.confidence), 4),
                "label": self.label, "source": self.source}

@dataclass
class DetectionResult:
    """One leg's reading of one frame. available=False is an honest
    UNKNOWN, with the reason named - never an empty success."""
    source: str; available: bool = False; candidates: list = field(default_factory=list)
    engine: str = ""; detail: str = ""
    @property
    def state(self): return PASS if self.available else UNKNOWN
    def to_dict(self):
        return {"source": self.source, "available": bool(self.available), "state": self.state,
                "engine": self.engine, "detail": self.detail,
                "candidates": [c.to_dict() for c in self.candidates]}

@dataclass
class VisualElement:
    """One visual detection as a perception-model element (SF-005 shape)."""
    element_id: str; cls: str; label: str; bounds: tuple; confidence: float
    source: str; frame_seq: int = 0; geometry_version: int = 0
    witnesses: tuple = ("visual",); cross_state: str = ""; tree_state: str = ""
    class_state: str = UNKNOWN
    @property
    def name(self): return self.label or self.cls
    def to_dict(self):
        return {"id": self.element_id, "role": self.cls, "name": self.name, "label": self.label,
                "bounds": [int(v) for v in self.bounds], "cls": self.cls,
                "confidence": round(float(self.confidence), 4), "class_state": self.class_state,
                "source": self.source, "visual": True, "rung": "vision",
                "rung_confidence": VISION_RUNG_CONFIDENCE, "frame_seq": self.frame_seq,
                "geometry_version": self.geometry_version, "witnesses": list(self.witnesses),
                "cross_state": self.cross_state, "tree_state": self.tree_state,
                "actions": ["press"] if self.cls in ("button", "menu", "icon") else [],
                "editable": self.cls == "field", "sensitive": False}

# --- local leg: real pixel detection (contrast components + geometry) ----
def _components(mask, width, height):
    """Connected components (4-neighbour) over a 0/1 bytearray mask.
    Returns [(x, y, w, h, area)] - flood fill, no dependencies."""
    seen = bytearray(width * height); out = []
    for start in range(width * height):
        if not mask[start] or seen[start]: continue
        stack = [start]; seen[start] = 1; area = 0
        x0 = x1 = start % width; y0 = y1 = start // width
        while stack:
            p = stack.pop(); area += 1; x = p % width; y = p // width
            if x < x0: x0 = x
            if x > x1: x1 = x
            if y < y0: y0 = y
            if y > y1: y1 = y
            if x > 0 and mask[p - 1] and not seen[p - 1]: seen[p - 1] = 1; stack.append(p - 1)
            if x < width - 1 and mask[p + 1] and not seen[p + 1]: seen[p + 1] = 1; stack.append(p + 1)
            if y > 0 and mask[p - width] and not seen[p - width]: seen[p - width] = 1; stack.append(p - width)
            if y < height - 1 and mask[p + width] and not seen[p + width]: seen[p + width] = 1; stack.append(p + width)
        out.append((x0, y0, x1 - x0 + 1, y1 - y0 + 1, area))
    return out

def classify_geometry(w, h, fill):
    """(cls, confidence) for one component's geometry. Conservative: a
    shape that fits no known class is unknown-widget at low confidence."""
    if w <= 0 or h <= 0: return "unknown-widget", 0.0
    aspect = w / h
    if w <= 72 and h <= 72 and 0.55 <= aspect <= 1.8 and fill >= 0.45:
        return "icon", round(0.55 + 0.35 * fill, 4)
    if aspect >= 6.0 and 14 <= h <= 48 and fill >= 0.6:
        return "menu", 0.7
    if fill < 0.45 and aspect >= 2.0 and w >= 70 and h >= 18:
        return "field", 0.68
    if aspect >= 1.6 and 18 <= h <= 64 and fill >= 0.7:
        return "button", round(0.55 + 0.3 * fill, 4)
    return "unknown-widget", 0.3

class LocalVisualEngine:
    """Local visual leg. Segments a captured frame by contrast against
    its background (the modal grey), finds connected components, and
    classifies each by geometry. Runs entirely on this machine over the
    real pixels; unavailable only when given no usable frame."""
    name = "local-geometry"
    def __init__(self, contrast=40, min_area=60):
        self.contrast = int(contrast); self.min_area = int(min_area)
    def available(self): return True
    def detect(self, image):
        if isinstance(image, (bytes, bytearray)):
            return DetectionResult(source="local", available=False, engine=self.name,
                                   detail="local geometry leg needs raw pixels, not encoded bytes")
        grey, width, height = image_to_grey(image)
        if not grey or width <= 0 or height <= 0:
            return DetectionResult(source="local", available=False, engine=self.name,
                                   detail="frame carried no usable pixels; local visual leg cannot read it")
        hist = [0] * 256
        for v in grey: hist[v] += 1
        bg = max(range(256), key=lambda i: hist[i])
        mask = bytearray(width * height)
        for i, v in enumerate(grey):
            if abs(v - bg) >= self.contrast: mask[i] = 1
        cands = []
        for (x, y, w, h, area) in _components(mask, width, height):
            if area < self.min_area: continue
            if w >= width * 0.98 and h >= height * 0.98: continue
            cls, conf = classify_geometry(w, h, area / float(w * h))
            cands.append(VisualCandidate(cls=cls, bounds=(x, y, w, h), confidence=conf, source="local"))
        cands.sort(key=lambda c: (c.bounds[1], c.bounds[0]))
        return DetectionResult(source="local", available=True, engine=self.name, candidates=cands,
                               detail=f"local geometry leg found {len(cands)} candidate(s) over a {width}x{height} frame")

# --- vision leg: a provider over HTTP, endpoint from config only --------
class VisionVisualEngine:
    """Vision-provider detection leg (SF-012 shape: providers propose,
    they never execute). POSTs the frame to the configured endpoint and
    reads {detections:[{cls,label,bounds,confidence}]} back. A custom
    transport callable may be injected (tests, alternate carriers); with
    neither an endpoint nor a transport the leg is honestly unavailable."""
    name = "vision-provider"
    def __init__(self, endpoint="", transport=None, timeout_s=30.0, provider=""):
        self.endpoint = str(endpoint or ""); self.transport = transport
        self.timeout_s = float(timeout_s); self.provider = str(provider or "")
    def available(self): return bool(self.endpoint or self.transport)
    def detect(self, image):
        if not self.available():
            return DetectionResult(source="vision", available=False, engine=self.name,
                                   detail="no vision detection endpoint configured; vision leg unavailable (config/env only)")
        b64, fmt = image_to_png_b64(image)
        payload = {"image_b64": b64, "image_format": fmt, "provider": self.provider, "classes": list(KNOWN_CLASSES)}
        try:
            if self.transport is not None:
                data = self.transport(payload)
            else:
                req = urllib.request.Request(self.endpoint, data=json.dumps(payload).encode(),
                                             headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            return DetectionResult(source="vision", available=False, engine=self.name, detail=f"vision detection call failed: {exc}")
        cands = []
        for item in (data or {}).get("detections", []) if isinstance(data, dict) else []:
            if not isinstance(item, dict): continue
            bounds = tuple(item.get("bounds") or (0, 0, 0, 0))
            if len(bounds) < 4 or int(bounds[2]) <= 0 or int(bounds[3]) <= 0: continue
            cands.append(VisualCandidate(cls=str(item.get("cls", item.get("class", "")) or ""),
                                         bounds=bounds, confidence=float(item.get("confidence", 0.0) or 0.0),
                                         label=str(item.get("label", item.get("name", "")) or ""), source="vision"))
        return DetectionResult(source="vision", available=True, engine=self.name, candidates=cands,
                               detail=f"vision provider returned {len(cands)} detection(s)")

# --- cross-checking and fusion -------------------------------------------
@dataclass
class VisualCrossCheck:
    agreements: list = field(default_factory=list); conflicts: list = field(default_factory=list)
    local_only: list = field(default_factory=list); vision_only: list = field(default_factory=list)
    def to_dict(self):
        return {"agreements": self.agreements, "conflicts": self.conflicts,
                "local_only": self.local_only, "vision_only": self.vision_only}

def cross_check_visual(local_cands, vision_cands, iou_threshold=0.3):
    """Pair candidates from the two legs by overlap. Same class =
    agreement (compounds); different class over the same place =
    conflict (BOTH readings survive); unpaired = single-witness."""
    out = VisualCrossCheck(); used = set()
    for lc in local_cands or []:
        best, best_iou = None, 0.0
        for idx, vc in enumerate(vision_cands or []):
            if idx in used: continue
            v = _iou(lc.bounds, vc.bounds)
            if v > best_iou: best, best_iou = idx, v
        if best is None or best_iou < iou_threshold:
            out.local_only.append(lc.to_dict()); continue
        used.add(best); vc = vision_cands[best]
        row = {"bounds": list(lc.bounds), "local_cls": lc.cls, "vision_cls": vc.cls,
               "label": vc.label, "iou": round(best_iou, 4)}
        (out.agreements if lc.cls == vc.cls else out.conflicts).append(row)
    for idx, vc in enumerate(vision_cands or []):
        if idx not in used: out.vision_only.append(vc.to_dict())
    return out

@dataclass
class VisualPerceptionResult:
    frame_seq: int = 0; geometry_version: int = 0; elements: list = field(default_factory=list)
    legs: dict = field(default_factory=dict); cross: object = None; fusion: dict = field(default_factory=dict)
    state: str = UNKNOWN
    def to_dict(self):
        return {"frame_seq": self.frame_seq, "geometry_version": self.geometry_version, "state": self.state,
                "elements": [e.to_dict() for e in self.elements],
                "legs": {k: v.to_dict() for k, v in self.legs.items()},
                "cross_check": self.cross.to_dict() if self.cross else {}, "fusion": self.fusion}

class VisualPerception:
    """Fuses the visual legs (and the accessibility tree, when supplied)
    into perception elements for one frame."""
    def __init__(self, local_engine=None, vision_engine=None, journal=None, min_confidence=0.0, class_floor=0.5, config=None):
        if config is not None:
            local_engine = local_engine or LocalVisualEngine(contrast=int(getattr(config, "visual_contrast", 40)))
            vision_engine = vision_engine or VisionVisualEngine(endpoint=getattr(config, "visual_endpoint", ""),
                provider=getattr(config, "visual_provider", ""), timeout_s=float(getattr(config, "visual_timeout_s", 30.0)))
            min_confidence = float(getattr(config, "visual_min_confidence", 0.0))
        self.local_engine = local_engine; self.vision_engine = vision_engine
        self.journal = journal; self.min_confidence = float(min_confidence)
        self.class_floor = float(class_floor); self.last_result = None
    @classmethod
    def from_config(cls, config, journal=None, vision_transport=None):
        vision = VisionVisualEngine(endpoint=getattr(config, "visual_endpoint", ""),
            provider=getattr(config, "visual_provider", ""), timeout_s=float(getattr(config, "visual_timeout_s", 30.0)),
            transport=vision_transport)
        return cls(local_engine=LocalVisualEngine(contrast=int(getattr(config, "visual_contrast", 40))),
                   vision_engine=vision, journal=journal,
                   min_confidence=float(getattr(config, "visual_min_confidence", 0.0)))
    def _log(self, kind, detail):
        if self.journal is not None: self.journal.log(kind, detail)
    def perceive(self, image, frame_seq=0, geometry_version=0, ax_elements=()):
        legs = {}
        if self.local_engine is not None: legs["local"] = self.local_engine.detect(image)
        if self.vision_engine is not None: legs["vision"] = self.vision_engine.detect(image)
        local_cands = legs["local"].candidates if legs.get("local") and legs["local"].available else []
        vision_cands = legs["vision"].candidates if legs.get("vision") and legs["vision"].available else []
        cross = cross_check_visual(local_cands, vision_cands) if (local_cands or vision_cands) else VisualCrossCheck()
        for row in cross.conflicts:
            self._log("visual_cross_conflict", f"frame_seq={frame_seq} local={row['local_cls']!r} vision={row['vision_cls']!r} iou={row['iou']}")
        agree_keys = {(tuple(r["bounds"]), r["local_cls"]) for r in cross.agreements}
        elements = []; n = 0
        def add(cand, source_label, witnesses, cross_state, label=""):
            nonlocal n
            if float(cand.confidence) < self.min_confidence: return
            conf = float(cand.confidence)
            if cross_state == "agree":
                conf = min(0.99, 1.0 - (1.0 - conf) * 0.5)
            elements.append(VisualElement(element_id=f"vis_{frame_seq}:{n}", cls=cand.cls,
                label=label or cand.label, bounds=cand.bounds, confidence=conf, source=source_label,
                frame_seq=int(frame_seq), geometry_version=int(geometry_version), witnesses=witnesses,
                cross_state=cross_state, class_state=class_state_for(cand.cls, conf, self.class_floor))); n += 1
        vision_by_key = {(tuple(c.bounds), c.cls): c for c in vision_cands}
        for cand in local_cands:
            agreed = (tuple(cand.bounds), cand.cls) in agree_keys
            vc = vision_by_key.get((tuple(cand.bounds), cand.cls)) if agreed else None
            add(cand, "local", ("visual-local", "visual-vision") if agreed else ("visual-local",),
                "agree" if agreed else ("single" if not vision_cands else "local_only"),
                label=(vc.label if vc else cand.label))
        agreed_vision_keys = {(tuple(r["bounds"]), r["vision_cls"]) for r in cross.agreements}
        conflict_classes = {r["vision_cls"] for r in cross.conflicts}
        for cand in vision_cands:
            if (tuple(cand.bounds), cand.cls) in agreed_vision_keys: continue
            add(cand, "vision", ("visual-vision",), "conflict" if cand.cls in conflict_classes else "vision_only")
        fusion = self._fuse_tree(elements, ax_elements or [], frame_seq)
        any_leg = any(leg.available for leg in legs.values())
        state = PASS if any_leg else UNKNOWN
        result = VisualPerceptionResult(frame_seq=int(frame_seq), geometry_version=int(geometry_version),
                                        elements=elements, legs=legs, cross=cross, fusion=fusion, state=state)
        self.last_result = result
        self._log("visual_perceive", f"frame_seq={frame_seq} elements={len(elements)} state={state} agreements={len(cross.agreements)} conflicts={len(cross.conflicts)}")
        return result
    def _fuse_tree(self, elements, ax_elements, frame_seq):
        """Tree + vision as two witnesses: overlap + compatible class (or
        matching name) compounds; overlap + incompatible reading is a
        journaled disagreement and both readings survive."""
        agreements = []; disagreements = []
        for el in elements:
            for ax in ax_elements:
                if not isinstance(ax, dict): continue
                if _iou(el.bounds, ax.get("bounds") or (0, 0, 0, 0)) < 0.3: continue
                ax_cls = ROLE_TO_CLASS.get(str(ax.get("role", "")).strip().lower(), "")
                name_sim = _text_similarity(el.label, ax.get("name", "")) if el.label else 0.0
                if (ax_cls and ax_cls == el.cls) or name_sim >= 0.8:
                    el.confidence = min(0.99, 1.0 - (1.0 - el.confidence) * 0.5)
                    el.class_state = class_state_for(el.cls, el.confidence, self.class_floor)
                    el.witnesses = tuple(dict.fromkeys(list(el.witnesses) + ["tree"])); el.tree_state = "agree"
                    agreements.append({"cls": el.cls, "ax_id": ax.get("id", ""), "ax_role": ax.get("role", "")}); break
                el.tree_state = "disagree"
                disagreements.append({"visual_cls": el.cls, "ax_role": ax.get("role", ""), "ax_id": ax.get("id", "")})
                self._log("visual_tree_disagreement", f"frame_seq={frame_seq} visual={el.cls!r} ax_role={ax.get('role', '')!r} ax_name={ax.get('name', '')!r}")
                break
        return {"agreements": agreements, "disagreements": disagreements}
    # -- targeting seams: fingerprint discipline only (SF-016) ------------
    def snapshot(self, app="", window=""):
        els = [e.to_dict() for e in self.last_result.elements] if self.last_result else []
        return TargetSnapshot(elements=els, app=app, window=window,
                              table_id=f"vis_{self.last_result.frame_seq}" if self.last_result else "",
                              frame_seq=self.last_result.frame_seq if self.last_result else 0)
    def capture_ref(self, element, app="", window="", expected=""):
        """Capture an SF-016 ElementRef for a perceived visual element.
        Identity is the fingerprint - never the element id, never bounds."""
        snap = self.snapshot(app=app, window=window)
        target = element.to_dict() if hasattr(element, "to_dict") else dict(element)
        return ElementRef.capture(snap, target, expected=expected)
    def visual_search(self, query):
        """Four-state search: (PASS, element) found; (ABSENT, None) a
        perception ran and it is not there; (UNKNOWN, None) nothing
        perceived or no leg available. rung_confidence stays 0.5."""
        if self.last_result is None: return UNKNOWN, None
        if self.last_result.state != PASS: return UNKNOWN, None
        want = " ".join(str(query or "").casefold().split())
        if not want: return UNKNOWN, None
        for el in self.last_result.elements:
            d = el.to_dict()
            if want in (el.label.casefold(), el.cls, el.name.casefold()) or (el.label and want in el.label.casefold()):
                return PASS, d
        return ABSENT, None
    def vision_ground(self, description):
        """SF-016 TargetResolver vision-rung seam: candidate dict or None."""
        state, hit = self.visual_search(description)
        return hit if state == PASS else None

# --- per-class coverage, measured against known-scene fixtures -----------
@dataclass
class KnownVisualFixture:
    """A rendered scene whose contents are known exactly: expected is a
    tuple of (cls, bounds) the scene is known to contain."""
    image: object = None; expected: tuple = ()

@dataclass
class VisualCoverageRecord:
    cls: str; state: str = UNKNOWN; score: float = 0.0; expected: int = 0
    detected: int = 0; matched: int = 0; engine: str = ""; detail: str = "unmeasured"
    def to_dict(self):
        return {"cls": self.cls, "state": self.state, "score": round(float(self.score), 4),
                "expected": self.expected, "detected": self.detected, "matched": self.matched,
                "engine": self.engine, "detail": self.detail}

class VisualCoverageLedger:
    """Per-class visual coverage (C-187): a class is claimed only at
    the score its known-scene fixtures measure."""
    def __init__(self, threshold=0.8):
        self.threshold = float(threshold); self.records = {}
    @classmethod
    def from_config(cls, config):
        return cls(threshold=float(getattr(config, "visual_coverage_threshold", 0.8)))
    def coverage_for(self, cls):
        c = str(cls or "unknown-widget").strip().lower()
        return self.records.get(c, VisualCoverageRecord(cls=c, state=UNKNOWN,
            detail="unmeasured: no known-scene fixture has been run for this class"))
    def measure(self, engine, fixtures):
        engine_name = getattr(engine, "name", "engine")
        if not engine.available():
            for c in VISUAL_CLASSES:
                self.records[c] = VisualCoverageRecord(cls=c, state=UNKNOWN, engine=engine_name,
                    detail="engine unavailable on this machine; competence unmeasured")
            return self.summary()
        exp = {c: [] for c in VISUAL_CLASSES}; det = {c: [] for c in VISUAL_CLASSES}
        for fx in fixtures or []:
            result = engine.detect(fx.image)
            if not result.available:
                for c in VISUAL_CLASSES:
                    self.records[c] = VisualCoverageRecord(cls=c, state=UNKNOWN, engine=engine_name,
                        detail="engine failed during measurement; competence unmeasured")
                return self.summary()
            for (cls, bounds) in fx.expected: exp[str(cls)].append(tuple(bounds))
            for cand in result.candidates: det[cand.cls].append(tuple(cand.bounds))
        for c in VISUAL_CLASSES:
            expected, detected = exp[c], det[c]
            used = set(); matched = 0
            for b in expected:
                for idx, db in enumerate(detected):
                    if idx in used: continue
                    if _iou(b, db) >= 0.3: used.add(idx); matched += 1; break
            if not expected and not detected:
                self.records[c] = VisualCoverageRecord(cls=c, state=ABSENT, engine=engine_name,
                    detail="expected nowhere in the measured scenes and detected nowhere: verified absent there")
            elif not expected:
                self.records[c] = VisualCoverageRecord(cls=c, state=FAIL, expected=0, detected=len(detected),
                    engine=engine_name, detail=f"false positives: {len(detected)} detection(s) of a class the scenes do not contain")
            else:
                score = matched / max(len(expected), len(detected)) if max(len(expected), len(detected)) else 0.0
                state = PASS if score >= self.threshold else FAIL
                self.records[c] = VisualCoverageRecord(cls=c, state=state, score=score, expected=len(expected),
                    detected=len(detected), matched=matched, engine=engine_name,
                    detail=f"measured on known-scene fixtures: {matched}/{len(expected)} expected matched, score {score:.3f} vs threshold {self.threshold:.3f}")
        return self.summary()
    def summary(self):
        return {c: rec.to_dict() for c, rec in sorted(self.records.items())}
