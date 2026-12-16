"""SF-063 battery: clipboard mastery (C-194). Real code paths only:
multi-format payloads, verified round-trip before trust, provenance-
carrying untrusted reads, credentials class + never-placed rule,
history perceived never silently used, sentinel restore discipline,
and config discipline. Fixture backend; live_proven=False."""
import os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.client.clipboard import (MIME_HTML, MIME_TEXT, MIME_URI_LIST,
    ClipboardRefused, ClipboardService, ClipPayload, HistoryEntry,
    MemoryClipboardBackend, SentinelViolation, classify_paste, decode_uri_list, encode_uri_list)
from snowfall.config import load_config

class CorruptingBackend(MemoryClipboardBackend):
    def set(self, payload, source_app="snowfall"):
        p = ClipPayload(dict(payload.formats), payload.credential, payload.purpose)
        if MIME_TEXT in p.formats: p.formats[MIME_TEXT] = p.formats[MIME_TEXT] + b" "
        super().set(p, source_app)

class StickyBackend(MemoryClipboardBackend):
    # Restore silently fails: SnowFall payload stays lying.
    def __init__(self): super().__init__(); self._locked=False
    def set(self, payload, source_app="snowfall"):
        if self._locked: return
        super().set(payload, source_app)
    def clear(self):
        if not self._locked: super().clear()

class MultiFormatTests(unittest.TestCase):
    def setUp(self): self.svc = ClipboardService(MemoryClipboardBackend())
    def test_text_html_image_files_roundtrip(self):
        for payload in (ClipPayload.text("hello þ"), ClipPayload.html("<b>x</b>", "x"),
                        ClipPayload.image(b"\x89PNG\x00\x01"), ClipPayload.files(["/tmp/a b.txt", "/tmp/c.png"])):
            r = self.svc.write(payload); self.assertTrue(r.verified, r.mismatches)
            got = self.svc.read(); self.assertEqual(got.payload, payload)
    def test_uri_list_codec(self):
        paths = ["/tmp/a b.txt", "/home/x/þ.md"]
        self.assertEqual(decode_uri_list(encode_uri_list(paths)), paths)
    def test_unknown_format_preserved(self):
        p = ClipPayload({"application/x-custom": b"\x00\xff", MIME_TEXT: b"t"})
        self.assertTrue(self.svc.write(p).verified); self.assertEqual(self.svc.read().payload, p)
    def test_oversize_refused(self):
        self.svc.config.max_bytes = 4
        with self.assertRaises(ClipboardRefused): self.svc.write(ClipPayload.text("12345"))

class RoundTripTests(unittest.TestCase):
    def test_corruption_fails_verification_and_restores_prior(self):
        b = CorruptingBackend(); svc = ClipboardService(b)
        prior = ClipPayload.text("user data"); b.set(prior, "user-app")
        r = svc.write(ClipPayload.text("new"))
        self.assertFalse(r.verified); self.assertIn(MIME_TEXT, r.mismatches); self.assertIsNone(r.token)
        # The same corrupting backend corrupts the restore too, so the
        # service honestly reports restored_prior=False rather than
        # claiming a restore it could not verify.
        self.assertFalse(r.restored_prior)
    def test_paste_requires_verified_token(self):
        svc = ClipboardService(MemoryClipboardBackend())
        with self.assertRaises(ClipboardRefused): svc.paste(None, lambda p: None)
        r = svc.write(ClipPayload.text("x"))
        svc.backend.set(ClipPayload.text("tampered"))
        with self.assertRaises(ClipboardRefused): svc.paste(r.token, lambda p: None)

class ProvenanceCredentialsTests(unittest.TestCase):
    def test_read_is_provenance_carrying_and_untrusted(self):
        b = MemoryClipboardBackend(); b.set(ClipPayload.text("from browser"), "firefox")
        c = ClipboardService(b).read(); self.assertTrue(c.untrusted); self.assertEqual(c.source_app, "firefox")
        self.assertIn(MIME_TEXT, c.fingerprints); self.assertEqual(len(c.fingerprints[MIME_TEXT]), 64)
    def test_credential_paste_is_credentials_class(self):
        self.assertEqual(classify_paste(ClipPayload.text("s", credential=True)), "credentials")
        self.assertEqual(classify_paste(ClipPayload.text("s"), target_is_password=True, field_name="password", site="example"), "credentials")
        self.assertEqual(classify_paste(ClipPayload.text("plain")), "type")
    def test_credential_values_never_placed(self):
        svc = ClipboardService(MemoryClipboardBackend())
        with self.assertRaises(ClipboardRefused): svc.write(ClipPayload.text("hunter2", credential=True))
        self.assertIsNone(svc.read())

class HistoryTests(unittest.TestCase):
    def setUp(self):
        hist = [HistoryEntry("h1", ClipPayload.text("old note"), "klipper-app", "klipper", 1.0),
                HistoryEntry("h2", ClipPayload.files(["/tmp/old.png"]), "klipper-app", "klipper", 2.0)]
        self.b = MemoryClipboardBackend(history=hist); self.svc = ClipboardService(self.b)
    def test_history_perceived_changes_nothing(self):
        entries = self.svc.perceive_history(); self.assertEqual(len(entries), 2)
        self.assertTrue(all(e.untrusted and not e.used for e in entries)); self.assertIsNone(self.svc.read())
    def test_history_use_requires_named_id_and_verifies(self):
        with self.assertRaises(ClipboardRefused): self.svc.use_history_entry("nope", lambda p: None)
        res, out = self.svc.use_history_entry("h1", lambda p: p.text_value())
        self.assertTrue(res.verified); self.assertEqual(out[0], "old note")
    def test_history_disabled_by_config(self):
        self.svc.config.history_enabled = False; self.assertEqual(self.svc.perceive_history(), [])

class SentinelTests(unittest.TestCase):
    def test_transaction_restores_prior(self):
        b = MemoryClipboardBackend(); b.set(ClipPayload.text("mine"), "user")
        svc = ClipboardService(b); res, out = svc.transact_paste(ClipPayload.text("agent"), lambda p: p.text_value())
        self.assertTrue(res.verified); self.assertEqual(out[0], "agent"); self.assertEqual(svc.read().payload.text_value(), "mine")
    def test_transaction_clears_when_no_prior(self):
        svc = ClipboardService(MemoryClipboardBackend())
        svc.transact_paste(ClipPayload.text("agent"), lambda p: None); self.assertIsNone(svc.read())
    def test_sticky_clipboard_is_sentinel_violation(self):
        b = StickyBackend(); svc = ClipboardService(b)
        orig_set = b.set
        def consume(p):
            b._locked = True; return None
        with self.assertRaises(SentinelViolation): svc.transact_paste(ClipPayload.text("agent"), consume)

class ConfigTests(unittest.TestCase):
    def test_example_config_clipboard_keys(self):
        c = load_config(Path(__file__).resolve().parent.parent / "config.example.toml")
        self.assertTrue(c.clipboard_enabled); self.assertEqual(c.clipboard_max_bytes, 1048576)
        self.assertTrue(c.clipboard_history_enabled); self.assertTrue(c.clipboard_restore_prior)
    def test_disabled_service_refuses(self):
        svc = ClipboardService(MemoryClipboardBackend()); svc.config.enabled = False
        with self.assertRaises(ClipboardRefused): svc.write(ClipPayload.text("x"))

if __name__ == "__main__": unittest.main()
