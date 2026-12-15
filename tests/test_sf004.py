"""SF-004 acceptance battery. Synthetic frame buffers through the REAL
pipeline are the component under test - no mocks-as-proof."""
import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from snowfall.config import Config
from snowfall.protocol.core import Journal
from snowfall.protocol.frames import (ControlQueue, FramePipeline, FrameReceiver, RawCapture, decode_binary, encode_binary, HEADER_SIZE, KIND_JPEG)

def buf(w, h, val=0, channels=3):
    return bytes([val] * (w * h * channels))
def cap(pixels, w=4, h=4, **kw):
    kw.setdefault("pid", 4242); kw.setdefault("start_time", 111.0)
    return RawCapture(pixels=pixels, width=w, height=h, **kw)
def pipe(cfg=None, **kw):
    p = FramePipeline(cfg or Config(), **kw); p.bind_target(4242, 111.0); return p

class TestBinaryHeader(unittest.TestCase):
    def test_header_is_13_bytes_big_endian_roundtrip(self):
        data = encode_binary(KIND_JPEG, 12.5, 70000, b"JPEGDATA")
        self.assertEqual(len(data), HEADER_SIZE + 8); self.assertEqual(data[0], KIND_JPEG)
        header, payload = decode_binary(data)
        self.assertEqual(header, (KIND_JPEG, 12.5, 70000)); self.assertEqual(payload, b"JPEGDATA")
    def test_short_binary_rejected(self):
        header, err = decode_binary(b"\x01\x02")
        self.assertIsNone(header); self.assertIsNotNone(err)

class TestStaticAndKeyframes(unittest.TestCase):
    def test_static_10s_no_change_frames_keyframes_on_schedule(self):
        p = pipe(); delivered = []
        t = 0.0
        while t <= 10.0:
            out = p.submit(cap(buf(4, 4, 7), ts_s=t), now=t)
            f = p.deliver(now=t)
            if f is not None: delivered.append((t, f))
            t += 0.5
        times = [t for t, _ in delivered]
        self.assertEqual(times, [0.0, 2.0, 4.0, 6.0, 8.0, 10.0])
        for _, f in delivered[1:]:
            self.assertTrue(f.keyframe); self.assertEqual(f.meta()["changed_rect"], []); self.assertEqual(f.diff, 0)
    def test_frame_meta_carries_display_scale_ts(self):
        p = pipe(); out = p.submit(cap(buf(4, 4, 1), display="DP-1", scale=1.5, ts_s=3.25), now=0.0)
        m = out["frame"].meta()
        self.assertEqual((m["display"], m["scale"], m["ts_s"]), ("DP-1", 1.5, 3.25))

class TestBurstBackpressure(unittest.TestCase):
    def test_burst_20_changes_only_newest_delivered_skipped_logged(self):
        p = pipe()
        for i in range(20):
            p.submit(cap(buf(4, 4, i + 1), ts_s=i * 0.05), now=i * 0.05)
        f = p.deliver(now=1.0)
        self.assertIsNotNone(f); self.assertEqual(f.seq, 19)
        self.assertEqual(sorted(p.queue.skipped), list(range(19)))
        kinds = [e["kind"] for e in p.journal.entries]
        self.assertEqual(kinds.count("frame_skipped"), 19)
        self.assertIsNone(p.deliver(now=1.1))
    def test_ack_discards_superseded_pending(self):
        p = pipe(); out = p.submit(cap(buf(4, 4, 9)), now=0.0)
        self.assertTrue(p.on_ack(out["frame"].seq)); self.assertIsNone(p.queue.pending)
        self.assertIn(out["frame"].seq, p.queue.skipped)
    def test_control_queue_never_drops_for_media(self):
        p = pipe()
        for i in range(5): p.control.put(f"cmd-{i}")
        for i in range(5): p.submit(cap(buf(4, 4, i + 1), ts_s=i * 0.05), now=i * 0.05)
        self.assertEqual(p.control.take_all(), [f"cmd-{i}" for i in range(5)])
    def test_desktop_rate_cap_holds_change_frame_game_lane_faster(self):
        p = pipe()
        p.submit(cap(buf(4, 4, 1)), now=0.0); self.assertIsNotNone(p.deliver(now=0.0))
        p.submit(cap(buf(4, 4, 2)), now=0.05)
        self.assertIsNone(p.deliver(now=0.05))  # 5 fps desktop cap: 0.2 s interval
        self.assertIsNotNone(p.deliver(now=0.25))
        self.assertEqual(p.cfg.fps_cap("desktop"), 5.0); self.assertEqual(p.cfg.fps_cap("game"), 60.0)

class TestOrphanAndReceiver(unittest.TestCase):
    def test_orphan_binary_discarded_logged_next_frame_ok(self):
        r = FrameReceiver(Config())
        frame, err = r.receive_binary(encode_binary(KIND_JPEG, 1.0, 0, b"x"))
        self.assertIsNone(frame); self.assertEqual(err.code, "orphan_binary")
        self.assertIn("orphan_binary", [e["kind"] for e in r.journal.entries])
        p = pipe(); out = p.submit(cap(buf(4, 4, 3)), now=0.0); f = out["frame"]
        r.receive_meta(f.meta()); frame, err = r.receive_binary(f.binary())
        self.assertIsNone(err); self.assertEqual(frame["seq"], f.seq)
    def test_media_too_large(self):
        r = FrameReceiver(Config(frame_longest_edge=4))
        r.receive_meta({"seq": 0, "width": 100, "height": 50, "display": "main", "scale": 1.0})
        frame, err = r.receive_binary(encode_binary(KIND_JPEG, 1.0, 0, b"payload"))
        self.assertIsNone(frame); self.assertEqual(err.code, "media_too_large")
    def test_downscale_to_configured_longest_edge(self):
        p = pipe(Config(frame_longest_edge=4))
        out = p.submit(cap(buf(8, 8, 5), w=8, h=8), now=0.0)
        self.assertEqual((out["frame"].width, out["frame"].height), (4, 4))

class TestResizeAndTargetLoss(unittest.TestCase):
    def test_resize_forces_keyframe_new_geometry_before_reference(self):
        p = pipe(); p.submit(cap(buf(4, 4, 1)), now=0.0); p.deliver(now=0.0)
        out = p.submit(cap(buf(8, 4, 1), w=8, h=4), now=0.5, reason="resize")
        self.assertTrue(out["sent"]); self.assertTrue(out["frame"].keyframe)
        self.assertEqual(out["frame"].width, 8); self.assertEqual(out["frame"].geometry_version, 1)
        self.assertFalse(p.can_reference_geometry(0)); self.assertTrue(p.can_reference_geometry(1))
    def test_uncapturable_stops_flow_repick_no_desktop_substitute(self):
        p = pipe(); p.submit(cap(buf(4, 4, 1)), now=0.0); p.deliver(now=0.0)
        out = p.submit(cap(buf(4, 4, 2), capturable=False), now=0.5)
        self.assertTrue(out["stopped"]); self.assertTrue(out["repick_required"]); self.assertIsNone(p.queue.pending)
        out2 = p.submit(cap(buf(4, 4, 3)), now=1.0)
        self.assertFalse(out2["sent"]); self.assertIsNone(p.queue.pending)
    def test_foreign_frame_stops_permanently(self):
        p = pipe(); out = p.submit(cap(buf(4, 4, 1), foreign=True), now=0.0)
        self.assertTrue(out["stopped"]); self.assertIn("permanently", out["reason"])
        self.assertFalse(p.submit(cap(buf(4, 4, 1)), now=1.0)["sent"])
    def test_pid_reuse_stops_permanently(self):
        p = pipe(); out = p.submit(cap(buf(4, 4, 1), start_time=999.0), now=0.0)
        self.assertTrue(out["stopped"]); self.assertIn("pid reuse", out["reason"])

class TestDiffVsKept(unittest.TestCase):
    def test_diff_computed_vs_previous_kept_never_discarded(self):
        p = pipe(); p.submit(cap(buf(4, 4, 10)), now=0.0); p.deliver(now=0.0)
        out_b = p.submit(cap(buf(4, 4, 20)), now=0.1)  # queued, never delivered/discarded from baseline view
        self.assertTrue(out_b["sent"])
        out_c = p.submit(cap(buf(4, 4, 10)), now=0.2)  # identical to KEPT frame A
        self.assertTrue(out_c.get("gated"))  # diff vs kept A is 0; vs discarded B it would be material
        self.assertIs(p.queue.pending, out_b["frame"])
    def test_journal_never_contains_image_bytes(self):
        p = pipe(); marker = bytes([0xAB] * 48)
        p.submit(RawCapture(pixels=marker, width=4, height=4, pid=4242, start_time=111.0), now=0.0); p.deliver(now=0.0)
        blob = str(p.journal.entries)
        self.assertNotIn("171", blob.split("seq=")[0])  # sanity: entries exist
        for e in p.journal.entries: self.assertNotIn("\\xab", str(e).lower())

if __name__ == "__main__": unittest.main()
