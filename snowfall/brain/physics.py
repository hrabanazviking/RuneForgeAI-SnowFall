"""Physics (SF-087). Clean-room, original code.
Claim C-218 (docs/ROADMAP.md, Wave 10 addendum VII).
A WORKING physics engine + knowledge that grounds prediction:
- KNOWLEDGE: gravity, projectile motion, momentum, collision,
  friction and bounce are carried as named entries, each with its
  formula AND its assumptions stated openly - no formula is ever
  handed out without the conditions it holds under.
- ENGINE: point-mass bodies in a 2D plane (x horizontal, y up,
  ground at y=0) integrated under uniform gravity with ground
  bounce (restitution) and Coulomb friction; projectile arcs are
  computed BOTH analytically and by stepped simulation and the two
  are compared - a disagreement is a named GAP, never hidden.
- MOMENTUM & COLLISION: momentum and kinetic energy are measured
  from the real masses and velocities; two-body collisions resolve
  by conservation of momentum with a stated restitution, and the
  energy lost is named, never silently absorbed.
- FRICTION: a sliding body stops under mu*g deceleration; the
  stopping time and distance are computed, not asserted.
- GROUNDING SF-084: ground_motion() takes a track's fitted motion
  (SF-084 constant-acceleration estimate) and judges it against
  physics: an airborne body's vertical acceleration must be -g;
  a mismatch indicts the named assumption, openly.
- PHYSICS VETOES PERCEPTION: veto_perception() judges a perceived
  motion - a body below the ground, mechanical energy created from
  nothing in free flight, or an airborne acceleration physics
  forbids is VETOED (flagged, not believed). A wrong prediction
  indicts a named assumption via diagnose_prediction().
- HONEST LIMITS: no live seat or live frame stream was driven;
  bodies run over supplied numbers - live_proven=False in every
  result and in state(). Point masses only: rotation, torque,
  air resistance (unless a drag-free arc is being indicted) and
  terrain are NOT modelled, and that is said, not hidden.
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field as dc_field

MECHANISM = "physics"

ASSUMPTIONS = [
    "point masses: rotation, torque and shape (beyond a radius for ground/contact tests) are not modelled",
    "uniform gravity: acceleration is (0, -g) everywhere, g from configuration",
    "no air resistance: drag is not modelled; an arc that falls short indicts this assumption",
    "flat ground at y=0, infinite and rigid",
    "collisions are instantaneous impulses between pairs of bodies",
    "Coulomb friction: deceleration mu*g while sliding, independent of speed",
    "restitution e in [0, 1] is constant per bounce/collision, from configuration unless stated per call",
]

KNOWLEDGE = {
    "gravity": {"formula": "a = (0, -g); v_y(t) = v_y0 - g*t; y(t) = y0 + v_y0*t - g*t^2/2", "assumptions": ["uniform g near the surface", "no air resistance", "y is up"]},
    "projectile_motion": {"formula": "x(t) = x0 + v_x*t; y(t) = y0 + v_y0*t - g*t^2/2; range = v_x * flight_time; apex at t = v_y0/g", "assumptions": ["gravity only", "flat ground at y=0", "no air resistance"]},
    "momentum": {"formula": "p = m*v (per body); total p is conserved in collisions; KE = m*v^2/2", "assumptions": ["no external impulse during the collision instant", "masses constant"]},
    "collision": {"formula": "momentum conserved; relative separation speed = e * approach speed (restitution e)", "assumptions": ["instantaneous impulse", "e in [0,1]: e=1 elastic (KE conserved), e=0 perfectly inelastic (bodies move together)"]},
    "friction": {"formula": "sliding deceleration a = -mu*g opposing motion; stop distance = v^2/(2*mu*g); stop time = v/(mu*g)", "assumptions": ["Coulomb model: mu independent of speed and contact area", "flat surface", "body sliding, not rolling"]},
    "bounce": {"formula": "on ground contact: v_y -> -e*v_y and v_x -> v_x*(1-mu) for that impact", "assumptions": ["rigid flat ground", "constant e and mu", "impact is instantaneous"]},
}

class PhysicsRefused(Exception):
    """A physics operation refused by discipline, naming why."""

@dataclass
class PhysicsConfig:
    enabled: bool = True; require_proof: bool = True
    min_confidence: float = 0.5; max_bodies: int = 256
    max_steps: int = 100000; gravity: float = 9.81
    restitution: float = 0.8; friction: float = 0.1
    veto_tolerance: float = 0.05
    @classmethod
    def from_config(cls, cfg):
        if cfg is None or isinstance(cfg, PhysicsConfig): return cfg or cls()
        return cls(enabled=bool(getattr(cfg, "physics_enabled", True)),
            require_proof=bool(getattr(cfg, "physics_require_proof", True)),
            min_confidence=float(getattr(cfg, "physics_min_confidence", 0.5)),
            max_bodies=int(getattr(cfg, "physics_max_bodies", 256)),
            max_steps=int(getattr(cfg, "physics_max_steps", 100000)),
            gravity=float(getattr(cfg, "physics_gravity", 9.81)),
            restitution=float(getattr(cfg, "physics_restitution", 0.8)),
            friction=float(getattr(cfg, "physics_friction", 0.1)),
            veto_tolerance=float(getattr(cfg, "physics_veto_tolerance", 0.05)))

def _r(v): return round(float(v), 6)
def _rv(v): return [_r(v[0]), _r(v[1])]
def _speed(v): return math.sqrt(v[0]*v[0] + v[1]*v[1])

@dataclass
class Body:
    body_id: int = 0; name: str = ""; mass: float = 1.0
    pos: tuple = (0.0, 0.0); vel: tuple = (0.0, 0.0); radius: float = 0.0

class PhysicsEngine:
    """Gravity, projectiles, momentum, collision, friction, bounce - and a veto over perception."""
    def __init__(self, config=None):
        self.config = PhysicsConfig.from_config(config)
        self.bodies = {}; self._next_id = 1; self.events = []
    def _require(self):
        if not self.config.enabled: raise PhysicsRefused("physics is disabled by configuration")
    def _log(self, event, **kw): self.events.append({"event": event, **kw})
    def _get(self, body_id):
        b = self.bodies.get(int(body_id))
        if b is None: raise PhysicsRefused(f"unknown body {body_id!r}")
        return b
    def _base(self):
        return {"assumptions": list(ASSUMPTIONS), "gravity": float(self.config.gravity), "is_measurement": True, "live_proven": False}
    # ---- knowledge ----
    def knowledge(self, topic):
        self._require(); k = KNOWLEDGE.get(str(topic))
        if k is None: raise PhysicsRefused(f"no physics knowledge entry named {topic!r} - topics are {sorted(KNOWLEDGE)}")
        return {"topic": str(topic), "formula": k["formula"], "assumptions": list(k["assumptions"]), "live_proven": False}
    def topics(self):
        self._require(); return {"topics": sorted(KNOWLEDGE), "live_proven": False}
    # ---- bodies ----
    def create_body(self, name, mass, position, velocity=(0.0, 0.0), radius=0.0):
        self._require()
        if float(mass) <= 0: raise PhysicsRefused("mass must be positive - a massless or negative-mass body is not modelled")
        if float(radius) < 0: raise PhysicsRefused("radius must not be negative")
        if len(self.bodies) >= int(self.config.max_bodies): raise PhysicsRefused("body count exceeds configured max_bodies")
        b = Body(body_id=self._next_id, name=str(name or ""), mass=float(mass),
                 pos=(float(position[0]), float(position[1])), vel=(float(velocity[0]), float(velocity[1])), radius=float(radius))
        self._next_id += 1; self.bodies[b.body_id] = b
        self._log("body_created", body_id=b.body_id, name=b.name)
        return self.describe(b.body_id)
    def describe(self, body_id):
        self._require(); b = self._get(body_id)
        out = {"body_id": b.body_id, "name": b.name, "mass": _r(b.mass), "position": _rv(b.pos), "velocity": _rv(b.vel),
               "radius": _r(b.radius), "speed": _r(_speed(b.vel))}; out.update(self._base()); return out
    def momentum(self, body_id):
        self._require(); b = self._get(body_id)
        p = (b.mass*b.vel[0], b.mass*b.vel[1]); ke = 0.5*b.mass*_speed(b.vel)**2
        out = {"body_id": b.body_id, "momentum": _rv(p), "momentum_magnitude": _r(_speed(p)), "kinetic_energy": _r(ke)}; out.update(self._base()); return out
    def total_momentum(self):
        self._require(); px = sum(b.mass*b.vel[0] for b in self.bodies.values()); py = sum(b.mass*b.vel[1] for b in self.bodies.values())
        ke = sum(0.5*b.mass*_speed(b.vel)**2 for b in self.bodies.values())
        out = {"body_count": len(self.bodies), "total_momentum": [_r(px), _r(py)], "total_kinetic_energy": _r(ke)}; out.update(self._base()); return out
    # ---- projectiles: analytic AND simulated, compared ----
    def projectile(self, position, velocity):
        self._require(); g = float(self.config.gravity)
        x0, y0 = float(position[0]), float(position[1]); vx, vy = float(velocity[0]), float(velocity[1])
        if y0 < 0: raise PhysicsRefused("projectile starts below the ground (y<0) - physics refuses the premise")
        disc = vy*vy + 2.0*g*y0; t_flight = (vy + math.sqrt(disc))/g if g > 0 else 0.0
        apex_t = vy/g if g > 0 else 0.0; apex_y = y0 + vy*apex_t - 0.5*g*apex_t*apex_t if vy > 0 else y0
        out = {"launch": [_r(x0), _r(y0)], "velocity": [_r(vx), _r(vy)], "flight_time_s": _r(t_flight),
               "range_x": _r(x0 + vx*t_flight), "landing_x": _r(x0 + vx*t_flight), "apex_height": _r(apex_y), "apex_time_s": _r(max(0.0, apex_t))}
        out.update(self._base()); return out
    def position_at(self, position, velocity, t):
        self._require(); g = float(self.config.gravity); t = float(t)
        if t < 0: raise PhysicsRefused("time must not be negative")
        x = float(position[0]) + float(velocity[0])*t; y = float(position[1]) + float(velocity[1])*t - 0.5*g*t*t
        out = {"t": _r(t), "position": [_r(x), _r(y)], "velocity": [_r(float(velocity[0])), _r(float(velocity[1]) - g*t)], "below_ground": y < 0}
        out.update(self._base()); return out
    def simulate(self, body_id, duration_s, dt=0.01, restitution=None, friction=None):
        self._require(); b = self._get(body_id); g = float(self.config.gravity)
        e = float(self.config.restitution if restitution is None else restitution); mu = float(self.config.friction if friction is None else friction)
        if not (0.0 <= e <= 1.0): raise PhysicsRefused("restitution must lie in [0, 1]")
        if mu < 0: raise PhysicsRefused("friction must not be negative")
        if float(dt) <= 0: raise PhysicsRefused("dt must be positive")
        steps = int(math.ceil(float(duration_s)/float(dt)))
        if steps > int(self.config.max_steps): raise PhysicsRefused("step count exceeds configured max_steps")
        x, y = b.pos; vx, vy = b.vel; t = 0.0; bounces = 0; points = [[_r(x), _r(y)]]; rest = False
        for _ in range(steps):
            vy -= g*float(dt); x += vx*float(dt); y += vy*float(dt); t += float(dt)
            if y < b.radius:
                y = b.radius
                if vy < 0:
                    vy = -e*vy; vx = vx*(1.0 - mu); bounces += 1
                    if abs(vy) < g*float(dt): vy = 0.0; rest = True
            if rest and y <= b.radius:
                # sliding friction on the ground brings vx to rest
                dec = mu*g*float(dt)
                vx = 0.0 if abs(vx) <= dec else vx - math.copysign(dec, vx)
                if vx == 0.0: points.append([_r(x), _r(y)]); break
            points.append([_r(x), _r(y)])
        b.pos = (x, y); b.vel = (vx, vy)
        self._log("simulated", body_id=b.body_id, bounces=bounces)
        out = {"body_id": b.body_id, "elapsed_s": _r(t), "steps": len(points)-1, "bounces": bounces, "at_rest": bool(rest and vx == 0.0 and vy == 0.0),
               "final_position": [_r(x), _r(y)], "final_velocity": [_r(vx), _r(vy)], "trajectory": points,
               "restitution": e, "friction": mu}; out.update(self._base()); return out
    def check_arc(self, position, velocity, dt=0.005):
        """Analytic arc vs stepped simulation of a radius-0 body: the two must agree."""
        self._require(); ana = self.projectile(position, velocity)
        tmp = self.create_body("_arc_check", 1.0, position, velocity, radius=0.0)
        sim = self.simulate(tmp["body_id"], ana["flight_time_s"] + float(dt), dt=dt, restitution=0.0, friction=0.0)
        del self.bodies[tmp["body_id"]]
        err = abs(sim["final_position"][0] - ana["landing_x"])
        tol = max(0.05, abs(float(velocity[0]))*float(dt)*2.0)
        out = {"status": "AGREE" if err <= tol else "GAP", "analytic_landing_x": ana["landing_x"], "simulated_landing_x": sim["final_position"][0],
               "error": _r(err), "tolerance": _r(tol)}; out.update(self._base()); return out
    # ---- friction ----
    def friction_stop(self, speed, friction=None):
        self._require(); g = float(self.config.gravity); mu = float(self.config.friction if friction is None else friction); v = abs(float(speed))
        if mu <= 0: raise PhysicsRefused("with zero friction a sliding body never stops - refusing to invent a stop")
        out = {"speed": _r(v), "friction": mu, "deceleration": _r(mu*g), "stop_time_s": _r(v/(mu*g)), "stop_distance": _r(v*v/(2.0*mu*g))}
        out.update(self._base()); return out
    # ---- collision ----
    def collide(self, a_id, b_id, restitution=None):
        self._require(); a, b = self._get(a_id), self._get(b_id)
        if a.body_id == b.body_id: raise PhysicsRefused("a body cannot collide with itself")
        e = float(self.config.restitution if restitution is None else restitution)
        if not (0.0 <= e <= 1.0): raise PhysicsRefused("restitution must lie in [0, 1]")
        dx, dy = b.pos[0]-a.pos[0], b.pos[1]-a.pos[1]; dist = math.sqrt(dx*dx + dy*dy)
        reach = a.radius + b.radius
        if dist > reach + 1e-9: raise PhysicsRefused(f"bodies are not in contact: distance {_r(dist)} exceeds radii sum {_r(reach)} - no collision to resolve")
        nx, ny = (dx/dist, dy/dist) if dist > 1e-12 else (1.0, 0.0)
        rvx, rvy = b.vel[0]-a.vel[0], b.vel[1]-a.vel[1]; vn = rvx*nx + rvy*ny
        if vn >= 0: raise PhysicsRefused("bodies are in contact but separating - no impulse applies")
        p_before = self.total_momentum(); jimp = -(1.0 + e)*vn/(1.0/a.mass + 1.0/b.mass)
        a.vel = (a.vel[0] - jimp/a.mass*nx, a.vel[1] - jimp/a.mass*ny)
        b.vel = (b.vel[0] + jimp/b.mass*nx, b.vel[1] + jimp/b.mass*ny)
        p_after = self.total_momentum()
        ke_loss = p_before["total_kinetic_energy"] - p_after["total_kinetic_energy"]
        self._log("collision", a=a.body_id, b=b.body_id, restitution=e)
        out = {"a": a.body_id, "b": b.body_id, "restitution": e, "a_velocity": _rv(a.vel), "b_velocity": _rv(b.vel),
               "momentum_before": p_before["total_momentum"], "momentum_after": p_after["total_momentum"],
               "momentum_conserved": abs(p_before["total_momentum"][0]-p_after["total_momentum"][0]) < 1e-4 and abs(p_before["total_momentum"][1]-p_after["total_momentum"][1]) < 1e-4,
               "kinetic_energy_lost": _r(ke_loss), "elastic": e == 1.0}; out.update(self._base()); return out
    # ---- grounding SF-084 + the perception veto ----
    def ground_motion(self, velocity, acceleration, airborne=True):
        """Judge an SF-084-style fitted motion against physics."""
        self._require(); g = float(self.config.gravity); tol = float(self.config.veto_tolerance)
        ax, ay = float(acceleration[0]), float(acceleration[1])
        expected = (0.0, -g) if airborne else (0.0, 0.0)
        dev_y = abs(ay - expected[1]); dev_x = abs(ax - expected[0])
        scale = max(g, 1.0); ok = dev_y <= tol*scale and dev_x <= tol*scale
        indicted = None
        if not ok:
            indicted = ("SF-084 constant-acceleration assumption (airborne body must accelerate at (0, -g); a support or thrust force is unmodelled)"
                        if airborne else "supported-body assumption (a resting/supported body must show ~zero acceleration; an unmodelled force is acting)")
        out = {"status": "GROUNDED" if ok else "INDICTED", "velocity": [_r(float(velocity[0])), _r(float(velocity[1]))],
               "claimed_acceleration": [_r(ax), _r(ay)], "expected_acceleration": [_r(expected[0]), _r(expected[1])],
               "deviation": [_r(dev_x), _r(dev_y)], "indicted_assumption": indicted, "airborne": bool(airborne)}
        out.update(self._base()); return out
    def veto_perception(self, samples, radius=0.0, airborne=True):
        """samples: [(t, x, y), ...] perceived positions of ONE body. Physics judges them."""
        self._require(); g = float(self.config.gravity); tol = float(self.config.veto_tolerance)
        pts = [(float(t), float(x), float(y)) for (t, x, y) in (samples or [])]
        if len(pts) < 2: raise PhysicsRefused("a perception veto needs at least two samples")
        violations = []
        for (t, x, y) in pts:
            if y < float(radius) - tol: violations.append({"kind": "below_ground", "t": _r(t), "detail": f"perceived y={_r(y)} is below the ground for radius {_r(radius)} - solid ground forbids it"})
        if airborne and len(pts) >= 2:
            def vel(i):
                dt = pts[i+1][0]-pts[i][0]
                return None if dt <= 0 else ((pts[i+1][1]-pts[i][1])/dt, (pts[i+1][2]-pts[i][2])/dt)
            def energy(i):
                v = vel(i); return None if v is None else 0.5*(v[0]**2 + v[1]**2) + g*pts[i][2]
            for i in range(len(pts)-2):
                v0, v1 = vel(i), vel(i+1); dt = pts[i+2][0]-pts[i+1][0]
                if v0 is None or v1 is None or dt <= 0: continue
                ay = (v1[1]-v0[1])/dt; ax = (v1[0]-v0[0])/dt
                if abs(ay + g) > tol*max(g, 1.0) or abs(ax) > tol*max(g, 1.0):
                    violations.append({"kind": "forbidden_acceleration", "t": _r(pts[i+1][0]), "detail": f"implied acceleration ({_r(ax)}, {_r(ay)}) is not gravity (0, {_r(-g)}) for an airborne body"})
            for i in range(len(pts)-2):
                e0, e1 = energy(i), energy(i+1)
                if e0 is not None and e1 is not None and e1 > e0 + tol*max(abs(e0), 1.0):
                    violations.append({"kind": "energy_created", "t": _r(pts[i+1][0]), "detail": f"specific mechanical energy rose {_r(e0)} -> {_r(e1)} in free flight - energy from nothing is forbidden"})
        out = {"status": "VETOED" if violations else "PLAUSIBLE", "violations": violations, "sample_count": len(pts),
               "believed": not violations, "airborne": bool(airborne)}; out.update(self._base()); return out
    def diagnose_prediction(self, predicted, actual):
        """A wrong prediction indicts a named assumption."""
        self._require(); px, py = float(predicted[0]), float(predicted[1]); ax, ay = float(actual[0]), float(actual[1])
        ex, ey = ax-px, ay-py; err = math.sqrt(ex*ex + ey*ey); tol = float(self.config.veto_tolerance)*max(1.0, math.sqrt(px*px + py*py))
        if err <= tol: indicted, verdict = None, "WITHIN_TOLERANCE"
        elif abs(ex) >= abs(ey) and ex < 0: indicted, verdict = "no-air-resistance assumption", "INDICTED"
        elif abs(ex) >= abs(ey): indicted, verdict = "initial-velocity assumption (horizontal component)", "INDICTED"
        else: indicted, verdict = "gravity / initial-vertical-velocity assumption", "INDICTED"
        out = {"status": verdict, "predicted": [_r(px), _r(py)], "actual": [_r(ax), _r(ay)], "error": [_r(ex), _r(ey)],
               "error_magnitude": _r(err), "indicted_assumption": indicted}; out.update(self._base()); return out
    # ---- proof & state ----
    def prove_physics(self):
        self._require(); gaps = []
        e = PhysicsEngine(PhysicsConfig())
        if set(e.topics()["topics"]) != {"gravity", "projectile_motion", "momentum", "collision", "friction", "bounce"}: gaps.append("knowledge topics incomplete")
        for t in e.topics()["topics"]:
            k = e.knowledge(t)
            if not k["assumptions"]: gaps.append(f"knowledge {t} states no assumptions")
        arc = e.check_arc((0.0, 0.0), (10.0, 10.0))
        if arc["status"] != "AGREE": gaps.append(f"analytic vs simulated arc disagree: {arc}")
        p = e.projectile((0.0, 0.0), (10.0, 10.0))
        if abs(p["landing_x"] - 20.38736) > 0.01: gaps.append(f"projectile range off: {p['landing_x']}")
        a = e.create_body("a", 1.0, (0.0, 1.0), (2.0, 0.0), radius=1.0); b = e.create_body("b", 1.0, (2.0, 1.0), (-2.0, 0.0), radius=1.0)
        c = e.collide(a["body_id"], b["body_id"], restitution=1.0)
        if not c["momentum_conserved"] or c["kinetic_energy_lost"] != 0.0: gaps.append(f"elastic collision off: {c}")
        v = e.veto_perception([(0.0, 0.0, -5.0), (0.1, 0.0, -5.0)])
        if v["status"] != "VETOED": gaps.append(f"below-ground perception not vetoed: {v}")
        gm = e.ground_motion((5.0, 0.0), (0.0, -9.81))
        if gm["status"] != "GROUNDED": gaps.append(f"true free fall indicted: {gm}")
        if self.config.require_proof and gaps: raise PhysicsRefused(f"physics proof has named GAPs: {gaps}")
        self._log("physics_proved", gaps=gaps)
        return {"status": "PASS" if not gaps else "GAP", "gaps": gaps, "live_proven": False}
    def state(self):
        return {"mechanism": MECHANISM, "body_count": len(self.bodies), "bodies": sorted(self.bodies),
                "topics": sorted(KNOWLEDGE), "gravity": float(self.config.gravity), "live_proven": False}
