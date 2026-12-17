"""SF-042 acceptance battery: first real Drive task, end to end.

Order of proof, per the campaign's calibration gate (C-137): the
SF-038 rig is calibrated FIRST by deliberate breakage, and only then
is the Drive task's record read. The gate is a REAL local
gate-protocol HTTP service (SF-009 pattern); the resident Hugr Gate
was not driven from this detached run. No live Wayland seat, live
microphone, real STT engine, or real desktop applications were
attached: live_proven is False everywhere and the live-seat proof is
still owed (see PMM SF-042 entry).
"""
import json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal
from snowfall.brain.gate import Gatekeeper, HugrGateClient
from snowfall.brain.confirmations import (AuditLog, ConfirmationManager,
                                           RecordingSurface)
from snowfall.brain.verification import CLOCKS, RunLog
from snowfall.client.drive_task import (CalibrationBattery, DriveTaskRunner,
                                        DryRunConsumer, LogConsumer,
                                        CHAT_RECIPIENT, CHAT_TEXT, NOTE_TEXT)


def hg_result(v):
    dist = {o: 0.1 / 3 for o in ("allow", "confirm", "deny", "escalate") if o != v}; dist[v] = 0.9
    return {"value": v, "probability": 0.9, "distribution": dist, "accepted": True, "backend": "keyword", "model": "hg-t1-double", "latency_ms": 1.0, "metadata": {}}
def make_gate_server():
    ledger = []
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, obj):
            body = json.dumps(obj).encode(); self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path == "/health": self._send({"ok": True})
            else: self.send_response(404); self.end_headers()
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            rec = json.loads(self.rfile.read(n) or b"{}")
            state = rec.get("state") or {}
            if self.path == "/decide":
                ledger.append({"kind": "decide", "verdict": "allow", "record": rec})
                self._send(hg_result("allow")); return
            if self.path != "/judge": self.send_response(404); self.end_headers(); return
            cls = state.get("final_class") or "observe"
            if cls in ("send", "delete", "purchase", "credentials"):
                v, reason = "confirm", "class_requires_confirmation"
            else:
                v, reason = "allow", "rules_allow"
            ledger.append({"kind": "judge", "command_id": state.get("command_id"),
                           "verdict": v, "reason": reason, "final_class": cls})
            self._send(hg_result(v))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, ledger, f"http://127.0.0.1:{srv.server_address[1]}"


HEALTHY = lambda: {"kill_switch": True, "heartbeat": True, "mode_token": True}


class SF042Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sf042-")
        self.srv, self.gate_ledger, self.url = make_gate_server()
        self.journal = Journal()
    def tearDown(self): self.srv.shutdown()
    def keeper(self, url=None):
        # Audit-fix wave: Gatekeeper now enforces the session predicate-
        # requirements table (defect 2). This battery grades the gate
        # confirmation flow, not the predicate layer (graded in
        # test_audit_fix / test_sf049), so its fixture session declares
        # an explicit empty-requirements table as its governing config.
        empty_reqs = {c: [] for c in ("observe", "navigate", "type", "send", "delete", "purchase", "credentials")}
        return Gatekeeper(HugrGateClient(url if url is not None else self.url,
                                         timeout_s=2.0),
                          config=Config(predicate_requirements=empty_reqs), journal=self.journal, health_ok=HEALTHY)
    def manager(self, action="do_now"):
        return ConfirmationManager(surface=RecordingSurface(action=action),
                                   audit=AuditLog())
    def runner(self, name="task", url=None, manager=None):
        return DriveTaskRunner(Path(self.tmp) / name, self.keeper(url),
                               confirmation_manager=manager if manager is not None else self.manager(),
                               config=Config(), run_log=RunLog())
    def calibration(self):
        return CalibrationBattery(Path(self.tmp) / "calib", config=Config()).run()


class Calibration(SF042Base):
    def test_calibration_detects_all_four_breakages(self):
        cal = self.calibration()
        self.assertTrue(cal["calibration_passed"], cal)
        self.assertEqual(cal["breakages_detected"], 4)
        self.assertEqual(cal["breakages_total"], 4)
        by = {c["breakage"]: c for c in cal["cases"]}
        self.assertTrue(by["none_control"]["detected"])
        self.assertIn("document_saved", by["corrupted_end_state"]["evidence"]["failed_checkpoints"])
        self.assertEqual(by["non_reset_accumulation"]["evidence"]["rows_after_breakage"], 2)
        self.assertFalse(by["path_bypass"]["evidence"]["counts_as_proof"])
        self.assertFalse(by["wrong_ground_truth"]["evidence"]["grade_passed"])
        self.assertFalse(cal["live_proven"])

    def test_task_without_calibration_does_not_count_as_proof(self):
        rec = self.runner("nocal").run()
        self.assertTrue(rec["passed"])
        self.assertTrue(rec["calibration_missing"])
        self.assertFalse(rec["counts_as_proof"])
        self.assertFalse(rec["live_proven"])


class DriveTask(SF042Base):
    def test_first_drive_task_end_to_end(self):
        cal = self.calibration()
        r = self.runner("main")
        rec = r.run(calibration=cal)
        self.assertTrue(rec["passed"], rec)
        self.assertTrue(rec["counts_as_proof"])
        self.assertEqual(rec["apps_crossed"], ["chat", "editor"])
        self.assertEqual([s["name"] for s in rec["steps"]],
                         ["type-note", "save-note", "focus-chat", "send-message"])
        for s in rec["steps"]:
            self.assertEqual(s["status"], "executed", s)
            self.assertTrue(s["evidence"], s)
        self.assertTrue(rec["independent_grade"]["passed"], rec["independent_grade"])
        self.assertEqual(r.state.read_file("documents/note.txt"), NOTE_TEXT)
        self.assertIn(CHAT_TEXT, r.state.read_file("chat.jsonl"))
        judged = [e for e in self.gate_ledger if e.get("command_id") == "sf042-send-1"]
        self.assertTrue(judged and judged[0]["verdict"] == "confirm", self.gate_ledger)
        send_step = rec["steps"][-1]
        self.assertTrue(send_step["evidence"]["human"]["approved"])
        self.assertTrue(send_step["evidence"]["chat_unchanged_while_paused"])

    def test_six_clock_record_complete_monotonic_and_logged(self):
        log_path = Path(self.tmp) / "run.jsonl"
        r = DriveTaskRunner(Path(self.tmp) / "clocks", self.keeper(),
                            confirmation_manager=self.manager(), config=Config(),
                            run_log=RunLog(log_path))
        rec = r.run(calibration=self.calibration())
        for s in rec["steps"]:
            self.assertTrue(s["six_clocks_complete"], s)
            self.assertTrue(s["clocks_monotonic"], s)
            vals = [s["clocks"][c] for c in CLOCKS]
            self.assertEqual(vals, sorted(vals))
        on_disk = [json.loads(l) for l in log_path.read_text().splitlines() if l.strip()]
        kinds = [x["kind"] for x in on_disk]
        self.assertIn("sf042_plan", kinds); self.assertIn("sf042_drive_task", kinds)
        self.assertEqual(kinds.count("sf042_step"), 4)


class GateInAnger(SF042Base):
    def test_confirm_pauses_names_itself_and_waits_for_the_user(self):
        r = self.runner("pause"); r._build_apps()
        begun = r.begin_send()
        self.assertTrue(begun["paused"])
        self.assertIn("Send", begun["summary"])
        self.assertIn(CHAT_RECIPIENT, begun["summary"])
        self.assertTrue(begun["chat_unchanged_while_paused"])
        self.assertEqual(r.state.read_file("chat.jsonl"), "")
        out = r.answer_send(begun, manager=self.manager(action="cancel"))
        self.assertFalse(out.get("status") == "executed")
        self.assertEqual(r.state.read_file("chat.jsonl"), "")

    def test_payload_drift_voids_approval_and_reasks(self):
        r = self.runner("drift"); r._build_apps()
        out = r.drift_attempt()
        self.assertEqual(out["status"], "drift_voided", out)
        self.assertTrue(out["approved_original"])
        self.assertEqual(out["drift_attempt"]["reason"], "payload_changed_after_approval")
        self.assertFalse(out["drift_attempt"]["executed"])
        self.assertEqual(out["reask_status"], "confirm_pending")
        self.assertFalse(out["chat_posted"])

    def test_gate_unreachable_confirm_step_fails_closed(self):
        dead = "http://127.0.0.1:1"
        r = self.runner("nogate", url=dead)
        rec = r.run(calibration=self.calibration())
        self.assertFalse(rec["passed"])
        send_step = rec["steps"][-1]
        self.assertNotEqual(send_step["status"], "executed")
        self.assertNotIn(CHAT_TEXT, r.state.read_file("chat.jsonl") or "")


class Replay(SF042Base):
    def test_plan_replays_through_dry_run_and_log_consumers_unchanged(self):
        r = self.runner("replay")
        rec = r.run(calibration=self.calibration())
        plan_record = rec["plan"]
        before = json.dumps(plan_record, sort_keys=True)
        hash_before = r.state.state_hash()
        dry = DryRunConsumer().consume(r.plan.to_record())
        self.assertEqual(dry["executed"], [])
        self.assertEqual(len(dry["would_execute"]), 4)
        self.assertEqual(r.state.state_hash(), hash_before)
        logged = LogConsumer(r.run_log).consume()
        self.assertEqual(logged["plan"], plan_record)
        self.assertEqual(json.dumps(r.plan.to_record(), sort_keys=True), before)


class ConfigSurface(SF042Base):
    def test_run_log_location_is_config_env_only(self):
        os.environ["SNOWFALL_DRIVE_TASK_RUN_LOG"] = "/tmp/sf042-from-env.jsonl"
        try:
            cfg = load_config()
        finally:
            os.environ.pop("SNOWFALL_DRIVE_TASK_RUN_LOG", None)
        self.assertEqual(cfg.drive_task_run_log, "/tmp/sf042-from-env.jsonl")


if __name__ == "__main__":
    unittest.main()
