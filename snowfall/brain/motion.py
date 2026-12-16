"""Movement awareness and prediction (SF-084). Clean-room, original code.
Claim C-215 (docs/ROADMAP.md, Wave 10).
Moving things are perceived as TRACKS whose identity is held, whose
motion is ESTIMATED, and whose future is PREDICTED honestly:
- IDENTITY HELD: each observation is assigned to the existing track
  whose extrapolated position is nearest, inside the configured gate;
  outside every gate it starts a NEW track - it is never silently
  merged into a stranger. A supplied tag that conflicts with the
  geometrically matched track's established tag is recorded as a
  named IDENTITY SWITCH event; the track keeps its own identity and
  the conflict is reported, never absorbed quietly. Tracks unseen
  past the configured lost horizon are named LOST, never forgotten
  silently and never resurrected under a new observation's identity.
- ESTIMATION: velocity and acceleration are fitted (least squares,
  linear then quadratic in time) over the track's real observation
  history; the fit residual RMS is carried as evidence. Fewer than
  the configured minimum samples is INSUFFICIENT, named as such.
- PREDICTION: a prediction extrapolates position with the fitted
  velocity and acceleration and carries a STATED confidence (from
  sample count, fit residual and horizon) AND the track's MEASURED
  error so far: whenever an observation lands at a previously
  predicted time, the prediction's error is measured against the
  real position and folded into the track's error record.
- INTERCEPTION: an interception plan searches the prediction for
  the earliest moment a pursuer at a stated speed can be within the
  hit radius; grading is by HIT RATE over attempts whose aim and
  actual landing are both measured - a miss counts exactly like a
  hit, in the open.
- HONEST LIMITS: no live seat or live frame stream was driven;
  tracks run over supplied observations - live_proven=False in
  every result and in state().
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field as dc_field

MECHANISM = "motion"

class MotionRefused(Exception):
    """A motion operation refused by discipline, naming why."""

@dataclass
class MotionConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_tracks: int = 256
    max_history: int = 512; gate_distance: float = 50.0
    lost_after_s: float = 2.0; min_samples: int = 3
    max_horizon_s: float = 10.0
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, MotionConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "motion_enabled", True)),
            require_proof=bool(getattr(cfg, "motion_require_proof", True)),
            min_confidence=float(getattr(cfg, "motion_min_confidence", 0.5)),
            max_tracks=int(getattr(cfg, "motion_max_tracks", 256)),
            max_history=int(getattr(cfg, "motion_max_history", 512)),
            gate_distance=float(getattr(cfg, "motion_gate_distance", 50.0)),
            lost_after_s=float(getattr(cfg, "motion_lost_after_s", 2.0)),
            min_samples=int(getattr(cfg, "motion_min_samples", 3)),
            max_horizon_s=float(getattr(cfg, "motion_max_horizon_s", 10.0)))

def _fit_axis(ts, vs):
    """Least-squares fit of one axis. Returns (kind, coeffs, rms):
    linear coeffs (a, b) for a + b*t; quadratic (a, b, c) adds c*t^2."""
    n = len(ts)
    if n < 2: return ("none", (), float("inf"))
    t0 = ts[0]; xs = [t - t0 for t in ts]
    deg = 2 if n >= 4 and xs[-1] > 0 else 1
    # normal equations for polynomial of degree deg
    m = deg + 1
    A = [[sum(x ** (i + j) for x in xs) for j in range(m)] for i in range(m)]
    B = [sum(v * (x ** i) for x, v in zip(xs, vs)) for i in range(m)]
    # gaussian elimination with partial pivoting
    for col in range(m):
        piv = max(range(col, m), key=lambda r: abs(A[r][col]))
        if abs(A[piv][col]) < 1e-12: return ("none", (), float("inf"))
        A[col], A[piv] = A[piv], A[col]; B[col], B[piv] = B[piv], B[col]
        for r in range(m):
            if r != col and A[col][col] != 0:
                f = A[r][col] / A[col][col]
                for c in range(m): A[r][c] -= f * A[col][c]
                B[r] -= f * B[col]
    coeffs = tuple(B[i] / A[i][i] for i in range(m))
    rms = math.sqrt(sum((v - sum(coeffs[k] * (x ** k) for k in range(m))) ** 2 for x, v in zip(xs, vs)) / n)
    return ("quadratic" if deg == 2 else "linear", (t0, coeffs), rms)

@dataclass
class Track:
    track_id: int = 0; tag: str = ""
    history: list = dc_field(default_factory=list)  # (t, x, y)
    status: str = "active"  # active | lost
    events: list = dc_field(default_factory=list)
    errors: list = dc_field(default_factory=list)  # measured prediction errors
    pending: list = dc_field(default_factory=list)  # (target_t, x, y, confidence)
    def last(self): return self.history[-1]

class MotionEngine:
    """Tracks moving objects, estimates motion, predicts, intercepts."""
    def __init__(self, config=None):
        self.config = MotionConfig.from_config(config)
        self.tracks = {}; self._next_id = 1; self.events = []
    def _require(self):
        if not self.config.enabled: raise MotionRefused("motion awareness is disabled by configuration")
    def _log(self, event, **kw): self.events.append({"event": event, **kw})
    # ---- estimation ----
    def estimate(self, track):
        """Fit velocity/acceleration over the track's real history."""
        hist = track.history; n = len(hist)
        if n < 2:
            return {"status": "INSUFFICIENT", "samples": n, "velocity": [], "acceleration": [],
                "residual_rms": None, "fit": "none", "live_proven": False}
        ts = [h[0] for h in hist]
        fx = _fit_axis(ts, [h[1] for h in hist]); fy = _fit_axis(ts, [h[2] for h in hist])
        if fx[0] == "none" or fy[0] == "none":
            return {"status": "INSUFFICIENT", "samples": n, "velocity": [], "acceleration": [],
                "residual_rms": None, "fit": "none", "live_proven": False}
        t_last = ts[-1]
        def axis(f):
            t0, coeffs = f[1]; dt = t_last - t0
            if len(coeffs) == 3:
                pos = coeffs[0] + coeffs[1] * dt + coeffs[2] * dt * dt
                vel = coeffs[1] + 2 * coeffs[2] * dt; acc = 2 * coeffs[2]
            else:
                pos = coeffs[0] + coeffs[1] * dt; vel = coeffs[1]; acc = 0.0
            return pos, vel, acc
        px, vx, ax = axis(fx); py, vy, ay = axis(fy)
        rms = math.hypot(fx[2], fy[2])
        return {"status": "PASS" if n >= int(self.config.min_samples) else "INSUFFICIENT",
            "samples": n, "position": [round(px, 6), round(py, 6)],
            "velocity": [round(vx, 6), round(vy, 6)], "acceleration": [round(ax, 6), round(ay, 6)],
            "residual_rms": round(rms, 6), "fit": fx[0] if fx[0] == fy[0] else "mixed",
            "is_measurement": True, "live_proven": False}
    def _confidence(self, est, horizon_s):
        n = est["samples"]; rms = est["residual_rms"] or 0.0
        conf = min(1.0, n / 8.0) * math.exp(-rms / 10.0) * math.exp(-max(0.0, horizon_s) / max(0.001, float(self.config.max_horizon_s)))
        return round(max(0.0, min(1.0, conf)), 6)
    def _extrapolate(self, track, t):
        est = self.estimate(track)
        if not est.get("position"): return None, est
        dt = t - track.last()[0]
        p = est["position"]; v = est["velocity"]; a = est["acceleration"]
        return [p[0] + v[0] * dt + 0.5 * a[0] * dt * dt, p[1] + v[1] * dt + 0.5 * a[1] * dt * dt], est
    # ---- tracking ----
    def observe(self, t, x, y, tag=""):
        """Feed one observation (t seconds, x, y, optional external tag).
        Assigns identity geometrically; names switches and losses."""
        self._require()
        t = float(t); x = float(x); y = float(y); tag = str(tag or "").strip()
        switches = []; newly_lost = self._expire(t)
        best = None; best_d = None
        for tr in self.tracks.values():
            if tr.status != "active": continue
            pred, _ = self._extrapolate(tr, t) if len(tr.history) >= 2 else (list(tr.last()[1:]), None)
            if pred is None: pred = list(tr.last()[1:])  # un-fittable history (e.g. duplicate timestamps): fall back to last seen position
            d = math.hypot(pred[0] - x, pred[1] - y)
            if d <= float(self.config.gate_distance) and (best_d is None or d < best_d): best, best_d = tr, d
        if best is None:
            if len([tr for tr in self.tracks.values() if tr.status == "active"]) >= int(self.config.max_tracks):
                raise MotionRefused("active track count exceeds configured max_tracks")
            tr = Track(track_id=self._next_id, tag=tag); self._next_id += 1
            self.tracks[tr.track_id] = tr; assignment = "new"
        else:
            tr = best; assignment = "matched"
            if tag and tr.tag and tag != tr.tag:
                ev = {"type": "identity_switch", "track_id": tr.track_id, "established_tag": tr.tag,
                    "conflicting_tag": tag, "t": t}
                tr.events.append(ev); switches.append(ev)
                self._log("identity_switch", **ev)
            elif tag and not tr.tag: tr.tag = tag
        # measure any pending prediction aimed at this moment
        measured = []
        keep = []
        for (tt, px_, py_, conf) in tr.pending:
            if abs(tt - t) < 1e-6:
                err = math.hypot(px_ - x, py_ - y); tr.errors.append(err); measured.append(round(err, 6))
            elif tt > t: keep.append((tt, px_, py_, conf))
            else: tr.errors.append(math.hypot(px_ - x, py_ - y)); measured.append(round(tr.errors[-1], 6))
        tr.pending = keep
        tr.history.append((t, x, y))
        if len(tr.history) > int(self.config.max_history): tr.history = tr.history[-int(self.config.max_history):]
        res = {"track_id": tr.track_id, "assignment": assignment, "tag": tr.tag,
            "identity_switches": switches, "lost_tracks": newly_lost,
            "measured_prediction_errors": measured,
            "estimate": self.estimate(tr), "live_proven": False}
        self._log("observed", track_id=tr.track_id, assignment=assignment, t=t)
        return res
    def _expire(self, t):
        lost = []
        for tr in self.tracks.values():
            if tr.status == "active" and t - tr.last()[0] > float(self.config.lost_after_s):
                tr.status = "lost"; ev = {"track_id": tr.track_id, "tag": tr.tag, "last_seen_t": tr.last()[0]}
                tr.events.append({"type": "lost", **ev}); lost.append(ev); self._log("track_lost", **ev)
        return lost
    def expire(self, t):
        self._require(); lost = self._expire(float(t))
        return {"lost_tracks": lost, "live_proven": False}
    # ---- prediction ----
    def predict(self, track_id, horizon_s):
        self._require()
        tr = self.tracks.get(int(track_id))
        if tr is None: raise MotionRefused(f"unknown track {track_id!r}")
        horizon_s = float(horizon_s)
        if horizon_s < 0 or horizon_s > float(self.config.max_horizon_s):
            raise MotionRefused(f"horizon {horizon_s} outside configured max_horizon_s {self.config.max_horizon_s}")
        target_t = tr.last()[0] + horizon_s
        pos, est = self._extrapolate(tr, target_t)
        if pos is None:
            return {"track_id": tr.track_id, "status": "INSUFFICIENT", "position": [], "confidence": 0.0,
                "measured_error_mean": None, "measured_error_max": None, "live_proven": False}
        conf = self._confidence(est, horizon_s)
        tr.pending.append((target_t, pos[0], pos[1], conf))
        errs = tr.errors
        res = {"track_id": tr.track_id, "status": "PASS" if (est["status"] == "PASS" and conf >= float(self.config.min_confidence)) else "LOW_CONFIDENCE",
            "position": [round(pos[0], 6), round(pos[1], 6)], "target_time": round(target_t, 6),
            "horizon_s": horizon_s, "velocity": est["velocity"], "acceleration": est["acceleration"],
            "confidence": conf, "residual_rms": est["residual_rms"], "samples": est["samples"],
            "measured_error_mean": round(sum(errs) / len(errs), 6) if errs else None,
            "measured_error_max": round(max(errs), 6) if errs else None,
            "measured_error_count": len(errs), "is_measurement": True, "live_proven": False}
        self._log("predicted", track_id=tr.track_id, horizon_s=horizon_s, confidence=conf); return res
    # ---- interception ----
    def plan_interception(self, track_id, origin, speed, hit_radius=5.0):
        self._require()
        tr = self.tracks.get(int(track_id))
        if tr is None: raise MotionRefused(f"unknown track {track_id!r}")
        speed = float(speed); hit_radius = float(hit_radius)
        if speed <= 0: raise MotionRefused("interception speed must be positive")
        if hit_radius < 0: raise MotionRefused("hit radius must not be negative")
        ox, oy = float(origin[0]), float(origin[1]); t0 = tr.last()[0]
        steps = int(float(self.config.max_horizon_s) / 0.01)
        for i in range(1, steps + 1):
            dt = i * 0.01; pos, est = self._extrapolate(tr, t0 + dt)
            if pos is None: break
            if math.hypot(pos[0] - ox, pos[1] - oy) <= speed * dt + hit_radius:
                conf = self._confidence(est, dt)
                return {"track_id": tr.track_id, "status": "PASS", "aim": [round(pos[0], 6), round(pos[1], 6)],
                    "eta_s": round(dt, 4), "target_time": round(t0 + dt, 6), "confidence": conf,
                    "speed": speed, "hit_radius": hit_radius, "live_proven": False}
        return {"track_id": tr.track_id, "status": "NO_INTERCEPT", "aim": [], "eta_s": None,
            "reason": f"no moment within max_horizon_s {self.config.max_horizon_s} is reachable at speed {speed}",
            "confidence": 0.0, "live_proven": False}
    def grade_interceptions(self, attempts):
        self._require(); items = list(attempts or [])
        if not items: raise MotionRefused("grading needs at least one interception attempt")
        rows = []; hits = 0
        for a in items:
            try: aim = a["aim"]; act = a["actual"]; rad = float(a.get("hit_radius", 5.0))
            except Exception: raise MotionRefused(f"interception attempt {a!r} needs aim, actual and hit_radius")
            err = math.hypot(float(aim[0]) - float(act[0]), float(aim[1]) - float(act[1]))
            hit = err <= rad; hits += 1 if hit else 0
            rows.append({"aim": list(aim), "actual": list(act), "error": round(err, 6), "hit_radius": rad, "hit": hit})
        return {"attempts": rows, "attempt_count": len(rows), "hits": hits,
            "hit_rate": round(hits / len(rows), 6), "live_proven": False}
    # ---- proof & state ----
    def prove_motion(self):
        self._require(); gaps = []
        e = MotionEngine(MotionConfig(gate_distance=1000.0, lost_after_s=10000.0))
        for i in range(6): e.observe(i * 0.5, 10.0 * (i * 0.5), 5.0 * (i * 0.5), tag="const")
        est = e.estimate(e.tracks[1])
        if abs(est["velocity"][0] - 10.0) > 0.5 or abs(est["velocity"][1] - 5.0) > 0.5: gaps.append(f"constant-velocity estimate off: {est['velocity']}")
        p = e.predict(1, 1.0)
        if p["status"] != "PASS": gaps.append(f"clean constant-motion prediction not PASS: {p['status']}")
        e.observe(3.5, 35.0, 17.5, tag="const")
        if not e.tracks[1].errors or e.tracks[1].errors[-1] > 0.5: gaps.append("prediction error not measured small on known motion")
        e2 = MotionEngine(MotionConfig(gate_distance=1000.0, lost_after_s=10000.0))
        for i in range(6):
            tt = i * 0.5; e2.observe(tt, 2.0 * tt * tt, 0.0, tag="accel")
        est2 = e2.estimate(e2.tracks[1])
        if abs(est2["acceleration"][0] - 4.0) > 1.0: gaps.append(f"acceleration estimate off: {est2['acceleration']}")
        plan = e.plan_interception(1, (0.0, 0.0), speed=50.0, hit_radius=5.0)
        if plan["status"] != "PASS": gaps.append("interception plan failed on a reachable known track")
        if self.config.require_proof and gaps: raise MotionRefused(f"motion proof has named GAPs: {gaps}")
        self._log("motion_proved", gaps=gaps)
        return {"status": "PASS" if not gaps else "GAP", "gaps": gaps, "live_proven": False}
    def state(self):
        return {"mechanism": MECHANISM, "track_count": len(self.tracks),
            "active_tracks": [tr.track_id for tr in self.tracks.values() if tr.status == "active"],
            "lost_tracks": [tr.track_id for tr in self.tracks.values() if tr.status == "lost"],
            "identity_switch_events": sum(1 for tr in self.tracks.values() for ev in tr.events if ev.get("type") == "identity_switch"),
            "min_confidence": float(self.config.min_confidence), "gate_distance": float(self.config.gate_distance),
            "live_proven": False}
