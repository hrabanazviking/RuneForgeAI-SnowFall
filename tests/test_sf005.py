"""SF-005 acceptance battery. Fixture trees through the REAL snapshot code
are the component under test - no mocks-as-proof."""
import json, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from snowfall.config import Config, load_config
from snowfall.protocol.core import Journal
from snowfall.protocol.ax import (AXNode, AxSnapshotter, SnapshotRegistry, frame_rect_to_global_logical, frame_rect_to_global_pixels, global_logical_to_frame_rect, validate_table)

SECRET = "hunter2-fixture-secret"

def fixture_tree():
    return AXNode(role="window", name="Fixture", children=(
        AXNode(role="label", name="Welcome"),
        AXNode(role="button", name="Save", bounds=(10, 20, 80, 30), actions=("press",)),
        AXNode(role="entry", name="Username", bounds=(10, 60, 200, 30), actions=("activate",), editable=True),
        AXNode(role="group", children=(  # non-actionable container: pruned, children kept
            AXNode(role="button", name="Cancel", bounds=(100, 20, 80, 30), actions=("press",)),
            AXNode(role="check box", name="Remember me", bounds=(10, 100, 120, 24), actions=("toggle",)),
        )),
        AXNode(role="image", bounds=(300, 300, 16, 16)),  # unnamed non-informative: pruned
    ))

def snap(tree, cfg=None, journal=None, **kw):
    s = AxSnapshotter(cfg or Config(), journal=journal)
    kw.setdefault("frame_seq", 7); kw.setdefault("frame_width", 800); kw.setdefault("frame_height", 600)
    return s, s.handle_query({"query_id": "q1"}, tree, **kw)

class TestKnownTree(unittest.TestCase):
    def test_exact_expected_actionable_elements(self):
        _, (result, table) = snap(fixture_tree())
        got = [(e["role"], e["name"]) for e in table.elements]
        self.assertEqual(got, [("label", "Welcome"), ("button", "Save"), ("entry", "Username"), ("button", "Cancel"), ("check box", "Remember me")])
        self.assertEqual(result["type"], "ax.result"); self.assertEqual(result["query_id"], "q1")
        self.assertEqual(table.frame_seq, 7); self.assertFalse(table.truncated)
        save = table.elements[1]
        self.assertEqual(save["id"], f"{table.table_id}:1"); self.assertEqual(save["bounds"], [10, 20, 80, 30])
        self.assertEqual(save["actions"], ["press"]); self.assertFalse(save["editable"]); self.assertFalse(save["sensitive"])
        self.assertTrue(table.elements[2]["editable"])
        for e in table.elements: self.assertNotIn("value", e)
    def test_message_shape_and_receiver_validation(self):
        _, (_, table) = snap(fixture_tree())
        msg = table.to_message()
        self.assertEqual(msg["type"], "ax.elements"); self.assertIsNone(validate_table(msg))
        big = dict(msg); big["elements"] = [{"n": i, "role": "button"} for i in range(151)]
        err = validate_table(big); self.assertIsNotNone(err); self.assertEqual(err.code, "ax_table_too_large")
        leaky = dict(msg); leaky["elements"] = [{"n": 0, "role": "entry", "value": "x"}]
        self.assertEqual(validate_table(leaky).code, "ax_value_leak")

class TestCapTruncation(unittest.TestCase):
    def test_over_cap_tree_capped_and_flagged(self):
        kids = tuple(AXNode(role="button", name=f"B{i}", actions=("press",)) for i in range(200))
        _, (_, table) = snap(AXNode(role="window", children=kids))
        self.assertEqual(len(table.elements), 150); self.assertTrue(table.truncated)
        self.assertIsNone(validate_table(table.to_message()))
    def test_cap_is_config_driven(self):
        import os
        os.environ["SNOWFALL_AX_ELEMENT_CAP"] = "3"
        try: cfg = load_config(Path("/nonexistent/snowfall.toml"))
        finally: del os.environ["SNOWFALL_AX_ELEMENT_CAP"]
        self.assertEqual(cfg.ax_element_cap, 3)
        _, (_, table) = snap(fixture_tree(), cfg=cfg)
        self.assertEqual(len(table.elements), 3); self.assertTrue(table.truncated)

class TestSecureFields(unittest.TestCase):
    def tree_with_password(self):
        return AXNode(role="window", children=(
            AXNode(role="entry", name="Username", actions=("activate",), editable=True),
            AXNode(role="password", name="Password", editable=True, sensitive=True, value=SECRET, children=(
                AXNode(role="button", name="Show password", actions=("press",)),
            )),
            AXNode(role="entry", name="PIN", editable=True, sensitive=True, value="1234"),
        ))
    def test_secure_field_and_subtree_absent_entirely(self):
        _, (_, table) = snap(self.tree_with_password())
        names = [e["name"] for e in table.elements]
        self.assertEqual(names, ["Username", "PIN"])  # password + its child button absent (Wire 10.3)
        pin = table.elements[1]; self.assertTrue(pin["sensitive"]); self.assertNotIn("value", pin)
    def test_no_secret_in_message_log_or_journal(self):
        with tempfile.TemporaryDirectory() as td:
            jpath = Path(td) / "journal.jsonl"
            journal = Journal(path=jpath)
            _, (_, table) = snap(self.tree_with_password(), journal=journal)
            blobs = {"message": json.dumps(table.to_message()),
                     "journal_file": jpath.read_text(),
                     "journal_mem": json.dumps(journal.entries)}
            for where, blob in blobs.items():
                self.assertNotIn(SECRET, blob, where); self.assertNotIn("1234", blob, where)
                self.assertNotIn("Show password", blob, where)

class TestStaleness(unittest.TestCase):
    def test_superseded_ids_stale_no_guessed_action(self):
        s = AxSnapshotter(Config())
        _, t1 = s.handle_query({"query_id": "q1"}, fixture_tree(), frame_seq=1, frame_width=800, frame_height=600)
        reg = SnapshotRegistry(); reg.register(t1)
        el, err = reg.resolve(t1.elements[1]["id"], "c1")
        self.assertIsNotNone(el); self.assertIsNone(err)
        changed = AXNode(role="window", children=(AXNode(role="button", name="Other", actions=("press",)),))
        _, t2 = s.handle_query({"query_id": "q2"}, changed, frame_seq=2, frame_width=800, frame_height=600)
        reg.register(t2)
        el, res = reg.resolve(t1.elements[1]["id"], "c2")
        self.assertIsNone(el); self.assertEqual(res["status"], "stale"); self.assertFalse(res["ok"])
        for bad in ("nonsense", f"{t2.table_id}:99", f"{t2.table_id}:x", ""):
            el, res = reg.resolve(bad, "c3")
            self.assertIsNone(el); self.assertEqual(res["status"], "stale")

class TestUnchanged(unittest.TestCase):
    def test_identical_table_substitutes_unchanged_flag(self):
        s = AxSnapshotter(Config())
        _, t1 = s.handle_query({"query_id": "q1"}, fixture_tree(), frame_seq=1, frame_width=800, frame_height=600)
        _, t2 = s.handle_query({"query_id": "q2"}, fixture_tree(), frame_seq=2, frame_width=800, frame_height=600)
        self.assertTrue(t2.unchanged); self.assertEqual(t2.elements, []); self.assertEqual(t2.previous_table_id, t1.table_id)
        reg = SnapshotRegistry(); reg.register(t1); reg.register(t2)
        el, err = reg.resolve(t1.elements[1]["id"], "c1")
        self.assertIsNotNone(el); self.assertEqual(reg.current.frame_seq, 2)

class TestCoordinates(unittest.TestCase):
    ORIGIN = (10.0, 20.0); GLOBAL = (100.0, 50.0, 80.0, 40.0)
    def test_same_element_at_100_and_150_percent(self):
        r100 = global_logical_to_frame_rect(self.GLOBAL, self.ORIGIN, 1.0)
        r150 = global_logical_to_frame_rect(self.GLOBAL, self.ORIGIN, 1.5)
        self.assertEqual(r100, (90, 30, 80, 40)); self.assertEqual(r150, (135, 45, 120, 60))
        self.assertEqual(frame_rect_to_global_logical(r100, self.ORIGIN, 1.0), self.GLOBAL)
        self.assertEqual(frame_rect_to_global_logical(r150, self.ORIGIN, 1.5), self.GLOBAL)
    def test_roundtrip_and_global_pixels(self):
        for scale in (1.0, 1.25, 1.5, 2.0):
            rt = frame_rect_to_global_logical(global_logical_to_frame_rect(self.GLOBAL, self.ORIGIN, scale), self.ORIGIN, scale)
            # frame rects are integer pixels: round-trip is exact where the
            # scaled values are integral, else within one frame pixel.
            for got, want in zip(rt, self.GLOBAL): self.assertAlmostEqual(got, want, delta=1.0 / scale + 1e-9)
        self.assertEqual(frame_rect_to_global_pixels((90, 30, 80, 40), self.ORIGIN, 1.0), (100, 50, 80, 40))
        with self.assertRaises(ValueError): frame_rect_to_global_logical((0, 0, 1, 1), self.ORIGIN, 0)

if __name__ == "__main__": unittest.main()
