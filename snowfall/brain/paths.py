"""Path understanding (SF-085). Clean-room, original code.
Claim C-216 (docs/ROADMAP.md, Wave 10).
Paths are FIRST-CLASS THINGS, not polylines an agent happens to walk:
- SHAPE AND COST ARE MEASURED: length, displacement, straightness
  (displacement / length), segment lengths, turn count and total
  turning are computed from the real waypoints (is_measurement=True);
  cost is length plus the configured turn penalty times total
  turning - a supplied cost is never taken on trust.
- BRANCHES ARE PART OF THE PATH: a branch leaves the main chain at
  one waypoint and rejoins at a later one, carrying its own measured
  shape and cost; branches are named, never flattened away.
- FOLLOWING IS TRACKED: follow() projects a real position onto the
  path, reporting progress along it and deviation from it. Leaving
  the path past the configured divergence distance is a named
  DIVERGENCE event; coming back within the rejoin distance is a
  named REJOIN - neither is absorbed silently, and a follower that
  has not diverged cannot 'rejoin'.
- BLOCKAGES ARE NAMED AND RE-PLANNED OPENLY: mark_blocked() names
  the blocked edge and its reason. replan() runs Dijkstra over the
  path graph (main chain minus blocked edges, branches, and any
  supplied extra edges) and, when a different route exists, returns
  a NEW path object - the original is never silently edited. When
  no route exists the result is NO_ROUTE with the blockages named.
- RECORDED INTO THE ATLAS: record_to_atlas() writes the path's
  measured summary into an SF-072 Atlas entry as a learned claim
  with evidence, and reports proven only on read-back. With no
  Atlas, or a write that does not read back, recording is REFUSED
  honestly - never reported as done.
- HONEST LIMITS: no live seat or live frame stream was driven;
  paths run over supplied waypoints and positions -
  live_proven=False in every result and in state().
"""
from __future__ import annotations
import heapq, math
from dataclasses import dataclass, field as dc_field

MECHANISM = "paths"

class PathRefused(Exception):
    """A path operation refused by discipline, naming why."""

@dataclass
class PathsConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_paths: int = 256
    max_waypoints: int = 10000; divergence_distance: float = 10.0
    rejoin_distance: float = 5.0; turn_penalty: float = 1.0
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, PathsConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "paths_enabled", True)),
            require_proof=bool(getattr(cfg, "paths_require_proof", True)),
            min_confidence=float(getattr(cfg, "paths_min_confidence", 0.5)),
            max_paths=int(getattr(cfg, "paths_max_paths", 256)),
            max_waypoints=int(getattr(cfg, "paths_max_waypoints", 10000)),
            divergence_distance=float(getattr(cfg, "paths_divergence_distance", 10.0)),
            rejoin_distance=float(getattr(cfg, "paths_rejoin_distance", 5.0)),
            turn_penalty=float(getattr(cfg, "paths_turn_penalty", 1.0)))

def _seg_len(a, b): return math.hypot(b[0] - a[0], b[1] - a[1])
def _poly_len(pts): return sum(_seg_len(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
def _turns(pts):
    total = 0.0; count = 0
    for i in range(1, len(pts) - 1):
        v1 = (pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
        v2 = (pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        if math.hypot(*v1) == 0 or math.hypot(*v2) == 0: continue
        ang = math.atan2(v1[0] * v2[1] - v1[1] * v2[0], v1[0] * v2[0] + v1[1] * v2[1])
        if abs(ang) > 1e-9: count += 1
        total += abs(ang)
    return count, total

@dataclass
class Path:
    path_id: int = 0; name: str = ""
    waypoints: list = dc_field(default_factory=list)  # [(x, y), ...]
    branches: dict = dc_field(default_factory=dict)  # branch_id -> {"from": i, "to": j, "waypoints": [...]}
    blocked: dict = dc_field(default_factory=dict)  # edge_index -> reason
    extra_edges: list = dc_field(default_factory=list)  # [(i, j)]
    derived_from: int = 0; events: list = dc_field(default_factory=list)

class PathEngine:
    """Creates, measures, follows, re-plans and records paths."""
    def __init__(self, config=None):
        self.config = PathsConfig.from_config(config)
        self.paths = {}; self._next_id = 1; self.events = []
        self._follow = {}  # path_id -> {"diverged": bool, "divergences": int, "rejoins": int}
    def _require(self):
        if not self.config.enabled: raise PathRefused("path understanding is disabled by configuration")
    def _log(self, event, **kw): self.events.append({"event": event, **kw})
    def _get(self, path_id):
        p = self.paths.get(int(path_id))
        if p is None: raise PathRefused(f"unknown path {path_id!r}")
        return p
    # ---- creation & measurement ----
    def create_path(self, name, waypoints, branches=None, extra_edges=None):
        self._require()
        pts = [(float(x), float(y)) for x, y in (waypoints or [])]
        if len(pts) < 2: raise PathRefused("a path needs at least two waypoints")
        if len(pts) > int(self.config.max_waypoints): raise PathRefused("waypoint count exceeds configured max_waypoints")
        if len(self.paths) >= int(self.config.max_paths): raise PathRefused("path count exceeds configured max_paths")
        br = {}
        for bid, b in dict(branches or {}).items():
            i, j = int(b["from"]), int(b["to"])
            if not (0 <= i < j < len(pts)): raise PathRefused(f"branch {bid!r} must leave and rejoin inside the path, from < to")
            bw = [(float(x), float(y)) for x, y in b.get("waypoints", [])]
            br[str(bid)] = {"from": i, "to": j, "waypoints": bw}
        ee = []
        for (i, j) in (extra_edges or []):
            i, j = int(i), int(j)
            if not (0 <= i < len(pts) and 0 <= j < len(pts)) or i == j: raise PathRefused(f"extra edge {(i, j)!r} outside the path")
            ee.append((i, j))
        p = Path(path_id=self._next_id, name=str(name or ""), waypoints=pts, branches=br, extra_edges=ee)
        self._next_id += 1; self.paths[p.path_id] = p
        self._follow[p.path_id] = {"diverged": False, "divergences": 0, "rejoins": 0}
        self._log("path_created", path_id=p.path_id, name=p.name)
        return self.describe(p.path_id)
    def shape(self, pts):
        length = _poly_len(pts); disp = _seg_len(pts[0], pts[-1]) if len(pts) >= 2 else 0.0
        tc, tt = _turns(pts)
        xs = [q[0] for q in pts]; ys = [q[1] for q in pts]
        return {"waypoints": len(pts), "length": round(length, 6), "displacement": round(disp, 6),
            "straightness": round(disp / length, 6) if length > 0 else 1.0,
            "segment_lengths": [round(_seg_len(pts[i], pts[i + 1]), 6) for i in range(len(pts) - 1)],
            "turn_count": tc, "total_turn_rad": round(tt, 6),
            "bbox": [min(xs), min(ys), max(xs), max(ys)], "is_measurement": True, "live_proven": False}
    def cost_of(self, pts):
        s = self.shape(pts)
        return round(s["length"] + float(self.config.turn_penalty) * s["total_turn_rad"], 6)
    def describe(self, path_id):
        self._require(); p = self._get(path_id); s = self.shape(p.waypoints)
        branches = {}
        for bid, b in p.branches.items():
            full = [p.waypoints[b["from"]]] + list(b["waypoints"]) + [p.waypoints[b["to"]]]
            branches[bid] = {"from": b["from"], "to": b["to"], "shape": self.shape(full), "cost": self.cost_of(full)}
        return {"path_id": p.path_id, "name": p.name, "waypoints": [list(q) for q in p.waypoints],
            "shape": s, "cost": self.cost_of(p.waypoints), "branches": branches,
            "blocked": {str(k): v for k, v in p.blocked.items()}, "derived_from": p.derived_from,
            "live_proven": False}
    # ---- following, divergence, rejoin ----
    def follow(self, path_id, x, y):
        self._require(); p = self._get(path_id); x, y = float(x), float(y)
        best = None; travelled = 0.0; along = 0.0
        for i in range(len(p.waypoints) - 1):
            a, b = p.waypoints[i], p.waypoints[i + 1]
            vx, vy = b[0] - a[0], b[1] - a[1]; L2 = vx * vx + vy * vy; seg = math.sqrt(L2)
            t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x - a[0]) * vx + (y - a[1]) * vy) / L2))
            px, py = a[0] + t * vx, a[1] + t * vy; d = math.hypot(x - px, y - py)
            if best is None or d < best[0]: best = (d, i, t); along = travelled + t * seg
            travelled += seg
        total = travelled; dev = best[0]; st = self._follow[p.path_id]; events = []
        if not st["diverged"] and dev > float(self.config.divergence_distance):
            st["diverged"] = True; st["divergences"] += 1
            ev = {"type": "divergence", "path_id": p.path_id, "deviation": round(dev, 6), "segment": best[1]}
            p.events.append(ev); events.append(ev); self._log("divergence", **ev)
        elif st["diverged"] and dev <= float(self.config.rejoin_distance):
            st["diverged"] = False; st["rejoins"] += 1
            ev = {"type": "rejoin", "path_id": p.path_id, "deviation": round(dev, 6), "segment": best[1]}
            p.events.append(ev); events.append(ev); self._log("rejoin", **ev)
        status = "DIVERGED" if st["diverged"] else "ON_PATH"
        return {"path_id": p.path_id, "status": status, "deviation": round(dev, 6),
            "segment": best[1], "progress": round(along, 6),
            "progress_fraction": round(along / total, 6) if total > 0 else 0.0,
            "total_length": round(total, 6), "events": events,
            "divergences": st["divergences"], "rejoins": st["rejoins"], "live_proven": False}
    # ---- blockages & re-planning ----
    def mark_blocked(self, path_id, edge_index, reason):
        self._require(); p = self._get(path_id); i = int(edge_index)
        if not (0 <= i < len(p.waypoints) - 1): raise PathRefused(f"edge {edge_index!r} outside the path")
        if not str(reason or "").strip(): raise PathRefused("a blockage needs a named reason - unnamed blockages are refused")
        p.blocked[i] = str(reason)
        ev = {"type": "blocked", "path_id": p.path_id, "edge": i, "reason": str(reason)}
        p.events.append(ev); self._log("blocked", **ev); return self.describe(p.path_id)
    def clear_blockage(self, path_id, edge_index):
        self._require(); p = self._get(path_id); i = int(edge_index)
        if i not in p.blocked: raise PathRefused(f"edge {edge_index!r} is not blocked")
        del p.blocked[i]; self._log("blockage_cleared", path_id=p.path_id, edge=i)
        return self.describe(p.path_id)
    def _graph(self, p):
        adj = {i: [] for i in range(len(p.waypoints))}
        def add(i, j, pts):
            adj[i].append((j, self.cost_of(pts), pts)); adj[j].append((i, self.cost_of(pts), list(reversed(pts))))
        for i in range(len(p.waypoints) - 1):
            if i not in p.blocked: add(i, i + 1, [p.waypoints[i], p.waypoints[i + 1]])
        for bid, b in p.branches.items():
            full = [p.waypoints[b["from"]]] + list(b["waypoints"]) + [p.waypoints[b["to"]]]
            add(b["from"], b["to"], full)
        for (i, j) in p.extra_edges: add(i, j, [p.waypoints[i], p.waypoints[j]])
        return adj
    def replan(self, path_id, start=0, goal=None):
        """Dijkstra over the path graph. A different route becomes a
        NEW path; the original is never silently edited."""
        self._require(); p = self._get(path_id)
        start = int(start); goal = len(p.waypoints) - 1 if goal is None else int(goal)
        if not (0 <= start < len(p.waypoints)) or not (0 <= goal < len(p.waypoints)):
            raise PathRefused("replan start/goal outside the path")
        adj = self._graph(p); dist = {start: 0.0}; prev = {}; seen = set(); pq = [(0.0, start)]
        while pq:
            d, u = heapq.heappop(pq)
            if u in seen: continue
            seen.add(u)
            if u == goal: break
            for (v, c, pts) in adj.get(u, []):
                nd = d + c
                if v not in dist or nd < dist[v] - 1e-12: dist[v] = nd; prev[v] = (u, pts); heapq.heappush(pq, (nd, v))
        blocked_named = {str(k): v for k, v in p.blocked.items()}
        if goal not in dist:
            self._log("replan_no_route", path_id=p.path_id, blocked=blocked_named)
            return {"path_id": p.path_id, "status": "NO_ROUTE", "new_path_id": None,
                "reason": "no route avoids the named blockages", "blocked": blocked_named, "live_proven": False}
        # rebuild waypoint chain
        chain = []; node = goal; hops = []
        while node != start:
            u, pts = prev[node]; hops.append(pts if pts[0] == p.waypoints[u] or True else pts); chain.append((u, node, pts)); node = u
        chain.reverse(); new_pts = []
        for (u, v, pts) in chain:
            seg = list(pts)
            # orient segment from u to v
            if seg[0] != p.waypoints[u]: seg = list(reversed(seg))
            if not new_pts: new_pts.extend(seg)
            else: new_pts.extend(seg[1:])
        same = [list(q) for q in new_pts] == [list(q) for q in p.waypoints[start:goal + 1]] if start == 0 and goal == len(p.waypoints) - 1 else False
        if same and not p.blocked:
            return {"path_id": p.path_id, "status": "UNCHANGED", "new_path_id": p.path_id,
                "reason": "no blockage: the original path is already the cheapest route", "cost": round(dist[goal], 6), "live_proven": False}
        created = self.create_path(f"{p.name or 'path'} (replanned)", new_pts)
        np_ = self.paths[created["path_id"]]; np_.derived_from = p.path_id
        ev = {"type": "replanned", "from_path": p.path_id, "new_path": np_.path_id, "blocked": blocked_named, "cost": round(dist[goal], 6)}
        np_.events.append(ev); p.events.append(ev); self._log("replanned", **ev)
        return {"path_id": p.path_id, "status": "REPLANNED", "new_path_id": np_.path_id,
            "reason": "new plan stated as a new path; the original was not edited", "blocked": blocked_named,
            "cost": round(dist[goal], 6), "waypoints": created["waypoints"], "live_proven": False}
    # ---- Atlas recording ----
    def record_to_atlas(self, atlas, app_id, path_id, evidence):
        self._require(); p = self._get(path_id)
        if atlas is None: raise PathRefused("no Atlas supplied - recording refused honestly, not faked")
        if not str(evidence or "").strip(): raise PathRefused("Atlas recording is a claim with evidence - evidence is required")
        if not str(app_id or "").strip(): raise PathRefused("Atlas recording needs an app_id")
        d = self.describe(path_id); s = d["shape"]
        summary = (f"path:{p.name or p.path_id} len={s['length']} cost={d['cost']} turns={s['turn_count']} "
                   f"straightness={s['straightness']} branches={sorted(p.branches)} blocked={sorted(p.blocked)}")
        try:
            atlas.learn(str(app_id), str(evidence), patterns=[summary], workflows=[f"path:{p.path_id}:{p.name or 'unnamed'}"])
            entry = atlas.get(str(app_id))
        except Exception as ex:
            raise PathRefused(f"Atlas recording failed and is refused honestly: {ex}")
        if summary not in list(entry.patterns):
            raise PathRefused("Atlas write did not read back - recording not proven")
        self._log("recorded_to_atlas", path_id=p.path_id, app_id=str(app_id))
        return {"path_id": p.path_id, "app_id": str(app_id), "status": "PASS", "summary": summary, "proven": True, "live_proven": False}
    # ---- proof & state ----
    def prove_paths(self):
        self._require(); gaps = []
        e = PathEngine(PathsConfig(divergence_distance=10.0, rejoin_distance=5.0))
        d = e.create_path("straight", [(0, 0), (30, 0), (60, 0)])
        if abs(d["shape"]["length"] - 60.0) > 1e-6 or d["shape"]["straightness"] != 1.0: gaps.append(f"straight shape off: {d['shape']}")
        d2 = e.create_path("ell", [(0, 0), (10, 0), (10, 10)], branches={"shortcut": {"from": 0, "to": 2, "waypoints": [(7, 7)]}})
        if d2["shape"]["turn_count"] != 1: gaps.append("L path turn count not 1")
        if "shortcut" not in d2["branches"]: gaps.append("branch missing from description")
        f = e.follow(d["path_id"], 30.0, 3.0)
        if f["status"] != "ON_PATH" or abs(f["progress"] - 30.0) > 1e-6: gaps.append(f"follow off: {f}")
        f = e.follow(d["path_id"], 30.0, 50.0)
        if f["status"] != "DIVERGED": gaps.append("divergence not named")
        f = e.follow(d["path_id"], 30.0, 1.0)
        if f["status"] != "ON_PATH" or f["rejoins"] != 1: gaps.append("rejoin not named")
        e.mark_blocked(d2["path_id"], 0, "proof blockage")
        r = e.replan(d2["path_id"])
        if r["status"] != "REPLANNED" or r["new_path_id"] == d2["path_id"]: gaps.append(f"blockage replan failed: {r}")
        if e.paths[d2["path_id"]].waypoints != [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]: gaps.append("original path was edited by replan")
        if self.config.require_proof and gaps: raise PathRefused(f"paths proof has named GAPs: {gaps}")
        self._log("paths_proved", gaps=gaps)
        return {"status": "PASS" if not gaps else "GAP", "gaps": gaps, "live_proven": False}
    def state(self):
        return {"mechanism": MECHANISM, "path_count": len(self.paths),
            "paths": sorted(self.paths), "blocked_edges": {str(k): sorted(v.blocked) for k, v in self.paths.items() if v.blocked},
            "divergences": sum(v["divergences"] for v in self._follow.values()),
            "rejoins": sum(v["rejoins"] for v in self._follow.values()), "live_proven": False}
