"""Vector graphics (SF-088). Clean-room, original code.
Claim C-219 (docs/ROADMAP.md, Wave 10 addendum VIII).
DUAL AWARENESS of the vector medium:
- STRUCTURAL: a vector file - SVG above all - is TEXT describing exact
  geometry. It is parsed as data: path data (M/L/H/V/C/S/Q/T/A/Z,
  absolute and relative), primitive shapes, groups and transforms,
  strokes, fills and gradients - every number the file states is the
  number held, and structural edits are verified STRUCTURALLY by
  re-parsing the serialised file and comparing the exact geometry.
- VISUAL: the same geometry is understood as a picture - paths are
  flattened (Beziers evaluated, arcs converted), measured (length,
  bounds, point-at-length), rasterised headlessly, and visual
  results are verified VISUALLY by comparing rasters (agreement and
  intersection-over-union), never by trusting the structure alone.
- THROUGH SF-083: outlines are classified by the shapes engine and
  shape readings become vector paths - vector geometry and shape
  knowledge are the same geometry seen two ways.
- SKILLS of the vector editor, as operations with named actions:
  node editing (move / insert by true Bezier split / delete /
  convert line<->curve), path operations (union, intersection,
  difference, exclusion by Greiner-Hormann polygon clipping over
  the flattened geometry - pure Python, no third-party code),
  tracing (a bitmap's filled cells traced to a contour path by
  marching edges, then simplified), and type on a path (glyphs
  placed by arc length with tangent angles).
- HONEST LIMITS: no live seat, live editor or live frame stream was
  driven; documents run over supplied SVG text and geometry -
  live_proven=False in every result and in state(). Boolean
  operations act on ONE closed subpath per operand; collinear
  overlapping edges are a named refusal, not a silent wrong answer.
  Text layout uses a configured fixed glyph advance - it is layout
  geometry, not font shaping.
"""
from __future__ import annotations
import math, re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

MECHANISM = "vector"

ASSUMPTIONS = [
    "SVG subset: path, rect, circle, ellipse, line, polyline, polygon, g, defs and gradients; other elements are named as unsupported, never silently dropped",
    "transforms (translate/scale/rotate/matrix) are baked into geometry at parse time; the raw transform text is kept in attrs",
    "curves are flattened by uniform parameter sampling (curve_samples per curve) for measurement, raster and boolean work; the exact segments are always kept alongside",
    "boolean path operations run on one closed subpath per operand, both simple (non-self-intersecting) polygons",
    "text on a path uses a fixed glyph advance from the call (or configuration); no font metrics or shaping are claimed",
    "raster verification samples cell centres over the document viewBox (or bounds) - a measured sample, not a pixel-exact proof",
]

KNOWLEDGE = {
    "paths": {"formula": "a path is an ordered list of segments (move/line/cubic/quadratic/arc/close) over anchor points; its geometry is exactly those numbers", "assumptions": ["SVG path data grammar, absolute and relative commands", "a close returns to the subpath start"]},
    "nodes": {"formula": "an anchor (node) is a segment endpoint; inserting a node splits its segment at parameter t so the geometry is unchanged", "assumptions": ["Bezier segments split exactly by de Casteljau subdivision", "moving an anchor does not move neighbouring control points (standard editor behaviour)"]},
    "beziers": {"formula": "cubic B(t) = (1-t)^3 P0 + 3(1-t)^2 t C1 + 3(1-t) t^2 C2 + t^3 P1; quadratic B(t) = (1-t)^2 P0 + 2(1-t) t C + t^2 P1", "assumptions": ["t in [0, 1]", "flattening samples t uniformly; chord error shrinks with samples"]},
    "strokes": {"formula": "a stroke paints the path outline at stroke-width, centred on the geometry; stroke is paint, not geometry - it changes the picture, not the path", "assumptions": ["width in user units", "dash/joins are presentation attributes carried structurally"]},
    "fills": {"formula": "a fill paints the interior of closed subpaths under the even-odd or nonzero winding rule; fill is paint over geometry", "assumptions": ["fill-rule stated per element, default nonzero", "open subpaths are implicitly closed for fill"]},
    "gradients": {"formula": "a gradient is an ordered stop list (offset, colour, opacity); the colour at t is the linear interpolation of the bracketing stops in RGB", "assumptions": ["linear/radial share the stop model; geometry of the gradient is carried structurally", "interpolation in sRGB space, as SVG states"]},
    "path_operations": {"formula": "union / intersection / difference / exclusion combine two closed regions; areas obey |A union B| = |A| + |B| - |A cap B|", "assumptions": ["simple polygons, transversal crossings", "collinear overlapping edges are refused by name - a degenerate case, not a wrong answer"]},
    "svg_structure": {"formula": "an SVG document is elements + attributes; serialise(parse(x)) preserves geometry exactly (within verify_tolerance) or the difference is named", "assumptions": ["the supported subset above", "numbers serialised at 6 decimal places"]},
    "tracing": {"formula": "a bitmap's silhouette is the boundary between filled and empty cells; marching those edges gives the contour, Douglas-Peucker simplifies it within trace_tolerance", "assumptions": ["binary input: a cell is filled or not - thresholding a grey image is the caller's stated choice", "the largest contour is the silhouette; inner holes are reported as extra contours"]},
    "type_on_path": {"formula": "glyph i sits at arc distance offset + (i + 0.5) * advance along the flattened path, rotated to the local tangent", "assumptions": ["fixed advance per glyph (monospace layout geometry)", "glyphs past the path end are named overflow, never placed by invention"]},
}

class VectorRefused(Exception):
    """A vector operation refused by discipline, naming why."""

@dataclass
class VectorConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_documents: int = 64
    max_elements: int = 4096; max_points: int = 200000
    curve_samples: int = 16; verify_tolerance: float = 0.001
    trace_tolerance: float = 1.5; default_advance: float = 10.0
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, VectorConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "vector_enabled", True)),
            require_proof=bool(getattr(cfg, "vector_require_proof", True)),
            min_confidence=float(getattr(cfg, "vector_min_confidence", 0.5)),
            max_documents=int(getattr(cfg, "vector_max_documents", 64)),
            max_elements=int(getattr(cfg, "vector_max_elements", 4096)),
            max_points=int(getattr(cfg, "vector_max_points", 200000)),
            curve_samples=int(getattr(cfg, "vector_curve_samples", 16)),
            verify_tolerance=float(getattr(cfg, "vector_verify_tolerance", 0.001)),
            trace_tolerance=float(getattr(cfg, "vector_trace_tolerance", 1.5)),
            default_advance=float(getattr(cfg, "vector_default_advance", 10.0)))

def _r(v): return round(float(v), 6)
def _pt(p): return [_r(p[0]), _r(p[1])]
def _dist(a, b): return math.hypot(a[0]-b[0], a[1]-b[1])

# ---- Bezier evaluation and splitting (de Casteljau) ----
def cubic_point(p0, c1, c2, p1, t):
    u = 1.0-t
    return (u**3*p0[0] + 3*u*u*t*c1[0] + 3*u*t*t*c2[0] + t**3*p1[0],
            u**3*p0[1] + 3*u*u*t*c1[1] + 3*u*t*t*c2[1] + t**3*p1[1])
def quad_point(p0, c, p1, t):
    u = 1.0-t
    return (u*u*p0[0] + 2*u*t*c[0] + t*t*p1[0], u*u*p0[1] + 2*u*t*c[1] + t*t*p1[1])
def _lerp(a, b, t): return (a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t)
def split_cubic(p0, c1, c2, p1, t):
    a = _lerp(p0, c1, t); b = _lerp(c1, c2, t); c = _lerp(c2, p1, t)
    d = _lerp(a, b, t); e = _lerp(b, c, t); m = _lerp(d, e, t)
    return ((p0, a, d, m), (m, e, c, p1))
def split_quad(p0, c, p1, t):
    a = _lerp(p0, c, t); b = _lerp(c, p1, t); m = _lerp(a, b, t)
    return ((p0, a, m), (m, b, p1))

# ---- SVG path data: parse to absolute segments ----
_TOKEN_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_ARGC = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}

def parse_path(d):
    """SVG path data -> absolute segments:
    ("M", p) ("L", p) ("C", c1, c2, p) ("Q", c, p)
    ("A", rx, ry, rot, large, sweep, p) ("Z",). Refuses malformed data by name."""
    if not isinstance(d, str) or not d.strip(): raise VectorRefused("path data is empty - there is no geometry to read")
    toks = _TOKEN_RE.findall(d)
    if "".join(toks).replace(",", "").replace(" ", "") != d.replace(",", "").replace(" ", "").replace("\n", "").replace("\t", ""):
        raise VectorRefused("path data contains characters outside the SVG path grammar - refused, not guessed")
    segs = []; i = 0; cmd = None; cur = (0.0, 0.0); start = (0.0, 0.0)
    prev_kind = None; prev_c2 = None
    def num():
        nonlocal i
        if i >= len(toks) or toks[i].isalpha(): raise VectorRefused("path data ends mid-command - refused")
        v = float(toks[i]); i += 1; return v
    while i < len(toks):
        if toks[i].isalpha(): cmd = toks[i]; i += 1
        if cmd is None: raise VectorRefused("path data must begin with a command")
        upper = cmd.upper(); rel = cmd.islower()
        if upper == "Z":
            segs.append(("Z",)); cur = start; prev_kind = "Z"; cmd = None; continue
        first = True
        while i < len(toks) and not toks[i].isalpha():
            eff = upper
            if upper == "M" and not first: eff = "L"
            vals = [num() for _ in range(_ARGC[eff])]
            def relp(x, y): return (cur[0]+x, cur[1]+y) if rel else (x, y)
            if eff == "M":
                cur = relp(vals[0], vals[1]); start = cur; segs.append(("M", cur)); prev_kind = "M"
            elif eff == "L":
                cur = relp(vals[0], vals[1]); segs.append(("L", cur)); prev_kind = "L"
            elif eff == "H":
                cur = (cur[0]+vals[0], cur[1]) if rel else (vals[0], cur[1]); segs.append(("L", cur)); prev_kind = "L"
            elif eff == "V":
                cur = (cur[0], cur[1]+vals[0]) if rel else (cur[0], vals[0]); segs.append(("L", cur)); prev_kind = "L"
            elif eff == "C":
                c1 = relp(vals[0], vals[1]); c2 = relp(vals[2], vals[3]); cur = relp(vals[4], vals[5])
                segs.append(("C", c1, c2, cur)); prev_kind = "C"; prev_c2 = c2
            elif eff == "S":
                c1 = (2*cur[0]-prev_c2[0], 2*cur[1]-prev_c2[1]) if prev_kind in ("C", "S") and prev_c2 else cur
                c2 = relp(vals[0], vals[1]); cur = relp(vals[2], vals[3])
                segs.append(("C", c1, c2, cur)); prev_kind = "S"; prev_c2 = c2
            elif eff == "Q":
                c = relp(vals[0], vals[1]); cur = relp(vals[2], vals[3])
                segs.append(("Q", c, cur)); prev_kind = "Q"; prev_c2 = c
            elif eff == "T":
                c = (2*cur[0]-prev_c2[0], 2*cur[1]-prev_c2[1]) if prev_kind in ("Q", "T") and prev_c2 else cur
                cur = relp(vals[0], vals[1]); segs.append(("Q", c, cur)); prev_kind = "T"; prev_c2 = c
            elif eff == "A":
                cur = relp(vals[5], vals[6])
                segs.append(("A", vals[0], vals[1], vals[2], int(vals[3]), int(vals[4]), cur)); prev_kind = "A"
            first = False
        if first and upper != "Z": raise VectorRefused(f"command {cmd!r} carries no values - refused")
    if not segs or segs[0][0] != "M": raise VectorRefused("a path must begin with a move (M) - refused")
    return segs

def segments_to_d(segs):
    out = []
    for s in segs:
        if s[0] == "M": out.append(f"M {_r(s[1][0])} {_r(s[1][1])}")
        elif s[0] == "L": out.append(f"L {_r(s[1][0])} {_r(s[1][1])}")
        elif s[0] == "C": out.append(f"C {_r(s[1][0])} {_r(s[1][1])} {_r(s[2][0])} {_r(s[2][1])} {_r(s[3][0])} {_r(s[3][1])}")
        elif s[0] == "Q": out.append(f"Q {_r(s[1][0])} {_r(s[1][1])} {_r(s[2][0])} {_r(s[2][1])}")
        elif s[0] == "A": out.append(f"A {_r(s[1])} {_r(s[2])} {_r(s[3])} {s[4]} {s[5]} {_r(s[6][0])} {_r(s[6][1])}")
        elif s[0] == "Z": out.append("Z")
    return " ".join(out)

def _arc_points(p0, rx, ry, rot, large, sweep, p1, samples):
    """SVG endpoint->centre arc conversion (spec F.6), sampled."""
    if rx == 0 or ry == 0: return [p1]
    rx, ry = abs(rx), abs(ry); phi = math.radians(rot % 360.0)
    cosf, sinf = math.cos(phi), math.sin(phi)
    dx, dy = (p0[0]-p1[0])/2.0, (p0[1]-p1[1])/2.0
    x1p = cosf*dx + sinf*dy; y1p = -sinf*dx + cosf*dy
    lam = x1p*x1p/(rx*rx) + y1p*y1p/(ry*ry)
    if lam > 1.0: rx *= math.sqrt(lam); ry *= math.sqrt(lam)
    num = rx*rx*ry*ry - rx*rx*y1p*y1p - ry*ry*x1p*x1p
    den = rx*rx*y1p*y1p + ry*ry*x1p*x1p
    co = math.sqrt(max(0.0, num/den)) if den else 0.0
    if bool(large) == bool(sweep): co = -co
    cxp = co*rx*y1p/ry; cyp = -co*ry*x1p/rx
    cx = cosf*cxp - sinf*cyp + (p0[0]+p1[0])/2.0; cy = sinf*cxp + cosf*cyp + (p0[1]+p1[1])/2.0
    def ang(ux, uy, vx, vy):
        d = (ux*vx + uy*vy)/max(1e-12, math.hypot(ux, uy)*math.hypot(vx, vy)); d = max(-1.0, min(1.0, d))
        a = math.acos(d); return -a if ux*vy - uy*vx < 0 else a
    th1 = ang(1.0, 0.0, (x1p-cxp)/rx, (y1p-cyp)/ry)
    dth = ang((x1p-cxp)/rx, (y1p-cyp)/ry, (-x1p-cxp)/rx, (-y1p-cyp)/ry) % (2*math.pi)
    if not sweep and dth > 0: dth -= 2*math.pi
    if sweep and dth < 0: dth += 2*math.pi
    n = max(2, int(samples*max(1.0, abs(dth)/math.pi)))
    pts = []
    for k in range(1, n+1):
        t = th1 + dth*k/n; ex, ey = rx*math.cos(t), ry*math.sin(t)
        pts.append((cosf*ex - sinf*ey + cx, sinf*ex + cosf*ey + cy))
    pts[-1] = p1
    return pts

def flatten_segments(segs, samples=16):
    """Segments -> subpaths: a list of point lists (exact anchors kept,
    curves sampled). A closed subpath repeats its start point at the end."""
    subs = []; cur = None; pos = None; start = None
    for s in segs:
        if s[0] == "M":
            if cur: subs.append(cur)
            cur = [s[1]]; pos = s[1]; start = s[1]
        elif s[0] == "L": cur.append(s[1]); pos = s[1]
        elif s[0] == "C":
            for k in range(1, samples+1): cur.append(cubic_point(pos, s[1], s[2], s[3], k/samples))
            pos = s[3]
        elif s[0] == "Q":
            for k in range(1, samples+1): cur.append(quad_point(pos, s[1], s[2], k/samples))
            pos = s[2]
        elif s[0] == "A":
            cur.extend(_arc_points(pos, s[1], s[2], s[3], s[4], s[5], s[6], samples)); pos = s[6]
        elif s[0] == "Z":
            if cur and pos != start: cur.append(start)
            pos = start
    if cur: subs.append(cur)
    return subs

def polyline_length(pts):
    return sum(_dist(pts[i], pts[i+1]) for i in range(len(pts)-1))
def polygon_area(pts):
    p = pts[:-1] if len(pts) > 1 and pts[0] == pts[-1] else pts
    return 0.5*sum(p[i][0]*p[(i+1) % len(p)][1] - p[(i+1) % len(p)][0]*p[i][1] for i in range(len(p)))
def points_bbox(all_pts):
    xs = [p[0] for p in all_pts]; ys = [p[1] for p in all_pts]
    return [ _r(min(xs)), _r(min(ys)), _r(max(xs)), _r(max(ys)) ] if xs else []
def point_in_polygon(pt, poly):
    """Ray casting, even-odd, over one polygon (open or closed list)."""
    x, y = pt; inside = False; n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]; x2, y2 = poly[(i+1) % n]
        if (y1 > y) != (y2 > y):
            xin = x1 + (y-y1)*(x2-x1)/(y2-y1)
            if x < xin: inside = not inside
    return inside

# ---- polygon boolean operations (Greiner-Hormann, pure Python) ----
class _GHNode:
    __slots__ = ("pt", "next", "prev", "neighbor", "entry", "visited", "alpha", "isect")
    def __init__(self, pt, alpha=0.0, isect=False):
        self.pt = pt; self.next = None; self.prev = None; self.neighbor = None
        self.entry = None; self.visited = False; self.alpha = alpha; self.isect = isect

def _ccw(pts):
    p = pts[:-1] if len(pts) > 1 and pts[0] == pts[-1] else list(pts)
    return p if polygon_area(p) >= 0 else list(reversed(p))

def _seg_crossing(p1, p2, p3, p4):
    """Proper crossing of segments p1p2 and p3p4 -> (point, t, u) or None.
    Collinear overlap -> the string 'degenerate'."""
    d1 = (p2[0]-p1[0], p2[1]-p1[1]); d2 = (p4[0]-p3[0], p4[1]-p3[1])
    den = d1[0]*d2[1] - d1[1]*d2[0]
    if abs(den) < 1e-12:
        # parallel: collinear overlap is degenerate for boolean work
        if abs((p3[0]-p1[0])*d1[1] - (p3[1]-p1[1])*d1[0]) < 1e-9:
            lo = max(min(p1[0], p2[0]), min(p3[0], p4[0])); hi = min(max(p1[0], p2[0]), max(p3[0], p4[0]))
            lo2 = max(min(p1[1], p2[1]), min(p3[1], p4[1])); hi2 = min(max(p1[1], p2[1]), max(p3[1], p4[1]))
            if hi-lo > 1e-9 or hi2-lo2 > 1e-9: return "degenerate"
        return None
    t = ((p3[0]-p1[0])*d2[1] - (p3[1]-p1[1])*d2[0])/den
    u = ((p3[0]-p1[0])*d1[1] - (p3[1]-p1[1])*d1[0])/den
    if 1e-9 < t < 1-1e-9 and 1e-9 < u < 1-1e-9:
        return ((p1[0]+t*d1[0], p1[1]+t*d1[1]), t, u)
    return None

def _gh_lists(subject, clip):
    """Build linked lists with intersection nodes inserted; returns
    (first_subject_node, first_clip_node, intersection_nodes_in_subject)."""
    def build(pts):
        nodes = [_GHNode(p) for p in pts]
        for i, nd in enumerate(nodes):
            nd.next = nodes[(i+1) % len(nodes)]; nd.prev = nodes[(i-1) % len(nodes)]
        return nodes
    sn = build(subject); cn = build(clip); crossings = []
    for i, a in enumerate(subject):
        b = subject[(i+1) % len(subject)]
        for j, c in enumerate(clip):
            d = clip[(j+1) % len(clip)]
            hit = _seg_crossing(a, b, c, d)
            if hit == "degenerate":
                raise VectorRefused("boolean operation refused: the two outlines share a collinear overlapping edge - a degenerate case, named rather than answered wrongly")
            if hit: crossings.append((hit[0], i, hit[1], j, hit[2]))
    if not crossings: return sn[0], cn[0], []
    def insert(nodes, edge_idx, alpha, pt):
        nd = _GHNode(pt, alpha=alpha, isect=True)
        cur = nodes[edge_idx]
        while cur.next.isect and cur.next.alpha < alpha and cur.next is not nodes[(edge_idx+1) % len(nodes)]:
            cur = cur.next
        nd.next = cur.next; nd.prev = cur; cur.next.prev = nd; cur.next = nd
        return nd
    isects = []
    by_edge_s = {}; by_edge_c = {}
    for (pt, i, t, j, u) in crossings:
        by_edge_s.setdefault(i, []).append((t, pt)); by_edge_c.setdefault(j, []).append((u, pt))
    pair = {}
    for i, lst in by_edge_s.items():
        for (t, pt) in sorted(lst): pair.setdefault(pt, {})["s"] = insert(sn, i, t, pt)
    for j, lst in by_edge_c.items():
        for (u, pt) in sorted(lst): pair.setdefault(pt, {})["c"] = insert(cn, j, u, pt)
    for pt, dd in pair.items():
        dd["s"].neighbor = dd["c"]; dd["c"].neighbor = dd["s"]; isects.append(dd["s"])
    # label entry/exit on the subject list: entry = following subject edge inside clip
    for nd in isects:
        nxt = nd.next; mid = ((nd.pt[0]+nxt.pt[0])/2.0, (nd.pt[1]+nxt.pt[1])/2.0)
        nd.entry = point_in_polygon(mid, clip); nd.neighbor.entry = nd.entry
    return sn[0], cn[0], isects

def boolean_polygons(subject, clip, op):
    """op in union/intersection/difference/exclusion over two simple
    closed polygons. Returns a list of {points, hole} polygons."""
    S = _ccw(subject); C = _ccw(clip)
    if len(S) < 3 or len(C) < 3: raise VectorRefused("a path operation needs two closed outlines of at least 3 points")
    s0, c0, isects = _gh_lists(S, C)
    if not isects:
        s_in_c = point_in_polygon(S[0], C); c_in_s = point_in_polygon(C[0], S)
        if op == "intersection":
            if s_in_c: return [{"points": [_pt(p) for p in S], "hole": False}]
            if c_in_s: return [{"points": [_pt(p) for p in C], "hole": False}]
            return []
        if op == "union":
            if s_in_c: return [{"points": [_pt(p) for p in C], "hole": False}]
            if c_in_s: return [{"points": [_pt(p) for p in S], "hole": False}]
            return [{"points": [_pt(p) for p in S], "hole": False}, {"points": [_pt(p) for p in C], "hole": False}]
        if op == "difference":
            if s_in_c: return []
            if c_in_s: return [{"points": [_pt(p) for p in S], "hole": False}, {"points": [_pt(p) for p in reversed(C)], "hole": True}]
            return [{"points": [_pt(p) for p in S], "hole": False}]
        if op == "exclusion":
            if s_in_c: return [{"points": [_pt(p) for p in C], "hole": False}, {"points": [_pt(p) for p in reversed(S)], "hole": True}]
            if c_in_s: return [{"points": [_pt(p) for p in S], "hole": False}, {"points": [_pt(p) for p in reversed(C)], "hole": True}]
            return [{"points": [_pt(p) for p in S], "hole": False}, {"points": [_pt(p) for p in C], "hole": False}]
        raise VectorRefused(f"unknown path operation {op!r}")
    results = []
    def follow(node, forward, out):
        cur = node
        while True:
            cur = cur.next if forward else cur.prev
            if cur.isect or cur is node: break
            out.append(cur.pt)
        return cur
    def traverse(start_entry, start_on_subject, second_forward):
        # phase 1 follows the start list forward; phase 2 follows the other list in second_forward direction
        out = [start_entry.pt]; start_entry.visited = True; start_entry.neighbor.visited = True
        cur = start_entry; on_subject = start_on_subject; fwd = True
        for _ in range(10000):
            nxt = follow(cur, fwd, out)
            out.append(nxt.pt)
            if nxt is start_entry or nxt.neighbor is start_entry: break
            nxt.visited = True; nxt.neighbor.visited = True
            cur = nxt.neighbor; on_subject = not on_subject; fwd = True if on_subject else second_forward
        else: raise VectorRefused("path operation traversal did not close - geometry refused rather than mis-answered")
        return out
    if op == "intersection":
        for nd in isects:
            if nd.entry and not nd.visited: results.append({"points": [_pt(p) for p in traverse(nd, True, True)], "hole": False})
    elif op == "union":
        for nd in isects:
            if not nd.entry and not nd.visited: results.append({"points": [_pt(p) for p in traverse(nd, True, True)], "hole": False})
    elif op == "difference":
        for nd in isects:
            if not nd.entry and not nd.visited: results.append({"points": [_pt(p) for p in traverse(nd, True, False)], "hole": False})
    elif op == "exclusion":
        results = boolean_polygons(S, C, "union") + boolean_polygons(S, C, "intersection")
        # exclusion = union outline(s) with the intersection as hole(s) only when nested; disjoint parts stand alone
        if len(results) == 2:
            outer, inner = results
            if point_in_polygon(tuple(inner["points"][0]), [tuple(p) for p in outer["points"]]):
                results = [outer, {"points": inner["points"], "hole": True}]
    else: raise VectorRefused(f"unknown path operation {op!r}")
    return results

# ---- primitive shapes -> segments (through the same geometry) ----
def shape_segments(kind, **kw):
    k = str(kind)
    if k == "rect":
        x, y, w, h = float(kw.get("x", 0)), float(kw.get("y", 0)), float(kw["width"]), float(kw["height"])
        if w <= 0 or h <= 0: raise VectorRefused("a rect needs positive width and height")
        return [("M", (x, y)), ("L", (x+w, y)), ("L", (x+w, y+h)), ("L", (x, y+h)), ("Z",)]
    if k in ("circle", "ellipse"):
        cx, cy = float(kw.get("cx", 0)), float(kw.get("cy", 0))
        rx = float(kw.get("rx", kw.get("r", 0))); ry = float(kw.get("ry", kw.get("r", 0)))
        if rx <= 0 or ry <= 0: raise VectorRefused("a circle/ellipse needs positive radii")
        return [("M", (cx-rx, cy)), ("A", rx, ry, 0.0, 1, 1, (cx+rx, cy)), ("A", rx, ry, 0.0, 1, 1, (cx-rx, cy)), ("Z",)]
    if k == "line":
        return [("M", (float(kw.get("x1", 0)), float(kw.get("y1", 0)))), ("L", (float(kw.get("x2", 0)), float(kw.get("y2", 0))))]
    if k in ("polyline", "polygon"):
        pts = [(float(p[0]), float(p[1])) for p in kw["points"]]
        if len(pts) < 2: raise VectorRefused("a polyline needs at least 2 points")
        segs = [("M", pts[0])] + [("L", p) for p in pts[1:]]
        if k == "polygon": segs.append(("Z",))
        return segs
    raise VectorRefused(f"no vector shape kind named {kind!r} - kinds are rect, circle, ellipse, line, polyline, polygon")

# ---- transforms ----
def parse_transform(text):
    """SVG transform list -> 3x3 matrix (tuple of 3 rows)."""
    m = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
    def mul(a, b):
        return tuple(sum(a[i*3+k]*b[k*3+j] for k in range(3)) for i in range(3) for j in range(3))
    for name, args in re.findall(r"(translate|scale|rotate|matrix)\s*\(([^)]*)\)", str(text or "")):
        v = [float(t) for t in re.split(r"[ ,]+", args.strip()) if t]
        if name == "translate": t = (1, 0, v[0], 0, 1, v[1] if len(v) > 1 else 0.0, 0, 0, 1)
        elif name == "scale": t = (v[0], 0, 0, 0, v[1] if len(v) > 1 else v[0], 0, 0, 0, 1)
        elif name == "rotate":
            a = math.radians(v[0]); c, s = math.cos(a), math.sin(a)
            t = (c, -s, 0, s, c, 0, 0, 0, 1)
            if len(v) == 3:
                t = mul(mul((1, 0, v[1], 0, 1, v[2], 0, 0, 1), t), (1, 0, -v[1], 0, 1, -v[2], 0, 0, 1))
        else: t = (v[0], v[2], v[4], v[1], v[3], v[5], 0, 0, 1)
        m = mul(m, tuple(float(x) for x in t))
    return m
def apply_matrix(m, p):
    return (m[0]*p[0] + m[1]*p[1] + m[2], m[3]*p[0] + m[4]*p[1] + m[5])
def transform_segments(segs, m):
    if m == (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0): return segs
    out = []
    sx = math.hypot(m[0], m[3]); sy = math.hypot(m[1], m[4])
    for s in segs:
        if s[0] in ("M", "L"): out.append((s[0], apply_matrix(m, s[1])))
        elif s[0] == "C": out.append(("C", apply_matrix(m, s[1]), apply_matrix(m, s[2]), apply_matrix(m, s[3])))
        elif s[0] == "Q": out.append(("Q", apply_matrix(m, s[1]), apply_matrix(m, s[2])))
        elif s[0] == "A": out.append(("A", s[1]*sx, s[2]*sy, s[3], s[4], s[5], apply_matrix(m, s[6])))
        else: out.append(s)
    return out

# ---- colours and gradients ----
_NAMED = {"black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0), "green": (0, 128, 0), "blue": (0, 0, 255), "yellow": (255, 255, 0), "none": None}
def parse_color(text):
    t = str(text or "").strip().lower()
    if t in _NAMED: return _NAMED[t]
    if t.startswith("#") and len(t) == 4: return tuple(int(c*2, 16) for c in t[1:])
    if t.startswith("#") and len(t) == 7: return (int(t[1:3], 16), int(t[3:5], 16), int(t[5:7], 16))
    raise VectorRefused(f"colour {text!r} is not a named or #hex colour in the supported subset - refused, not guessed")
def gradient_color_at(stops, t):
    """stops: [(offset, (r,g,b), opacity)] sorted; t clamped to [0,1]."""
    if not stops: raise VectorRefused("a gradient with no stops has no colour - refused")
    t = max(0.0, min(1.0, float(t))); ss = sorted(stops)
    if t <= ss[0][0]: c, o = ss[0][1], ss[0][2]
    elif t >= ss[-1][0]: c, o = ss[-1][1], ss[-1][2]
    else:
        c, o = ss[-1][1], ss[-1][2]
        for i in range(len(ss)-1):
            if ss[i][0] <= t <= ss[i+1][0]:
                f = 0.0 if ss[i+1][0] == ss[i][0] else (t-ss[i][0])/(ss[i+1][0]-ss[i][0])
                c = tuple(ss[i][1][k] + (ss[i+1][1][k]-ss[i][1][k])*f for k in range(3)); o = ss[i][2] + (ss[i+1][2]-ss[i][2])*f; break
    return {"rgb": [_r(v) for v in c], "hex": "#%02x%02x%02x" % tuple(int(round(v)) for v in c), "opacity": _r(o), "t": _r(t)}

# ---- tracing: bitmap -> contour path ----
def _simplify_dp(pts, tol):
    if len(pts) <= 2: return pts
    def rec(p):
        if len(p) <= 2: return p
        a, b = p[0], p[-1]; best, idx = -1.0, 0
        for i in range(1, len(p)-1):
            vx, vy = b[0]-a[0], b[1]-a[1]; L = math.hypot(vx, vy) or 1.0
            d = abs((p[i][0]-a[0])*vy - (p[i][1]-a[1])*vx)/L
            if d > best: best, idx = d, i
        if best <= tol: return [a, b]
        left = rec(p[:idx+1]); right = rec(p[idx:]); return left[:-1] + right
    closed = len(pts) > 1 and pts[0] == pts[-1]
    core = pts[:-1] if closed else pts
    out = rec(core + [core[0]]) if closed and len(core) > 2 else rec(core)
    return out

def trace_grid(grid):
    """grid: rows (top first) of 0/1 or '#'/'.'. Returns contour loops
    in picture coordinates (x right, y down as in the grid rows) as
    lists of points, largest first. Marching directed edges keep the
    filled cell on the left in y-down coordinates (visually CCW)."""
    rows = []
    for row in grid or []:
        if isinstance(row, str): rows.append([1 if ch == "#" else 0 for ch in row])
        else: rows.append([1 if v else 0 for v in row])
    if not rows or not rows[0]: raise VectorRefused("a trace needs a non-empty bitmap grid")
    H = len(rows); W = len(rows[0])
    if any(len(r) != W for r in rows): raise VectorRefused("bitmap rows disagree in width - refused")
    def filled(x, y): return 0 <= x < W and 0 <= y < H and rows[y][x] == 1
    edges = {}
    def add(a, b): edges.setdefault(a, []).append(b)
    for y in range(H):
        for x in range(W):
            if not filled(x, y): continue
            if not filled(x, y-1): add((x+1, y), (x, y))          # top edge
            if not filled(x, y+1): add((x, y+1), (x+1, y+1))      # bottom edge
            if not filled(x-1, y): add((x, y), (x, y+1))          # left edge
            if not filled(x+1, y): add((x+1, y+1), (x+1, y))      # right edge
    loops = []
    while edges:
        start = next(iter(edges)); loop = [start]; cur = start
        for _ in range(100000):
            nxts = edges.get(cur) or []
            if not nxts: break
            nxt = nxts.pop(0)
            if not nxts: edges.pop(cur, None)
            if nxt == start: break
            loop.append(nxt); cur = nxt
        if len(loop) >= 4: loops.append(loop)
    loops.sort(key=lambda lp: -abs(polygon_area(lp)))
    return loops

def _local(tag): return tag.rsplit("}", 1)[-1] if "}" in str(tag) else str(tag)
def _paint_value(v):
    if v is None: return None
    t = str(v).strip()
    if t.lower() == "none": return None
    if t.startswith("url(#") and t.endswith(")"): return {"kind": "gradient", "ref": t[5:-1]}
    c = parse_color(t); return {"kind": "color", "rgb": list(c), "hex": "#%02x%02x%02x" % c}
def _paint_to_attr(p):
    if p is None: return "none"
    if p.get("kind") == "gradient": return f"url(#{p['ref']})"
    return p.get("hex", "#000000")
def _winding_number(pt, poly):
    wn = 0; n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i+1) % n]
        if a[1] <= pt[1]:
            if b[1] > pt[1] and (b[0]-a[0])*(pt[1]-a[1]) - (pt[0]-a[0])*(b[1]-a[1]) > 0: wn += 1
        else:
            if b[1] <= pt[1] and (b[0]-a[0])*(pt[1]-a[1]) - (pt[0]-a[0])*(b[1]-a[1]) < 0: wn -= 1
    return wn

class VectorEngine:
    """Dual awareness of vector graphics: exact structure + measured picture."""
    def __init__(self, config=None):
        self.config = VectorConfig.from_config(config)
        self.documents = {}; self._next_doc = 1; self.events = []
    def _require(self):
        if not self.config.enabled: raise VectorRefused("vector graphics is disabled by configuration")
    def _log(self, event, **kw): self.events.append({"event": event, **kw})
    def _base(self): return {"assumptions": list(ASSUMPTIONS), "is_measurement": True, "live_proven": False}
    def _doc(self, doc_id):
        d = self.documents.get(int(doc_id))
        if d is None: raise VectorRefused(f"unknown vector document {doc_id!r}")
        return d
    def _el(self, doc, element_id):
        for e in doc["elements"]:
            if e["element_id"] == int(element_id): return e
        raise VectorRefused(f"unknown element {element_id!r} in document {doc['doc_id']}")
    # ---- knowledge ----
    def knowledge(self, topic):
        self._require(); k = KNOWLEDGE.get(str(topic))
        if k is None: raise VectorRefused(f"no vector knowledge entry named {topic!r} - topics are {sorted(KNOWLEDGE)}")
        return {"topic": str(topic), "formula": k["formula"], "assumptions": list(k["assumptions"]), "live_proven": False}
    def topics(self):
        self._require(); return {"topics": sorted(KNOWLEDGE), "live_proven": False}
    # ---- documents ----
    def create_document(self, name="", width=100.0, height=100.0, view_box=None):
        self._require()
        if len(self.documents) >= int(self.config.max_documents): raise VectorRefused("document count exceeds configured max_documents")
        if float(width) <= 0 or float(height) <= 0: raise VectorRefused("a document needs positive width and height")
        vb = [float(v) for v in view_box] if view_box else [0.0, 0.0, float(width), float(height)]
        doc = {"doc_id": self._next_doc, "name": str(name or ""), "width": float(width), "height": float(height),
               "view_box": vb, "elements": [], "gradients": {}, "_next_el": 1}
        self.documents[doc["doc_id"]] = doc; self._next_doc += 1
        self._log("document_created", doc_id=doc["doc_id"], name=doc["name"])
        return self.describe_document(doc["doc_id"])
    def describe_document(self, doc_id):
        self._require(); d = self._doc(doc_id)
        out = {"doc_id": d["doc_id"], "name": d["name"], "width": _r(d["width"]), "height": _r(d["height"]),
               "view_box": [_r(v) for v in d["view_box"]], "element_count": len(d["elements"]),
               "element_ids": [e["element_id"] for e in d["elements"]], "gradients": sorted(d["gradients"])}
        out.update(self._base()); return out
    def _add_element(self, doc, etype, segments, paint, geometry=None, extra=None):
        if len(doc["elements"]) >= int(self.config.max_elements): raise VectorRefused("element count exceeds configured max_elements")
        el = {"element_id": doc["_next_el"], "type": etype, "segments": segments,
              "paint": paint or {"fill": _paint_value("#000000"), "stroke": None, "stroke_width": None, "fill_rule": "nonzero"},
              "geometry": geometry or {}, "extra": extra or {}}
        doc["_next_el"] += 1; doc["elements"].append(el)
        return el
    def _check_points(self, subs):
        n = sum(len(s) for s in subs)
        if n > int(self.config.max_points): raise VectorRefused("flattened point count exceeds configured max_points")
    def add_path(self, doc_id, d, paint=None):
        self._require(); doc = self._doc(doc_id)
        segs = parse_path(d) if isinstance(d, str) else list(d)
        self._check_points(flatten_segments(segs, int(self.config.curve_samples)))
        el = self._add_element(doc, "path", segs, paint)
        self._log("path_added", doc_id=doc["doc_id"], element_id=el["element_id"])
        return self.describe_element(doc_id, el["element_id"])
    def add_shape(self, doc_id, kind, paint=None, **kw):
        self._require(); doc = self._doc(doc_id)
        segs = shape_segments(kind, **kw)
        el = self._add_element(doc, str(kind), segs, paint, geometry={k: float(v) for k, v in kw.items() if isinstance(v, (int, float))})
        self._log("shape_added", doc_id=doc["doc_id"], element_id=el["element_id"], kind=str(kind))
        return self.describe_element(doc_id, el["element_id"])
    def define_gradient(self, doc_id, gradient_id, stops, kind="linear"):
        self._require(); doc = self._doc(doc_id)
        if str(kind) not in ("linear", "radial"): raise VectorRefused("gradient kind must be linear or radial")
        parsed = []
        for (off, col, opa) in stops:
            c = parse_color(col)
            parsed.append((float(off), c, float(opa)))
        if not parsed: raise VectorRefused("a gradient needs at least one stop")
        if any(not (0.0 <= o <= 1.0) for (o, _, _) in parsed): raise VectorRefused("gradient stop offsets must lie in [0, 1]")
        doc["gradients"][str(gradient_id)] = {"kind": str(kind), "stops": sorted(parsed)}
        self._log("gradient_defined", doc_id=doc["doc_id"], gradient_id=str(gradient_id))
        return {"gradient_id": str(gradient_id), "kind": str(kind), "stops": [[_r(o), list(c), _r(p)] for (o, c, p) in sorted(parsed)], "live_proven": False}
    def gradient_color(self, doc_id, gradient_id, t):
        self._require(); doc = self._doc(doc_id); g = doc["gradients"].get(str(gradient_id))
        if g is None: raise VectorRefused(f"unknown gradient {gradient_id!r} in document {doc_id}")
        out = gradient_color_at(g["stops"], t); out.update({"gradient_id": str(gradient_id), "live_proven": False}); return out
    def set_paint(self, doc_id, element_id, fill="__keep__", stroke="__keep__", stroke_width="__keep__", fill_rule="__keep__"):
        self._require(); doc = self._doc(doc_id); el = self._el(doc, element_id)
        if fill != "__keep__": el["paint"]["fill"] = _paint_value(fill)
        if stroke != "__keep__": el["paint"]["stroke"] = _paint_value(stroke)
        if stroke_width != "__keep__":
            if stroke_width is not None and float(stroke_width) < 0: raise VectorRefused("stroke width must not be negative")
            el["paint"]["stroke_width"] = None if stroke_width is None else float(stroke_width)
        if fill_rule != "__keep__":
            if fill_rule not in ("nonzero", "evenodd"): raise VectorRefused("fill_rule must be nonzero or evenodd")
            el["paint"]["fill_rule"] = fill_rule
        self._log("paint_set", doc_id=doc["doc_id"], element_id=el["element_id"])
        return self.describe_element(doc_id, element_id)
    # ---- geometry of an element ----
    def _subs(self, el): return flatten_segments(el["segments"], int(self.config.curve_samples)) if el["segments"] else []
    def describe_element(self, doc_id, element_id):
        self._require(); doc = self._doc(doc_id); el = self._el(doc, element_id)
        subs = self._subs(el); all_pts = [p for s in subs for p in s]
        closed = bool(el["segments"] and any(s[0] == "Z" for s in el["segments"]))
        area = sum(abs(polygon_area(s)) for s in subs) if closed else 0.0
        out = {"doc_id": doc["doc_id"], "element_id": el["element_id"], "type": el["type"],
               "d": segments_to_d(el["segments"]) if el["segments"] else "",
               "subpaths": [[_pt(p) for p in s] for s in subs], "point_count": len(all_pts),
               "length": _r(sum(polyline_length(s) for s in subs)), "bounds": points_bbox(all_pts),
               "closed": closed, "area": _r(area), "paint": el["paint"], "geometry": el["geometry"]}
        out.update(self._base()); return out
    def measure_path(self, doc_id, element_id):
        d = self.describe_element(doc_id, element_id)
        return {k: d[k] for k in ("doc_id", "element_id", "length", "bounds", "closed", "area", "point_count", "assumptions", "is_measurement", "live_proven")}
    def point_at(self, doc_id, element_id, fraction):
        self._require(); doc = self._doc(doc_id); el = self._el(doc, element_id)
        subs = self._subs(el); total = sum(polyline_length(s) for s in subs)
        if total <= 0: raise VectorRefused("the path has zero length - no point at a fraction exists")
        target = max(0.0, min(1.0, float(fraction)))*total; walked = 0.0
        for s in subs:
            for i in range(len(s)-1):
                seg = _dist(s[i], s[i+1])
                if walked + seg >= target:
                    f = 0.0 if seg == 0 else (target-walked)/seg
                    p = _lerp(s[i], s[i+1], f); ang = math.degrees(math.atan2(s[i+1][1]-s[i][1], s[i+1][0]-s[i][0]))
                    return {"point": _pt(p), "angle_deg": _r(ang), "distance": _r(target), "length": _r(total), "live_proven": False}
                walked += seg
        last = subs[-1][-1]; return {"point": _pt(last), "angle_deg": 0.0, "distance": _r(total), "length": _r(total), "live_proven": False}
    # ---- SVG: parse (structural reading) and serialise ----
    def parse_svg(self, text, name=""):
        self._require()
        try: root = ET.fromstring(text)
        except ET.ParseError as e: raise VectorRefused(f"the SVG text does not parse as XML: {e} - refused, not guessed")
        if _local(root.tag) != "svg": raise VectorRefused(f"the document root is {_local(root.tag)!r}, not svg - refused")
        vb = None
        if root.get("viewBox"):
            vb = [float(v) for v in re.split(r"[ ,]+", root.get("viewBox").strip()) if v]
        w = float(re.sub(r"[^0-9.]", "", root.get("width") or "100") or 100)
        h = float(re.sub(r"[^0-9.]", "", root.get("height") or "100") or 100)
        doc = self._doc(self.create_document(name or "parsed-svg", w, h, vb)["doc_id"])
        unsupported = []
        def paint_of(node):
            p = {"fill": _paint_value(node.get("fill")) if node.get("fill") is not None else _paint_value("#000000"),
                 "stroke": _paint_value(node.get("stroke")) if node.get("stroke") else None,
                 "stroke_width": float(node.get("stroke-width")) if node.get("stroke-width") else None,
                 "fill_rule": node.get("fill-rule") or "nonzero"}
            return p
        def read_gradient(node):
            stops = []
            for st in node:
                if _local(st.tag) != "stop": continue
                off = st.get("offset") or "0"
                off = float(off[:-1])/100.0 if str(off).endswith("%") else float(off)
                col = st.get("stop-color"); opa = st.get("stop-opacity")
                style = st.get("style") or ""
                for part in style.split(";"):
                    if "stop-color:" in part: col = part.split(":", 1)[1].strip()
                    if "stop-opacity:" in part: opa = part.split(":", 1)[1].strip()
                stops.append((off, parse_color(col or "#000000"), float(opa) if opa is not None else 1.0))
            doc["gradients"][node.get("id") or f"gradient-{len(doc['gradients'])+1}"] = {"kind": "radial" if _local(node.tag) == "radialGradient" else "linear", "stops": sorted(stops)}
        ident = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
        def walk(node, matrix):
            tag = _local(node.tag)
            m = parse_transform(node.get("transform")) if node.get("transform") else ident
            mm = tuple(sum(matrix[i*3+k]*m[k*3+j] for k in range(3)) for i in range(3) for j in range(3)) if m != ident else matrix
            if tag in ("linearGradient", "radialGradient"): read_gradient(node); return
            if tag == "defs":
                for ch in node: walk(ch, mm)
                return
            if tag == "g" or tag == "svg":
                for ch in node: walk(ch, mm)
                return
            if tag == "path":
                segs = transform_segments(parse_path(node.get("d") or ""), mm)
                el = self._add_element(doc, "path", segs, paint_of(node), extra={"transform": node.get("transform") or ""})
                return
            if tag in ("rect", "circle", "ellipse", "line", "polyline", "polygon"):
                kw = {}
                if tag == "rect": kw = {"x": float(node.get("x") or 0), "y": float(node.get("y") or 0), "width": float(node.get("width") or 0), "height": float(node.get("height") or 0)}
                elif tag == "circle": kw = {"cx": float(node.get("cx") or 0), "cy": float(node.get("cy") or 0), "r": float(node.get("r") or 0)}
                elif tag == "ellipse": kw = {"cx": float(node.get("cx") or 0), "cy": float(node.get("cy") or 0), "rx": float(node.get("rx") or 0), "ry": float(node.get("ry") or 0)}
                elif tag == "line": kw = {"x1": float(node.get("x1") or 0), "y1": float(node.get("y1") or 0), "x2": float(node.get("x2") or 0), "y2": float(node.get("y2") or 0)}
                else:
                    raw = [float(v) for v in re.split(r"[ ,]+", (node.get("points") or "").strip()) if v]
                    kw = {"points": [(raw[i], raw[i+1]) for i in range(0, len(raw)-1, 2)]}
                segs = transform_segments(shape_segments(tag, **kw), mm)
                geo = {k: float(v) for k, v in kw.items() if isinstance(v, (int, float))}
                self._add_element(doc, tag, segs, paint_of(node), geometry=geo, extra={"transform": node.get("transform") or ""})
                return
            if tag == "text":
                el = self._add_element(doc, "text", None, paint_of(node),
                    geometry={"x": float(node.get("x") or 0), "y": float(node.get("y") or 0)}, extra={"text": "".join(node.itertext())})
                return
            unsupported.append(tag)
        for ch in root: walk(ch, ident)
        self._log("svg_parsed", doc_id=doc["doc_id"], elements=len(doc["elements"]), unsupported=unsupported)
        out = self.describe_document(doc["doc_id"]); out["unsupported_elements"] = sorted(set(unsupported)); return out
    def serialize_svg(self, doc_id):
        self._require(); doc = self._doc(doc_id)
        vb = doc["view_box"]
        parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{_r(doc["width"])}" height="{_r(doc["height"])}" viewBox="{" ".join(str(_r(v)) for v in vb)}">']
        if doc["gradients"]:
            parts.append("<defs>")
            for gid, g in doc["gradients"].items():
                tag = "radialGradient" if g["kind"] == "radial" else "linearGradient"
                parts.append(f'<{tag} id="{gid}">')
                for (off, c, opa) in g["stops"]:
                    parts.append(f'<stop offset="{_r(off)}" stop-color="#%02x%02x%02x" stop-opacity="{_r(opa)}"/>' % c)
                parts.append(f"</{tag}>")
            parts.append("</defs>")
        for el in doc["elements"]:
            p = el["paint"]
            paint = f' fill="{_paint_to_attr(p["fill"])}"'
            if p["stroke"] is not None: paint += f' stroke="{_paint_to_attr(p["stroke"])}"'
            if p["stroke_width"] is not None: paint += f' stroke-width="{_r(p["stroke_width"])}"'
            if p["fill_rule"] != "nonzero": paint += f' fill-rule="{p["fill_rule"]}"'
            g = el["geometry"]
            if el["type"] == "path": parts.append(f'<path d="{segments_to_d(el["segments"])}"{paint}/>')
            elif el["type"] == "rect": parts.append(f'<rect x="{_r(g.get("x", 0))}" y="{_r(g.get("y", 0))}" width="{_r(g.get("width", 0))}" height="{_r(g.get("height", 0))}"{paint}/>')
            elif el["type"] == "circle": parts.append(f'<circle cx="{_r(g.get("cx", 0))}" cy="{_r(g.get("cy", 0))}" r="{_r(g.get("r", 0))}"{paint}/>')
            elif el["type"] == "ellipse": parts.append(f'<ellipse cx="{_r(g.get("cx", 0))}" cy="{_r(g.get("cy", 0))}" rx="{_r(g.get("rx", 0))}" ry="{_r(g.get("ry", 0))}"{paint}/>')
            elif el["type"] == "line": parts.append(f'<line x1="{_r(g.get("x1", 0))}" y1="{_r(g.get("y1", 0))}" x2="{_r(g.get("x2", 0))}" y2="{_r(g.get("y2", 0))}"{paint}/>')
            elif el["type"] in ("polyline", "polygon"):
                subs = self._subs(el); pts = " ".join(f"{_r(x)},{_r(y)}" for (x, y) in (subs[0][:-1] if el["type"] == "polygon" and subs else subs[0] if subs else []))
                parts.append(f'<{el["type"]} points="{pts}"{paint}/>')
            elif el["type"] == "text":
                txt = (el["extra"].get("text") or "").replace("&", "&amp;").replace("<", "&lt;")
                parts.append(f'<text x="{_r(g.get("x", 0))}" y="{_r(g.get("y", 0))}"{paint}>{txt}</text>')
            else: parts.append(f'<path d="{segments_to_d(el["segments"])}"{paint}/>')
        parts.append("</svg>")
        return {"doc_id": doc["doc_id"], "svg": "\n".join(parts), "live_proven": False}
    # ---- verification: structural by re-parse, visual by raster ----
    def verify_structural(self, doc_id, svg_text=None):
        self._require(); doc = self._doc(doc_id)
        text = svg_text if svg_text is not None else self.serialize_svg(doc_id)["svg"]
        tmp = VectorEngine(VectorConfig(max_documents=1000000, max_elements=1000000, max_points=100000000))
        parsed = tmp.parse_svg(text)
        other = tmp._doc(parsed["doc_id"]); tol = float(self.config.verify_tolerance); gaps = []
        if len(other["elements"]) != len(doc["elements"]): gaps.append(f"element count differs: {len(doc['elements'])} vs re-parsed {len(other['elements'])}")
        max_dev = 0.0
        for a, b in zip(doc["elements"], other["elements"]):
            sa, sb = self._subs(a), tmp._subs(b)
            if len(sa) != len(sb): gaps.append(f"element {a['element_id']}: subpath count differs"); continue
            for pa, pb in zip(sa, sb):
                if len(pa) != len(pb): gaps.append(f"element {a['element_id']}: flattened point count differs {len(pa)} vs {len(pb)}"); continue
                for x, y in zip(pa, pb): max_dev = max(max_dev, _dist(x, y))
            if a["paint"] != b["paint"]: gaps.append(f"element {a['element_id']}: paint differs after round-trip")
        if set(doc["gradients"]) != set(other["gradients"]): gaps.append("gradient set differs after round-trip")
        if max_dev > tol: gaps.append(f"geometry deviates by {max_dev} beyond tolerance {tol}")
        status = "PASS" if not gaps and max_dev <= tol else "GAP"
        out = {"status": status, "gaps": gaps, "max_deviation": _r(max_dev), "tolerance": tol, "elements_compared": min(len(doc["elements"]), len(other["elements"]))}
        out.update(self._base()); return out
    def rasterize(self, doc_id, cols=64, rows=64):
        self._require(); doc = self._doc(doc_id)
        if int(cols) <= 0 or int(rows) <= 0: raise VectorRefused("a raster needs positive dimensions")
        vx, vy, vw, vh = doc["view_box"]
        grid = []
        for r_i in range(int(rows)):
            row = []
            cy = vy + (r_i + 0.5)*vh/int(rows)
            for c_i in range(int(cols)):
                cx = vx + (c_i + 0.5)*vw/int(cols); pt = (cx, cy); filled = 0
                for el in doc["elements"]:
                    if el["paint"]["fill"] is None or not el["segments"]: continue
                    subs = self._subs(el)
                    if el["paint"]["fill_rule"] == "evenodd":
                        inside = False
                        for s in subs: inside = inside != point_in_polygon(pt, s)
                    else:
                        inside = sum(_winding_number(pt, s) for s in subs) != 0
                    if inside: filled = 1; break
                row.append(filled)
            grid.append(row)
        return {"doc_id": doc["doc_id"], "cols": int(cols), "rows": int(rows), "grid": grid,
                "filled_cells": sum(sum(r) for r in grid), "live_proven": False}
    def verify_visual(self, doc_id, other_doc_id, cols=64, rows=64):
        self._require()
        a = self.rasterize(doc_id, cols, rows); b = self.rasterize(other_doc_id, cols, rows)
        agree = inter = union = 0
        for ra, rb in zip(a["grid"], b["grid"]):
            for x, y in zip(ra, rb):
                if x == y: agree += 1
                if x and y: inter += 1
                if x or y: union += 1
        total = int(cols)*int(rows)
        out = {"status": "PASS" if inter == union else "GAP", "agreement": _r(agree/total), "iou": _r(inter/union) if union else 1.0,
               "filled_a": a["filled_cells"], "filled_b": b["filled_cells"], "cols": int(cols), "rows": int(rows)}
        out.update(self._base()); return out
    # ---- node editing (the vector editor's core skill) ----
    def nodes(self, doc_id, element_id):
        self._require(); doc = self._doc(doc_id); el = self._el(doc, element_id)
        if not el["segments"]: raise VectorRefused("a text element has no path nodes to edit")
        out = []; pos = None
        for idx, s in enumerate(el["segments"]):
            if s[0] == "M": out.append({"node": len(out), "segment": idx, "kind": "move", "point": _pt(s[1])}); pos = s[1]
            elif s[0] == "L": out.append({"node": len(out), "segment": idx, "kind": "line", "point": _pt(s[1])}); pos = s[1]
            elif s[0] == "C": out.append({"node": len(out), "segment": idx, "kind": "cubic", "point": _pt(s[3]), "controls": [_pt(s[1]), _pt(s[2])]}); pos = s[3]
            elif s[0] == "Q": out.append({"node": len(out), "segment": idx, "kind": "quadratic", "point": _pt(s[2]), "controls": [_pt(s[1])]}); pos = s[2]
            elif s[0] == "A": out.append({"node": len(out), "segment": idx, "kind": "arc", "point": _pt(s[6])}); pos = s[6]
            elif s[0] == "Z": out.append({"node": len(out), "segment": idx, "kind": "close", "point": None})
        return {"doc_id": doc["doc_id"], "element_id": el["element_id"], "nodes": out, "node_count": len(out), "live_proven": False}
    def _seg_start(self, el, idx):
        pos = None; start = None
        for s in el["segments"][:idx]:
            if s[0] == "M": pos = s[1]; start = s[1]
            elif s[0] == "L": pos = s[1]
            elif s[0] == "C": pos = s[3]
            elif s[0] == "Q": pos = s[2]
            elif s[0] == "A": pos = s[6]
            elif s[0] == "Z": pos = start
        return pos
    def move_node(self, doc_id, element_id, segment_index, to):
        self._require(); doc = self._doc(doc_id); el = self._el(doc, element_id)
        segs = list(el["segments"] or []); idx = int(segment_index)
        if idx < 0 or idx >= len(segs): raise VectorRefused(f"no segment {segment_index!r} to move a node on")
        s = segs[idx]; to = (float(to[0]), float(to[1]))
        if s[0] == "M": segs[idx] = ("M", to)
        elif s[0] == "L": segs[idx] = ("L", to)
        elif s[0] == "C": segs[idx] = ("C", s[1], s[2], to)
        elif s[0] == "Q": segs[idx] = ("Q", s[1], to)
        elif s[0] == "A": segs[idx] = ("A", s[1], s[2], s[3], s[4], s[5], to)
        else: raise VectorRefused("a close (Z) has no node of its own to move - move the subpath start instead")
        el["segments"] = segs; self._log("node_moved", doc_id=doc["doc_id"], element_id=el["element_id"], segment=idx)
        out = self.describe_element(doc_id, element_id); out["actions"] = [f"node_moved: segment {idx} anchor -> {_pt(to)}"]; return out
    def insert_node(self, doc_id, element_id, segment_index, t=0.5):
        self._require(); doc = self._doc(doc_id); el = self._el(doc, element_id)
        segs = list(el["segments"] or []); idx = int(segment_index); t = float(t)
        if idx < 0 or idx >= len(segs): raise VectorRefused(f"no segment {segment_index!r} to split")
        if not (0.0 < t < 1.0): raise VectorRefused("a split parameter t must lie strictly inside (0, 1)")
        s = segs[idx]; p0 = self._seg_start(el, idx)
        if s[0] == "L":
            mid = _lerp(p0, s[1], t); new = [("L", mid), ("L", s[1])]
        elif s[0] == "C":
            (a, b) = split_cubic(p0, s[1], s[2], s[3], t); new = [("C", a[1], a[2], a[3]), ("C", b[1], b[2], b[3])]
        elif s[0] == "Q":
            (a, b) = split_quad(p0, s[1], s[2], t); new = [("Q", a[1], a[2]), ("Q", b[1], b[2])]
        elif s[0] == "A": raise VectorRefused("splitting an arc node is refused: convert the arc's geometry first - named, not faked")
        else: raise VectorRefused(f"segment kind {s[0]!r} has no interior to split")
        el["segments"] = segs[:idx] + new + segs[idx+1:]
        self._log("node_inserted", doc_id=doc["doc_id"], element_id=el["element_id"], segment=idx, t=t)
        out = self.describe_element(doc_id, element_id); out["actions"] = [f"node_inserted: segment {idx} split at t={_r(t)} (geometry unchanged by construction)"]; return out
    def delete_node(self, doc_id, element_id, segment_index):
        self._require(); doc = self._doc(doc_id); el = self._el(doc, element_id)
        segs = list(el["segments"] or []); idx = int(segment_index)
        if idx < 0 or idx >= len(segs): raise VectorRefused(f"no segment {segment_index!r} to delete")
        if segs[idx][0] in ("M", "Z"): raise VectorRefused("the move (M) and close (Z) are structural - they are not deletable nodes")
        del segs[idx]; el["segments"] = segs
        self._log("node_deleted", doc_id=doc["doc_id"], element_id=el["element_id"], segment=idx)
        out = self.describe_element(doc_id, element_id); out["actions"] = [f"node_deleted: segment {idx} removed; the outline reconnects from the previous anchor"]; return out
    def convert_segment(self, doc_id, element_id, segment_index, to_kind):
        self._require(); doc = self._doc(doc_id); el = self._el(doc, element_id)
        segs = list(el["segments"] or []); idx = int(segment_index)
        if idx < 0 or idx >= len(segs): raise VectorRefused(f"no segment {segment_index!r} to convert")
        s = segs[idx]; p0 = self._seg_start(el, idx)
        if to_kind == "cubic" and s[0] == "L":
            segs[idx] = ("C", _lerp(p0, s[1], 1/3), _lerp(p0, s[1], 2/3), s[1])
        elif to_kind == "line" and s[0] == "C": segs[idx] = ("L", s[3])
        elif to_kind == "line" and s[0] == "Q": segs[idx] = ("L", s[2])
        elif to_kind == "quadratic" and s[0] == "L": segs[idx] = ("Q", _lerp(p0, s[1], 0.5), s[1])
        else: raise VectorRefused(f"cannot convert segment kind {s[0]!r} to {to_kind!r} - supported: line->cubic, line->quadratic, cubic->line, quadratic->line")
        el["segments"] = segs; self._log("segment_converted", doc_id=doc["doc_id"], element_id=el["element_id"], segment=idx, to=to_kind)
        out = self.describe_element(doc_id, element_id); out["actions"] = [f"segment_converted: segment {idx} -> {to_kind}"]; return out
    # ---- path operations through the flattened geometry ----
    def _closed_poly(self, el):
        subs = [s for s in self._subs(el) if len(s) >= 3]
        if not subs: raise VectorRefused("a path operation needs a closed outline - this element has none")
        return subs[0]
    def path_operation(self, doc_id, element_a, element_b, op, paint=None):
        self._require(); doc = self._doc(doc_id)
        if op not in ("union", "intersection", "difference", "exclusion"): raise VectorRefused(f"unknown path operation {op!r}")
        A = self._closed_poly(self._el(doc, element_a)); B = self._closed_poly(self._el(doc, element_b))
        res = boolean_polygons(A, B, op)
        segs = []
        for poly in res:
            pts = [tuple(p) for p in poly["points"]]
            if pts and pts[0] == pts[-1]: pts = pts[:-1]
            if len(pts) < 3: continue
            segs.append(("M", pts[0])); segs.extend(("L", p) for p in pts[1:]); segs.append(("Z",))
        p = dict(paint) if paint else dict(self._el(doc, element_a)["paint"])
        if any(poly["hole"] for poly in res): p["fill_rule"] = "evenodd"
        el = self._add_element(doc, "path", segs, p)
        area = sum(-abs(polygon_area([tuple(q) for q in poly["points"]])) if poly["hole"] else abs(polygon_area([tuple(q) for q in poly["points"]])) for poly in res)
        self._log("path_operation", doc_id=doc["doc_id"], op=op, result=el["element_id"])
        out = self.describe_element(doc_id, el["element_id"])
        out.update({"operation": op, "result_area": _r(area), "subject_area": _r(abs(polygon_area(A))), "clip_area": _r(abs(polygon_area(B))),
                    "polygons": len(res), "holes": sum(1 for poly in res if poly["hole"]), "actions": [f"path_operation {op}: elements {element_a} and {element_b} -> element {el['element_id']}"]})
        return out
    # ---- tracing a bitmap into this document ----
    def trace_bitmap(self, doc_id, grid, tolerance=None, paint=None):
        self._require(); doc = self._doc(doc_id)
        loops = trace_grid(grid)
        if not loops: raise VectorRefused("the bitmap has no filled cells - there is no silhouette to trace")
        tol = float(self.config.trace_tolerance if tolerance is None else tolerance)
        outer = _simplify_dp(loops[0], tol)
        segs = [("M", tuple(outer[0]))] + [("L", tuple(p)) for p in outer[1:]] + [("Z",)]
        el = self._add_element(doc, "path", segs, paint)
        self._log("bitmap_traced", doc_id=doc["doc_id"], element_id=el["element_id"], contours=len(loops))
        out = self.describe_element(doc_id, el["element_id"])
        out.update({"contours_found": len(loops), "extra_contours_are_holes_or_parts": len(loops)-1, "tolerance": tol,
                    "actions": ["bitmap_traced: marching-edge contour, Douglas-Peucker simplified"]})
        return out
    # ---- type on a path ----
    def text_on_path(self, doc_id, element_id, text, advance=None, start_offset=0.0):
        self._require(); doc = self._doc(doc_id); el = self._el(doc, element_id)
        adv = float(self.config.default_advance if advance is None else advance)
        if adv <= 0: raise VectorRefused("glyph advance must be positive")
        subs = self._subs(el); total = sum(polyline_length(s) for s in subs)
        placed = []; overflow = []
        for i, ch in enumerate(str(text)):
            d = float(start_offset) + (i + 0.5)*adv
            if d > total: overflow.append(ch); continue
            r = self.point_at(doc_id, element_id, d/total if total else 0.0)
            placed.append({"char": ch, "position": r["point"], "angle_deg": r["angle_deg"], "distance": _r(d)})
        self._log("text_on_path", doc_id=doc["doc_id"], element_id=el["element_id"], placed=len(placed), overflow=len(overflow))
        return {"doc_id": doc["doc_id"], "element_id": el["element_id"], "text": str(text), "advance": adv,
                "placed": placed, "overflow": overflow, "path_length": _r(total), "live_proven": False}
    # ---- through SF-083's shapes ----
    def from_shape_outline(self, doc_id, points, closed=True, paint=None):
        self._require(); doc = self._doc(doc_id)
        from snowfall.brain.shapes import ShapesEngine
        reading = ShapesEngine().analyse_outline(points, closed=closed)
        pts = [(float(p[0]), float(p[1])) for p in points]
        segs = [("M", pts[0])] + [("L", p) for p in pts[1:]] + ([("Z",)] if closed else [])
        el = self._add_element(doc, "path", segs, paint)
        out = self.describe_element(doc_id, el["element_id"])
        out.update({"shape_kind": reading.kind, "shape_status": reading.status, "via": "SF-083 shapes"})
        return out
    def classify_path(self, doc_id, element_id):
        self._require(); doc = self._doc(doc_id); el = self._el(doc, element_id)
        from snowfall.brain.shapes import ShapesEngine
        subs = self._subs(el)
        if not subs: raise VectorRefused("the element has no outline to classify")
        reading = ShapesEngine().analyse_outline(subs[0], closed=el["segments"] is not None and any(s[0] == "Z" for s in el["segments"]))
        return {"doc_id": doc["doc_id"], "element_id": el["element_id"], "reading": reading.to_dict(), "via": "SF-083 shapes", "live_proven": False}
    # ---- proof & state ----
    def prove_vector(self):
        self._require(); gaps = []
        e = VectorEngine(VectorConfig())
        if set(e.topics()["topics"]) != {"beziers", "fills", "gradients", "nodes", "path_operations", "paths", "strokes", "svg_structure", "tracing", "type_on_path"}: gaps.append("knowledge topics incomplete")
        for t in e.topics()["topics"]:
            if not e.knowledge(t)["assumptions"]: gaps.append(f"knowledge {t} states no assumptions")
        d = e.create_document("proof", 100, 100)["doc_id"]
        e.define_gradient(d, "g1", [(0.0, "#000000", 1.0), (1.0, "#ffffff", 1.0)])
        if e.gradient_color(d, "g1", 0.5)["hex"] != "#808080": gaps.append("gradient midpoint is not the interpolated grey")
        r = e.add_shape(d, "rect", x=0, y=0, width=10, height=10)
        e.set_paint(d, r["element_id"], fill="url(#g1)")
        v = e.verify_structural(d)
        if v["status"] != "PASS": gaps.append(f"structural round-trip failed: {v['gaps']}")
        a = e.add_shape(d, "rect", x=0, y=0, width=10, height=10); b = e.add_shape(d, "rect", x=5, y=5, width=10, height=10)
        inter = e.path_operation(d, a["element_id"], b["element_id"], "intersection")
        if abs(inter["result_area"] - 25.0) > 0.01: gaps.append(f"intersection area off: {inter['result_area']}")
        tr = e.trace_bitmap(d, ["####", "####", "####", "####"], tolerance=0.1)
        if tr["bounds"] != [0.0, 0.0, 4.0, 4.0]: gaps.append(f"trace bounds off: {tr['bounds']}")
        line = e.add_path(d, "M 0 0 L 100 0")
        lay = e.text_on_path(d, line["element_id"], "AB", advance=10.0)
        if [p["position"] for p in lay["placed"]] != [[5.0, 0.0], [15.0, 0.0]]: gaps.append(f"type on path off: {lay['placed']}")
        if self.config.require_proof and gaps: raise VectorRefused(f"vector proof has named GAPs: {gaps}")
        self._log("vector_proved", gaps=gaps)
        return {"status": "PASS" if not gaps else "GAP", "gaps": gaps, "live_proven": False}
    def state(self):
        return {"mechanism": MECHANISM, "document_count": len(self.documents),
                "documents": sorted(self.documents), "topics": sorted(KNOWLEDGE), "live_proven": False}
