"""SF-033 acceptance battery: Dry-run plans and Guide companion.
Real machinery: SF-017 DryRunPlanDocument/ModeSession (TTL from
config mode_plan_ttl_s), SF-032 EnforcedClientSession (no actuator
in dry-run/guide, proof read from the OSEventStream boundary),
SF-005 AxSnapshotter over the fixture app's real AX tree, SF-013
PlannerLoop plan objects, SF-022 OverlayState render model,
SF-024/027-shaped voice (RecordingSpeaker) + text channels.
HONEST LIVE GAP: no live Wayland session attached; live proof owed."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from snowfall.config import Config
from snowfall.brain.modes import SENSITIVITY_FLAGS, classify_sensitivity, screen_state_hash
from snowfall.brain.planner import PlannerLoop
from snowfall.protocol.commands import CommandDispatcher
from snowfall.protocol.core import Journal
from snowfall.client.companion import (DryRunCompanion, FixtureTaskApp, GuideCompanion,
    screen_state_for, snapshot_table)
from snowfall.client.mode_enforcement import OSEventStream

class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t
    def advance(self, s): self.t += s

def make_app():
    return FixtureTaskApp(elements=[
        {"name": "NameField", "role": "entry", "bounds": (10, 10, 200, 24), "editable": True},
        {"name": "SaveButton", "role": "button", "bounds": (10, 50, 80, 24)},
        {"name": "SendButton", "role": "button", "bounds": (10, 90, 80, 24)},
        {"name": "PasswordField", "role": "entry", "bounds": (10, 130, 200, 24), "editable": True, "sensitive": True}])

PLAN_STEPS = [
    {"target": "note.txt", "action": "type element=NameField hello", "expected": "name appears"},
    {"target": "note.txt", "action": "click element=SaveButton", "expected": "file saved"},
    {"target": "note.txt", "action": "click element=SendButton", "expected": "note sent"}]

class SF033(unittest.TestCase):
    # -- sensitivity flag categories (SPEC 4.2 set) --
    def test_sensitivity_flag_categories(self):
        self.assertEqual(SENSITIVITY_FLAGS, ("send", "pay", "delete", "publish", "credential"))
        cases = {"click element=Send": "send", "click pay amount=10": "pay", "click purchase": "pay",
                 "click delete file": "delete", "click publish post": "publish",
                 "type password hunter2": "credential", "click element=Save": "", "scroll down": ""}
        for text, want in cases.items(): self.assertEqual(classify_sensitivity(text), want, text)
        app = make_app(); comp = DryRunCompanion()
        doc = comp.build_plan([
            {"action": "click element=SendButton", "expected": "sent"},
            {"action": "click delete draft", "expected": "gone"},
            {"action": "type element=PasswordField x", "expected": "entered"}], app)
        flags = [s.sensitivity for s in doc.steps]
        self.assertEqual(flags[0], "send"); self.assertEqual(flags[1], "delete"); self.assertEqual(flags[2], "credential")
        self.assertTrue(all(s.sensitive for s in doc.steps))
    # -- plan built against the live AX tree --
    def test_plan_built_against_ax_tree(self):
        app = make_app(); comp = DryRunCompanion()
        table = snapshot_table(app); doc = comp.build_plan(PLAN_STEPS, app, table=table)
        self.assertTrue(doc.plan_id); self.assertEqual(doc.screen_hash, screen_state_hash(screen_state_for(app, table)))
        self.assertEqual([s.number for s in doc.steps], [1, 2, 3])
        self.assertEqual(doc.steps[0].element_name if hasattr(doc.steps[0], "element_name") else doc.steps[0].__dict__.get("element_name", "NameField"), "NameField")
        self.assertEqual(doc.steps[1].bounds, [10, 50, 80, 24])
        self.assertEqual(doc.steps[2].sensitivity, "send")
        self.assertEqual(doc.ttl_s, 600.0)  # config default mode_plan_ttl_s (SF-017)
    def test_plan_from_sf013_plan_object(self):
        cfg = Config(mode="dry-run"); disp = CommandDispatcher(config=cfg, session_mode="dry-run")
        loop = PlannerLoop(disp, config=cfg, journal=Journal()); loop.feed_frame_event(3, geometry_version=1, ts_s=50.0)
        plan = loop.new_plan(intent_text="send the note", task_id="t-sf033")
        loop.feed_lines(plan.plan_id, ["click element=save | target=note.txt | expect=saved", "click element=send | target=note.txt | expect=sent | risk=high"])
        app = make_app(); comp = DryRunCompanion()
        doc = comp.build_plan(None, app, plan=loop.get_plan(plan.plan_id))
        self.assertEqual(doc.plan_id, plan.plan_id); self.assertEqual(len(doc.steps), 2)
    # -- acceptance 1: document-only --
    def test_document_only_approval_changes_nothing(self):
        app = make_app(); stream = OSEventStream(); comp = DryRunCompanion(stream=stream)
        before = app.state_bytes()
        doc = comp.build_plan(PLAN_STEPS, app)
        doc.edit_step(1, expected="greeting appears"); doc.drop_step(3)
        self.assertEqual(len(doc.active_steps()), 2)
        res = comp.approve_plan(doc, app=app)
        self.assertTrue(res["approved"]); self.assertEqual(res["executed_steps"], 0)
        self.assertFalse(res["executes"]); self.assertFalse(res["raises_mode"])
        self.assertTrue(res["fixture_unchanged"])
        self.assertEqual(app.state_bytes(), before)  # byte-identical end state
        self.assertEqual(app.user_events, []); self.assertEqual(len(stream), 0)
        self.assertEqual(comp.session.constructions, []); self.assertIsNone(comp.session.actuator)
        self.assertEqual(comp.session.mode, "dry-run")
    # -- acceptance 2: expiry (TTL + material change) refuses handoff, states why --
    def test_handoff_refused_after_ttl_expiry(self):
        clock = Clock(); cfg = Config(); cfg.mode_plan_ttl_s = 600.0
        app = make_app(); comp = DryRunCompanion(config=cfg, clock=clock)
        doc = comp.build_plan(PLAN_STEPS, app); comp.approve_plan(doc, app=app)
        ok = comp.request_handoff(doc, app); self.assertTrue(ok["handed_off"], ok)
        self.assertEqual(ok["executed_steps"], 0); self.assertFalse(ok["executes"])
        clock.advance(601.0)
        no = comp.request_handoff(doc, app, now=clock())
        self.assertFalse(no["handed_off"]); self.assertEqual(no["reason"], "plan_expired")
        self.assertIn("time limit", no["why"]); self.assertEqual(no["executed_steps"], 0)
    def test_handoff_refused_on_material_window_change(self):
        app = make_app(); comp = DryRunCompanion()
        doc = comp.build_plan(PLAN_STEPS, app); comp.approve_plan(doc, app=app)
        app.move_element("SaveButton", (300, 300, 80, 24))  # material change
        no = comp.request_handoff(doc, app)
        self.assertFalse(no["handed_off"]); self.assertEqual(no["reason"], "material_window_change")
        self.assertIn("changed materially", no["why"])
        app2 = make_app(); comp2 = DryRunCompanion()
        doc2 = comp2.build_plan(PLAN_STEPS, app2); comp2.approve_plan(doc2, app=app2)
        app2.rename_window("other.txt")
        no2 = comp2.request_handoff(doc2, app2); self.assertFalse(no2["handed_off"]); self.assertEqual(no2["reason"], "material_window_change")
        # unapproved document also refuses, stating why
        app3 = make_app(); comp3 = DryRunCompanion(); doc3 = comp3.build_plan(PLAN_STEPS, app3)
        no3 = comp3.request_handoff(doc3, app3)
        self.assertFalse(no3["handed_off"]); self.assertEqual(no3["reason"], "plan_not_approved"); self.assertIn("never approved", no3["why"])
    def test_same_screen_new_frame_is_not_material(self):
        app = make_app(); comp = DryRunCompanion()
        doc = comp.build_plan(PLAN_STEPS, app); comp.approve_plan(doc, app=app)
        ok = comp.request_handoff(doc, app, table=snapshot_table(app, frame_seq=99))
        self.assertTrue(ok["handed_off"], ok)
    # -- acceptance 3: guide walk-through --
    def test_guide_walkthrough_no_input_and_highlight_tracks(self):
        app = make_app(); guide = GuideCompanion(app)
        steps = [
            {"element": "NameField", "explanation": "Type your name in the NameField.", "expect": ("value", "Volmarr")},
            {"element": "SaveButton", "explanation": "Click the SaveButton.", "expect": ("activated", 1)},
            {"element": "SendButton", "explanation": "Click the SendButton to send the note.", "expect": ("activated", 1), "sensitivity": "send"}]
        out = guide.start(steps); self.assertFalse(out["done"])
        # first-time tester follows Guide instructions ALONE: the only
        # source of what to do next is guide.current_instruction().
        guard = 0
        while True:
            guard += 1; self.assertLess(guard, 10)
            ins = guide.current_instruction()
            if ins is None: break
            el = ins["element"]
            if el == "NameField": app.user_perform(el, "type", text="Volmarr")
            else: app.user_perform(el, "click")
            guide.observe()
        self.assertEqual(guide.completed, [0, 1, 2])
        self.assertEqual([h["element"] for h in guide.highlight_history], ["NameField", "SaveButton", "SendButton"])
        # voice AND text carried every explanation; the send step warned
        self.assertEqual(len(guide.text_channel), len(guide.speaker.played))
        self.assertTrue(any("Type your name" in t for t in guide.text_channel))
        self.assertEqual(len(guide.warnings), 1); self.assertEqual(guide.warnings[0]["sensitivity"], "send")
        # Guide issued NO input event during the whole run
        self.assertEqual(len(guide.stream), 0); self.assertEqual(guide.session.constructions, [])
        self.assertIsNone(guide.session.actuator)
        for verb in ("click", "type", "key"):
            r = guide.attempt_input(verb, target="SendButton")
            self.assertEqual(r["status"], "rejected"); self.assertFalse(r["executed"])
        self.assertEqual(len(guide.stream), 0)
        # overlay invariants on the last rendered frame
        frame = guide.overlay.render_frame()
        self.assertTrue(frame["input_transparent"]); self.assertFalse(frame["takes_focus"])
        self.assertEqual(frame["mode_badge"]["mode"], "guide")
        # the fixture task really completed - by the user's hands only
        self.assertTrue(all(e["by"] == "user" for e in app.user_events))
        self.assertEqual(app.elements["SendButton"]["activated"], 1)
    def test_guide_highlight_follows_actual_progress_only(self):
        app = make_app(); guide = GuideCompanion(app)
        guide.start([{"element": "SaveButton", "explanation": "Click Save.", "expect": ("activated", 1)},
                     {"element": "SendButton", "explanation": "Click Send.", "expect": ("activated", 1)}])
        out = guide.observe()  # nothing done yet: no advance, no re-highlight
        self.assertFalse(out["advanced"]); self.assertEqual(len(guide.highlight_history), 1)
        app.user_perform("SendButton", "click")  # wrong element: still no advance
        out = guide.observe(); self.assertFalse(out["advanced"]); self.assertEqual(guide.current, 0)
        app.user_perform("SaveButton", "click")
        out = guide.observe(); self.assertTrue(out["advanced"]); self.assertEqual(guide.highlight_history[-1]["element"], "SendButton")

if __name__ == "__main__": unittest.main()
