"""3D understanding (SF-086). Clean-room, original code.
Claim C-217 (docs/ROADMAP.md, Wave 10 addendum VII).
3D is understood NATIVELY, never flattened:
- OBJECTS ARE VOLUMES: a volume is a closed set of faces in three
  axes. Volume, surface area, centroid, bounding box and per-face
  normals are MEASURED from the real faces (divergence theorem and
  Newell's method; is_measurement=True) - a supplied volume or
  extent is never taken on trust, and a face set that is not closed
  (every edge shared by exactly two faces) is refused by name.
- ORIENTATION IS REAL: each volume carries yaw/pitch/roll; its
  facing vector is derived from them, rotations turn the real
  vertices around the centroid, and the angle between two facings
  is measured in degrees.
- OCCLUSION IS CAST, NOT GUESSED: rays from an observer to sampled
  points of a target are intersected with the real triangles of
  every other volume (Moeller-Trumbore). The blocked fraction is
  measured; a target is VISIBLE, PARTIALLY_OCCLUDED or OCCLUDED by
  the configured threshold, with the nearest occluder named.
- SCENES LIVE IN THREE AXES: distances are 3D, relations name the
  dominant axis, containment is a ray-parity test against the real
  mesh, and overlap reports the measured bounding-box overlap
  volume, named as a bbox estimate, never as exact mesh volume.
- GRADED IN 3D TERMS: placement grading reports per-axis error,
  the 3D distance error and the orientation error in degrees, and
  passes/fails on those - a 2D projection is never the grade.
- SERVES FLAT-SCREEN 3D AND VR: project() returns a perspective
  screen point WITH its depth for a flat display, and a stereo
  pair (left/right eye, configured separation) for VR; depth is
  retained in both, never discarded by the projection.
- HONEST LIMITS: no live seat, live frame stream or headset was
  driven; volumes run over supplied faces - live_proven=False in
  every result and in state().
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field as dc_field

MECHANISM = "threed"

class ThreeDRefused(Exception):
    """A 3D operation refused by discipline, naming why."""

@dataclass
class ThreeDConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_volumes: int = 256
    max_faces: int = 4096; occlusion_threshold: float = 0.8
    eye_separation: float = 0.064; focal_length: float = 1.0
    near_plane: float = 0.01
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, ThreeDConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "threed_enabled", True)),
            require_proof=bool(getattr(cfg, "threed_require_proof", True)),
            min_confidence=float(getattr(cfg, "threed_min_confidence", 0.5)),
            max_volumes=int(getattr(cfg, "threed_max_volumes", 256)),
            max_faces=int(getattr(cfg, "threed_max_faces", 4096)),
            occlusion_threshold=float(getattr(cfg, "threed_occlusion_threshold", 0.8)),
            eye_separation=float(getattr(cfg, "threed_eye_separation", 0.064)),
            focal_length=float(getattr(cfg, "threed_focal_length", 1.0)),
            near_plane=float(getattr(cfg, "threed_near_plane", 0.01)))

def _sub(a, b): return (a[0]-b[0], a[1]-b[1], a[2]-b[2])
def _cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
def _dot(a, b): return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]
def _norm(a):
    n = math.sqrt(_dot(a, a)); return (a[0]/n, a[1]/n, a[2]/n) if n > 0 else (0.0, 0.0, 0.0)
def _dist(a, b): return math.sqrt(_dot(_sub(a, b), _sub(a, b)))
def _r(v): return round(float(v), 6)
def _rv(v): return [_r(v[0]), _r(v[1]), _r(v[2])]

def _face_area_vec(face):
    nx = ny = nz = 0.0
    for i in range(len(face)):
        a, b = face[i], face[(i+1) % len(face)]
        nx += (a[1]-b[1])*(a[2]+b[2]); ny += (a[2]-b[2])*(a[0]+b[0]); nz += (a[0]-b[0])*(a[1]+b[1])
    return (nx/2.0, ny/2.0, nz/2.0)

def _measure(faces):
    vol6 = 0.0; cx = cy = cz = 0.0; area = 0.0; normals = []
    for face in faces:
        av = _face_area_vec(face); area += math.sqrt(_dot(av, av)); normals.append(_rv(_norm(av)))
        for i in range(1, len(face)-1):
            a, b, c = face[0], face[i], face[i+1]; cr = _cross(b, c); d = _dot(a, cr); vol6 += d
            cx += d*(a[0]+b[0]+c[0]); cy += d*(a[1]+b[1]+c[1]); cz += d*(a[2]+b[2]+c[2])
    vol = vol6/6.0
    if abs(vol6) < 1e-12: centroid = tuple(sum(f[i][k] for f in faces for i in range(len(f)))/max(1, sum(len(f) for f in faces)) for k in range(3))
    else: centroid = (cx/(24.0*vol), cy/(24.0*vol), cz/(24.0*vol))
    pts = [p for f in faces for p in f]
    bbox = [[min(p[k] for p in pts), max(p[k] for p in pts)] for k in range(3)]
    return {"volume": _r(abs(vol)), "signed_volume": _r(vol), "surface_area": _r(area), "centroid": _rv(centroid),
            "bbox": [[_r(lo), _r(hi)] for lo, hi in bbox], "extents": [_r(bbox[k][1]-bbox[k][0]) for k in range(3)],
            "face_count": len(faces), "face_normals": normals, "is_measurement": True, "live_proven": False}

def _triangles(faces):
    tris = []
    for fi, face in enumerate(faces):
        for i in range(1, len(face)-1): tris.append((face[0], face[i], face[i+1], fi))
    return tris

def _ray_tri(origin, direction, a, b, c):
    e1, e2 = _sub(b, a), _sub(c, a); p = _cross(direction, e2); det = _dot(e1, p)
    if abs(det) < 1e-12: return None
    inv = 1.0/det; tvec = _sub(origin, a); u = _dot(tvec, p)*inv
    if u < -1e-9 or u > 1.0+1e-9: return None
    q = _cross(tvec, e1); v = _dot(direction, q)*inv
    if v < -1e-9 or u+v > 1.0+1e-9: return None
    t = _dot(e2, q)*inv
    return t if t > 1e-9 else None


def _rotate_vec(v, yaw, pitch, roll):
    # R = Ry(yaw) * Rx(pitch) * Rz(roll), applied to v.
    x, y, z = v
    x, y = math.cos(roll)*x - math.sin(roll)*y, math.sin(roll)*x + math.cos(roll)*y
    y, z = math.cos(pitch)*y - math.sin(pitch)*z, math.sin(pitch)*y + math.cos(pitch)*z
    x, z = math.cos(yaw)*x + math.sin(yaw)*z, -math.sin(yaw)*x + math.cos(yaw)*z
    return (x, y, z)

def _facing(yaw, pitch, roll):
    return _rotate_vec((0.0, 0.0, -1.0), yaw, pitch, roll)

@dataclass
class Volume:
    obj_id: int = 0; name: str = ""
    faces: list = dc_field(default_factory=list)
    yaw: float = 0.0; pitch: float = 0.0; roll: float = 0.0

class ThreeDEngine:
    """Volumes, orientation, occlusion, 3-axis scenes, 3D grading."""
    def __init__(self, config=None):
        self.config = ThreeDConfig.from_config(config)
        self.volumes = {}; self._next_id = 1; self.events = []
    def _require(self):
        if not self.config.enabled: raise ThreeDRefused("3D understanding is disabled by configuration")
    def _log(self, event, **kw): self.events.append({"event": event, **kw})
    def _get(self, obj_id):
        o = self.volumes.get(int(obj_id))
        if o is None: raise ThreeDRefused(f"unknown volume {obj_id!r}")
        return o
    # ---- creation ----
    def create_volume(self, name, faces, yaw=0.0, pitch=0.0, roll=0.0):
        self._require()
        fs = [[(float(x), float(y), float(z)) for x, y, z in face] for face in (faces or [])]
        if len(fs) < 4: raise ThreeDRefused("a volume needs at least four faces")
        if len(fs) > int(self.config.max_faces): raise ThreeDRefused("face count exceeds configured max_faces")
        if len(self.volumes) >= int(self.config.max_volumes): raise ThreeDRefused("volume count exceeds configured max_volumes")
        for face in fs:
            if len(face) < 3: raise ThreeDRefused("every face needs at least three vertices")
            if math.sqrt(_dot(_face_area_vec(face), _face_area_vec(face))) < 1e-12: raise ThreeDRefused("a face has zero area - degenerate faces are refused")
        edges = {}
        for face in fs:
            for i in range(len(face)):
                a, b = face[i], face[(i+1) % len(face)]; key = (a, b) if a <= b else (b, a)
                edges[key] = edges.get(key, 0) + 1
        open_edges = [k for k, v in edges.items() if v != 2]
        if open_edges: raise ThreeDRefused(f"face set is not closed: {len(open_edges)} edge(s) are not shared by exactly two faces - an open shell has no volume")
        m = _measure(fs)
        if m["volume"] <= 0.0: raise ThreeDRefused("measured volume is zero - the faces enclose nothing")
        o = Volume(obj_id=self._next_id, name=str(name or ""), faces=fs, yaw=float(yaw), pitch=float(pitch), roll=float(roll))
        self._next_id += 1; self.volumes[o.obj_id] = o
        self._log("volume_created", obj_id=o.obj_id, name=o.name)
        return self.describe(o.obj_id)
    def create_box(self, name, center, size, yaw=0.0, pitch=0.0, roll=0.0):
        cx, cy, cz = (float(v) for v in center); sx, sy, sz = (float(v) for v in size)
        if min(sx, sy, sz) <= 0: raise ThreeDRefused("box size must be positive on all three axes")
        hx, hy, hz = sx/2.0, sy/2.0, sz/2.0
        c = [(cx-hx, cy-hy, cz-hz), (cx+hx, cy-hy, cz-hz), (cx+hx, cy+hy, cz-hz), (cx-hx, cy+hy, cz-hz),
             (cx-hx, cy-hy, cz+hz), (cx+hx, cy-hy, cz+hz), (cx+hx, cy+hy, cz+hz), (cx-hx, cy+hy, cz+hz)]
        faces = [[c[0], c[3], c[2], c[1]], [c[4], c[5], c[6], c[7]], [c[0], c[1], c[5], c[4]],
                 [c[3], c[7], c[6], c[2]], [c[0], c[4], c[7], c[3]], [c[1], c[2], c[6], c[5]]]
        d = self.create_volume(name, faces, yaw=yaw, pitch=pitch, roll=roll)
        if yaw or pitch or roll:
            self.rotate(d["obj_id"], yaw, pitch, roll, absolute=True)
            d = self.describe(d["obj_id"])
        return d
    def describe(self, obj_id):
        self._require(); o = self._get(obj_id); m = _measure(o.faces)
        return {"obj_id": o.obj_id, "name": o.name, "measurement": m, "volume": m["volume"], "surface_area": m["surface_area"],
            "centroid": m["centroid"], "bbox": m["bbox"], "extents": m["extents"], "face_count": m["face_count"],
            "orientation_deg": {"yaw": _r(math.degrees(o.yaw)), "pitch": _r(math.degrees(o.pitch)), "roll": _r(math.degrees(o.roll))},
            "facing": _rv(_facing(o.yaw, o.pitch, o.roll)), "axes": 3, "live_proven": False}
    # ---- orientation & motion in 3D ----
    def rotate(self, obj_id, yaw=0.0, pitch=0.0, roll=0.0, absolute=False):
        self._require(); o = self._get(obj_id)
        dy, dp, dr = (float(yaw), float(pitch), float(roll)) if not absolute else (float(yaw)-o.yaw, float(pitch)-o.pitch, float(roll)-o.roll)
        cen = _measure(o.faces)["centroid"]; cen = tuple(cen)
        o.faces = [[_add(cen, _rotate_vec(_sub(p, cen), dy, dp, dr)) for p in face] for face in o.faces]
        o.yaw += dy; o.pitch += dp; o.roll += dr
        self._log("rotated", obj_id=o.obj_id)
        return self.describe(o.obj_id)
    def translate(self, obj_id, delta):
        self._require(); o = self._get(obj_id); d = tuple(float(v) for v in delta)
        o.faces = [[_add(p, d) for p in face] for face in o.faces]
        self._log("translated", obj_id=o.obj_id)
        return self.describe(o.obj_id)
    def facing_angle(self, a_id, b_id):
        self._require(); a, b = self._get(a_id), self._get(b_id)
        fa, fb = _facing(a.yaw, a.pitch, a.roll), _facing(b.yaw, b.pitch, b.roll)
        ang = math.degrees(math.acos(max(-1.0, min(1.0, _dot(fa, fb)))))
        return {"a": a.obj_id, "b": b.obj_id, "angle_deg": _r(ang), "is_measurement": True, "live_proven": False}
    # ---- scene relations in three axes ----
    def distance_between(self, a_id, b_id):
        self._require(); a, b = self._get(a_id), self._get(b_id)
        ca, cb = tuple(_measure(a.faces)["centroid"]), tuple(_measure(b.faces)["centroid"])
        per_axis = [_r(abs(cb[k]-ca[k])) for k in range(3)]
        return {"a": a.obj_id, "b": b.obj_id, "distance_3d": _r(_dist(ca, cb)), "per_axis": per_axis, "axes": 3, "is_measurement": True, "live_proven": False}
    def relations(self, a_id, b_id):
        self._require(); a, b = self._get(a_id), self._get(b_id)
        ca, cb = tuple(_measure(a.faces)["centroid"]), tuple(_measure(b.faces)["centroid"])
        d = _sub(cb, ca); labels = [("right", "left"), ("above", "below"), ("behind", "in_front")]
        dom = max(range(3), key=lambda k: abs(d[k]))
        rel = labels[dom][0] if d[dom] > 0 else labels[dom][1]
        return {"a": a.obj_id, "b": b.obj_id, "delta": _rv(d), "dominant_axis": "xyz"[dom], "relation": rel,
            "distance_3d": _r(_dist(ca, cb)), "axes": 3, "live_proven": False}
    def contains_point(self, obj_id, point):
        self._require(); o = self._get(obj_id); origin = tuple(float(v) for v in point); direction = (1.0, 0.0, 0.0)
        ts = sorted({round(t, 9) for (a, b, c, fi) in _triangles(o.faces) for t in [_ray_tri(origin, direction, a, b, c)] if t is not None})
        hits = len(ts)  # distinct distances: a ray through a shared triangle edge is one crossing, not two
        return {"obj_id": o.obj_id, "point": _rv(origin), "inside": hits % 2 == 1, "ray_hits": hits, "is_measurement": True, "live_proven": False}
    def overlaps(self, a_id, b_id):
        self._require(); a, b = self._get(a_id), self._get(b_id)
        ba, bb = _measure(a.faces)["bbox"], _measure(b.faces)["bbox"]
        lo = [max(ba[k][0], bb[k][0]) for k in range(3)]; hi = [min(ba[k][1], bb[k][1]) for k in range(3)]
        dims = [max(0.0, hi[k]-lo[k]) for k in range(3)]; vol = dims[0]*dims[1]*dims[2]
        return {"a": a.obj_id, "b": b.obj_id, "overlaps": vol > 0.0, "bbox_overlap_volume": _r(vol),
            "overlap_extents": [_r(v) for v in dims], "basis": "bounding-box overlap (named estimate, not exact mesh intersection)", "live_proven": False}
    # ---- ray casting & occlusion ----
    def ray_cast(self, origin, direction, exclude=None):
        self._require(); o0 = tuple(float(v) for v in origin); d0 = _norm(tuple(float(v) for v in direction))
        if _dot(d0, d0) == 0.0: raise ThreeDRefused("ray direction is the zero vector")
        excl = set(exclude or []); best = None
        for o in self.volumes.values():
            if o.obj_id in excl: continue
            for (a, b, c, fi) in _triangles(o.faces):
                t = _ray_tri(o0, d0, a, b, c)
                if t is not None and (best is None or t < best[0]): best = (t, o.obj_id, fi)
        if best is None: return {"status": "MISS", "obj_id": None, "distance": None, "point": None, "face_index": None, "live_proven": False}
        t, oid, fi = best; pt = (o0[0]+d0[0]*t, o0[1]+d0[1]*t, o0[2]+d0[2]*t)
        return {"status": "HIT", "obj_id": oid, "distance": _r(t), "point": _rv(pt), "face_index": fi, "live_proven": False}
    def occlusion(self, observer, target_id, occluder_ids=None):
        self._require(); tgt = self._get(target_id); obs = tuple(float(v) for v in observer)
        m = _measure(tgt.faces); samples = [tuple(p) for f in tgt.faces for p in f] + [tuple(m["centroid"])]
        occluders = [self._get(i) for i in occluder_ids] if occluder_ids is not None else [o for o in self.volumes.values() if o.obj_id != tgt.obj_id]
        blocked = 0; nearest = {}
        for s in samples:
            d = _sub(s, obs); dist = math.sqrt(_dot(d, d))
            if dist < 1e-12: continue
            dn = _norm(d); hit_by = None; hit_t = None
            for o in occluders:
                for (a, b, c, fi) in _triangles(o.faces):
                    t = _ray_tri(obs, dn, a, b, c)
                    if t is not None and t < dist - 1e-6 and (hit_t is None or t < hit_t): hit_t, hit_by = t, o.obj_id
            if hit_by is not None: blocked += 1; nearest[hit_by] = min(nearest.get(hit_by, hit_t), hit_t)
        total = len(samples); frac = blocked/total if total else 0.0
        status = "OCCLUDED" if frac >= float(self.config.occlusion_threshold) else ("PARTIALLY_OCCLUDED" if frac > 0.0 else "VISIBLE")
        named = min(nearest, key=nearest.get) if nearest else None
        return {"target": tgt.obj_id, "status": status, "blocked_fraction": _r(frac), "blocked": blocked, "samples": total,
            "nearest_occluder": named, "threshold": float(self.config.occlusion_threshold), "is_measurement": True, "live_proven": False}
    # ---- projection: flat screen and VR, depth retained ----
    def project(self, point, camera, mode="flat"):
        self._require()
        if mode not in ("flat", "vr"): raise ThreeDRefused(f"unknown projection mode {mode!r} - flat or vr")
        cam = tuple(float(v) for v in (camera or {}).get("position", (0.0, 0.0, 0.0)))
        yaw = math.radians(float((camera or {}).get("yaw_deg", 0.0))); pitch = math.radians(float((camera or {}).get("pitch_deg", 0.0)))
        rel = _sub(tuple(float(v) for v in point), cam)
        view = _rotate_vec(rel, -yaw, -pitch, 0.0)  # camera space: forward is -Z
        depth = -view[2]; f = float(self.config.focal_length)
        if depth <= float(self.config.near_plane):
            return {"mode": mode, "status": "BEHIND", "depth": _r(depth), "screen": None, "live_proven": False}
        if mode == "flat":
            return {"mode": "flat", "status": "PROJECTED", "screen": [_r(f*view[0]/depth), _r(f*view[1]/depth)], "depth": _r(depth), "depth_retained": True, "live_proven": False}
        half = float(self.config.eye_separation)/2.0; out = {}
        for label, off in (("left", -half), ("right", half)):
            ev = _rotate_vec(_sub(tuple(float(v) for v in point), _add(cam, _rotate_vec((off, 0.0, 0.0), yaw, pitch, 0.0))), -yaw, -pitch, 0.0)
            ed = -ev[2]
            out[label] = None if ed <= float(self.config.near_plane) else [_r(f*ev[0]/ed), _r(f*ev[1]/ed)]
        return {"mode": "vr", "status": "PROJECTED", "screen": out, "depth": _r(depth), "depth_retained": True, "eye_separation": float(self.config.eye_separation), "live_proven": False}
    # ---- grading in 3D terms, never flattened ----
    def grade_placement(self, obj_id, expected_centroid, expected_yaw_deg=None, position_tolerance=1.0, angle_tolerance_deg=15.0):
        self._require(); o = self._get(obj_id); m = _measure(o.faces)
        exp = tuple(float(v) for v in expected_centroid); act = tuple(m["centroid"])
        per_axis = [_r(abs(act[k]-exp[k])) for k in range(3)]; dist = _dist(act, exp)
        angle_err = None
        if expected_yaw_deg is not None:
            ef = _facing(math.radians(float(expected_yaw_deg)), 0.0, 0.0); af = _facing(o.yaw, o.pitch, o.roll)
            angle_err = _r(math.degrees(math.acos(max(-1.0, min(1.0, _dot(ef, af))))))
        ok = dist <= float(position_tolerance) and (angle_err is None or angle_err <= float(angle_tolerance_deg))
        return {"obj_id": o.obj_id, "status": "PASS" if ok else "FAIL", "per_axis_error": per_axis, "distance_3d_error": _r(dist),
            "orientation_error_deg": angle_err, "position_tolerance": float(position_tolerance), "angle_tolerance_deg": float(angle_tolerance_deg),
            "graded_in": "3D", "axes": 3, "flattened": False, "is_measurement": True, "live_proven": False}
    # ---- proof & state ----
    def prove_threed(self):
        self._require(); gaps = []
        e = ThreeDEngine(ThreeDConfig(occlusion_threshold=0.8))
        cube = e.create_box("cube", (20, 20, 20), (2, 2, 2))
        if abs(cube["volume"]-8.0) > 1e-6 or abs(cube["surface_area"]-24.0) > 1e-6: gaps.append(f"cube measure off: {cube['volume']}/{cube['surface_area']}")
        if cube["extents"] != [2.0, 2.0, 2.0] or cube["face_count"] != 6: gaps.append("cube extents/faces off")
        front = e.create_box("front", (0, 0, -5), (4, 4, 1)); back = e.create_box("back", (0, 0, -10), (2, 2, 1))
        occ = e.occlusion((0, 0, 5), back["obj_id"])
        if occ["status"] != "OCCLUDED" or occ["nearest_occluder"] != front["obj_id"]: gaps.append(f"occlusion off: {occ}")
        side = e.create_box("side", (20, 0, -10), (2, 2, 1)); occ2 = e.occlusion((0, 0, 5), side["obj_id"])
        if occ2["status"] != "VISIBLE": gaps.append(f"visible target occluded: {occ2}")
        g = e.grade_placement(cube["obj_id"], (20, 20, 20))
        if g["status"] != "PASS" or g["flattened"]: gaps.append(f"grade off: {g}")
        g2 = e.grade_placement(cube["obj_id"], (20, 20, 29))
        if g2["status"] != "FAIL" or g2["per_axis_error"] != [0.0, 0.0, 9.0]: gaps.append(f"z-only error not graded in 3D: {g2}")
        p = e.project((0, 0, -10), {"position": (0, 0, 0)}, mode="vr")
        if p["status"] != "PROJECTED" or p["screen"]["left"] == p["screen"]["right"] or not p["depth_retained"]: gaps.append(f"vr projection off: {p}")
        if self.config.require_proof and gaps: raise ThreeDRefused(f"threed proof has named GAPs: {gaps}")
        self._log("threed_proved", gaps=gaps)
        return {"status": "PASS" if not gaps else "GAP", "gaps": gaps, "live_proven": False}
    def state(self):
        return {"mechanism": MECHANISM, "volume_count": len(self.volumes), "volumes": sorted(self.volumes), "axes": 3, "live_proven": False}

def _add(a, b): return (a[0]+b[0], a[1]+b[1], a[2]+b[2])
