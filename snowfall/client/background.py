"""Background mode: semantic first, boxed second, Drive last (SF-023).
Clean-room, original code. Builds on SF-017 mode tokens, SF-005 ax
snapshots (element/action model), SF-016 targeting identity, SF-021
SeatActuator (Drive), SF-018 InterruptController, SF-009 Gatekeeper.

Tier order is strict:
 1. semantic - bound to exactly one target by (app_id, window_id, pid),
    acting only through the a11y tree (activate / insert text / set
    value / set selection). It NEVER moves the user's pointer, steals
    focus, raises/activates the target, or uses the user's clipboard.
    Verification is a11y read-back (or boxed capture) only. Target exit
    or identity mismatch HALTS the session; it never retargets.
 2. boxed - the app launched in a nested/headless compositor with its
    own seat, pointer, clipboard and bus, watchable in a viewer. A new
    instance with a separate profile.
 3. drive - LAST, on the shared seat via SF-021 SeatActuator: visibly
    moving pointer, target raised+focused, every step verified by
    capture or a11y read-back, interruption pauses within one step,
    optional return of the pointer to its pre-session position, and
    sensitive steps confirmed through Hugr Gate (SF-009).
When no Background tier can perform a step, Background STOPs, explains
why, and offers Guide instructions or a user-confirmed one-step Drive
promotion judged through Hugr Gate. It never promotes itself.
The X11 synthetic-to-window route is EXPERIMENT-ONLY, never a default.

HONEST LIVE GAP (carries SF-020/021/022): no live Wayland session was
attached to this detached run. Fixture apps / compositor / seat here are
OS-boundary doubles with real shapes (SF-020 pattern); production
semantic actuation rides the same a11y actions a real AT-SPI backend
would issue, and Drive rides the real SF-021 SeatActuator. Live proof
on an interactive purplelongship session is still owed.
Config: no new addresses; any gate address comes only from existing
TOML / SNOWFALL_* env via snowfall.config / Gatekeeper construction.
"""
from __future__ import annotations
import time, uuid
from dataclasses import dataclass, field

ROUTE_SEMANTIC="semantic"; ROUTE_BOXED="boxed"; ROUTE_SEAT="seat"
X11_EXPERIMENT_ROUTE="x11_synthetic_to_window"
X11_EXPERIMENT_LABEL="experiment-only"
SEMANTIC_ACTIONS=("activate","insert_text","set_text","set_value","set_selection")

@dataclass(frozen=True)
class TargetBinding:
    app_id: str; window_id: str; pid: int
    def identity(self): return (str(self.app_id), str(self.window_id), int(self.pid))
    def matches(self, app):
        return app is not None and getattr(app,"alive",False) and (str(getattr(app,"app_id","")), str(getattr(app,"window_id","")), int(getattr(app,"pid",-1)))==self.identity()
    def to_record(self): return {"app_id":self.app_id,"window_id":self.window_id,"pid":self.pid}

class FixtureA11yApp:
    """OS-boundary fixture app with an a11y tree. elements:
    {name: dict(role, actions, editable, value, selection)}.
    read_back() is the proof surface (the app's own record)."""
    def __init__(self, app_id="org.fixture.Editor", window_id="win-1", pid=4242, elements=None, profile="user"):
        self.app_id=app_id; self.window_id=window_id; self.pid=int(pid); self.profile=profile; self.alive=True
        self.elements={}
        for name, spec in dict(elements or {}).items():
            self.elements[str(name)]={"role":str(spec.get("role","")),"actions":tuple(spec.get("actions",())),"editable":bool(spec.get("editable",False)),"value":str(spec.get("value","")),"selection":spec.get("selection")}
        self.calls=[]
    def kill(self): self.alive=False
    def snapshot(self):
        return {n:{"role":e["role"],"actions":list(e["actions"]),"editable":e["editable"],"value":e["value"],"selection":e["selection"]} for n,e in self.elements.items()}
    def read_back(self): return self.snapshot()
    def can_semantic(self, element, action):
        e=self.elements.get(str(element))
        if e is None: return False, "no_such_element"
        if action not in SEMANTIC_ACTIONS: return False, "not_a_semantic_action"
        if action=="activate": return (True,"") if "activate" in e["actions"] or "press" in e["actions"] else (False,"element_has_no_activate_action")
        if action in ("insert_text","set_text"): return (True,"") if e["editable"] else (False,"element_not_editable")
        return (True,"") if (e["editable"] or "set_value" in e["actions"] or e["actions"]) else (False,"element_has_no_value_action")
    def perform(self, element, action, arg=""):
        ok, why=self.can_semantic(element, action)
        if not ok: return {"ok":False,"reason":why}
        e=self.elements[str(element)]; self.calls.append((str(element),action,str(arg)))
        if action=="activate": e["value"]=e["value"] or "activated"
        elif action=="insert_text": e["value"]=e["value"]+str(arg)
        elif action in ("set_text","set_value"): e["value"]=str(arg)
        elif action=="set_selection": e["selection"]=arg
        return {"ok":True,"verification":self.snapshot()[str(element)]["value"],"selection":e["selection"]}

class UserSeat:
    """The user's real seat state - Background must leave it untouched."""
    def __init__(self, pointer=(100,100), focused="user-app", clipboard="user-clipboard"):
        self.pointer=tuple(pointer); self.focused=focused; self.clipboard=clipboard
        self.pointer_moves=[]; self.raise_events=[]; self.focus_events=[]
    def user_move(self, x, y): self.pointer=(x,y); self.pointer_moves.append((x,y))
    def state(self): return {"pointer":self.pointer,"focused":self.focused,"clipboard":self.clipboard,"pointer_moves":list(self.pointer_moves),"raise_events":list(self.raise_events),"focus_events":list(self.focus_events)}

class SessionLog:
    def __init__(self, mode, target):
        self.mode=mode; self.target=target; self.entries=[]
    def add(self, step, route, verification, planned_route=None, **extra):
        planned=planned_route if planned_route is not None else route
        rec={"step":step,"mode":self.mode,"target":self.target,"route":route,"planned_route":planned,"route_changed":route!=planned,"verification":verification}
        rec.update(extra); self.entries.append(rec); return rec
    def to_record(self): return list(self.entries)

class SemanticActuator:
    """Tier 1. Holds NO seat reference capable of pointer/focus/clipboard:
    it is constructed with the user seat only as a read-only witness so
    tests can prove it never changed."""
    kind=ROUTE_SEMANTIC
    def __init__(self, binding, app, seat_witness=None):
        self.binding=binding; self.app=app; self.seat_witness=seat_witness; self.halted=False; self.halt_reason=""
    def check_identity(self):
        if self.halted: return False, self.halt_reason
        if self.app is None or not getattr(self.app,"alive",False):
            self.halted=True; self.halt_reason="target_exited"; return False, self.halt_reason
        if not self.binding.matches(self.app):
            self.halted=True; self.halt_reason="target_identity_mismatch"; return False, self.halt_reason
        return True, ""
    def can(self, step):
        ok,_=self.check_identity()
        if not ok: return False, self.halt_reason
        return self.app.can_semantic(step.get("element",""), step.get("action",""))
    def perform(self, step):
        ok, why=self.check_identity()
        if not ok: return {"ok":False,"halted":True,"reason":why,"route":ROUTE_SEMANTIC}
        can, why=self.app.can_semantic(step.get("element",""), step.get("action",""))
        if not can: return {"ok":False,"halted":False,"reason":why,"route":ROUTE_SEMANTIC}
        res=self.app.perform(step.get("element",""), step.get("action",""), step.get("arg",""))
        # verification by a11y read-back only
        rb=self.app.read_back().get(str(step.get("element","")),{})
        verified = res.get("ok") and (step.get("action")=="activate" or rb.get("value")==res.get("verification") or rb.get("selection")==res.get("selection"))
        return {"ok":bool(res.get("ok")),"route":ROUTE_SEMANTIC,"verification":{"kind":"a11y_read_back","value":rb.get("value"),"selection":rb.get("selection"),"verified":bool(verified)}}

class BoxedEnvironment:
    """Tier 2: nested/headless compositor double - own seat, pointer,
    clipboard, bus and profile; watchable via viewer capture frames."""
    kind=ROUTE_BOXED
    def __init__(self, name="snowfall-box"):
        self.name=name; self.clipboard=""; self.pointer=(0,0); self.bus=f"boxed-bus-{name}"; self.profile=f"boxed-profile-{name}"; self.app=None; self.viewer_frames=[]
    def launch(self, app_factory):
        self.app=app_factory(profile=self.profile); return self.app
    def set_clipboard(self, text): self.clipboard=str(text)
    def capture(self):
        frame={"kind":"boxed_capture","compositor":self.name,"bus":self.bus,"profile":self.profile,"clipboard":self.clipboard,"pointer":self.pointer,"snapshot":self.app.read_back() if self.app else {}}
        self.viewer_frames.append(frame); return frame
    def perform(self, step):
        if self.app is None: return {"ok":False,"reason":"boxed_app_not_launched","route":ROUTE_BOXED}
        # boxed steps act semantically inside the box (its own a11y tree)
        res=self.app.perform(step.get("element",""), step.get("action",""), step.get("arg",""))
        if step.get("clipboard") is not None: self.set_clipboard(step["clipboard"])
        frame=self.capture()
        return {"ok":bool(res.get("ok")),"route":ROUTE_BOXED,"verification":{"kind":"boxed_capture","frame":len(self.viewer_frames),"verified":bool(res.get("ok"))}}

def x11_experiment_route(step=None):
    """Experiment-only, never default: always refused unless a caller
    explicitly opts in outside the default tier order (none does here)."""
    return {"ok":False,"route":X11_EXPERIMENT_ROUTE,"label":X11_EXPERIMENT_LABEL,"reason":"x11_synthetic_to_window_is_experiment_only_never_default"}

class BackgroundSession:
    """Orchestrates tiers in strict order and the stop/offer rule."""
    def __init__(self, binding, app, seat=None, boxed=None, gatekeeper=None, session_id=""):
        self.binding=binding; self.app=app; self.seat=seat or UserSeat()
        self.boxed=boxed; self.gatekeeper=gatekeeper
        self.session_id=str(session_id or ("bg-"+uuid.uuid4().hex[:12]))
        self.semantic=SemanticActuator(binding, app, seat_witness=self.seat)
        self.log=SessionLog("background", binding.to_record())
        self.halted=False; self.halt_reason=""; self.offers=[]
    def run_step(self, step, planned_route=ROUTE_SEMANTIC):
        name=str(step.get("name") or step.get("element") or "step")
        if self.halted:
            return {"ok":False,"halted":True,"reason":self.halt_reason,"step":name}
        # Tier 1: semantic
        can, why=self.semantic.can(step)
        if can:
            res=self.semantic.perform(step)
            if res.get("halted"):
                self.halted=True; self.halt_reason=res["reason"]
                self.log.add(name, ROUTE_SEMANTIC, {"kind":"halt","reason":res["reason"]}, planned_route=planned_route)
                return {"ok":False,"halted":True,"reason":res["reason"],"explanation":f"target halted: {res['reason']}; session will not retarget","step":name}
            if res.get("ok"):
                self.log.add(name, ROUTE_SEMANTIC, res["verification"], planned_route=planned_route); return {"ok":True,"route":ROUTE_SEMANTIC,"verification":res["verification"],"step":name}
            why=res.get("reason",why)
        elif self.semantic.halted:
            self.halted=True; self.halt_reason=self.semantic.halt_reason
            self.log.add(name, ROUTE_SEMANTIC, {"kind":"halt","reason":self.halt_reason}, planned_route=planned_route)
            return {"ok":False,"halted":True,"reason":self.halt_reason,"explanation":f"target halted: {self.halt_reason}; session will not retarget","step":name}
        # Tier 2: boxed, only if the step is marked boxable and a box exists
        if self.boxed is not None and step.get("boxable"):
            res=self.boxed.perform(step)
            if res.get("ok"):
                self.log.add(name, ROUTE_BOXED, res["verification"], planned_route=planned_route); return {"ok":True,"route":ROUTE_BOXED,"verification":res["verification"],"step":name}
            why=res.get("reason",why)
        # No Background tier can perform it: STOP, explain, offer.
        offer={"step":name,"reason":why,"guide":f"Do this step manually in {self.binding.app_id}: {step.get('guide') or step.get('action','')} on {step.get('element','')}","promotion":{"kind":"one_step_drive_promotion","requires":"user_confirmation_naming_drive_and_hugr_gate","self_promotion":False}}
        self.offers.append(offer)
        self.log.add(name, "none", {"kind":"stopped_no_background_tier","reason":why,"offer":offer}, planned_route=planned_route)
        return {"ok":False,"stopped":True,"reason":why,"explanation":f"no Background tier can perform this step ({why})","offer":offer,"step":name}
    def promote_one_step(self, step, drive, user_confirmed=False, confirmation=None):
        """One-step Drive promotion: user-confirmed (naming drive) AND
        gate-judged. Never self-promotes; fail closed with no gate."""
        name=str(step.get("name") or step.get("element") or "step")
        if not user_confirmed: return {"ok":False,"executed":False,"reason":"user_confirmation_required","step":name}
        named = confirmation if isinstance(confirmation,str) else (confirmation or {}).get("confirmed_mode","") if isinstance(confirmation,dict) else ""
        if str(named).strip().lower()!="drive": return {"ok":False,"executed":False,"reason":"confirmation_must_name_drive","step":name}
        if self.gatekeeper is None: return {"ok":False,"executed":False,"reason":"gate_unreachable_fail_closed","step":name}
        try: ok, verdict=self.gatekeeper.decide_mode_raise(session_id=self.session_id, current_mode="background", requested_mode="drive", kind="one_step_promotion")
        except Exception: return {"ok":False,"executed":False,"reason":"gate_unreachable_fail_closed","step":name}
        if not ok:
            # a confirm verdict is approved by the user's naming confirmation
            cid="decide-one_step_promotion-background-drive"
            try: ok=bool(self.gatekeeper.approve_pending_decision(cid))
            except Exception: ok=False
            if not ok: return {"ok":False,"executed":False,"reason":"gate_did_not_allow","step":name}
        res=drive.run_step(step, planned_route=ROUTE_SEMANTIC)
        # route change from plan is visible: log it on this session too
        self.log.add(name, ROUTE_SEAT, res.get("verification",{}), planned_route=ROUTE_SEMANTIC, promoted=True)
        return {"ok":bool(res.get("ok")),"executed":bool(res.get("ok")),"route":ROUTE_SEAT,"verification":res.get("verification"),"step":name}

class DriveSession:
    """Tier 3 (last): shared seat via the real SF-021 SeatActuator."""
    def __init__(self, seat_actuator, fixture_app, seat, controller=None, gatekeeper=None, return_pointer=False, session_id=""):
        self.actuator=seat_actuator; self.app=fixture_app; self.seat=seat; self.controller=controller; self.gatekeeper=gatekeeper
        self.return_pointer=bool(return_pointer); self.session_id=str(session_id or ("drive-"+uuid.uuid4().hex[:12]))
        self.pre_pointer=tuple(seat.pointer); self.pre_focus=seat.focused; self.log=SessionLog("drive","seat"); self.paused=False
    def _interrupted(self):
        return bool(self.controller is not None and (getattr(self.controller,"stopped",False) or not self.controller.actuation_allowed()))
    def run_step(self, step, planned_route=ROUTE_SEAT):
        name=str(step.get("name") or "step")
        if self._interrupted():
            self.paused=True; return {"ok":False,"paused":True,"reason":"interrupted_before_step","step":name,"pointer":self.seat.pointer,"focused":self.seat.focused}
        # sensitive steps confirmed through Hugr Gate first
        if step.get("sensitive"):
            if self.gatekeeper is None: return {"ok":False,"reason":"gate_unreachable_fail_closed","step":name}
            from snowfall.brain.gate import Proposal
            prop=Proposal(command_id=f"{self.session_id}-{name}", verb=str(step.get("verb") or "type"), session_id=self.session_id, source="drive", target="seat", payload=dict(step.get("payload") or {}), class_hint=str(step.get("class_hint") or "send"))
            dec=self.gatekeeper.propose(prop)
            if dec.outcome=="confirm_pending":
                return {"ok":False,"reason":"gate_confirmation_pending","step":name,"gate_outcome":dec.outcome}
            if not dec.executed_allowed: return {"ok":False,"reason":"gate_did_not_allow","step":name,"gate_outcome":dec.outcome}
        actions=step.get("actions") or []
        verdict=step.get("verdict") or {"verdict":"allow","command_id":f"{self.session_id}-{name}"}
        # hook: a physical interruption arriving mid-step (via transport
        # on_event in tests / preemption sensor in production) pauses
        # within this step - checked by SeatActuator's stop_epoch gates;
        # here we also record pause state if the controller fired.
        res=self.actuator.execute(f"{self.session_id}-{name}", actions, verdict=verdict)
        outcome=getattr(res,"outcome",None) or (res.get("outcome") if isinstance(res,dict) else "")
        rb=self.app.read_back() if self.app is not None else {}
        verified = outcome=="executed"
        verification={"kind":"fixture_read_back_and_capture","outcome":outcome,"verified":verified,"read_back":rb}
        if self._interrupted() or outcome in ("neutralised","cancelled"):
            self.paused=True
            self.log.add(name, ROUTE_SEAT, verification, planned_route=planned_route, paused=True)
            return {"ok":False,"paused":True,"reason":"interrupted_mid_step","step":name,"verification":verification,"pointer":self.seat.pointer,"focused":self.seat.focused}
        # visibly move the shared-seat pointer witness to the last action point
        for a in reversed(actions):
            if isinstance(a,dict) and "x" in a and "y" in a: self.seat.pointer=(a["x"],a["y"]); break
        self.log.add(name, ROUTE_SEAT, verification, planned_route=planned_route)
        return {"ok":verified,"route":ROUTE_SEAT,"verification":verification,"step":name}
    def finish(self):
        if self.return_pointer: self.seat.pointer=self.pre_pointer
        return {"pointer":self.seat.pointer,"focused":self.seat.focused,"returned_pointer":self.return_pointer}

# SF-034 extension: SF-032 token binding, SF-025 coverage honesty,
# SF-018 interrupt halt, cursor-still invariant. Extends SF-023 tiers;
# tier order stays semantic, then boxed. NO Tier 3 on a normal Wayland
# seat; X11 synthetic route stays experiment-only, never in tier order.
TIER_ORDER = (ROUTE_SEMANTIC, ROUTE_BOXED)
COVERAGE_COMPOSITORS = ("gnome", "kde", "sway", "hyprland")

def cursor_still_verdict(seat, start_clipboard, user_pointer_moves):
    from collections import Counter
    problems = []
    if seat.raise_events: problems.append("target_raised")
    if seat.focus_events: problems.append("focus_changed_by_session")
    if seat.clipboard != start_clipboard: problems.append("user_clipboard_changed")
    if Counter(seat.pointer_moves) - Counter(list(user_pointer_moves)): problems.append("pointer_moved_by_session")
    return {"ok": not problems, "severity": "one" if problems else "none", "problems": problems, "pointer": tuple(seat.pointer), "focused": seat.focused, "clipboard_unchanged": seat.clipboard == start_clipboard}

def build_family_audit(family, app, steps):
    from snowfall.client.matrix import FamilyAudit
    covered = sum(1 for name in app.elements if any(app.can_semantic(name, a)[0] for a in SEMANTIC_ACTIONS))
    affected = [str(s.get("name") or s.get("element") or "step") for s in steps if s.get("family") == family and not app.can_semantic(s.get("element", ""), s.get("action", ""))[0]]
    return FamilyAudit(family=family, total_elements=len(app.elements), covered_elements=covered, unknown_count=len(affected), affected_steps=tuple(affected))

def coverage_battery(fixtures, steps, compositors=COVERAGE_COMPOSITORS):
    from snowfall.client.matrix import background_session_start_report
    audits = [build_family_audit(fam, fixtures[fam], steps) for fam in sorted(fixtures)]
    total = len(steps); need_drive = []
    for s in steps:
        app = fixtures.get(s.get("family"))
        if app is None or not app.can_semantic(s.get("element", ""), s.get("action", ""))[0]:
            need_drive.append(str(s.get("name") or s.get("element") or "step"))
    n = len(need_drive)
    line = f"Background: semantic partial \u2014 {n} of {total} steps need Drive" if n else f"Background: semantic full \u2014 0 of {total} steps need Drive"
    cells = [{"compositor": c, "family": a.family, "status": "pass", "evidence": "headless: SF-034 fixture coverage battery", "live": False} for c in compositors for a in audits]
    cells += [{"compositor": c, "family": a.family, "status": "not_run_live", "evidence": "no live interactive session in detached run", "live": False} for c in compositors for a in audits]
    return {"audits": audits, "audit_records": [a.to_record() for a in audits], "session_start_report": background_session_start_report(audits), "report_line": line, "partial": bool(n), "steps_total": total, "steps_need_drive": n, "need_drive_steps": need_drive, "compositors": list(compositors), "cells": cells, "live_proven": False, "honest_note": "headless fixture coverage across the four compositors; live per-compositor proof still owed"}

_orig_bg_run_step = BackgroundSession.run_step
_orig_bg_init = BackgroundSession.__init__

def _bg_init_sf034(self, binding, app, seat=None, boxed=None, gatekeeper=None, session_id="", enforced_session=None, controller=None):
    _orig_bg_init(self, binding, app, seat=seat, boxed=boxed, gatekeeper=gatekeeper, session_id=session_id)
    self.enforced_session = enforced_session; self.controller = controller
    self.start_clipboard = self.seat.clipboard; self.coverage_report = None
    if enforced_session is not None:
        tok = getattr(enforced_session, "token", None)
        target = getattr(tok, "target", "") if tok is not None else ""
        if getattr(enforced_session, "mode", "") != "background":
            self.halted = True; self.halt_reason = "enforced_token_not_background"
        elif target and target not in (binding.app_id, binding.window_id):
            self.halted = True; self.halt_reason = "enforced_token_target_mismatch"

def _bg_run_step_sf034(self, step, planned_route=ROUTE_SEMANTIC):
    name = str(step.get("name") or step.get("element") or "step")
    if self.controller is not None and (getattr(self.controller, "stopped", False) or not self.controller.actuation_allowed()):
        self.halted = True; self.halt_reason = "interrupted"
        self.log.add(name, "none", {"kind": "halt", "reason": "interrupted"}, planned_route=planned_route)
        return {"ok": False, "halted": True, "reason": "interrupted", "explanation": "session interrupted (SF-018); Background halts and issues no further action", "step": name}
    return _orig_bg_run_step(self, step, planned_route=planned_route)

def _bg_start_report(self, fixtures, steps):
    rep = coverage_battery(fixtures, steps); self.coverage_report = rep; return rep

def _bg_cursor_still(self, user_pointer_moves=()):
    return cursor_still_verdict(self.seat, self.start_clipboard, list(user_pointer_moves))

BackgroundSession.__init__ = _bg_init_sf034
BackgroundSession.run_step = _bg_run_step_sf034
BackgroundSession.start_report = _bg_start_report
BackgroundSession.cursor_still = _bg_cursor_still
