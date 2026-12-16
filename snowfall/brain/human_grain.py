"""The human grain: seeded, bounded motion variation (SF-076).
Clean-room, original code. Claim C-207 (docs/ROADMAP.md,
docs/LEARNING-DESIGN.md Wave 10 Addendum IV).
- HUMAN MOVEMENT IS NOT OPTIMAL MOVEMENT. It eases in and
  out, overshoots a breath and corrects, pauses where a mind
  would pause. This engine lays that grain over the shipped
  motor machinery - SF-068's minimum-jerk trajectories,
  SF-069's click dwell and wheel, workflow step timing -
  as SEEDED, BOUNDED variation in: path curvature, speed
  profile (move duration), micro-corrections along the path,
  overshoot-and-correct at the target, dwell before a click,
  typing rhythm, and the settle at the end of a scroll.
- SEEDED AND JOURNALED, SO REPRODUCIBLE AND AUDITABLE.
  Every draw comes from one random.Random seeded by the
  configured seed; the same seed and the same request give
  byte-identical variation, and every varied act is
  journaled with the seed and the parameters drawn - the
  grain is a named mechanism in the journal, like everything
  else SnowFall does. Reseeding is itself journaled.
- BOUNDED, ALWAYS. No draw can exceed its configured bound:
  curvature and durations vary only within their jitter
  fractions, micro-corrections within their pixel bound,
  overshoot within its bound and ALWAYS corrected - a
  grained trajectory still starts exactly at the start and
  ends exactly on the target, and a grained scroll still
  sums exactly to the ticks asked for. The grain varies the
  road, never the destination.
- IDENTITY HONESTY UNTOUCHED. The grain is naturalness of
  motion, openly an agent's motion: this module claims to be
  human NOWHERE, carries claims_human=False and
  defeats_attestation=False in every state/report, and
  offers no attestation-defeating function at all. It moves
  like a hand; it does not claim to be one (Addendum IV).
- GRAIN OFF IS EXACT. With grain disabled the engine is a
  passthrough: the unvaried SF-068 plan, the unvaried dwell,
  the unvaried intervals - journaled as a passthrough, so an
  ungrain run is auditable too.
- HONEST LIMITS: trajectories are SF-068's fixture-space
  plans; no live seat, pointer or keyboard was driven,
  live_proven=False in every result.
"""
from __future__ import annotations
import math, random
from dataclasses import dataclass, field as dc_field
from snowfall.client.mouse import plan_trajectory

MECHANISM = "human_grain"

class GrainRefused(Exception):
    """A grain operation refused by discipline (fail closed)."""

@dataclass
class GrainConfig:
    enabled: bool = True; seed: int = 0
    curvature_jitter: float = 0.35; speed_jitter: float = 0.15
    micro_correction_px: float = 2.5; overshoot_px: float = 3.0
    dwell_jitter: float = 0.4; typing_jitter: float = 0.45; scroll_jitter: float = 0.3
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, GrainConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "grain_enabled", True)),
            seed=int(getattr(cfg, "grain_seed", 0)),
            curvature_jitter=float(getattr(cfg, "grain_curvature_jitter", 0.35)),
            speed_jitter=float(getattr(cfg, "grain_speed_jitter", 0.15)),
            micro_correction_px=float(getattr(cfg, "grain_micro_correction_px", 2.5)),
            overshoot_px=float(getattr(cfg, "grain_overshoot_px", 3.0)),
            dwell_jitter=float(getattr(cfg, "grain_dwell_jitter", 0.4)),
            typing_jitter=float(getattr(cfg, "grain_typing_jitter", 0.45)),
            scroll_jitter=float(getattr(cfg, "grain_scroll_jitter", 0.3)))

@dataclass
class GrainTrajectory:
    points: tuple = (); duration_ms: float = 0.0; step_ms: float = 0.0
    curvature: float = 0.0; overshoot_px: float = 0.0; micro_corrections: int = 0
    seed: int = 0; grained: bool = False; live_proven: bool = False
    def to_dict(self):
        return {"points": [list(p) for p in self.points], "duration_ms": float(self.duration_ms),
            "step_ms": float(self.step_ms), "curvature": float(self.curvature),
            "overshoot_px": float(self.overshoot_px), "micro_corrections": int(self.micro_corrections),
            "seed": int(self.seed), "grained": bool(self.grained), "mechanism": MECHANISM, "live_proven": False}

class GrainEngine:
    """Seeded, bounded, journaled variation over motor acts."""
    def __init__(self, config=None, journal=None):
        self.config = GrainConfig.from_config(config)
        self.journal = journal; self.log = []
        self.seed = int(self.config.seed)
        self._rng = random.Random(self.seed)
        self._record("grain_init", {"seed": self.seed, "enabled": bool(self.config.enabled)})
    def _record(self, kind, detail):
        entry = {"kind": kind, "mechanism": MECHANISM, "seed": int(self.seed), "detail": detail}
        self.log.append(entry)
        if self.journal is not None:
            try: self.journal.log(kind, str(detail))
            except TypeError:
                try: self.journal.log(kind, str(detail), "")
                except Exception: pass
            except Exception: pass
        return entry
    def reseed(self, seed):
        self.seed = int(seed); self._rng = random.Random(self.seed)
        self._record("grain_reseed", {"seed": self.seed})
    def _u(self, lo, hi): return self._rng.uniform(float(lo), float(hi))
    # -- trajectories over SF-068 --
    def vary_trajectory(self, start, target, duration_ms, step_ms, base_curvature=0.08):
        sx, sy = float(start[0]), float(start[1]); tx, ty = float(target[0]), float(target[1])
        if not self.config.enabled:
            points, step = plan_trajectory((sx, sy), (tx, ty), duration_ms, step_ms, curvature=base_curvature)
            self._record("grain_passthrough", {"act": "trajectory", "points": len(points)})
            return GrainTrajectory(points, float(duration_ms), float(step), float(base_curvature), 0.0, 0, self.seed, False)
        cj = float(self.config.curvature_jitter); sj = float(self.config.speed_jitter)
        curvature = float(base_curvature) * self._u(1.0 - cj, 1.0 + cj)
        duration = float(duration_ms) * self._u(1.0 - sj, 1.0 + sj)
        points, step = plan_trajectory((sx, sy), (tx, ty), duration, step_ms, curvature=curvature)
        dist = math.hypot(tx - sx, ty - sy)
        pts = [list(p) for p in points]; micro = 0
        if dist > 0.0 and len(pts) > 2 and float(self.config.micro_correction_px) > 0.0:
            ux, uy = (tx - sx) / dist, (ty - sy) / dist; px, py = -uy, ux
            n = len(pts) - 1
            for i in range(1, n):
                t = i / n; env = math.sin(math.pi * t)
                off = self._u(-1.0, 1.0) * float(self.config.micro_correction_px) * env
                if abs(off) > 0.01: micro += 1
                pts[i][0] += px * off; pts[i][1] += py * off
        overshoot = 0.0
        if dist >= 10.0 and float(self.config.overshoot_px) > 0.0:
            overshoot = self._u(0.0, float(self.config.overshoot_px))
            if overshoot >= 0.5:
                ux, uy = (tx - sx) / dist, (ty - sy) / dist
                pts.insert(len(pts) - 1, [tx + ux * overshoot, ty + uy * overshoot])
            else: overshoot = 0.0
        pts[0] = [sx, sy]; pts[-1] = [tx, ty]
        out = tuple(tuple(p) for p in pts)
        self._record("grain_trajectory", {"curvature": round(curvature, 6), "duration_ms": round(duration, 3),
            "overshoot_px": round(overshoot, 3), "micro_corrections": micro, "points": len(out)})
        return GrainTrajectory(out, duration, float(step), curvature, overshoot, micro, self.seed, True)
    # -- timing grain: dwell, typing, workflow steps --
    def dwell_ms(self, base_ms):
        base = float(base_ms)
        if not self.config.enabled:
            self._record("grain_passthrough", {"act": "dwell", "base_ms": base}); return base
        dj = float(self.config.dwell_jitter)
        varied = max(0.0, base * self._u(1.0 - dj, 1.0 + dj))
        self._record("grain_dwell", {"base_ms": base, "varied_ms": round(varied, 3)})
        return varied
    def typing_intervals(self, text, base_ms=90.0):
        base = float(base_ms); chars = list(str(text or ""))
        if not self.config.enabled:
            self._record("grain_passthrough", {"act": "typing", "chars": len(chars)})
            return tuple(base for _ in chars)
        tj = float(self.config.typing_jitter); out = []
        for _c in chars:
            v = base * self._u(1.0 - tj, 1.0 + tj)
            if self._rng.random() < 0.08: v *= self._u(1.5, 2.5)  # a mind-pause, still bounded
            out.append(round(min(v, base * 3.0), 3))
        self._record("grain_typing", {"chars": len(chars), "base_ms": base, "total_ms": round(sum(out), 3)})
        return tuple(out)
    def workflow_timing(self, base_dwells_ms):
        return tuple(self.dwell_ms(b) for b in (base_dwells_ms or ()))
    # -- scroll settle over SF-069's wheel --
    def scroll_settle(self, total_ticks):
        total = float(total_ticks)
        if not self.config.enabled or total == 0.0:
            self._record("grain_passthrough", {"act": "scroll", "total_ticks": total})
            return (total,)
        sj = float(self.config.scroll_jitter)
        first = total * (1.0 + self._u(-sj, sj))
        remainder = total - first
        second = remainder * 0.7; third = remainder - second
        seq = tuple(round(v, 6) for v in (first, second, third) if abs(v) > 1e-9)
        drift = total - sum(seq)
        if abs(drift) > 1e-9: seq = seq[:-1] + (round(seq[-1] + drift, 6),) if seq else (total,)
        self._record("grain_scroll", {"total_ticks": total, "steps": [float(v) for v in seq]})
        return seq
    # -- honesty + state --
    def identity(self):
        return {"mechanism": MECHANISM, "claims_human": False, "defeats_attestation": False,
            "description": "naturalness of motion, openly an agent's motion"}
    def journal_snapshot(self): return [dict(e) for e in self.log]
    def state(self):
        return {"enabled": bool(self.config.enabled), "seed": int(self.seed),
            "journal_entries": len(self.log), "identity": self.identity(), "live_proven": False}
