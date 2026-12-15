"""SF-007 acceptance battery. The fakes run behind the REAL SF-002..SF-006
interfaces (negotiation, frame pipeline, snapshotter/registry, dispatcher)
- the components under test are those real modules plus the fakes and
the contract harness themselves. Fakes prove CONTRACTS only: no real
capture/AX/input proof is claimed (Wave 4). The fake->real client swap
is proven only in SF-020 and is an open obligation until then."""
import os, subprocess, sys, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from snowfall.config import Config, load_config
from snowfall.protocol.commands import command_from_dict
from snowfall.protocol.fakes import (FakeBrain, FakeClient, FakeProvider,
                                     ProviderDropped, ProviderMalformed, ProviderTimeout)
from snowfall.protocol.harness import HarnessError, fixture_tree, run_contract_scenario

SCRIPT = [[
    {"cmd_id": "s1-click", "verb": "click", "task_id": "task-1", "target": {"x": 2, "y": 2}},
    {"cmd_id": "s1-say", "verb": "say", "task_id": "task-1", "args": "working"},
    {"cmd_id": "s1-done", "verb": "done", "task_id": "task-1"},
]]

def trio(script=SCRIPT, **provider_kw):
    provider = FakeProvider(**provider_kw)
    brain = FakeBrain(script=script, provider=provider)
    client = FakeClient(Config())
    return client, brain, provider

class TestFullScenario(unittest.TestCase):
    def test_full_scenario_end_to_end_vs_fakes(self):
        client, brain, _ = trio()
        report = run_contract_scenario(client, brain, brain.provider, tree=fixture_tree())
        self.assertTrue(report["ok"])
        self.assertEqual(report["steps"], ["negotiate", "provider", "frame", "snapshot", "command", "confirm", "interrupt", "teardown"])
        self.assertEqual(report["results"], ["ok", "ok", "ok"])
        self.assertEqual(report["plan_text"], "planned step")
        self.assertEqual(report["nacks"], ["permission", "escape"])
        self.assertEqual(client.injected, [])
    def test_fake_client_records_instead_of_injecting(self):
        client, brain, _ = trio()
        out = client.negotiate(); self.assertTrue(out.ok)
        frame = client.capture_frame(bytes([9] * (8 * 8 * 3)), now=1.0)
        cmds = brain.next_commands(frame_seq=frame.seq, geometry_version=frame.geometry_version)
        batch = client.dispatch(cmds)
        self.assertEqual([r["status"] for r in batch.results], ["ok"] * 3)
        self.assertEqual([r["verb"] for r in client.recorded], ["click", "say", "done"])
        self.assertEqual(client.injected, [])
    def test_harness_swap_factory_no_scenario_change(self):
        # The harness takes any client factory result implementing the
        # interface; a subclassed client runs the identical scenario.
        class AltClient(FakeClient): pass
        provider = FakeProvider(); brain = FakeBrain(script=SCRIPT, provider=provider)
        report = run_contract_scenario(AltClient(Config()), brain, provider)
        self.assertTrue(report["ok"])
    def test_harness_never_silently_skips_absent_side(self):
        client, brain, provider = trio()
        for args in ((None, brain, provider), (client, None, provider), (client, brain, None)):
            with self.assertRaises(HarnessError) as cm: run_contract_scenario(*args)
            self.assertIn("absent side", str(cm.exception))

class TestProviderFailures(unittest.TestCase):
    def _assert_fast_failure(self, exc, **kw):
        provider = FakeProvider(**kw); t0 = time.monotonic()
        with self.assertRaises(exc): provider.collect(timeout_s=0.2)
        self.assertLess(time.monotonic() - t0, 2.0, "failure must be specified behaviour, not a hang")
    def test_timeout(self): self._assert_fast_failure(ProviderTimeout, failure="timeout", delay_s=30.0)
    def test_delay_over_budget_is_timeout(self): self._assert_fast_failure(ProviderTimeout, delay_s=30.0)
    def test_dropped_connection(self): self._assert_fast_failure(ProviderDropped, failure="drop", chunks=("a", "b", "c"))
    def test_malformed_response(self): self._assert_fast_failure(ProviderMalformed, failure="malformed")
    def test_canned_stream_within_budget(self):
        p = FakeProvider(chunks=("a", "b"), delay_s=0.01)
        self.assertEqual(p.collect(timeout_s=5.0), "ab")

class TestConfirmationAndInterrupt(unittest.TestCase):
    def _live_client(self):
        client, brain, _ = trio(); client.negotiate()
        frame = client.capture_frame(bytes([7] * (8 * 8 * 3)), now=1.0)
        return client, frame
    def test_denied_confirmation_posts_no_input(self):
        client, frame = self._live_client()
        client.hold("shift")
        cmd = command_from_dict({"cmd_id": "gated-1", "verb": "click", "task_id": "t",
                                 "frame_seq": frame.seq, "geometry_version": frame.geometry_version,
                                 "target": {"x": 1, "y": 1}}, seq=0)
        before = len(client.recorded)
        out = client.confirm_and_dispatch(cmd, "deny")
        self.assertEqual(out["outcome"], "deny"); self.assertFalse(out["posted_input"])
        self.assertEqual(len(client.recorded), before); self.assertEqual(client.injected, [])
        self.assertEqual(out["nack"]["scope"], "permission")
        self.assertEqual(out["nack"]["released"], ["shift"]); self.assertEqual(client.held, [])
        self.assertIn("gated-1", client.invalidated)
    def test_allowed_confirmation_dispatches(self):
        client, frame = self._live_client()
        cmd = command_from_dict({"cmd_id": "gated-2", "verb": "say", "task_id": "t",
                                 "frame_seq": frame.seq, "geometry_version": frame.geometry_version}, seq=0)
        out = client.confirm_and_dispatch(cmd, "allow")
        self.assertEqual(out["result"]["status"], "ok")
    def test_double_escape_nack(self):
        client, frame = self._live_client()
        client.begin_in_flight("fly-1"); client.begin_in_flight("fly-2")
        client.hold("ctrl"); client.hold("mouse-left")
        nack = client.double_escape()
        self.assertEqual(nack["type"], "computer.input.nack"); self.assertEqual(nack["scope"], "escape")
        self.assertEqual(nack["cmd_ids"], ["fly-1", "fly-2"])
        self.assertEqual(set(nack["released"]), {"ctrl", "mouse-left"})
        self.assertEqual(client.held, []); self.assertEqual(client.in_flight, [])
        self.assertEqual(client.mode, "dry-run"); self.assertEqual(client.dispatcher.session_mode, "dry-run")
        self.assertTrue({"fly-1", "fly-2"} <= set(client.invalidated))
    def test_teardown_releases_held(self):
        client, _ = self._live_client(); client.hold("alt")
        td = client.teardown(); self.assertEqual(td["released"], ["alt"]); self.assertEqual(client.held, [])

class TestNoFakeFromProductionConfig(unittest.TestCase):
    def test_default_config_selects_no_fake(self):
        cfg = Config()
        for f in ("provider_planner", "provider_decider", "provider_realtime", "provider_transcriber"):
            self.assertNotIn("fake", str(getattr(cfg, f)).lower())
    def test_fake_provider_value_refused_by_loader(self):
        env = dict(os.environ); env["SNOWFALL_PROVIDER_PLANNER"] = "fake-provider"
        with self.assertRaises(ValueError): load_config(Path("/nonexistent/snowfall.toml")) if False else self._load(env)
    def _load(self, env):
        old = os.environ.get("SNOWFALL_PROVIDER_PLANNER")
        os.environ["SNOWFALL_PROVIDER_PLANNER"] = env["SNOWFALL_PROVIDER_PLANNER"]
        try: return load_config(Path("/nonexistent-dir/snowfall-config.toml"))
        finally:
            if old is None: os.environ.pop("SNOWFALL_PROVIDER_PLANNER", None)
            else: os.environ["SNOWFALL_PROVIDER_PLANNER"] = old
    def test_production_code_never_imports_fakes(self):
        for rel in ("snowfall/brain/server.py", "snowfall/client/launcher.py", "snowfall/config.py"):
            src = (ROOT / rel).read_text()
            imports = [ln for ln in src.splitlines() if "import" in ln]
            self.assertFalse(any("fake" in ln.lower() for ln in imports), (rel, imports))
            self.assertNotIn("FakeClient", src, rel); self.assertNotIn("FakeProvider", src, rel)
    def test_startup_log_shows_no_fake(self):
        code = "from snowfall.config import load_config; c=load_config(); print('providers:', c.provider_planner, c.provider_decider, c.provider_realtime, c.provider_transcriber)"
        out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("fake", out.stdout.lower())

class TestFakeBrain(unittest.TestCase):
    def test_script_rebases_and_exhausts(self):
        brain = FakeBrain(script=SCRIPT)
        cmds = brain.next_commands(frame_seq=5, geometry_version=2)
        self.assertTrue(all(c.frame_seq == 5 and c.geometry_version == 2 for c in cmds))
        self.assertTrue(brain.exhausted); self.assertEqual(brain.next_commands(), [])
    def test_wrong_token_negotiation_refused_no_session(self):
        cfg = Config(); cfg.install_token = "expected-token"
        client = FakeClient(cfg)  # hello carries the configured token: matches
        self.assertTrue(client.negotiate().ok)
        bad = FakeClient(Config())  # brain expects a token, client sends none
        brain_cfg = Config(); brain_cfg.install_token = "expected-token"
        bad.negotiation = None
        from snowfall.protocol.negotiation import SessionNegotiation
        neg = SessionNegotiation(brain_cfg); out = neg.negotiate("session.create", bad.hello_body(), probe_data={})
        self.assertFalse(out.ok); self.assertEqual(out.error.code, "auth_failed")

if __name__ == "__main__": unittest.main()
