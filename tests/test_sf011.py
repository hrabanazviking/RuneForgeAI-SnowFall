"""SF-011 acceptance: shared confirmation, countdown, grants, audit."""
import tempfile, time, unittest
from pathlib import Path
from snowfall.brain.confirmations import (AuditLog, ConfirmationManager,
    GrantStore, RecordingSurface, plain_language, request_for)
from snowfall.config import Config

SECRET = "fixture-secret-hunter2-9911"

def mgr(surface, audit=None, grants=None, cd=0.15, pt=0.15):
    return ConfirmationManager(surface=surface, audit=audit or AuditLog(),
        grants=grants or GrantStore(), countdown_s=cd, prompt_timeout_s=pt, poll_interval_s=0.005)

def send_req(cid="c1", recipient="alice@example.org"):
    return request_for(cid, "send", {"recipient": recipient, "text": "hello"}, application="mail")

class TestCountdown(unittest.TestCase):
    def test_send_proceeds_after_untouched_countdown_audited(self):
        a = AuditLog(); r = mgr(RecordingSurface(action="none"), audit=a).confirm(send_req())
        self.assertTrue(r.approved); self.assertEqual(r.outcome, "approved_countdown")
        outs = [x for x in a.records if x["phase"] == "outcome"]
        self.assertEqual(outs[-1]["outcome"], "approved_countdown")
    def test_send_cancel_stops(self):
        a = AuditLog(); r = mgr(RecordingSurface(action="cancel"), audit=a).confirm(send_req("c2"))
        self.assertFalse(r.approved); self.assertEqual(r.outcome, "cancelled")
        self.assertIn("cancelled", [x["outcome"] for x in a.records])
    def test_send_do_it_now_immediate(self):
        a = AuditLog(); t0 = time.monotonic()
        r = mgr(RecordingSurface(action="do_now"), audit=a, cd=30.0).confirm(send_req("c3"))
        self.assertLess(time.monotonic() - t0, 5.0)
        self.assertTrue(r.approved); self.assertEqual(r.outcome, "approved_immediate")
        self.assertIn("approved_immediate", [x["outcome"] for x in a.records])
    def test_shared_component_across_surfaces(self):
        for name in ("tray", "overlay", "voice"):
            s = RecordingSurface(name=name, action="do_now")
            r = mgr(s).confirm(send_req("cx-" + name))
            self.assertTrue(r.approved); self.assertEqual(len(s.shown), 1)
            self.assertIn("alice@example.org", s.shown[0].summary)
    def test_countdown_config_bounded(self):
        self.assertEqual(ConfirmationManager.from_config(Config(rulebook_send_countdown_s=99.0)).countdown_s, 15.0)
        self.assertEqual(ConfirmationManager.from_config(Config(rulebook_send_countdown_s=1.0)).countdown_s, 5.0)
        self.assertEqual(ConfirmationManager.from_config(Config()).countdown_s, 8.0)
        self.assertEqual(ConfirmationManager.from_config(Config()).prompt_timeout_s, 60.0)

class TestExpiryRefusal(unittest.TestCase):
    def test_unanswered_prompts_expire_to_refusal(self):
        cases = [
            request_for("d1", "delete", {"target": "report.txt"}, application="files"),
            request_for("p1", "purchase", {"amount": 10, "currency": "USD", "payee": "Shop"}, application="browser"),
            request_for("k1", "enter_password", {"field": "password", "site": "bank.example", "secret": SECRET}, application="browser"),
        ]
        for req in cases:
            r = mgr(RecordingSurface(action="none")).confirm(req)
            self.assertFalse(r.approved, req.final_class); self.assertEqual(r.outcome, "expired_refusal")

class TestGrants(unittest.TestCase):
    def setUp(self):
        self.g = GrantStore(); self.g.begin_session("s1")
    def test_grant_scoped_to_recipient(self):
        m = mgr(RecordingSurface(action="do_now"), grants=self.g)
        r1 = m.confirm(send_req("g1"), remember=True); self.assertTrue(r1.approved)
        r2 = m.confirm(send_req("g2")); self.assertTrue(r2.approved); self.assertTrue(r2.via_grant)
        s3 = RecordingSurface(action="none")
        r3 = mgr(s3, grants=self.g).confirm(send_req("g3", recipient="bob@example.org"))
        self.assertFalse(r3.via_grant); self.assertEqual(len(s3.shown), 1)
    def test_grant_never_for_credentials(self):
        self.assertIsNone(self.g.create("credentials", "browser", "bank.example"))
        req = request_for("k9", "enter_password", {"field": "password", "site": "bank.example", "secret": SECRET}, application="browser")
        s = RecordingSurface(action="none"); r = mgr(s, grants=self.g).confirm(req)
        self.assertFalse(r.via_grant); self.assertEqual(len(s.shown), 1)
    def test_purchase_ceiling_prompts_again(self):
        self.g.create("purchase", "browser", "Shop", amount_ceiling=50, currency="USD")
        over = request_for("p9", "purchase", {"amount": 75, "currency": "USD", "payee": "Shop"}, application="browser")
        s = RecordingSurface(action="none"); r = mgr(s, grants=self.g).confirm(over)
        self.assertFalse(r.via_grant); self.assertEqual(len(s.shown), 1)
        under = request_for("p10", "purchase", {"amount": 25, "currency": "USD", "payee": "Shop"}, application="browser")
        r2 = mgr(RecordingSurface(action="none"), grants=self.g).confirm(under)
        self.assertTrue(r2.via_grant); self.assertTrue(r2.approved)
    def test_revoke_all_and_session_end(self):
        self.g.create("send", "mail", "alice@example.org")
        self.g.create("purchase", "browser", "Shop", amount_ceiling=50, currency="USD")
        self.assertEqual(self.g.revoke_all(), 2); self.assertEqual(len(self.g.grants), 0)
        self.g.create("send", "mail", "alice@example.org"); self.g.end_session()
        self.assertEqual(len(self.g.grants), 0)
    def test_hard_refusal_no_grant_no_confirm(self):
        req = request_for("h1", "delete", {"target": "x"}, application="files", hard_refusal=True)
        s = RecordingSurface(action="do_now"); r = mgr(s, grants=self.g).confirm(req, remember=True)
        self.assertFalse(r.approved); self.assertEqual(r.outcome, "denied_hard_refusal"); self.assertEqual(len(s.shown), 0)
        self.assertEqual(len(self.g.grants), 0)

class TestSurfaceDenial(unittest.TestCase):
    def test_unavailable_surface_denies(self):
        r = mgr(RecordingSurface(available=False)).confirm(send_req("s1"))
        self.assertFalse(r.approved); self.assertEqual(r.outcome, "denied_surface")
        r2 = mgr(None).confirm(send_req("s2"))
        self.assertFalse(r2.approved); self.assertEqual(r2.outcome, "denied_surface")
    def test_killed_surface_mid_prompt_denies_not_hang(self):
        s = RecordingSurface(action="none", hide_after_polls=2)
        t0 = time.monotonic(); r = mgr(s, cd=30.0).confirm(send_req("s3"))
        self.assertLess(time.monotonic() - t0, 5.0)
        self.assertFalse(r.approved); self.assertEqual(r.outcome, "denied_surface")

class TestAudit(unittest.TestCase):
    def test_credentials_audit_names_field_site_no_secret(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "audit.jsonl"; a = AuditLog(path)
            req = request_for("k1", "enter_password", {"field": "password", "site": "bank.example", "secret": SECRET}, application="browser")
            r = mgr(RecordingSurface(action="do_now"), audit=a).confirm(req)
            self.assertTrue(r.approved)
            text = path.read_text()
            self.assertNotIn(SECRET, text); self.assertIn("bank.example", text); self.assertIn("password", text)
            self.assertIn("<secret", text)
            self.assertTrue(a.verify_chain())
            phases = [x["phase"] for x in a.records]; self.assertEqual(phases, ["intent", "outcome"])
    def test_audit_covers_send_level_and_above_only(self):
        a = AuditLog(); m = mgr(RecordingSurface(action="do_now"), audit=a)
        m.confirm(send_req("a1"))
        self.assertTrue(any(x["final_class"] == "send" for x in a.records))
        for rec in a.records:
            self.assertIn("ts", rec); self.assertIn("preview", rec); self.assertIn("outcome", rec)
    def test_plain_language(self):
        self.assertIn("alice@example.org", plain_language("send", {"recipient": "alice@example.org"}, "send"))
        self.assertIn("Shop", plain_language("purchase", {"amount": 5, "currency": "USD", "payee": "Shop"}, "purchase"))

if __name__ == "__main__":
    unittest.main()
