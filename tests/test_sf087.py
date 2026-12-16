"""SF-087 battery: physics (C-218).
Real code paths: physics KNOWLEDGE carried as named entries whose
assumptions are always stated; projectile arcs computed analytically
AND by stepped simulation and compared; momentum measured and
conserved in collisions with the energy loss named; friction stops
computed from mu*g; bounces simulated under gravity with restitution;
SF-084-style fitted motion GROUNDED or INDICTED against gravity;
perception VETOED when physics forbids it (below ground, forbidden
acceleration, energy from nothing) and a wrong prediction indicting a
named assumption; config via TOML/env only, bounds fail closed.
Fixture numbers; live_proven=False throughout."""
import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.brain.physics import PhysicsEngine, PhysicsRefused, PhysicsConfig
from snowfall.config import load_config

def eng(**kw): return PhysicsEngine(PhysicsConfig(**kw))

class KnowledgeTests(unittest.TestCase):
    def test_all_six_topics_with_assumptions_stated(self):
        e = eng(); topics = e.topics()["topics"]
        self.assertEqual(topics, ["bounce", "collision", "friction", "gravity", "momentum", "projectile_motion"])
        for t in topics:
            k = e.knowledge(t); self.assertTrue(k["formula"]); self.assertTrue(k["assumptions"]); self.assertFalse(k["live_proven"])
    def test_unknown_topic_refused_never_invented(self):
        with self.assertRaises(PhysicsRefused): eng().knowledge("teleportation")

class ProjectileTests(unittest.TestCase):
    def test_analytic_arc_numbers(self):
        p = eng().projectile((0, 0), (10, 10))  # range = vx * 2*vy/g = 10*20/9.81
        self.assertAlmostEqual(p["landing_x"], 20.38736, places=4)
        self.assertAlmostEqual(p["flight_time_s"], 2.038736, places=4)
        self.assertAlmostEqual(p["apex_height"], 5.09684, places=4); self.assertTrue(p["assumptions"]); self.assertFalse(p["live_proven"])
    def test_position_at_matches_parabola(self):
        r = eng().position_at((0, 10), (5, 0), 1.0)
        self.assertEqual(r["position"], [5.0, 5.095]); self.assertEqual(r["velocity"], [5.0, -9.81]); self.assertFalse(r["below_ground"])
        with self.assertRaises(PhysicsRefused): eng().position_at((0, 0), (1, 1), -1.0)
    def test_below_ground_launch_refused(self):
        with self.assertRaises(PhysicsRefused): eng().projectile((0, -1), (1, 1))
    def test_analytic_and_simulated_arc_agree(self):
        out = eng().check_arc((0, 0), (10, 10)); self.assertEqual(out["status"], "AGREE"); self.assertLessEqual(out["error"], out["tolerance"])
    def test_simulation_bounces_and_loses_speed(self):
        e = eng(); b = e.create_body("ball", 1.0, (0, 5), (4, 0), radius=0.5)
        s = e.simulate(b["body_id"], 2.0, dt=0.01)
        self.assertGreaterEqual(s["bounces"], 1); self.assertGreaterEqual(s["final_position"][1], 0.5)
        self.assertLess(abs(s["final_velocity"][0]), 4.0)  # impact friction took horizontal speed
    def test_simulation_rest_and_bad_params_refused(self):
        e = eng(); b = e.create_body("puck", 1.0, (0, 0), (2, 0), radius=0.0)
        s = e.simulate(b["body_id"], 30.0, dt=0.01)
        self.assertTrue(s["at_rest"]); self.assertEqual(s["final_velocity"], [0.0, 0.0])
        with self.assertRaises(PhysicsRefused): e.simulate(b["body_id"], 1.0, restitution=1.5)
        with self.assertRaises(PhysicsRefused): e.simulate(b["body_id"], 1.0, dt=0.0)

class MomentumCollisionTests(unittest.TestCase):
    def test_momentum_and_energy_measured(self):
        e = eng(); b = e.create_body("m", 2.0, (0, 3), (3, 4))
        m = e.momentum(b["body_id"]); self.assertEqual(m["momentum"], [6.0, 8.0]); self.assertEqual(m["momentum_magnitude"], 10.0); self.assertEqual(m["kinetic_energy"], 25.0)
    def test_elastic_collision_swaps_equal_mass_velocities(self):
        e = eng(); a = e.create_body("a", 1.0, (0, 1), (2, 0), radius=1.0); b = e.create_body("b", 1.0, (2, 1), (-2, 0), radius=1.0)
        c = e.collide(a["body_id"], b["body_id"], restitution=1.0)
        self.assertEqual(c["a_velocity"], [-2.0, 0.0]); self.assertEqual(c["b_velocity"], [2.0, 0.0])
        self.assertTrue(c["momentum_conserved"]); self.assertEqual(c["kinetic_energy_lost"], 0.0); self.assertTrue(c["elastic"])
    def test_perfectly_inelastic_moves_together_with_named_loss(self):
        e = eng(); a = e.create_body("a", 1.0, (0, 1), (4, 0), radius=1.0); b = e.create_body("b", 3.0, (2, 1), (0, 0), radius=1.0)
        c = e.collide(a["body_id"], b["body_id"], restitution=0.0)
        self.assertEqual(c["a_velocity"], [1.0, 0.0]); self.assertEqual(c["b_velocity"], [1.0, 0.0])
        self.assertTrue(c["momentum_conserved"]); self.assertEqual(c["kinetic_energy_lost"], 6.0); self.assertFalse(c["elastic"])
    def test_collision_refusals(self):
        e = eng(); a = e.create_body("a", 1.0, (0, 1), (1, 0), radius=0.5); b = e.create_body("b", 1.0, (10, 1), (-1, 0), radius=0.5)
        with self.assertRaises(PhysicsRefused): e.collide(a["body_id"], b["body_id"])  # not in contact
        c = e.create_body("c", 1.0, (0.9, 1), (2, 0), radius=0.5)  # in contact with a, separating
        with self.assertRaises(PhysicsRefused): e.collide(a["body_id"], c["body_id"])
        with self.assertRaises(PhysicsRefused): e.collide(a["body_id"], a["body_id"])
    def test_body_creation_discipline(self):
        e = eng()
        with self.assertRaises(PhysicsRefused): e.create_body("ghost", 0.0, (0, 0))
        with self.assertRaises(PhysicsRefused): e.create_body("neg", 1.0, (0, 0), radius=-1.0)
        e2 = eng(max_bodies=1); e2.create_body("one", 1.0, (0, 0))
        with self.assertRaises(PhysicsRefused): e2.create_body("two", 1.0, (1, 0))

class FrictionTests(unittest.TestCase):
    def test_friction_stop_computed(self):
        f = eng().friction_stop(9.81, friction=0.5)  # a = 4.905 -> t = 2 s, d = v^2/(2a) = 9.81
        self.assertEqual(f["deceleration"], 4.905); self.assertEqual(f["stop_time_s"], 2.0); self.assertAlmostEqual(f["stop_distance"], 9.81, places=4)
    def test_zero_friction_never_stops_refused(self):
        with self.assertRaises(PhysicsRefused): eng().friction_stop(5.0, friction=0.0)

class GroundingAndVetoTests(unittest.TestCase):
    def test_true_freefall_grounded(self):
        g = eng().ground_motion((5, -3), (0, -9.81)); self.assertEqual(g["status"], "GROUNDED"); self.assertIsNone(g["indicted_assumption"])
    def test_wrong_acceleration_indicts_named_assumption(self):
        g = eng().ground_motion((5, 0), (0, 0.0))  # hovering airborne body, no force named
        self.assertEqual(g["status"], "INDICTED"); self.assertIn("constant-acceleration", g["indicted_assumption"])
        g2 = eng().ground_motion((0, 0), (3.0, 0.0), airborne=False)
        self.assertEqual(g2["status"], "INDICTED"); self.assertIn("supported", g2["indicted_assumption"])
    def test_veto_below_ground(self):
        v = eng().veto_perception([(0.0, 0.0, 10.0), (0.1, 0.0, -2.0)])
        self.assertEqual(v["status"], "VETOED"); self.assertFalse(v["believed"]); self.assertEqual(v["violations"][0]["kind"], "below_ground")
    def test_veto_forbidden_acceleration_and_energy(self):
        v = eng().veto_perception([(0.0, 0.0, 100.0), (0.1, 0.0, 100.0), (0.2, 0.0, 100.0)])  # hovers: no gravity
        kinds = {x["kind"] for x in v["violations"]}; self.assertEqual(v["status"], "VETOED"); self.assertIn("forbidden_acceleration", kinds)
        v2 = eng().veto_perception([(0.0, 0.0, 10.0), (0.1, 0.0, 9.95), (0.2, 50.0, 9.9)])  # teleports sideways, energy explodes
        self.assertEqual(v2["status"], "VETOED"); self.assertIn("energy_created", {x["kind"] for x in v2["violations"]})
    def test_real_freefall_samples_plausible(self):
        e = eng(); samples = []
        for i in range(6):
            t = i*0.1; samples.append((t, 3.0*t, 20.0 - 0.5*9.81*t*t))
        v = e.veto_perception(samples); self.assertEqual(v["status"], "PLAUSIBLE"); self.assertTrue(v["believed"]); self.assertEqual(v["violations"], [])
        with self.assertRaises(PhysicsRefused): e.veto_perception([(0.0, 0.0, 0.0)])
    def test_wrong_prediction_indicts_named_assumption(self):
        e = eng(); d = e.diagnose_prediction((20.0, 0.0), (12.0, 0.0))  # fell short horizontally: drag
        self.assertEqual(d["status"], "INDICTED"); self.assertEqual(d["indicted_assumption"], "no-air-resistance assumption")
        d2 = e.diagnose_prediction((20.0, 0.0), (20.0, 6.0))
        self.assertIn("gravity", d2["indicted_assumption"])
        d3 = e.diagnose_prediction((20.0, 0.0), (20.05, 0.0)); self.assertEqual(d3["status"], "WITHIN_TOLERANCE"); self.assertIsNone(d3["indicted_assumption"])

class ProofAndConfigTests(unittest.TestCase):
    def test_prove_physics_passes_and_state_honest(self):
        e = eng(); out = e.prove_physics(); self.assertEqual(out["status"], "PASS"); self.assertEqual(out["gaps"], [])
        st = e.state(); self.assertFalse(st["live_proven"]); self.assertEqual(st["mechanism"], "physics"); self.assertEqual(st["gravity"], 9.81)
    def test_disabled_refused(self):
        with self.assertRaises(PhysicsRefused): PhysicsEngine(PhysicsConfig(enabled=False)).create_body("x", 1.0, (0, 0))
    def test_config_toml_env_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd)/"c.toml"; p.write_text("[physics]\ngravity = 1.62\n")
            cfg = load_config(p); self.assertEqual(cfg.physics_gravity, 1.62)
            os.environ["SNOWFALL_PHYSICS_GRAVITY"] = "3.71"
            try: self.assertEqual(load_config(p).physics_gravity, 3.71)
            finally: del os.environ["SNOWFALL_PHYSICS_GRAVITY"]
            p.write_text("[physics]\nrestitution = 1.5\n")
            with self.assertRaises(ValueError): load_config(p)
            p.write_text("[physics]\ngravity = 0.0\n")
            with self.assertRaises(ValueError): load_config(p)
    def test_engine_from_full_config(self):
        with tempfile.TemporaryDirectory() as dd:
            p = Path(dd)/"c.toml"; p.write_text("[physics]\ngravity = 1.62\n")
            e = PhysicsEngine(load_config(p)); self.assertEqual(e.config.gravity, 1.62)
            pr = e.projectile((0, 0), (10, 10)); self.assertAlmostEqual(pr["landing_x"], 123.45679, places=3)  # lunar range

if __name__ == "__main__": unittest.main()
