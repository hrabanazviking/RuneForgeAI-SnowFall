"""SF-001 acceptance battery. Real processes, real sockets, no mocks."""
import os, re, socket, subprocess, sys, tempfile, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from snowfall.config import Config, load_config, ensure_first_run_config
from snowfall.brain.server import BrainServer
from snowfall.client.launcher import BrainHandle, brain_answers

def free_port():
    s = socket.socket(); s.bind(("localhost", 0)); p = s.getsockname()[1]; s.close(); return p

class TestConfig(unittest.TestCase):
    def test_first_run_config_is_dry_run(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            path, created = ensure_first_run_config(p)
            self.assertTrue(created)
            cfg = load_config(p)
            self.assertEqual(cfg.mode, "dry-run")
            path2, created2 = ensure_first_run_config(p)
            self.assertFalse(created2)
    def test_env_override(self):
        port = free_port()
        old = dict(os.environ)
        try:
            os.environ["SNOWFALL_PORT"] = str(port); os.environ["SNOWFALL_HOST"] = "localhost"
            with tempfile.TemporaryDirectory() as d:
                cfg = load_config(Path(d) / "none.toml")
            self.assertEqual(cfg.port, port)
        finally:
            os.environ.clear(); os.environ.update(old)

class TestEndpointMove(unittest.TestCase):
    def test_env_var_endpoint_move_live_connect(self):
        port = free_port()
        env = dict(os.environ); env["SNOWFALL_HOST"] = "localhost"; env["SNOWFALL_PORT"] = str(port)
        env["SNOWFALL_CONFIG"] = str(Path(tempfile.mkdtemp()) / "c.toml")
        env["PYTHONPATH"] = str(ROOT)
        proc = subprocess.Popen([sys.executable, "-m", "snowfall.brain"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            cfg = Config(host="localhost", port=port)
            deadline = time.monotonic() + 10
            ok = False
            while time.monotonic() < deadline:
                if brain_answers(cfg): ok = True; break
                time.sleep(0.05)
            self.assertTrue(ok, "brain did not answer on env-moved endpoint")
        finally:
            proc.terminate(); proc.wait(timeout=5)

class TestLauncher(unittest.TestCase):
    def test_spawn_own_brain_quit_kills_exactly_it(self):
        cfg = Config(host="localhost", port=free_port())
        handle = BrainHandle(cfg).ensure()
        self.assertTrue(handle.spawned)
        pid = handle.process.pid
        self.assertTrue(brain_answers(cfg))
        handle.close()
        self.assertFalse(brain_answers(cfg))
        with self.assertRaises(ProcessLookupError): os.kill(pid, 0)
    def test_adopt_existing_brain_quit_leaves_it(self):
        cfg = Config(host="localhost", port=free_port())
        server = BrainServer(cfg).start()
        try:
            handle = BrainHandle(cfg).ensure()
            self.assertFalse(handle.spawned)
            handle.close()
            self.assertTrue(brain_answers(cfg), "adopted brain must survive client quit")
        finally:
            server.stop()

class TestHygiene(unittest.TestCase):
    def test_no_ip_literals_in_code(self):
        pat = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
        hits = []
        for f in (ROOT / "snowfall").rglob("*.py"):
            for i, line in enumerate(f.read_text().splitlines(), 1):
                if pat.search(line): hits.append(f"{f}:{i}:{line.strip()}")
        self.assertEqual(hits, [], "IP literals in code: " + "; ".join(hits))
    def test_no_service_artefacts(self):
        bad = []
        for f in ROOT.rglob("*"):
            if ".git" in f.parts or "__pycache__" in f.parts: continue
            if f.is_file() and (f.suffix in (".service", ".timer", ".socket") or "systemd" in f.name): bad.append(str(f))
        self.assertEqual(bad, [])
        for name in ("build.sh", "Makefile", "pyproject.toml"):
            text = (ROOT / name).read_text()
            self.assertNotIn("systemctl", text); self.assertNotIn("enable --now", text)
    def test_one_command_build(self):
        r = subprocess.run(["./build.sh"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("snowfall build ok", r.stdout)

if __name__ == "__main__": unittest.main()
