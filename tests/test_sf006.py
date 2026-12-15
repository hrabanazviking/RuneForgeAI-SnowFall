"""SF-006 acceptance battery. The REAL dispatcher, frame registry and
SF-005 snapshot registry are the components under test - no mocks-as-proof.
Real input injection is Wave 4; executions here are the dispatcher's
recorded client-interface records."""
import json, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from snowfall.config import Config
from snowfall.protocol.core import Journal
from snowfall.protocol.ax import AXNode, AxSnapshotter, SnapshotRegistry
from snowfall.protocol.commands import (VERBS, Command, CommandDispatcher, command_from_dict)

SECRET = "hunter2-fixture-secret"

def dispatcher(mode="drive", **kw):
    d = CommandDispatcher(Config(), session_mode=mode, **kw)
    d.note_frame(5, geometry_version=2, target_id="app:fixture")
    return d

def cmd(cid, verb, seq=0, **kw):
    kw.setdefault("task_id", "task-1")
    return Command(cmd_id=cid, verb=verb, seq=seq, **kw)

def fixture_snapshot(d):
    tree = AXNode(role="window", name="Fixture", children=(
        AXNode(role="button", name="Save", bounds=(10, 20, 80, 30), actions=("press",)),
        AXNode(role="entry", name="Username", bounds=(10, 60, 200, 30), actions=("activate",), editable=True),
    ))
    s = AxSnapshotter(Config())
    _, table = s.handle_query({"query_id": "q1"}, tree, frame_seq=5, frame_width=800, frame_height=600, geometry_version=2)
    reg = SnapshotRegistry(); reg.register(table)
    d.snapshots = reg
    return table

class TestEveryVerb(unittest.TestCase):
    def test_every_verb_round_trips_to_recorded_result(self):
        d = dispatcher()
        table = fixture_snapshot(d)
        el = table.elements[0]["id"]
        specs = {
            "move": dict(target={"x": 10, "y": 20}), "click": dict(target={"x": 10, "y": 20}),
            "drag": dict(target={"x": 10, "y": 20}), "scroll": dict(target={"x": 10, "y": 20}),
            "key": dict(args="Return"), "type": dict(args="hello", text_len=5),
            "activate": dict(element=el), "wait": dict(args="100"),
            "annotate": dict(args="look here"), "say": dict(args="working on it"), "done": dict(),
        }
        self.assertEqual(tuple(specs), VERBS)
        for i, verb in enumerate(VERBS):
            res = d.dispatch(cmd(f"v-{verb}", verb, seq=i, frame_seq=5, geometry_version=2, **specs[verb]))
            self.assertEqual(res["status"], "ok", verb); self.assertTrue(res["ok"], verb)
            self.assertEqual(res["cmd_id"], f"v-{verb}")
        self.assertEqual([e["verb"] for e in d.executions], list(VERBS))
        by_verb = {e["verb"]: e for e in d.executions}
        self.assertEqual(by_verb["activate"]["via"], "ax-press")
        self.assertEqual(by_verb["click"]["via"], "hid-events")
        self.assertFalse(by_verb["say"]["posted_input"]); self.assertFalse(by_verb["annotate"]["posted_input"])
    def test_invented_verb_rejected_never_improvised(self):
        d = dispatcher()
        res = d.dispatch(cmd("bad-1", "teleport", frame_seq=5))
        self.assertEqual(res["status"], "rejected"); self.assertFalse(res["ok"]); self.assertEqual(res["error"], "bad_command")
        self.assertEqual(d.executions, [])
    def test_wire_lines_round_trip_and_invented_verb_rejected(self):
        d = dispatcher()
        out = d.dispatch_wire_batch({"task_id": "task-1", "commands": [
            {"cmd_id": "w1", "line": "click", "frame_seq": 5, "target": {"x": 3, "y": 4}},
            {"cmd_id": "w2", "line": "say hello there"},
            {"cmd_id": "w3", "line": "explode now"},
        ]})
        self.assertIsNone(out.error)
        self.assertEqual([r["status"] for r in out.results], ["ok", "ok", "rejected"])
        self.assertEqual([e["verb"] for e in d.executions], ["click", "say"])

class TestIdempotency(unittest.TestCase):
    def test_same_cmd_id_twice_one_execution_two_identical_results(self):
        d = dispatcher()
        c = cmd("dup-1", "click", frame_seq=5, target={"x": 1, "y": 2})
        r1 = d.dispatch(c); r2 = d.dispatch(c)
        self.assertEqual(r1, r2); self.assertEqual(len(d.executions), 1)
        out = d.dispatch_batch([cmd("dup-1", "click", frame_seq=5, target={"x": 9, "y": 9})])
        self.assertEqual(out.results[0], r1); self.assertEqual(len(d.executions), 1)

class TestStaleness(unittest.TestCase):
    def test_click_on_superseded_frame_stale_no_input_then_rebased_succeeds(self):
        d = dispatcher()
        stale = d.dispatch(cmd("s-1", "click", frame_seq=4, target={"x": 1, "y": 2}))
        self.assertEqual(stale["status"], "stale"); self.assertEqual(stale["error"], "stale_target"); self.assertFalse(stale["ok"])
        self.assertEqual(d.executions, [])
        ok = d.dispatch(cmd("s-2", "click", frame_seq=5, target={"x": 1, "y": 2}))
        self.assertEqual(ok["status"], "ok"); self.assertEqual(len(d.executions), 1)
    def test_resize_and_retarget_are_stale(self):
        d = dispatcher()
        r = d.dispatch(cmd("s-3", "click", frame_seq=5, geometry_version=1, target={"x": 1, "y": 2}))
        self.assertEqual(r["status"], "stale")
        r = d.dispatch(cmd("s-4", "click", frame_seq=5, target={"x": 1, "y": 2, "app": "app:other"}))
        self.assertEqual(r["status"], "stale")
        self.assertEqual(d.executions, [])
    def test_frame_age_window_stale(self):
        d = dispatcher(freshness_window_ms=100)
        r = d.dispatch(cmd("s-5", "click", frame_seq=5, frame_age_ms=5000, target={"x": 1, "y": 2}))
        self.assertEqual(r["status"], "stale")
        r = d.dispatch(cmd("s-6", "click", frame_seq=5, frame_age_ms=10, target={"x": 1, "y": 2}))
        self.assertEqual(r["status"], "ok")
    def test_superseded_snapshot_element_stale(self):
        d = dispatcher()
        s = AxSnapshotter(Config())
        tree = AXNode(role="window", name="Fixture", children=(AXNode(role="button", name="Save", bounds=(10, 20, 80, 30), actions=("press",)),))
        _, table = s.handle_query({"query_id": "q1"}, tree, frame_seq=5, frame_width=800, frame_height=600, geometry_version=2)
        reg = SnapshotRegistry(); reg.register(table); d.snapshots = reg
        el = table.elements[0]["id"]
        ok = d.dispatch(cmd("s-7", "activate", frame_seq=5, element=el))
        self.assertEqual(ok["status"], "ok")
        _, t2 = s.handle_query({"query_id": "q2"}, AXNode(role="window", children=(AXNode(role="button", name="Other", actions=("press",)),)), frame_seq=5, frame_width=800, frame_height=600, geometry_version=2)
        self.assertNotEqual(t2.table_id, table.table_id)
        d.snapshots.register(t2)
        r = d.dispatch(cmd("s-8", "activate", frame_seq=5, element=el))
        self.assertEqual(r["status"], "stale"); self.assertEqual(len(d.executions), 1)

class TestActivate(unittest.TestCase):
    def test_activate_on_ax_element_no_pointer_coordinates(self):
        d = dispatcher(); table = fixture_snapshot(d)
        c = cmd("a-1", "activate", frame_seq=5, element=table.elements[1]["id"])
        self.assertIsNone(c.target)
        res = d.dispatch(c)
        self.assertEqual(res["status"], "ok"); self.assertEqual(res["observed"]["via"], "ax-press")
        self.assertNotIn("x", json.dumps(d.executions[0].get("target")) if d.executions[0].get("target") else "")

class TestOrdering(unittest.TestCase):
    def test_out_of_order_executed_strictly_in_sequence_order(self):
        d = dispatcher()
        batch = [cmd("o-3", "say", seq=3, args="third"), cmd("o-1", "say", seq=1, args="first"), cmd("o-2", "click", seq=2, frame_seq=5, target={"x": 1, "y": 1})]
        out = d.dispatch_batch(batch)
        self.assertEqual([r["cmd_id"] for r in out.results], ["o-1", "o-2", "o-3"])
        self.assertEqual([e["cmd_id"] for e in d.executions], ["o-1", "o-2", "o-3"])

class TestBatchValidity(unittest.TestCase):
    def test_batch_missing_cmd_id_or_line_invalid_in_full(self):
        d = dispatcher()
        out = d.dispatch_wire_batch({"task_id": "task-1", "commands": [
            {"cmd_id": "b-1", "line": "say hi"}, {"line": "say no id"}]})
        self.assertIsNotNone(out.error); self.assertEqual(out.error.code, "bad_command"); self.assertEqual(out.results, [])
        out = d.dispatch_wire_batch({"task_id": "task-1", "commands": [
            {"cmd_id": "b-2", "line": "say hi"}, {"cmd_id": "b-3"}]})
        self.assertIsNotNone(out.error); self.assertEqual(out.results, []); self.assertEqual(d.executions, [])
    def test_commands_after_done_skipped_and_reported(self):
        d = dispatcher()
        out = d.dispatch_batch([
            cmd("d-1", "say", seq=1, args="finishing"), cmd("d-2", "done", seq=2),
            cmd("d-3", "click", seq=3, frame_seq=5, target={"x": 1, "y": 2}),
            cmd("d-4", "say", seq=4, args="too late")])
        self.assertEqual([r["status"] for r in out.results], ["ok", "ok", "cancelled", "cancelled"])
        self.assertTrue(out.results[2]["skipped"]); self.assertEqual(out.results[2]["error"], "skipped_after_done")
        self.assertEqual([e["cmd_id"] for e in d.executions], ["d-1", "d-2"])
        later = d.dispatch(cmd("d-5", "say", args="new batch same task"))
        self.assertEqual(later["status"], "cancelled")
        other = d.dispatch(cmd("d-6", "say", task_id="task-2", args="new task"))
        self.assertEqual(other["status"], "ok")

class TestModeOverride(unittest.TestCase):
    def test_override_raising_rejected_lowering_allowed(self):
        d = dispatcher(mode="background")
        r = d.dispatch(cmd("m-1", "click", frame_seq=5, target={"x": 1, "y": 2}, mode="drive"))
        self.assertEqual(r["status"], "rejected"); self.assertEqual(d.executions, [])
        r = d.dispatch(cmd("m-2", "click", frame_seq=5, target={"x": 1, "y": 2}, mode="dry-run"))
        self.assertEqual(r["status"], "ok"); self.assertEqual(r["observed"]["via"], "dry-run")
        self.assertFalse(d.executions[0]["posted_input"])
    def test_dry_run_records_without_input_and_guide_refuses_input(self):
        d = dispatcher(mode="dry-run")
        r = d.dispatch(cmd("m-3", "click", frame_seq=5, target={"x": 1, "y": 2}))
        self.assertEqual(r["status"], "ok"); self.assertEqual(r["observed"]["via"], "dry-run")
        g = dispatcher(mode="guide")
        r = g.dispatch(cmd("m-4", "click", frame_seq=5, target={"x": 1, "y": 2}))
        self.assertEqual(r["status"], "rejected"); self.assertEqual(g.executions, [])
        r = g.dispatch(cmd("m-5", "annotate", args="here"))
        self.assertEqual(r["status"], "ok")

class TestFailuresAndJournal(unittest.TestCase):
    def test_missing_target_fails_no_target_app_and_bad_risk_rejected(self):
        d = dispatcher()
        r = d.dispatch(cmd("f-1", "click", frame_seq=5))
        self.assertEqual(r["status"], "failed"); self.assertEqual(r["error"], "no_target_app")
        r = d.dispatch(cmd("f-2", "activate", frame_seq=5))
        self.assertEqual(r["status"], "failed"); self.assertEqual(r["error"], "no_target_app")
        r = d.dispatch(cmd("f-3", "say", risk="extreme"))
        self.assertEqual(r["status"], "rejected"); self.assertEqual(d.executions, [])
    def test_typed_secret_never_in_journal_records_or_results(self):
        with tempfile.TemporaryDirectory() as td:
            jpath = Path(td) / "journal.jsonl"; journal = Journal(path=jpath)
            d = CommandDispatcher(Config(), journal=journal, session_mode="drive")
            d.note_frame(5, geometry_version=2)
            res = d.dispatch(command_from_dict({"cmd_id": "t-1", "verb": "type", "task_id": "task-1", "frame_seq": 5, "text": SECRET, "target": {"x": 1, "y": 2}}))
            self.assertEqual(res["status"], "ok")
            blobs = {"journal_file": jpath.read_text(), "journal_mem": json.dumps(journal.entries),
                     "executions": json.dumps(d.executions), "result": json.dumps(res)}
            for where, blob in blobs.items(): self.assertNotIn(SECRET, blob, where)
            self.assertEqual(d.executions[0]["text_len"], len(SECRET))

if __name__ == "__main__": unittest.main()
