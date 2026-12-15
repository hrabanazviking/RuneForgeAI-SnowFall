"""Dry-run plans and Guide companion, client side (SF-033).
Clean-room, original code. Companion behaviours for the two
non-acting modes, built by CONSUMING shipped machinery, never
duplicating it:
  - SF-017 DryRunPlanDocument / ModeSession (snowfall.brain.modes):
    plan documents, TTL (config mode_plan_ttl_s), screen-state hash,
    approval-is-document-only, hand-off validity. SF-033 adds only
    the per-step sensitivity FLAG categories there.
  - SF-032 EnforcedClientSession: dry-run/guide sessions construct
    NO actuator; every input verb is refused before any OS event.
  - SF-005 AxSnapshotter / AXNode: plans are built against the live
    accessibility tree; step element references resolve to the
    element's name and bounds in the CURRENT table.
  - SF-013 PlannerLoop plan objects: a plan document is built over
    the same Plan/PlanStep objects the executor consumes.
  - SF-022 OverlayState: Guide highlights live on the
    input-transparent overlay model (input_transparent always True,
    takes_focus always False).
  - SF-024/SF-027 voice/text channels: explanations go to a speaker
    sink (RecordingSpeaker shape, snowfall.brain.realtime) AND a
    text channel (list of strings) - the same two channels a live
    session binds to TTS and the transcript pane.

Dry-run: build_plan() grounds each step in the current AX table,
the document carries plan ID + screen-state hash (SF-017), the user
may edit/drop steps (SF-017), approving approves the document ONLY
(zero OS events, fixture state byte-identical), and request_handoff()
refuses - stating why - once the plan is past its TTL or the target
window changed materially (screen-state hash mismatch).

Guide: GuideCompanion highlights the current step's element on the
overlay, explains it in voice and text, warns on sensitivity-flagged
steps, and re-highlights as the USER progresses. It holds no
actuator (SF-032 guide session) and exposes no input method of its
own: observe() only READS the fixture/screen state the user's own
actions produced. The user's clicks remain the user's.

HONEST LIVE GAP (SF-020/021/022 pattern): FixtureTaskApp is an
OS-boundary double with real shapes - its AX tree goes through the
real SF-005 snapshotter and its byte state is hashed for the
document-only proof. No live Wayland session was attached to this
detached run, so live-session proof (real overlay surface, real
TTS, a human first-time tester) is still owed.
"""
from __future__ import annotations
import hashlib, json
from snowfall.brain.modes import screen_state_hash
from snowfall.brain.realtime import RecordingSpeaker
from snowfall.client.mode_enforcement import EnforcedClientSession
from snowfall.overlay import OverlayState
from snowfall.protocol.ax import AXNode, AxSnapshotter

# ---------------------------------------------------------------- fixture
class FixtureTaskApp:
    """A fixture desktop task app (OS-boundary double). Elements have
    user-visible state; ONLY user_perform() mutates it - that method
    models the human at the keyboard/pointer, never the agent."""
    def __init__(self, app="Fixture Editor", window="note.txt", elements=None):
        self.app = str(app); self.window = str(window)
        self.elements = {}
        for e in (elements or []):
            self.elements[e["name"]] = {"name": e["name"], "role": e.get("role", "button"),
                "bounds": tuple(e.get("bounds", (0, 0, 10, 10))), "editable": bool(e.get("editable", False)),
                "sensitive": bool(e.get("sensitive", False)), "value": str(e.get("value", "")),
                "activated": 0}
        self.user_events = []
    def ax_root(self):
        kids = []
        for e in self.elements.values():
            kids.append(AXNode(role=e["role"], name=e["name"], bounds=e["bounds"],
                actions=() if e["editable"] else ("click",), editable=e["editable"], sensitive=e["sensitive"]))
        return AXNode(role="window", name=self.window, children=tuple(kids))
    def state_bytes(self):
        blob = {"app": self.app, "window": self.window,
                "elements": {k: {"value": v["value"], "activated": v["activated"], "bounds": list(v["bounds"])}
                             for k, v in sorted(self.elements.items())}}
        return json.dumps(blob, sort_keys=True).encode()
    def state_hash(self): return hashlib.sha256(self.state_bytes()).hexdigest()
    def user_perform(self, name, action="click", text=""):
        """The USER's own action on an element (their clicks are theirs)."""
        el = self.elements[name]
        if action == "type": el["value"] = str(text)
        else: el["activated"] += 1
        self.user_events.append({"element": name, "action": action, "by": "user"})
        return el
    def move_element(self, name, bounds): self.elements[name]["bounds"] = tuple(bounds)
    def rename_window(self, window): self.window = str(window)

def snapshot_table(app, snapshotter=None, frame_seq=1):
    snap = snapshotter or AxSnapshotter()
    _result, table = snap.handle_query({"query_id": "sf033"}, app.ax_root(),
                                       frame_seq=frame_seq, frame_width=800, frame_height=600)
    return table

def screen_state_for(app, table):
    """Material screen state for the SF-017 hash: window identity +
    geometry + the element table's content (ids excluded - SF-005
    fingerprints content the same way). A moved/removed/renamed
    element or window is a MATERIAL change; a new frame of the same
    screen is not."""
    return {"app": app.app, "window": app.window,
            "elements": [{k: v for k, v in e.items() if k != "id"} for e in table.elements]}

def _element_index(table):
    return {e["id"]: e for e in table.elements} | {e["name"]: e for e in table.elements}

# ---------------------------------------------------------------- dry-run
class DryRunCompanion:
    """Dry-run companion over an SF-032 dry-run EnforcedClientSession
    (no actuator exists) and SF-017 plan documents."""
    def __init__(self, config=None, clock=None, stream=None):
        self.session = EnforcedClientSession(mode="dry-run", config=config, clock=clock, stream=stream)
        self.documents = {}
    @property
    def stream(self): return self.session.stream
    def build_plan(self, steps, app, table=None, plan=None):
        """Ground steps (dicts or an SF-013 Plan) in the live AX table.
        A step may name element=<id-or-name>; it resolves to that
        element's name/bounds, recorded on the step record."""
        table = table if table is not None else snapshot_table(app)
        state = screen_state_for(app, table)
        ms = self.session.mode_session
        if plan is not None:
            doc = ms.plan_from_sf013(plan, screen_state=state)
            raw = [s.to_record() for s in doc.steps]
        else:
            raw = [dict(s) for s in (steps or [])]
            doc = None
        index = _element_index(table)
        enriched = []
        for r in raw:
            action = str(r.get("action", "") or r.get("command", ""))
            ref = ""
            for tok in action.split():
                if tok.startswith("element="): ref = tok.split("=", 1)[1]
            el = index.get(ref) if ref else None
            item = {"target": str(r.get("target", "") or (el["name"] if el else "") or app.window),
                    "action": action, "verb": str(r.get("verb", "")),
                    "expected": str(r.get("expected", "")),
                    "sensitive": bool(r.get("sensitive", False)),
                    "sensitivity": str(r.get("sensitivity", "") or "")}
            if el is not None:
                item["element"] = el["id"]; item["element_name"] = el["name"]; item["bounds"] = list(el["bounds"])
                if el.get("sensitive") and not item["sensitivity"]: item["sensitivity"] = "credential"
            enriched.append(item)
        if doc is None:
            doc = ms.make_plan_document(enriched, screen_state=state)
        for step, item in zip(doc.steps, enriched):
            if item.get("sensitivity") and not step.sensitivity:
                step.sensitivity = item["sensitivity"]; step.sensitive = True
            step.element = item.get("element", ""); step.bounds = item.get("bounds")
        self.documents[doc.plan_id] = doc
        return doc
    def approve_plan(self, doc, by="user", app=None):
        """Approving approves the DOCUMENT only. Returns the SF-017
        approval record; executed_steps is always 0 and this session
        can post no OS event (it holds no actuator)."""
        before = app.state_hash() if app is not None else None
        res = doc.approve(by=by)
        res = dict(res); res["os_events"] = len(self.stream)
        if before is not None: res["fixture_unchanged"] = (app.state_hash() == before)
        return res
    def request_handoff(self, doc, app, table=None, now=None):
        """Hand-off attempt against the CURRENT screen: refused with a
        stated why when the plan expired or the window changed
        materially; a valid hand-off transfers the document only."""
        table = table if table is not None else snapshot_table(app)
        current = screen_state_hash(screen_state_for(app, table))
        return doc.handoff_refusal(now=now, current_screen_hash=current)
    def to_record(self):
        return {"mode": "dry-run", "constructions": list(self.session.constructions),
                "os_events": len(self.stream), "documents": list(self.documents)}

# ---------------------------------------------------------------- guide
class GuideCompanion:
    """Guide companion over an SF-032 guide EnforcedClientSession
    (no actuator), the SF-022 overlay model, and voice+text channels.
    Steps: {element, explanation, expect: (kind, value), sensitivity}.
    expect kinds: 'value' (element value equals), 'activated'
    (activation count >= value), 'any' (any user event on element)."""
    def __init__(self, app, config=None, speaker=None, compositor=""):
        self.app = app
        self.session = EnforcedClientSession(mode="guide", config=config)
        self.overlay = OverlayState(compositor=compositor, mode="guide")
        self.speaker = speaker if speaker is not None else RecordingSpeaker()
        self.text_channel = []
        self.steps = []; self.current = -1; self.completed = []
        self.highlight_history = []; self.warnings = []; self.explanations = []
        self._seen_user_events = 0
    @property
    def stream(self): return self.session.stream
    def start(self, steps):
        self.steps = [dict(s) for s in steps]; self.current = -1; self.completed = []
        return self._advance()
    def _explain(self, step):
        text = f"Step {self.current + 1}: {step['explanation']}"
        self.speaker.play(text); self.text_channel.append(text); self.explanations.append(text)
        sens = str(step.get("sensitivity", "") or "")
        if sens:
            warn = f"Warning: this step is flagged {sens} - check it carefully before you do it."
            self.speaker.play(warn); self.text_channel.append(warn); self.warnings.append({"step": self.current, "sensitivity": sens, "text": warn})
        return text
    def _highlight_current(self):
        step = self.steps[self.current]
        el = self.app.elements[step["element"]]
        x, y, w, h = el["bounds"]
        self.overlay.highlights = []
        self.overlay.highlight(x, y, w, h, label=step["element"])
        self.overlay.badges = []
        self.overlay.badge(self.current + 1, x, y, label=step["element"])
        frame = self.overlay.render_frame()
        self.highlight_history.append({"step": self.current, "element": step["element"], "frame_seq": frame["seq"]})
        return frame
    def _advance(self):
        self.current += 1
        if self.current >= len(self.steps):
            done = "Guide complete: you did every step yourself."
            self.speaker.play(done); self.text_channel.append(done)
            return {"done": True, "current": self.current}
        frame = self._highlight_current(); text = self._explain(self.steps[self.current])
        return {"done": False, "current": self.current, "element": self.steps[self.current]["element"],
                "explanation": text, "frame": frame}
    def current_instruction(self):
        if self.current < 0 or self.current >= len(self.steps): return None
        step = self.steps[self.current]
        return {"step": self.current, "element": step["element"], "explanation": step["explanation"],
                "sensitivity": str(step.get("sensitivity", "") or "")}
    def _step_done(self, step):
        el = self.app.elements[step["element"]]
        kind, value = step.get("expect", ("activated", 1))
        if kind == "value": return el["value"] == value
        if kind == "activated": return el["activated"] >= int(value)
        return any(e["element"] == step["element"] for e in self.app.user_events)
    def observe(self):
        """Read the screen state the USER's actions produced; if the
        current step is complete, re-highlight the next. Issues no
        input: this only reads fixture state and renders overlay."""
        if self.current < 0 or self.current >= len(self.steps): return {"done": self.current >= len(self.steps), "advanced": False}
        if not self._step_done(self.steps[self.current]): return {"done": False, "advanced": False, "current": self.current}
        self.completed.append(self.current)
        out = self._advance(); out["advanced"] = True
        return out
    def attempt_input(self, verb, target="", detail=""):
        """The only input-shaped surface: the SF-032 guide session's
        own refusal (no actuator exists, zero OS events)."""
        return self.session.dispatch_input(verb, target=target, detail=detail)
    def to_record(self):
        return {"mode": "guide", "constructions": list(self.session.constructions),
                "os_events": len(self.stream), "completed": list(self.completed),
                "highlights": list(self.highlight_history), "warnings": list(self.warnings),
                "spoken": list(getattr(self.speaker, "played", []))}
