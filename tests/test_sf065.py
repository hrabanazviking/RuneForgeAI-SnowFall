"""SF-065 battery: terminal mastery (C-196). Real code paths only:
exit codes graded as verdicts, long processes awaited on real
signals (timeout and exited-without-signal named, never assumed),
the prompt proven returned before the loop closes, TUI navigation
by text grid with cursor read-back, and tasks proven by their own
output + exit status. Fixture shell backend; live_proven=False."""
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.client.terminal import (MemoryTerminalBackend, TerminalConfig,
    TerminalProofError, TerminalRefused, TerminalService, TerminalTimeout,
    parse_grid, verdict_for)
from snowfall.config import load_config

class FakeClock:
    def __init__(self): self.now = 1000.0; self.sleeps = []
    def __call__(self): return self.now
    def sleep(self, ms): self.sleeps.append(ms); self.now += ms / 1000.0

def make_service(**cfgkw):
    clock = FakeClock(); backend = MemoryTerminalBackend()
    svc = TerminalService(backend, config=TerminalConfig(**cfgkw),
                          clock=clock, sleeper=clock.sleep)
    return svc, backend, clock

class VerdictTests(unittest.TestCase):
    def test_zero_is_success(self):
        v = verdict_for(0); self.assertTrue(v.ok); self.assertEqual(v.kind, "success")
    def test_nonzero_is_failure_with_code(self):
        v = verdict_for(3); self.assertFalse(v.ok); self.assertEqual(v.exit_code, 3)
        self.assertIn("3", v.describe())
    def test_127_is_named_not_found(self):
        v = verdict_for(127); self.assertEqual(v.kind, "not_found")
        self.assertIn("not found", v.describe())
    def test_signal_death_is_named(self):
        v = verdict_for(None, "SIGKILL"); self.assertEqual(v.kind, "signalled")
        self.assertIn("SIGKILL", v.describe()); self.assertFalse(v.ok)
    def test_no_verdict_before_exit(self):
        with self.assertRaises(TerminalRefused): verdict_for(None)

class LoopProofTests(unittest.TestCase):
    def test_run_proven_by_exit_and_output(self):
        svc, _, _ = make_service()
        r = svc.run("echo hello world", expect_output="hello")
        self.assertTrue(r.proven, r.reasons); self.assertEqual(r.exit_code, 0)
        self.assertTrue(r.prompt_returned); self.assertFalse(r.live_proven)
    def test_nonzero_default_expectation_unproven(self):
        svc, _, _ = make_service()
        r = svc.run("false")
        self.assertFalse(r.proven); self.assertTrue(any("exit 1" in x for x in r.reasons))
    def test_expected_failure_code_proves(self):
        svc, _, _ = make_service()
        r = svc.run("false", expect_exit=1); self.assertTrue(r.proven, r.reasons)
    def test_output_mismatch_names_missing_text(self):
        svc, _, _ = make_service()
        r = svc.run("echo hello", expect_output="goodbye")
        self.assertFalse(r.proven); self.assertTrue(any("goodbye" in x for x in r.reasons))
    def test_unknown_command_is_127_verdict(self):
        svc, _, _ = make_service()
        r = svc.run("frobnicate --fast", expect_exit=127)
        self.assertTrue(r.proven, r.reasons); self.assertEqual(r.verdict.kind, "not_found")
        self.assertIn("command not found", r.output)
    def test_prompt_not_returned_unproves(self):
        svc, backend, _ = make_service(); backend.show_prompt = False
        r = svc.run("echo hi")
        self.assertFalse(r.proven); self.assertFalse(r.prompt_returned)
        self.assertTrue(any("prompt" in x for x in r.reasons))
    def test_signalled_process_unproven_and_named(self):
        svc, backend, _ = make_service()
        backend.register("boom", lambda a, s: {"exit_code": 137, "signal": "SIGKILL", "chunks": []})
        r = svc.run("boom")
        self.assertFalse(r.proven); self.assertEqual(r.verdict.kind, "signalled")
    def test_empty_and_oversize_commands_refused(self):
        svc, _, _ = make_service(max_command_chars=8)
        with self.assertRaises(TerminalRefused): svc.run("   ")
        with self.assertRaises(TerminalRefused): svc.run("echo waytoolong")
    def test_disabled_terminal_refused(self):
        svc, _, _ = make_service(enabled=False)
        with self.assertRaises(TerminalRefused): svc.run("echo hi")

class AwaitSignalTests(unittest.TestCase):
    def _long(self, backend, chunks=3):
        backend.register("slow", lambda a, s: {"exit_code": 0, "chunks": [[f"line{i}"] for i in range(chunks)]})
    def test_long_process_awaited_on_real_signals(self):
        svc, backend, _ = make_service(); self._long(backend)
        h = svc.start("slow")
        a = svc.await_signal(h, "output"); self.assertEqual(a.signal, "output")
        svc.await_signal(h, "exited")
        self.assertEqual(h.state, "exited"); self.assertEqual(h.output, "line0\nline1\nline2")
    def test_busy_terminal_refuses_second_command(self):
        svc, backend, _ = make_service(); self._long(backend)
        svc.start("slow")
        with self.assertRaises(TerminalRefused): svc.run("echo nope")
    def test_await_timeout_names_the_signal(self):
        svc, backend, _ = make_service(await_timeout_ms=20.0, poll_interval_ms=5.0)
        backend.register("stuck", lambda a, s: {"exit_code": 0, "chunks": [["x"]] * 100000})
        h = svc.start("stuck")
        with self.assertRaises(TerminalTimeout) as cm: svc.await_signal(h, "exited")
        self.assertIn("exited", str(cm.exception))
    def test_exited_without_awaited_signal_is_named(self):
        svc, backend, _ = make_service()
        backend.register("quiet", lambda a, s: {"exit_code": 0, "chunks": []})
        h = svc.start("quiet")
        with self.assertRaises(TerminalRefused) as cm: svc.await_signal(h, "output")
        self.assertIn("output", str(cm.exception))

class GridTuiTests(unittest.TestCase):
    def test_grid_find_region_and_bounds(self):
        g = parse_grid("alpha beta\ngamma alpha\n")
        self.assertEqual(g.find("beta"), (0, 6)); self.assertEqual(len(g.find_all("alpha")), 2)
        self.assertEqual(g.region(0, 0), ("alpha beta",))
        with self.assertRaises(TerminalRefused): g.line(9)
    def test_navigate_to_label_with_readback(self):
        svc, backend, _ = make_service()
        backend.set_screen(["File  Edit  View", "  [Save]  [Quit]", "status: ready"])
        nav = svc.navigate_to("Save")
        self.assertEqual((nav.row, nav.col), (1, 3))
        self.assertEqual(backend.read_cursor(), (1, 3)); self.assertFalse(nav.live_proven)
    def test_navigate_missing_label_refused_never_guessed(self):
        svc, backend, _ = make_service()
        backend.set_screen(["nothing here"])
        with self.assertRaises(TerminalRefused): svc.navigate_to("Missing")
        self.assertEqual(backend.key_log, [])

class TaskProofTests(unittest.TestCase):
    def test_task_proven_when_every_step_proves(self):
        svc, _, _ = make_service()
        p = svc.prove_task([{"command": "echo one", "expect_output": "one"},
                            {"command": "pwd", "expect_output": "/home/fixture"}])
        self.assertTrue(p.proven); self.assertEqual(p.failed_step, -1)
    def test_task_names_the_failing_step(self):
        svc, _, _ = make_service()
        p = svc.prove_task(["echo ok", {"command": "false"}, "echo never"])
        self.assertFalse(p.proven); self.assertEqual(p.failed_step, 1)

class ConfigTests(unittest.TestCase):
    def test_example_toml_carries_terminal_section(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        self.assertTrue(c.terminal_enabled); self.assertEqual(c.terminal_await_timeout_ms, 30000.0)
        self.assertEqual(c.terminal_max_command_chars, 4096); self.assertTrue(c.terminal_require_prompt_proof)
    def test_env_override(self):
        os.environ["SNOWFALL_TERMINAL_MAX_COMMAND_CHARS"] = "99"
        try: c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        finally: del os.environ["SNOWFALL_TERMINAL_MAX_COMMAND_CHARS"]
        self.assertEqual(c.terminal_max_command_chars, 99)

if __name__ == "__main__": unittest.main()
