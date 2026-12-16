"""Shapes awareness (SF-083). Clean-room, original code.
Claim C-214 (docs/ROADMAP.md, Wave 10).
Geometry as a perception primitive: named kinds recognised by
STRUCTURE (measured outline geometry), never by a supplied name:
- MEASUREMENT FIRST: an outline (ordered points, closed or open)
  is measured - perimeter, signed area, centroid, bounding box,
  circularity 4*pi*A/P^2, aspect, corner count (turning angle),
  concave corners, side-length regularity, radial alternation,
  chord deviation for open paths, radius fit for arcs. Those
  measurements ARE the reading's evidence (is_measurement=True).
- NAMED KINDS: circle, ellipse, triangle, quadrilateral, square,
  rectangle, pentagon, hexagon, polygon, line_segment, arc,
  open_curve, star, cross, silhouette. Each kind is scored from
  the measurements; the best score governs only when it clears
  the configured confidence floor and is not in a near tie.
- HONEST AMBIGUITY: a near tie (two candidates within the
  configured tie margin) is AMBIGUOUS with BOTH candidates
  named, never forced; below the floor is UNKNOWN, never a guess.
- SILHOUETTES AND PARTS: a silhouette is a closed irregular
  outline no regular kind explains; decompose_silhouette()
  classifies each named part's outline, unions the bounds, and
  names unknown parts - a part is never invented.
- FEEDS: targeting_hint() gives the shape's true centroid as the
  aim (the centre of a shape is a different aim than its bounds
  suggest when the shape is irregular); icon_semantics() maps the
  recognised structure to SF-078 icon candidates and reads them
  through the visual-knowledge book; drawing_primitives() emits
  the primitives a drawing/animation hand (SF-081) needs to
  reproduce the shape (centre/radii, corner polygon, polyline).
- PROOF: prove_shapes() checks every kind in the book carries a
  structural signature and guidance AND that a canonical outline
  generated for the kind is classified back to that kind; any
  failure is a named GAP, never a silent hole.
- HONEST LIMITS: no live seat or live frame was driven; readings
  run over supplied outlines - live_proven=False throughout.
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field as dc_field

MECHANISM = "shapes"

class ShapesRefused(Exception):
    """A shapes operation refused by discipline."""

# kind -> (structural signature, guidance)
SHAPE_KINDS = {
    "circle": ("closed, no corners, circularity near 1, aspect near 1", "Aim at the centroid; radius is half the mean extent."),
    "ellipse": ("closed, no corners, high circularity, aspect clearly not 1", "Carries two radii; orientation is the major axis."),
    "triangle": ("closed, exactly 3 corners", "Orientation is set by which way the apex points."),
    "quadrilateral": ("closed, exactly 4 corners, neither square nor rectangle", "Four corners that fit no right-angled regular kind."),
    "square": ("closed, 4 corners, right angles, aspect near 1, sides regular", "A quadrilateral with equal sides and right angles."),
    "rectangle": ("closed, 4 corners, right angles, aspect clearly not 1", "A right-angled quadrilateral longer than it is tall (or vice versa)."),
    "pentagon": ("closed, exactly 5 corners, sides regular", "Five-sided regular polygon."),
    "hexagon": ("closed, exactly 6 corners, sides regular", "Six-sided regular polygon."),
    "polygon": ("closed, 7 or more corners, sides regular", "A regular many-sided polygon beyond the named counts."),
    "line_segment": ("open, points collinear within tolerance", "A straight open path: endpoints and direction only."),
    "arc": ("open, points at near-constant radius from one centre", "A circular arc: centre, radius and sweep describe it whole."),
    "open_curve": ("open, curved, no single radius fits", "A free curve: reproduce it as a polyline through its points."),
    "star": ("closed, many corners, radii alternate outer/inner regularly", "Alternating radii make the points; count them from the outer corners."),
    "cross": ("closed, 12 corners with at least 4 concave", "A plus/cross silhouette: two bars crossing."),
    "silhouette": ("closed, irregular: no regular kind explains the structure", "An irregular closed outline; its parts, not a kind name, carry the meaning."),
}
KIND_NAMES = tuple(SHAPE_KINDS)

@dataclass
class ShapesConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_points: int = 10000
    tie_margin: float = 0.05; max_results: int = 64
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, ShapesConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "shapes_enabled", True)),
            require_proof=bool(getattr(cfg, "shapes_require_proof", True)),
            min_confidence=float(getattr(cfg, "shapes_min_confidence", 0.5)),
            max_points=int(getattr(cfg, "shapes_max_points", 10000)),
            tie_margin=float(getattr(cfg, "shapes_tie_margin", 0.05)),
            max_results=int(getattr(cfg, "shapes_max_results", 64)))

@dataclass
class ShapeReading:
    kind: str = ""; confidence: float = 0.0; status: str = "UNKNOWN"
    candidates: tuple = (); scores: dict = dc_field(default_factory=dict)
    features: dict = dc_field(default_factory=dict)
    centre: tuple = (); bounds: tuple = (); corners: tuple = ()
    def to_dict(self):
        return {"kind": self.kind, "confidence": float(self.confidence), "status": self.status,
            "candidates": list(self.candidates), "scores": dict(self.scores),
            "features": dict(self.features), "centre": list(self.centre), "bounds": list(self.bounds),
            "corners": [list(c) for c in self.corners], "is_measurement": True, "live_proven": False}

def _pts(points):
    out = []
    for p in (points or []):
        try: out.append((float(p[0]), float(p[1])))
        except Exception: raise ShapesRefused(f"outline point {p!r} is not an (x, y) pair")
    return out

def _dist(a, b): return math.hypot(a[0]-b[0], a[1]-b[1])

def measure_outline(points, closed=True):
    pts = _pts(points)
    if len(pts) < 2: raise ShapesRefused("an outline needs at least 2 points")
    if closed and len(pts) > 1 and _dist(pts[0], pts[-1]) < 1e-9: pts = pts[:-1]
    if closed and len(pts) < 3: raise ShapesRefused("a closed outline needs at least 3 points")
    seg = list(zip(pts, pts[1:] + pts[:1])) if closed else list(zip(pts, pts[1:]))
    perim = sum(_dist(a, b) for a, b in seg)
    if perim <= 0: raise ShapesRefused("outline has zero perimeter")
    area = 0.0; cx = 0.0; cy = 0.0
    if closed:
        for (x1, y1), (x2, y2) in seg:
            cr = x1*y2 - x2*y1; area += cr; cx += (x1+x2)*cr; cy += (y1+y2)*cr
        area *= 0.5
        if abs(area) > 1e-12: cx /= (6*area); cy /= (6*area)
        else: cx = sum(p[0] for p in pts)/len(pts); cy = sum(p[1] for p in pts)/len(pts)
    else:
        cx = sum(p[0] for p in pts)/len(pts); cy = sum(p[1] for p in pts)/len(pts)
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    bounds = (min(xs), min(ys), max(xs), max(ys))
    w = bounds[2]-bounds[0]; h = bounds[3]-bounds[1]
    aspect = (max(w, h)/min(w, h)) if min(w, h) > 1e-12 else 99.0
    circularity = (4*math.pi*abs(area)/(perim*perim)) if closed and perim else 0.0
    # corners: turning angle at each vertex (closed) over threshold
    corners = []; concave = 0
    if closed:
        orient = 1.0 if area >= 0 else -1.0
        n = len(pts)
        for i in range(n):
            a, b, c = pts[i-1], pts[i], pts[(i+1) % n]
            v1 = (b[0]-a[0], b[1]-a[1]); v2 = (c[0]-b[0], c[1]-b[1])
            if math.hypot(*v1) < 1e-12 or math.hypot(*v2) < 1e-12: continue
            turn = math.degrees(math.atan2(v1[0]*v2[1]-v1[1]*v2[0], v1[0]*v2[0]+v1[1]*v2[1]))
            if abs(turn) > 25.0:
                corners.append(b)
                if turn * orient < 0: concave += 1
    # right-angle fraction among corners
    ra = 0
    if closed and corners:
        cset = corners
        for i, b in enumerate(cset):
            a = cset[i-1]; c = cset[(i+1) % len(cset)]
            v1 = (a[0]-b[0], a[1]-b[1]); v2 = (c[0]-b[0], c[1]-b[1])
            d = (v1[0]*v2[0]+v1[1]*v2[1]) / max(1e-12, math.hypot(*v1)*math.hypot(*v2))
            if abs(d) < 0.25: ra += 1
    sides = [_dist(corners[i], corners[(i+1) % len(corners)]) for i in range(len(corners))] if len(corners) >= 3 else []
    regularity = 0.0
    if sides:
        mean = sum(sides)/len(sides)
        if mean > 1e-12:
            var = sum((s-mean)**2 for s in sides)/len(sides); regularity = max(0.0, 1.0 - math.sqrt(var)/mean)
    radii = [_dist(p, (cx, cy)) for p in pts]
    # radial alternation (star): consecutive radii differences change sign often
    alt = 0.0
    if closed and len(radii) >= 8:
        diffs = [radii[(i+1) % len(radii)] - radii[i] for i in range(len(radii))]
        signs = [1 if d > 1e-9 else (-1 if d < -1e-9 else 0) for d in diffs]
        nz = [s for s in signs if s]; changes = sum(1 for i in range(1, len(nz)) if nz[i] != nz[i-1])
        rmean = sum(radii)/len(radii); rvar = math.sqrt(sum((r-rmean)**2 for r in radii)/len(radii))/max(1e-12, rmean)
        alt = (changes/max(1, len(nz)-1)) * min(1.0, rvar/0.25)
    # star alternation: corner radii must alternate by parity consistently
    star_alt = 0.0
    if closed and len(corners) >= 8:
        cr = [_dist(c, (cx, cy)) for c in corners]
        ev, od = cr[0::2], cr[1::2]
        if ev and od and (min(ev) > max(od) or min(od) > max(ev)):
            hi, lo = (ev, od) if min(ev) > max(od) else (od, ev)
            star_alt = min(1.0, (min(hi)/max(lo) - 1.0))
    # open-path measures
    chord_dev = 0.0; radius_fit = 0.0; arc_centre = ()
    if not closed:
        a, b = pts[0], pts[-1]; chord = _dist(a, b)
        if chord > 1e-12:
            mx = 0.0
            for p in pts:
                t = max(0.0, min(1.0, ((p[0]-a[0])*(b[0]-a[0]) + (p[1]-a[1])*(b[1]-a[1]))/(chord*chord)))
                mx = max(mx, _dist(p, (a[0]+t*(b[0]-a[0]), a[1]+t*(b[1]-a[1]))))
            chord_dev = mx/chord
        # arc fit: centre = circumcentre of first/mid/last
        m = pts[len(pts)//2]; (x1, y1), (x2, y2), (x3, y3) = a, m, b
        d = 2*(x1*(y2-y3) + x2*(y3-y1) + x3*(y1-y2))
        if abs(d) > 1e-9:
            ux = ((x1*x1+y1*y1)*(y2-y3) + (x2*x2+y2*y2)*(y3-y1) + (x3*x3+y3*y3)*(y1-y2))/d
            uy = ((x1*x1+y1*y1)*(x3-x2) + (x2*x2+y2*y2)*(x1-x3) + (x3*x3+y3*y3)*(x2-x1))/d
            rr = [_dist(p, (ux, uy)) for p in pts]; rmean = sum(rr)/len(rr)
            if rmean > 1e-12:
                cv = math.sqrt(sum((r-rmean)**2 for r in rr)/len(rr))/rmean
                radius_fit = max(0.0, 1.0 - cv*4.0); arc_centre = (ux, uy)
    feats = {"closed": bool(closed), "point_count": len(pts), "perimeter": round(perim, 4),
        "area": round(abs(area), 4), "circularity": round(circularity, 4), "aspect": round(aspect, 4),
        "corner_count": len(corners), "concave_corners": concave,
        "right_angle_fraction": round(ra/len(corners), 4) if corners else 0.0,
        "regularity": round(regularity, 4), "radial_alternation": round(alt, 4), "star_alternation": round(star_alt, 4),
        "chord_deviation": round(chord_dev, 4), "radius_fit": round(radius_fit, 4)}
    return {"features": feats, "centre": (cx, cy), "bounds": bounds, "corners": tuple(corners), "arc_centre": arc_centre}

def score_features(f):
    """Score every named kind from measured features. Pure function."""
    s = {}
    if not f.get("closed", True):
        dev = float(f.get("chord_deviation", 0.0)); fit = float(f.get("radius_fit", 0.0))
        s["line_segment"] = round(max(0.0, 1.0 - dev*6.0), 4)
        eff_fit = max(0.0, (fit - 0.85)/0.15) if fit > 0.85 else 0.0
        s["arc"] = round(eff_fit * (0.4 + 0.6*min(1.0, dev*3.0)), 4) if dev > 0.02 else 0.0
        s["open_curve"] = round(max(0.0, min(1.0, dev*2.5) * (0.5 + 0.5*(1.0 - fit))), 4)
        return s
    circ = float(f.get("circularity", 0.0)); aspect = float(f.get("aspect", 1.0))
    corners = int(f.get("corner_count", 0)); concave = int(f.get("concave_corners", 0))
    reg = float(f.get("regularity", 0.0)); raf = float(f.get("right_angle_fraction", 0.0))
    alt = float(f.get("radial_alternation", 0.0))
    asp_dev = abs(aspect - 1.0)
    if corners == 0:
        s["circle"] = round(circ * max(0.0, 1.0 - asp_dev), 4)
        s["ellipse"] = round(circ * (0.65 + 0.35*min(1.0, asp_dev/0.5)), 4) if asp_dev > 0.02 else round(circ*0.65, 4)
    if corners == 3: s["triangle"] = 0.97
    if corners == 4:
        s["square"] = round(0.97 * raf * max(0.0, 1.0 - asp_dev), 4) if raf else 0.0
        s["rectangle"] = round(0.95 * raf * (0.65 + 0.35*min(1.0, asp_dev/0.5)), 4) if raf else 0.0
        s["quadrilateral"] = 0.72
    if corners == 5: s["pentagon"] = round(0.55 + 0.42*reg, 4)
    if corners == 6: s["hexagon"] = round(0.55 + 0.42*reg, 4)
    if corners >= 7: s["polygon"] = round((0.35 + 0.6*reg) * (1.0 if concave == 0 else 0.4), 4)
    if corners >= 8 and not (corners == 12 and concave >= 4): s["star"] = round(float(f.get("star_alternation", 0.0)), 4)
    if corners == 12 and concave >= 4: s["cross"] = 0.94
    s["silhouette"] = 0.58
    return s

def _canonical_outline(kind):
    import math as _m
    if kind == "circle": return [(_m.cos(2*_m.pi*i/48), _m.sin(2*_m.pi*i/48)) for i in range(48)], True
    if kind == "ellipse": return [(2*_m.cos(2*_m.pi*i/48), _m.sin(2*_m.pi*i/48)) for i in range(48)], True
    if kind == "triangle": return [(0.0, 0.0), (10.0, 0.0), (5.0, 8.0)], True
    if kind == "quadrilateral": return [(0.0, 0.0), (10.0, 1.0), (8.0, 7.0), (1.0, 6.0)], True
    if kind == "square": return [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)], True
    if kind == "rectangle": return [(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (0.0, 10.0)], True
    if kind in ("pentagon", "hexagon", "polygon"):
        n = {"pentagon": 5, "hexagon": 6, "polygon": 7}[kind]
        return [(_m.cos(2*_m.pi*i/n), _m.sin(2*_m.pi*i/n)) for i in range(n)], True
    if kind == "line_segment": return [(float(i), 2.0*i) for i in range(6)], False
    if kind == "arc": return [(_m.cos(_m.pi*i/20), _m.sin(_m.pi*i/20)) for i in range(21)], False
    if kind == "open_curve": return [(i*0.5, _m.sin(i*0.7)*2.0) for i in range(16)], False
    if kind == "star":
        pts = []
        for i in range(10):
            r = 10.0 if i % 2 == 0 else 4.0; a = _m.pi*i/5 - _m.pi/2; pts.append((r*_m.cos(a), r*_m.sin(a)))
        return pts, True
    if kind == "cross":
        return [(4,0),(6,0),(6,4),(10,4),(10,6),(6,6),(6,10),(4,10),(4,6),(0,6),(0,4),(4,4)], True
    if kind == "silhouette":
        radii = [10, 7, 11, 5, 9, 13, 6, 10, 4, 8]
        return [(r*_m.cos(2*_m.pi*i/len(radii)), r*_m.sin(2*_m.pi*i/len(radii))) for i, r in enumerate(radii)], True
    raise ShapesRefused(f"no canonical outline for {kind!r}")

class ShapesBook:
    def __init__(self): self.entries = {}
    def put(self, e): self.entries[e["name"]] = e; return e
    def gaps(self): return [n for n, e in self.entries.items() if e["status"] == "GAP"]

class ShapesEngine:
    def __init__(self, config=None, journal=None):
        self.config = ShapesConfig.from_config(config); self.journal = journal; self.log = []; self.book = ShapesBook()
    def _require(self):
        if not self.config.enabled: raise ShapesRefused("shapes awareness is disabled - refusing rather than guessing (fail closed)")
        if not (0.0 <= float(self.config.min_confidence) <= 1.0): raise ShapesRefused("min_confidence out of [0,1]")
        if not (1 <= int(self.config.max_points) <= 1000000): raise ShapesRefused("max_points out of bounds")
        if not (0.0 <= float(self.config.tie_margin) <= 0.5): raise ShapesRefused("tie_margin out of bounds")
        if not (1 <= int(self.config.max_results) <= 10000): raise ShapesRefused("max_results out of bounds")
    def _log(self, event, **kw):
        row = {"kind": event, "mechanism": MECHANISM, **kw}; self.log.append(row)
        if self.journal is not None:
            try: self.journal.append(row)
            except Exception: pass
        return row
    def kind_info(self, kind):
        spec = SHAPE_KINDS.get(str(kind or ""))
        if spec is None: raise ShapesRefused(f"unknown shape kind {kind!r}")
        return {"kind": kind, "signature": spec[0], "guidance": spec[1], "live_proven": False}
    def classify_features(self, features):
        self._require(); scores = score_features(dict(features or {}))
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        best, conf = ranked[0] if ranked else ("", 0.0)
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        if conf < float(self.config.min_confidence):
            r = ShapeReading(confidence=conf, scores=scores, features=dict(features or {}), status="UNKNOWN")
        elif len(ranked) > 1 and (conf - second) <= float(self.config.tie_margin) and second >= float(self.config.min_confidence):
            r = ShapeReading(kind="", confidence=conf, scores=scores, features=dict(features or {}),
                candidates=tuple(k for k, v in ranked if conf - v <= float(self.config.tie_margin)), status="AMBIGUOUS")
        else:
            r = ShapeReading(kind=best, confidence=conf, scores=scores, features=dict(features or {}), candidates=(best,), status="PASS")
        self._log("shape_classified", kind=r.kind, status=r.status); return r
    def analyse_outline(self, points, closed=True):
        self._require(); pts = _pts(points)
        if len(pts) > int(self.config.max_points): raise ShapesRefused("outline point count exceeds configured max_points")
        m = measure_outline(pts, closed=closed)
        r = self.classify_features(m["features"])
        r.centre = tuple(round(v, 4) for v in m["centre"]); r.bounds = tuple(round(v, 4) for v in m["bounds"])
        r.corners = tuple((round(x, 4), round(y, 4)) for x, y in m["corners"])
        if m.get("arc_centre"): r.features["arc_centre"] = [round(v, 4) for v in m["arc_centre"]]
        return r
    # alias in the perception vocabulary
    def recognise_outline(self, points, closed=True): return self.analyse_outline(points, closed=closed)
    def decompose_silhouette(self, parts):
        """parts: [{name, outline, closed?}] - classify each part."""
        self._require(); items = list(parts or [])
        if not items: raise ShapesRefused("a decomposition needs at least one named part")
        if len(items) > int(self.config.max_results): raise ShapesRefused("part count exceeds configured max_results")
        out = []; unknowns = []
        for it in items:
            name = str((it or {}).get("name") or "").strip()
            if not name: raise ShapesRefused("every part needs a name")
            r = self.analyse_outline(it.get("outline"), closed=bool(it.get("closed", True)))
            row = {"name": name, "reading": r.to_dict()}; out.append(row)
            if r.status != "PASS": unknowns.append(name)
        all_bounds = []
        for row in out:
            b = row["reading"]["bounds"]
            if b: all_bounds.append(b)
        union = [min(b[0] for b in all_bounds), min(b[1] for b in all_bounds), max(b[2] for b in all_bounds), max(b[3] for b in all_bounds)] if all_bounds else []
        res = {"parts": out, "part_count": len(out), "unknown_parts": unknowns, "union_bounds": union,
            "status": "PASS" if not unknowns else "AMBIGUOUS", "live_proven": False}
        self._log("silhouette_decomposed", parts=len(out), unknowns=unknowns); return res
    def targeting_hint(self, reading):
        d = reading.to_dict() if hasattr(reading, "to_dict") else dict(reading or {})
        b = d.get("bounds") or []; c = d.get("centre") or []
        bounds_centre = [(b[0]+b[2])/2, (b[1]+b[3])/2] if len(b) == 4 else []
        offset = [round(c[0]-bounds_centre[0], 4), round(c[1]-bounds_centre[1], 4)] if c and bounds_centre else []
        return {"aim": list(c), "centre": list(c), "bounds": list(b), "bounds_centre": bounds_centre,
            "centre_offset_from_bounds": offset, "kind": d.get("kind", ""), "status": d.get("status", "UNKNOWN"),
            "is_measurement": True, "live_proven": False}
    def icon_semantics(self, reading, visual_engine=None):
        """Feed SF-078: structure -> icon candidates, read via the book."""
        d = reading.to_dict() if hasattr(reading, "to_dict") else dict(reading or {})
        kind = d.get("kind", ""); feats = d.get("features") or {}; corners = d.get("corners") or []
        cands = []
        if kind == "square" or kind == "rectangle": cands = ["stop"]
        elif kind == "star": cands = ["star"]
        elif kind == "cross": cands = ["plus"]
        elif kind == "triangle":
            # apex = corner farthest from the opposite side's midpoint
            if len(corners) == 3:
                # play: a near-vertical base with the apex pointing right of it
                for i in range(3):
                    o = [corners[j] for j in range(3) if j != i]; apex = corners[i]
                    if abs(o[0][0]-o[1][0]) <= 0.2*max(1e-9, abs(o[0][1]-o[1][1])) and apex[0] > o[0][0]: cands = ["play"]; break
            if not cands: cands = []
        elif kind == "circle": cands = ["refresh"]
        readings = []
        if cands:
            try:
                from snowfall.brain.visual_knowledge import VisualKnowledgeEngine
                ve = visual_engine or VisualKnowledgeEngine()
                readings = [ve.identify_icon(c).to_dict() for c in cands]
            except Exception: readings = []
        return {"shape_kind": kind, "icon_candidates": cands, "icon_readings": readings,
            "status": "PASS" if readings and all(r["status"] in ("PASS", "AMBIGUOUS") for r in readings) else "UNKNOWN",
            "live_proven": False}
    def drawing_primitives(self, reading, points=None, closed=True):
        """Feed SF-081 drawing: primitives to reproduce the shape."""
        d = reading.to_dict() if hasattr(reading, "to_dict") else dict(reading or {})
        kind = d.get("kind", ""); c = d.get("centre") or []; b = d.get("bounds") or []
        prims = []
        if kind in ("circle", "ellipse") and len(b) == 4:
            prims = [{"primitive": kind, "centre": list(c), "radius_x": round((b[2]-b[0])/2, 4), "radius_y": round((b[3]-b[1])/2, 4)}]
        elif kind in ("triangle", "quadrilateral", "square", "rectangle", "pentagon", "hexagon", "polygon", "star", "cross", "silhouette"):
            prims = [{"primitive": "polygon", "points": d.get("corners") or [], "closed": True}]
        elif kind in ("line_segment", "arc", "open_curve"):
            prims = [{"primitive": "polyline", "points": [list(p) for p in _pts(points)] if points else (d.get("corners") or []), "closed": False}]
            if kind == "arc" and (d.get("features") or {}).get("arc_centre"):
                prims[0]["arc_centre"] = d["features"]["arc_centre"]
        return {"shape_kind": kind, "primitives": prims, "feeds": "SF-081",
            "status": "PASS" if prims else "UNKNOWN", "live_proven": False}
    def prove_shapes(self):
        self._require(); recs = []
        for kind in KIND_NAMES:
            sig, guidance = SHAPE_KINDS[kind]; gaps = []
            if not sig: gaps.append("missing signature")
            if not guidance: gaps.append("missing guidance")
            pts, closed = _canonical_outline(kind)
            r = self.analyse_outline(pts, closed=closed)
            if r.status != "PASS" or r.kind != kind: gaps.append(f"canonical outline classified as {r.kind or r.status}, not {kind}")
            e = {"name": f"shape:{kind}", "kind": "shape", "status": "PASS" if not gaps else "GAP",
                "gaps": gaps, "confidence": r.confidence if not gaps else 0.0, "live_proven": False}
            recs.append(self.book.put(e))
        if self.config.require_proof and self.book.gaps(): raise ShapesRefused(f"shape book has named GAPs: {self.book.gaps()}")
        self._log("shapes_proved", entries=len(recs), gaps=self.book.gaps()); return recs
    def state(self):
        return {"mechanism": MECHANISM, "kinds": list(KIND_NAMES), "kind_count": len(KIND_NAMES),
            "book_entries": len(self.book.entries), "gap_entries": self.book.gaps(),
            "min_confidence": float(self.config.min_confidence), "tie_margin": float(self.config.tie_margin),
            "live_proven": False}
