"""Fixture tests for tools/memory_status_report.py (Strix Study F3).

Synthetic /proc trees only -- no live SnowFall process is started or
required (a live-seat session is Volmarr's to observe; the reporter
must never be the reason SnowFall runs). Runs anywhere:

    python3 -m unittest tests.test_memory_status_report
    python3 -m pytest tests/test_memory_status_report.py
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import memory_status_report as msr  # noqa: E402

BOOT_ID = "11111111-2222-3333-4444-555555555555"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _stat(pid, comm, ppid):
    # pid (comm) state ppid ... -- parser reads ppid after the last ')'
    return "%d (%s) S %d %d 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0\n" % (
        pid, comm, ppid, pid)


def build_proc(root, with_backend=True):
    """Root 100 = snowfall-client (listener on 8765 + optional established
    connection to a Hugr Gate on 8387); child 101 = brain module."""
    _write(root / "sys/kernel/random/boot_id", BOOT_ID + "\n")
    _write(root / "meminfo",
           "MemTotal:       1000000 kB\nMemAvailable:    500000 kB\n")
    _write(root / "pressure/memory",
           "some avg10=0.00 avg60=0.00 avg300=0.00 total=1234\n"
           "full avg10=0.00 avg60=0.00 avg300=0.00 total=567\n")
    _write(root / "uptime", "1000.00 900.00\n")
    tcp = ["  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode"]
    # listener on 8765 (0x223D), inode 1111
    tcp.append("   0: 0100007F:223D 00000000:0000 0A 00000000:00000000 "
               "00:00000000 00000000     0        0 1111 1 0000000000000000 100 0 0 10 0")
    if with_backend:
        # established 127.0.0.1:* -> 127.0.0.1:8387 (0x20C3), inode 2222
        tcp.append("   1: 0100007F:C000 0100007F:20C3 01 00000000:00000000 "
                   "00:00000000 00000000     0        0 2222 1 0000000000000000 100 0 0 10 0")
    _write(root / "net/tcp", "\n".join(tcp) + "\n")
    _write(root / "net/tcp6",
           "  sl  local_address                         remote_address                        st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n")

    for pid, comm, ppid, rss_kb, cmdline in (
        (100, "snowfall-client", 1, 10240, "snowfall-client\x00"),
        (101, "python3", 100, 20480,
         "/usr/bin/python3\x00-m\x00snowfall.brain.__main__\x00"),
    ):
        base = root / str(pid)
        _write(base / "status",
               "Name:\t%s\nVmRSS:\t%d kB\n" % (comm, rss_kb))
        _write(base / "stat", _stat(pid, comm, ppid))
        _write(base / "cmdline", cmdline)
        (base / "fdinfo").mkdir(parents=True, exist_ok=True)
        (base / "fd").mkdir(parents=True, exist_ok=True)
    _write(root / "100/task/100/children", "101\n")
    _write(root / "101/task/101/children", "")
    os.symlink("socket:[1111]", root / "100/fd/3")
    if with_backend:
        os.symlink("socket:[2222]", root / "100/fd/4")
    return root


class TestStatus(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.proc = build_proc(Path(self._tmp.name) / "proc")

    def tearDown(self):
        self._tmp.cleanup()

    def test_shape_and_estimates(self):
        doc = msr.build_status(100, str(self.proc))
        self.assertEqual(doc["schema_version"], "1.0")
        self.assertEqual(doc["producer"], "snowfall-memory-status-reporter")
        self.assertEqual(doc["snapshot_flags"], ["approximate"])
        self.assertEqual(doc["boot_id"], BOOT_ID)
        self.assertEqual(doc["source_sequence"], 1000000)
        self.assertEqual(doc["root_pid"], 100)
        self.assertEqual(doc["tree_process_count"], 2)
        self.assertEqual(doc["child_count"], 1)
        # RSS labelled an estimate at every appearance, exact fixture bytes
        self.assertEqual(doc["resident_estimate_bytes"], 10240 * 1024)
        self.assertTrue(doc["resident_estimate_is_estimate"])
        self.assertEqual(doc["tree_resident_estimate_bytes"],
                         (10240 + 20480) * 1024)
        for entry in doc["processes"]:
            self.assertTrue(entry["resident_estimate_is_estimate"])
        self.assertEqual(doc["processes"][1]["pid"], 101)
        self.assertTrue(doc["processes"][1]["is_snowfall_entry"])
        # platform observations carry sources
        self.assertEqual(doc["platform_observations"]
                         ["host_mem_available_bytes"], 500000 * 1024)
        self.assertIn("psi_memory_some_total",
                      doc["platform_observations"])

    def test_field_count_bounded(self):
        doc = msr.build_status(100, str(self.proc))
        self.assertLessEqual(doc["field_count"], 64)

    def test_capture_buffer_absent_and_declared(self):
        doc = msr.build_status(100, str(self.proc))
        self.assertNotIn("capture_buffer_bytes", doc)
        self.assertTrue(any(a.startswith("capture_buffer_bytes")
                            for a in doc["declared_absences"]))

    def test_refusals_honest_empty_form(self):
        doc = msr.build_status(100, str(self.proc))
        self.assertEqual(doc["refusals"], [])
        self.assertEqual(doc["refusal_capability"],
                         "absent_no_memory_admission")

    def test_backend_observation_is_consumer_only(self):
        doc = msr.build_status(100, str(self.proc))
        self.assertEqual(doc["backend_relationship"], "consumer")
        obs = doc["backend_observations"]
        # exactly one: the listener socket must NOT appear as a backend
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0]["pid"], 100)
        self.assertEqual(obs[0]["remote_ip"], "127.0.0.1")
        self.assertEqual(obs[0]["remote_port"], 8387)
        self.assertEqual(obs[0]["remote_service"],
                         "hugrgate_decision_service")
        self.assertEqual(obs[0]["relationship"], "consumer_observation")

    def test_no_backend_observation_when_no_connection(self):
        with tempfile.TemporaryDirectory() as d:
            proc = build_proc(Path(d) / "proc", with_backend=False)
            doc = msr.build_status(100, str(proc))
            self.assertEqual(doc["backend_observations"], [])

    def test_discovery_by_port(self):
        self.assertEqual(
            msr.discover_pid_by_port(str(self.proc), 8765), 100)
        self.assertIsNone(msr.discover_pid_by_port(str(self.proc), 9999))

    def test_discovery_by_cmdline_finds_tree_root(self):
        # 101 is a SnowFall entry too, but its parent 100 is one as
        # well, so the root is 100.
        self.assertEqual(msr.discover_snowfall_root(str(self.proc)), 100)

    def test_missing_process(self):
        with self.assertRaises(LookupError):
            msr.build_status(999, str(self.proc))
        self.assertEqual(
            msr.main(["--pid", "999", "--proc-root", str(self.proc)]), 2)


class TestRefusalHelpers(unittest.TestCase):
    def test_unknown_category_maps_to_state_error_reason_preserved(self):
        out = msr.classify_refusal({
            "schema_version": "1.0", "category": "brand_new_refusal",
            "reason": "engine_said_no_verbatim",
            "retry_category": "terminal", "policy_generation": 7})
        self.assertEqual(out["category"], "state_error")
        self.assertEqual(out["reason"], "engine_said_no_verbatim")
        self.assertEqual(out["policy_generation"], 7)

    def test_known_category_passes_through(self):
        obj = {"schema_version": "1.0", "category": "op_rate",
               "reason": "op_rate_budget_exceeded",
               "retry_category": "retry_after_deadline",
               "policy_generation": 1, "retry_after_ms": 250,
               "unknown_future_field": "ignored"}
        self.assertIs(msr.classify_refusal(obj), obj)

    def test_unknown_major_version_rejected_never_downgraded(self):
        out = msr.classify_refusal({
            "schema_version": "2.0", "category": "op_rate",
            "reason": "op_rate_budget_exceeded"})
        self.assertEqual(out["category"], "state_error")
        self.assertEqual(out["reason"], "op_rate_budget_exceeded")
        self.assertEqual(out["rejected_schema_version"], "2.0")
        self.assertTrue(msr.accepts_schema_version("1.0"))
        self.assertTrue(msr.accepts_schema_version("1.7"))
        self.assertFalse(msr.accepts_schema_version("2.0"))


if __name__ == "__main__":
    unittest.main()
