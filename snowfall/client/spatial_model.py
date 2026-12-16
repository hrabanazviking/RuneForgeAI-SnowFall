"""The spatial model (SF-057).
Clean-room, original code. Builds on SF-004 (frames bound to a frame seq
and a geometry_version; bounds are only comparable inside one geometry),
SF-005 (accessibility element tables: frame-relative bounds, element ids
short-lived per table), SF-015 (predicate states PASS / FAIL / UNKNOWN /
ABSENT, UNKNOWN != ABSENT, and the four freshness kinds), SF-016
(targeting: identity is an SF-016 fingerprint - app/window, role, name,
parents, ordinal - NEVER bounds or element id), SF-051 (VR perception:
a pose space of devices with positions/rotations in metres), and
SF-055/SF-056 (perception elements from OCR / visual legs enter the same
element shape and so enter this model unchanged).

WHAT THIS SLICE SHIPS (Claim C-188, docs/ROADMAP.md Wave 10):
- A PERSISTENT LAYOUT GRAPH. Every perceived element becomes a region
  whose identity is its SF-016 fingerprint. A region carries its last
  known frame-relative bounds, its containment (the smallest other
  region whose bounds contain it, plus the element's own parent chain),
  and its relations to the other current regions (left_of / right_of /
  above / below / overlaps / contains / contained_by / adjacent).
  Relations and containment are computed from bounds at update time and
  stored on the graph - a planner reasons over the graph, it does not
  re-derive geometry from a raw frame.
- REGION MEMORY ACROSS FRAMES AND SESSIONS. Regions survive the frames
  that do not show them: a region unseen for up to the configured miss
  tolerance is remembered (missed count carried), not deleted, and its
  return is a reappearance, not a new region. The whole graph serialises
  to a versioned JSON store at a location that comes ONLY from
  configuration and restores into a later session; a region re-seen
  after a restore is recognised by fingerprint, with its history
  (first seen, seen count, sessions seen) intact.
- CHANGE IS COMPUTED AGAINST THE MODEL. update() diffs one frame's
  elements against the remembered graph and returns a ChangeSet:
  added / removed / moved / resized / unchanged / reappeared, each
  naming the region. Nothing here compares two raw frames to each
  other; the model is the baseline. A geometry_version change makes
  old bounds incomparable (SF-004 discipline): the update re-baselines
  bounds WITHOUT claiming moved/resized, flags geometry_reset on the
  ChangeSet, and spatial queries against the stale geometry answer
  UNKNOWN until the re-baseline lands.
- FOUR-STATE QUERIES. query() answers PASS (region present and
  current), ABSENT (the model has coverage of that app/window and the
  region is not in it - including remembered-then-removed), UNKNOWN
  (no coverage yet, a different geometry, or the model is disabled),
  never a fabricated hit. FAIL is reserved for a present region whose
  recorded state contradicts the query's expectation.
- VR POSE-SPACE EXTENSION HOOK. The core graph is 2-D and knows
  nothing of VR. A pose space plugs in through register_pose_space():
  an extension object with a name and an observe() that feeds posed
  nodes into the graph. VRPoseSpaceHook is the shipped extension for
  SF-051's space: it accepts SF-051 Pose-shaped observations
  (device, position in metres, unit-quaternion rotation - duck-typed,
  this module never imports the VR pack, so the core runs whole
  without it), keeps one pose node per device, and computes 3-D
  relations (distance, left/right, above/below, in_front/behind
  relative to the HMD node's position) between pose nodes. Pose nodes
  live beside layout regions, never inside their bounds geometry.
- TARGETING ONLY VIA FINGERPRINT DISCIPLINE. snapshot() exposes the
  current regions as an SF-016 TargetSnapshot and capture_ref()
  captures an ElementRef over it, so a remembered region is targeted
  exactly like a fresh element: resolution runs at injection against a
  fresh snapshot; a region the model remembers but the fresh snapshot
  no longer shows resolves stale, never at its remembered bounds.
- HONEST LIMITS. The model remembers what perception reported; it
  does not perceive. A region's bounds are its LAST SEEN bounds and
  are labelled with the frame and geometry they came from. Capacity is
  bounded by configuration: beyond the cap the least-recently-seen
  region is evicted and the eviction is journaled, never silent.
"""
from __future__ import annotations
import hashlib, json, math, os, tempfile
from dataclasses import dataclass, field
from snowfall.brain.verification import ABSENT, FAIL, PASS, UNKNOWN
from snowfall.brain.targeting import ElementRef, TargetSnapshot, fingerprint_of

STORE_VERSION = 1
RELATIONS_2D = ("left_of", "right_of", "above", "below", "overlaps", "contains", "contained_by", "adjacent")

def _norm_bounds(b):
    v = [int(round(float(x))) for x in list(b or (0, 0, 0, 0))[:4]]
    return tuple(v) if len(v) == 4 else (0, 0, 0, 0)

def bounds_area(b): return max(0, b[2]) * max(0, b[3])

def bounds_contains(outer, inner):
    return (outer[0] <= inner[0] and outer[1] <= inner[1]
            and outer[0] + outer[2] >= inner[0] + inner[2]
            and outer[1] + outer[3] >= inner[1] + inner[3])

def bounds_overlap_area(a, b):
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h)

def centre(b): return (b[0] + b[2] / 2.0, b[1] + b[3] / 2.0)

def relations_between(a, b, adjacency_px=2):
    """Relations of region bounds a TO region bounds b (2-D, frame space)."""
    out = []
    if bounds_contains(a, b) and a != b: out.append("contains")
    if bounds_contains(b, a) and a != b: out.append("contained_by")
    if bounds_overlap_area(a, b) > 0: out.append("overlaps")
    ax, ay = centre(a); bx, by = centre(b)
    if a[0] + a[2] <= b[0]: out.append("left_of")
    if b[0] + b[2] <= a[0]: out.append("right_of")
    if a[1] + a[3] <= b[1]: out.append("above")
    if b[1] + b[3] <= a[1]: out.append("below")
    gap_x = max(b[0] - (a[0] + a[2]), a[0] - (b[0] + b[2]), 0)
    gap_y = max(b[1] - (a[1] + a[3]), a[1] - (b[1] + b[3]), 0)
    if bounds_overlap_area(a, b) == 0 and gap_x <= adjacency_px and gap_y <= adjacency_px and (gap_x or gap_y):
        out.append("adjacent")
    return tuple(out)

@dataclass
class SpatialConfig:
    enabled: bool = True; store_location: str = ""; max_regions: int = 512
    miss_tolerance: int = 2; move_threshold_px: int = 1; history_per_region: int = 8
    @classmethod
    def from_config(cls, cfg):
        if cfg is None: return cls()
        return cls(enabled=bool(getattr(cfg, "spatial_enabled", True)),
            store_location=str(getattr(cfg, "spatial_store_location", "") or ""),
            max_regions=int(getattr(cfg, "spatial_max_regions", 512)),
            miss_tolerance=int(getattr(cfg, "spatial_miss_tolerance", 2)),
            move_threshold_px=int(getattr(cfg, "spatial_move_threshold_px", 1)),
            history_per_region=int(getattr(cfg, "spatial_history_per_region", 8)))

@dataclass
class Region:
    """One remembered layout region. Identity is the SF-016 fingerprint
    identity tuple; region_id is a stable digest OF that identity (never
    of bounds, never of a per-table element id)."""
    region_id: str; app: str = ""; window: str = ""; role: str = ""; name: str = ""
    parents: tuple = (); ordinal: int = 0; bounds: tuple = (0, 0, 0, 0)
    frame_seq: int = 0; geometry_version: int = 0
    first_seen_frame: int = 0; last_seen_frame: int = 0; seen_count: int = 0
    missed: int = 0; sessions_seen: int = 1; present: bool = True
    container_id: str = ""; relations: dict = field(default_factory=dict)
    bounds_history: list = field(default_factory=list); pose: dict | None = None
    def identity(self): return (self.app, self.window, self.role, self.name, tuple(self.parents), int(self.ordinal))
    def to_dict(self):
        return {"region_id": self.region_id, "app": self.app, "window": self.window,
            "role": self.role, "name": self.name, "parents": list(self.parents),
            "ordinal": int(self.ordinal), "bounds": [int(v) for v in self.bounds],
            "frame_seq": int(self.frame_seq), "geometry_version": int(self.geometry_version),
            "first_seen_frame": int(self.first_seen_frame), "last_seen_frame": int(self.last_seen_frame),
            "seen_count": int(self.seen_count), "missed": int(self.missed),
            "sessions_seen": int(self.sessions_seen), "present": bool(self.present),
            "container_id": self.container_id, "relations": {k: list(v) for k, v in self.relations.items()},
            "bounds_history": [list(b) for b in self.bounds_history],
            "pose": dict(self.pose) if self.pose else None}
    @classmethod
    def from_dict(cls, d):
        return cls(region_id=str(d["region_id"]), app=str(d.get("app", "")), window=str(d.get("window", "")),
            role=str(d.get("role", "")), name=str(d.get("name", "")),
            parents=tuple(str(p) for p in d.get("parents", ())), ordinal=int(d.get("ordinal", 0)),
            bounds=_norm_bounds(d.get("bounds")), frame_seq=int(d.get("frame_seq", 0)),
            geometry_version=int(d.get("geometry_version", 0)),
            first_seen_frame=int(d.get("first_seen_frame", 0)), last_seen_frame=int(d.get("last_seen_frame", 0)),
            seen_count=int(d.get("seen_count", 0)), missed=int(d.get("missed", 0)),
            sessions_seen=int(d.get("sessions_seen", 1)), present=bool(d.get("present", True)),
            container_id=str(d.get("container_id", "")),
            relations={str(k): tuple(v) for k, v in dict(d.get("relations", {})).items()},
            bounds_history=[_norm_bounds(b) for b in d.get("bounds_history", [])],
            pose=dict(d["pose"]) if d.get("pose") else None)

def region_id_for(identity):
    app, window, role, name, parents, ordinal = identity
    raw = json.dumps([app, window, role, name, list(parents), int(ordinal)], sort_keys=True, default=str)
    return "reg_" + hashlib.sha256(raw.encode()).hexdigest()[:16]

@dataclass
class ChangeSet:
    """Change computed against the model for one update. Every list holds
    region dicts (Region.to_dict); moved/resized entries also carry
    from_bounds / to_bounds."""
    frame_seq: int = 0; geometry_version: int = 0; geometry_reset: bool = False
    added: list = field(default_factory=list); removed: list = field(default_factory=list)
    moved: list = field(default_factory=list); resized: list = field(default_factory=list)
    unchanged: list = field(default_factory=list); reappeared: list = field(default_factory=list)
    restored: list = field(default_factory=list)
    def counts(self):
        return {k: len(getattr(self, k)) for k in ("added", "removed", "moved", "resized", "unchanged", "reappeared", "restored")}
    def to_dict(self):
        return {"frame_seq": int(self.frame_seq), "geometry_version": int(self.geometry_version),
            "geometry_reset": bool(self.geometry_reset), "counts": self.counts(),
            **{k: getattr(self, k) for k in ("added", "removed", "moved", "resized", "unchanged", "reappeared", "restored")}}

@dataclass
class SpatialQueryResult:
    state: str; region: object = None; detail: str = ""
    def to_dict(self):
        return {"state": self.state, "detail": self.detail,
                "region": self.region.to_dict() if isinstance(self.region, Region) else self.region}

class SpatialModel:
    """The persistent layout graph + region memory."""
    def __init__(self, config=None, journal=None, session_id=""):
        self.cfg = SpatialConfig.from_config(config); self.journal = journal
        self.session_id = str(session_id or ""); self.regions = {}
        self.geometry_version = None; self.last_frame_seq = 0
        self.coverage = set(); self.extensions = {}; self.pose_spaces = {}
        self._restored_ids = set(); self._session_counted = set()
    # -- internals --
    def _log(self, kind, detail):
        if self.journal is not None:
            try: self.journal.log(kind, detail)
            except Exception: pass
    def _evict_if_needed(self):
        while len(self.regions) > max(1, int(self.cfg.max_regions)):
            victim = min(self.regions.values(), key=lambda r: (r.last_seen_frame, r.first_seen_frame, r.region_id))
            del self.regions[victim.region_id]
            self._log("spatial_region_evicted", f"region={victim.region_id} name={victim.name!r}")
    def _recompute_graph(self):
        present = [r for r in self.regions.values() if r.present and r.pose is None]
        for r in present:
            best = None
            for other in present:
                if other is r: continue
                if bounds_contains(other.bounds, r.bounds) and other.bounds != r.bounds:
                    if best is None or bounds_area(other.bounds) < bounds_area(best.bounds): best = other
            r.container_id = best.region_id if best else ""
            rel = {}
            for other in present:
                if other is r: continue
                rr = relations_between(r.bounds, other.bounds)
                if rr: rel[other.region_id] = rr
            r.relations = rel
    # -- core update: change computed against the model --
    def update(self, elements, frame_seq=0, geometry_version=0, app="", window="", session_id=""):
        cs = ChangeSet(frame_seq=int(frame_seq), geometry_version=int(geometry_version))
        if not self.cfg.enabled:
            self._log("spatial_update_disabled", f"frame={frame_seq}"); return cs
        if session_id and str(session_id) != self.session_id:
            self.session_id = str(session_id); self._session_counted = set()
        geometry_reset = (self.geometry_version is not None and int(geometry_version) != int(self.geometry_version))
        cs.geometry_reset = bool(geometry_reset)
        if geometry_reset:
            self._log("spatial_geometry_reset", f"from={self.geometry_version} to={geometry_version} frame={frame_seq}")
        self.geometry_version = int(geometry_version); self.last_frame_seq = int(frame_seq)
        self.coverage.add((str(app), str(window)))
        snap = TargetSnapshot(elements=[dict(e) for e in (elements or [])], app=str(app), window=str(window), frame_seq=int(frame_seq))
        seen_ids = set()
        for element in snap.elements:
            fp = fingerprint_of(element, app=str(app), window=str(window), ordinal=snap.ordinal_for(element))
            identity = fp.identity(); rid = region_id_for(identity)
            seen_ids.add(rid); bounds = _norm_bounds(element.get("bounds"))
            region = self.regions.get(rid)
            if region is None:
                region = Region(region_id=rid, app=fp.app, window=fp.window, role=fp.role, name=fp.name,
                    parents=tuple(fp.parents), ordinal=int(fp.ordinal), bounds=bounds,
                    frame_seq=int(frame_seq), geometry_version=int(geometry_version),
                    first_seen_frame=int(frame_seq), last_seen_frame=int(frame_seq), seen_count=1,
                    bounds_history=[bounds])
                self.regions[rid] = region; cs.added.append(region.to_dict()); continue
            was_restored = rid in self._restored_ids
            was_present = region.present; old_bounds = region.bounds
            if self.session_id and rid not in self._session_counted:
                self._session_counted.add(rid)
                if was_restored: region.sessions_seen = int(region.sessions_seen) + 1
            region.bounds = bounds; region.frame_seq = int(frame_seq); region.geometry_version = int(geometry_version)
            region.last_seen_frame = int(frame_seq); region.seen_count += 1; region.missed = 0; region.present = True
            if bounds not in region.bounds_history:
                region.bounds_history = (region.bounds_history + [bounds])[-max(1, int(self.cfg.history_per_region)):]
            entry = region.to_dict()
            if was_restored:
                self._restored_ids.discard(rid); cs.restored.append(entry)
            elif not was_present:
                cs.reappeared.append(entry)
            elif geometry_reset:
                cs.unchanged.append(entry)  # re-baselined: bounds incomparable, no move claimed
            else:
                oc, nc = centre(old_bounds), centre(bounds)
                moved = max(abs(nc[0] - oc[0]), abs(nc[1] - oc[1])) >= float(self.cfg.move_threshold_px) and (old_bounds[2], old_bounds[3]) == (bounds[2], bounds[3])
                resized = (old_bounds[2], old_bounds[3]) != (bounds[2], bounds[3])
                if resized:
                    e = region.to_dict(); e["from_bounds"] = [int(v) for v in old_bounds]; e["to_bounds"] = [int(v) for v in bounds]; cs.resized.append(e)
                elif moved:
                    e = region.to_dict(); e["from_bounds"] = [int(v) for v in old_bounds]; e["to_bounds"] = [int(v) for v in bounds]; cs.moved.append(e)
                else:
                    cs.unchanged.append(entry)
        for region in list(self.regions.values()):
            if region.pose is not None or not region.present: continue
            if (region.app, region.window) != (str(app), str(window)): continue
            if region.region_id in seen_ids: continue
            region.missed += 1
            if region.missed > int(self.cfg.miss_tolerance):
                region.present = False; cs.removed.append(region.to_dict())
                self._log("spatial_region_removed", f"region={region.region_id} name={region.name!r} missed={region.missed}")
                del self.regions[region.region_id]
        self._evict_if_needed(); self._recompute_graph()
        self._log("spatial_update", f"frame={frame_seq} geom={geometry_version} counts={cs.counts()}")
        return cs
    # -- queries (four-state) --
    def query(self, name="", role="", app="", window="", geometry_version=None, expected_bounds=None):
        if not self.cfg.enabled: return SpatialQueryResult(UNKNOWN, None, "spatial model disabled in config")
        if geometry_version is not None and self.geometry_version is not None and int(geometry_version) != int(self.geometry_version):
            return SpatialQueryResult(UNKNOWN, None, "query geometry differs from the model's geometry - bounds incomparable")
        if not self.coverage: return SpatialQueryResult(UNKNOWN, None, "no frame has been modelled yet - no coverage")
        matches = [r for r in self.regions.values() if r.pose is None and r.present
                   and (not name or r.name == str(name)) and (not role or r.role == str(role))
                   and (not app or r.app == str(app)) and (not window or r.window == str(window))]
        if matches:
            region = matches[0]
            if expected_bounds is not None and _norm_bounds(expected_bounds) != region.bounds:
                return SpatialQueryResult(FAIL, region, "region present but its bounds contradict the expected bounds")
            return SpatialQueryResult(PASS, region, "region present and current in the model")
        if (str(app), str(window)) in self.coverage or not app and not window:
            return SpatialQueryResult(ABSENT, None, "model has coverage and the region is not in it")
        return SpatialQueryResult(UNKNOWN, None, "no coverage of that app/window yet")
    def region(self, region_id): return self.regions.get(str(region_id))
    def current_regions(self, app="", window=""):
        return [r for r in self.regions.values() if r.present and (not app or r.app == str(app)) and (not window or r.window == str(window))]
    def relations_of(self, region_id):
        r = self.regions.get(str(region_id)); return dict(r.relations) if r else {}
    def container_of(self, region_id):
        r = self.regions.get(str(region_id))
        return self.regions.get(r.container_id) if r and r.container_id else None
    def children_of(self, region_id):
        return [r for r in self.regions.values() if r.present and r.container_id == str(region_id)]
    # -- targeting seam (SF-016) --
    def snapshot(self, app="", window=""):
        els = [{"id": r.region_id, "role": r.role, "name": r.name, "bounds": [int(v) for v in r.bounds],
                "parents": list(r.parents), "app": r.app, "window": r.window}
               for r in self.current_regions(app, window) if r.pose is None]
        return TargetSnapshot(elements=els, app=str(app), window=str(window), table_id=f"spatial:{self.last_frame_seq}", frame_seq=int(self.last_frame_seq))
    def capture_ref(self, region_id, expected=""):
        snap = self.snapshot(); 
        for e in snap.elements:
            if e["id"] == str(region_id): return ElementRef.capture(snap, e, expected=expected)
        return None
    # -- persistence across sessions --
    def to_store(self):
        return {"version": STORE_VERSION, "geometry_version": self.geometry_version,
            "last_frame_seq": int(self.last_frame_seq), "coverage": sorted(list(c) for c in self.coverage),
            "regions": [r.to_dict() for r in self.regions.values()]}
    def save(self, path=None):
        target = str(path or self.cfg.store_location or "")
        if not target: return ""
        data = json.dumps(self.to_store(), sort_keys=True)
        directory = os.path.dirname(os.path.abspath(target)); os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".spatial-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as fh: fh.write(data); fh.flush(); os.fsync(fh.fileno())
            os.replace(tmp, target)
        except Exception:
            try: os.unlink(tmp)
            except OSError: pass
            raise
        self._log("spatial_saved", f"path={target} regions={len(self.regions)}"); return target
    def load(self, path=None):
        source = str(path or self.cfg.store_location or "")
        if not source or not os.path.isfile(source): return False
        with open(source) as fh: data = json.load(fh)
        if int(data.get("version", 0)) != STORE_VERSION:
            raise ValueError(f"unsupported spatial store version: {data.get('version')!r}")
        self.regions = {}; self._restored_ids = set()
        for d in data.get("regions", []):
            r = Region.from_dict(d); self.regions[r.region_id] = r; self._restored_ids.add(r.region_id)
        self.geometry_version = data.get("geometry_version"); self.last_frame_seq = int(data.get("last_frame_seq", 0))
        self.coverage = {tuple(c) for c in data.get("coverage", [])}
        self._recompute_graph(); self._log("spatial_loaded", f"path={source} regions={len(self.regions)}"); return True
    @classmethod
    def from_config(cls, config=None, journal=None, session_id=""):
        model = cls(config=config, journal=journal, session_id=session_id)
        if model.cfg.store_location: model.load()
        return model
    # -- extension hooks --
    def register_extension(self, extension):
        name = str(getattr(extension, "name", "") or "")
        if not name: raise ValueError("spatial extension must carry a name")
        self.extensions[name] = extension; return extension
    def register_pose_space(self, name, extension=None):
        hook = extension or VRPoseSpaceHook(name=str(name))
        self.pose_spaces[str(name)] = hook; self.register_extension(hook); return hook

def pose_relations(a_pos, b_pos):
    """3-D relations of point a TO point b (metres, SF-051 room space:
    x right, y up, z back - so smaller z is further in front)."""
    dx, dy, dz = float(b_pos[0]) - float(a_pos[0]), float(b_pos[1]) - float(a_pos[1]), float(b_pos[2]) - float(a_pos[2])
    out = {"distance_m": round(math.sqrt(dx * dx + dy * dy + dz * dz), 4)}
    if dx > 0.01: out["horizontal"] = "right"
    elif dx < -0.01: out["horizontal"] = "left"
    else: out["horizontal"] = "aligned"
    if dy > 0.01: out["vertical"] = "above"
    elif dy < -0.01: out["vertical"] = "below"
    else: out["vertical"] = "level"
    if dz < -0.01: out["depth"] = "in_front"
    elif dz > 0.01: out["depth"] = "behind"
    else: out["depth"] = "level"
    return out

class VRPoseSpaceHook:
    """Extension hook for SF-051's pose space. Duck-typed: an observation
    is a mapping {device, position, rotation} or any object carrying
    .position/.rotation (the SF-051 Pose shape). This class never imports
    the VR pack; the core spatial model runs whole without it."""
    name = "vr-pose-space"
    def __init__(self, model=None, name="vr-pose-space"):
        self.name = str(name); self.model = model; self.nodes = {}
    def attach(self, model): self.model = model; model.register_pose_space(self.name, self); return self
    def observe(self, device, pose, frame_seq=0):
        if isinstance(pose, dict): position, rotation = pose.get("position"), pose.get("rotation")
        else: position, rotation = getattr(pose, "position", None), getattr(pose, "rotation", None)
        if position is None or len(list(position)) != 3: raise ValueError("pose observation needs a 3-component position")
        pos = tuple(float(v) for v in position); rot = tuple(float(v) for v in rotation) if rotation else (1.0, 0.0, 0.0, 0.0)
        node = {"device": str(device), "space": self.name, "position": [round(v, 6) for v in pos],
                "rotation": [round(v, 6) for v in rot], "frame_seq": int(frame_seq)}
        self.nodes[str(device)] = node
        if self.model is not None:
            rid = "pose_" + hashlib.sha256(f"{self.name}:{device}".encode()).hexdigest()[:16]
            region = self.model.regions.get(rid)
            if region is None:
                region = Region(region_id=rid, app=self.name, window="", role="pose-node", name=str(device),
                    first_seen_frame=int(frame_seq), last_seen_frame=int(frame_seq), seen_count=1)
                self.model.regions[rid] = region
            region.pose = dict(node); region.present = True; region.last_seen_frame = int(frame_seq); region.seen_count += 1
            node["region_id"] = rid
        return dict(node)
    def relations(self, device_a, device_b):
        a, b = self.nodes.get(str(device_a)), self.nodes.get(str(device_b))
        if a is None or b is None: return {"state": UNKNOWN, "detail": "pose node not observed"}
        return {"state": PASS, **pose_relations(a["position"], b["position"])}
    def distance_m(self, device_a, device_b):
        rel = self.relations(device_a, device_b)
        return rel.get("distance_m")
