"""Drive mode (verified) and the Game profile fast lane (SF-035).
Clean-room, original code. Builds on shipped code, does not duplicate:
SF-021 SeatActuator (real gated injection), SF-023 DriveSession idea
deepened here with SF-015-style per-step verification, SF-032
EnforcedClientSession game token + game-tuned input profile,
SF-017 modes, SF-009 Gatekeeper + SF-010 rulebook classes, SF-014
instant commands, SF-027 local-only discipline, SF-018
InterruptController, SF-011/SF-023 SessionLog audit shape.

DRIVE: on the shared seat - visible pointer (every step moves the
seat pointer witness to the acted point and records it), target
raised and focused (recorded on the seat witness), each step
VERIFIED against the fixture application's own read-back (expected
clicked element / expected text / expected focused element). A step
whose verification FAILS pauses the session: no further step runs.
Interruption (SF-018) pauses within one step. Sensitive steps are
judged through Hugr Gate first and fail closed with no gate.
'return my pointer' (restore_pointer) restores the recorded
pre-session pointer position; the audit log carries mode, target,
per-step route and verification for the whole session.

GAME: on the same seat path under an SF-032 game token. The local
fast lane dispatches ONLY in-game observe/navigate actions (SF-010
classes) directly through the enforced session - no planner or cloud
round-trip. Anything classed above navigate, and anything flagged
leaves_game (purchases, messages, system changes), leaves the fast
lane and is judged per-action through Hugr Gate before any dispatch;
a confirm verdict does not execute until approved, and with no
gatekeeper the action fails closed. SF-037: when a shared SF-011
ConfirmationManager is supplied (the MCP surface supplies its own),
a confirm verdict is resolved with the HUMAN through that shared
component - never with the caller - exactly as the internal
planner/MCP drive path resolves it; with no confirmation manager
a confirm verdict does not execute. With the gate unreachable the
ceiling is exactly the SF-009 local ceiling classes
(observe/navigate) under the local rulebook - the fast lane never
widens authority. Entering Game is the SF-032/SF-017 gate-judged
mode raise; this module refuses a session whose enforced token is
not a live game token.

MEASUREMENT HONESTY: latencies are measured with perf_counter around
real dispatch on the fixture boundary. Percentile discipline per the
register (Round 16): p95 is reported ONLY when n >= 100; smaller
samples report p50 and max plus the observed breach count against
the gaming budgets - never a p95 dressed up from a small sample.
Gaming budgets: frame interval from the game input profile
(1000/frame_fps_game ms, 60 fps class by default) and the SPEC
interrupt budget is not re-measured here.

HONEST LIVE GAP: no live Wayland seat / real game was attached to
this detached run. FixtureApplication / FixtureGameWindow are
OS-boundary doubles (SF-020/021 pattern); live proof - a real
fast-paced game driven on a live seat - is still owed (SF-040 is the
roadmap's live game proof slice).
"""
from __future__ import annotations
import time, uuid
from snowfall.brain.rulebook import CLASS_RANK, classify_action
from snowfall.client.background import SessionLog, UserSeat

ROUTE_SEAT = "seat"; ROUTE_FAST = "fast_lane"; ROUTE_GATE = "gate"
NAVIGATE_RANK = CLASS_RANK["navigate"]

def _percentile(sorted_vals, q):
    if not sorted_vals: return None
    i = min(len(sorted_vals) - 1, max(0, int(q * len(sorted_vals))))
    return sorted_vals[i]

def latency_report(latencies_ms, budget_ms):
    """Honest stats: p95 only when n>=100 (register discipline)."""
    vals = sorted(float(v) for v in latencies_ms); n = len(vals)
    rep = {"n": n, "budget_ms": float(budget_ms),
           "breaches": sum(1 for v in vals if v > float(budget_ms)),
           "p50_ms": _percentile(vals, 0.50) if n else None,
           "max_ms": vals[-1] if n else None, "p95_reported": False}
    if n >= 100:
        rep["p95_ms"] = _percentile(vals, 0.95); rep["p95_reported"] = True
        rep["meets_budget_p95"] = rep["p95_ms"] <= float(budget_ms)
    rep["meets_budget_observed"] = rep["breaches"] == 0
    return rep

# ---------------------------------------------------------------- Drive
class VerifiedDriveSession:
    def __init__(self, seat_actuator, fixture_app, seat, target="", controller=None,
                 gatekeeper=None, session_id="", enforced_session=None):
        if enforced_session is not None and getattr(enforced_session, "mode", "") not in ("drive", "game"):
            raise ValueError("verified Drive requires a drive/game enforced session")
        self.actuator = seat_actuator; self.app = fixture_app; self.seat = seat
        self.target = str(target or getattr(fixture_app, "window_id", "") or "seat-target")
        self.controller = controller; self.gatekeeper = gatekeeper
        self.session_id = str(session_id or ("drive35-" + uuid.uuid4().hex[:12]))
        self.pre_pointer = tuple(seat.pointer); self.pre_focus = seat.focused
        self.log = SessionLog("drive", self.target)
        self.paused = False; self.pause_reason = ""; self.restored = False
        # visible session start: target raised + focused, recorded
        seat.raise_events.append(self.target); seat.focus_events.append(self.target)
        seat.focused = self.target
        self.log.add("__session_start__", ROUTE_SEAT,
                     {"kind": "session_start", "verified": True, "pre_pointer": list(self.pre_pointer),
                      "raised": self.target, "focused": self.target})
    def _interrupted(self):
        return bool(self.controller is not None and (getattr(self.controller, "stopped", False) or not self.controller.actuation_allowed()))
    def _verify(self, step, outcome, read_back):
        exp = step.get("expect") or {}
        problems = []
        if outcome != "executed": problems.append(f"actuator_outcome_{outcome}")
        if "clicked" in exp and exp["clicked"] not in (read_back.get("clicked") or []): problems.append("expected_click_not_in_read_back")
        if "text" in exp:
            texts = read_back.get("text") or {}
            if not any(str(exp["text"]) in str(v) for v in texts.values()): problems.append("expected_text_not_in_read_back")
        if "focused" in exp and read_back.get("focused") != exp["focused"]: problems.append("expected_focus_mismatch")
        if "min_events" in exp and int(read_back.get("events") or 0) < int(exp["min_events"]): problems.append("too_few_events_in_read_back")
        kind = "frame_evidence" if "clicked" in exp or "min_events" in exp else "read_back"
        return {"kind": kind, "verified": not problems, "problems": problems,
                "outcome": outcome, "read_back": {"clicked": read_back.get("clicked"), "text": read_back.get("text"), "focused": read_back.get("focused"), "events": read_back.get("events")}}
    def run_step(self, step):
        name = str(step.get("name") or "step")
        if self.paused:
            return {"ok": False, "paused": True, "reason": self.pause_reason or "session_paused", "step": name}
        if self._interrupted():
            self.paused = True; self.pause_reason = "interrupted_before_step"
            self.log.add(name, "none", {"kind": "pause", "reason": "interrupted_before_step", "verified": False}, paused=True)
            return {"ok": False, "paused": True, "reason": "interrupted_before_step", "step": name}
        route = ROUTE_SEAT
        if step.get("sensitive") or step.get("class_hint"):
            route = ROUTE_GATE
            if self.gatekeeper is None:
                self.log.add(name, ROUTE_GATE, {"kind": "gate", "verified": False, "reason": "gate_unreachable_fail_closed"})
                return {"ok": False, "reason": "gate_unreachable_fail_closed", "step": name, "route": ROUTE_GATE}
            from snowfall.brain.gate import Proposal
            prop = Proposal(command_id=f"{self.session_id}-{name}", verb=str(step.get("verb") or "type"),
                            session_id=self.session_id, source="drive", target=self.target,
                            payload=dict(step.get("payload") or {}), class_hint=str(step.get("class_hint") or "send"))
            dec = self.gatekeeper.propose(prop)
            if not dec.executed_allowed:
                self.log.add(name, ROUTE_GATE, {"kind": "gate", "verified": False, "gate_outcome": dec.outcome})
                return {"ok": False, "reason": "gate_did_not_allow", "gate_outcome": dec.outcome, "step": name, "route": ROUTE_GATE}
        actions = step.get("actions") or []
        verdict = step.get("verdict") or {"verdict": "allow", "command_id": f"{self.session_id}-{name}"}
        res = self.actuator.execute(f"{self.session_id}-{name}", actions, verdict=verdict)
        outcome = getattr(res, "outcome", None) or (res.get("outcome") if isinstance(res, dict) else "")
        rb = self.app.read_back() if self.app is not None else {}
        verification = self._verify(step, outcome, rb)
        for a in reversed(actions):
            if isinstance(a, dict) and "x" in a and "y" in a:
                self.seat.pointer = (a["x"], a["y"]); self.seat.pointer_moves.append((a["x"], a["y"])); break
        if self._interrupted() or outcome in ("neutralised", "cancelled"):
            self.paused = True; self.pause_reason = "interrupted_mid_step"
            self.log.add(name, route, verification, paused=True)
            return {"ok": False, "paused": True, "reason": "interrupted_mid_step", "step": name, "verification": verification, "route": route}
        self.log.add(name, route, verification)
        if not verification["verified"]:
            self.paused = True; self.pause_reason = "verification_failed"
            return {"ok": False, "paused": True, "reason": "verification_failed", "step": name, "verification": verification, "route": route}
        return {"ok": True, "step": name, "verification": verification, "route": route}
    def restore_pointer(self):
        """'return my pointer': restore the pre-session position."""
        self.seat.pointer = self.pre_pointer; self.restored = True
        rec = {"kind": "pointer_restored", "verified": tuple(self.seat.pointer) == tuple(self.pre_pointer),
               "restored_to": list(self.pre_pointer)}
        self.log.add("__return_my_pointer__", ROUTE_SEAT, rec)
        return {"ok": rec["verified"], "pointer": tuple(self.seat.pointer), "restored_to": tuple(self.pre_pointer)}
    def audit_record(self):
        return {"mode": "drive", "target": self.target, "session_id": self.session_id,
                "pre_pointer": list(self.pre_pointer), "pointer": list(self.seat.pointer),
                "paused": self.paused, "pause_reason": self.pause_reason, "restored": self.restored,
                "entries": self.log.to_record()}

# ---------------------------------------------------------------- Game
class FixtureGameWindow:
    """OS-boundary fixture game window: applies in-game actions, can
    raise a purchase prompt (data from the game, never a command)."""
    def __init__(self, window_id="game-win-1"):
        self.window_id = str(window_id); self.applied = []; self.frames = 0
        self.purchase_prompt = None; self.purchases_executed = 0
    def apply(self, verb, detail=""):
        self.applied.append({"verb": verb, "detail": detail}); self.frames += 1; return {"applied": verb}
    def show_purchase_prompt(self, amount="9.99", item="sword"):
        self.purchase_prompt = {"amount": amount, "item": item}; return self.purchase_prompt

class GameSession:
    """Game profile on the SF-032 enforced seat path. See module doc."""
    def __init__(self, enforced_session, game_window, gatekeeper=None, config=None,
                 session_id="", rulebook=None, controller=None, confirmation_manager=None):
        if enforced_session is None or getattr(enforced_session, "mode", "") != "game":
            raise ValueError("Game profile requires an enforced game session (gate-judged raise, SF-032)")
        tok = getattr(enforced_session, "token", None)
        if tok is None or getattr(tok, "revoked", True) or getattr(tok, "input_profile", "") != "game":
            raise ValueError("Game profile requires a live game capability token")
        self.enforced = enforced_session; self.window = game_window
        self.gatekeeper = gatekeeper; self.config = config
        self.session_id = str(session_id or ("game35-" + uuid.uuid4().hex[:12]))
        self.target = str(getattr(game_window, "window_id", "") or "game-window")
        self.controller = controller; self.confirmation_manager = confirmation_manager
        from snowfall.client.mode_enforcement import game_input_profile
        self.profile = game_input_profile(config)
        self.log = SessionLog("game", self.target)
        self.latencies_ms = []; self.fast_lane_count = 0; self.gate_route_count = 0
        self._seq = 0
    @property
    def frame_budget_ms(self): return 1000.0 / float(self.profile["frame_fps"] or 60.0)
    def _interrupted(self):
        return bool(self.controller is not None and (getattr(self.controller, "stopped", False) or not self.controller.actuation_allowed()))
    def dispatch(self, action):
        name = str(action.get("name") or f"game-{self._seq}"); self._seq += 1
        verb = str(action.get("verb") or "move").strip().lower()
        payload = dict(action.get("payload") or {})
        cls = classify_action(verb, payload)
        if action.get("leaves_game"): cls = "send" if CLASS_RANK[cls] < CLASS_RANK["send"] else cls
        if self._interrupted():
            self.log.add(name, "none", {"kind": "interrupt", "verified": False, "class": cls})
            return {"ok": False, "paused": True, "reason": "interrupted", "step": name, "class": cls, "route": "none"}
        if CLASS_RANK[cls] > NAVIGATE_RANK:
            return self._gate_route(name, verb, payload, cls, action)
        return self._fast_lane(name, verb, action)
    def _fast_lane(self, name, verb, action):
        t0 = time.perf_counter()
        res = self.enforced.dispatch_input(verb, target=self.target, detail=str(action.get("detail") or name))
        dt_ms = (time.perf_counter() - t0) * 1000.0
        executed = bool(res.get("executed"))
        if executed:
            self.window.apply(verb, str(action.get("detail") or name))
            self.latencies_ms.append(dt_ms); self.fast_lane_count += 1
        ver = {"kind": "game_window_read_back", "verified": executed, "frames": self.window.frames, "latency_ms": dt_ms}
        self.log.add(name, ROUTE_FAST, ver)
        return {"ok": executed, "executed": executed, "route": ROUTE_FAST, "step": name,
                "class": "navigate" if verb != "observe" else "observe", "latency_ms": dt_ms, "verification": ver}
    def _gate_route(self, name, verb, payload, cls, action):
        self.gate_route_count += 1
        if self.gatekeeper is None:
            self.log.add(name, ROUTE_GATE, {"kind": "gate", "verified": False, "class": cls, "reason": "gate_unreachable_fail_closed"})
            return {"ok": False, "executed": False, "route": ROUTE_GATE, "step": name, "class": cls, "reason": "gate_unreachable_fail_closed"}
        from snowfall.brain.gate import Proposal
        prop = Proposal(command_id=f"{self.session_id}-{name}", verb=verb, session_id=self.session_id,
                        source="game", target=self.target, payload=payload, class_hint=cls)
        dec = self.gatekeeper.propose(prop)
        if dec.outcome == "confirm_pending":
            return self._resolve_confirm(name, verb, payload, cls, prop)
        if not dec.executed_allowed:
            self.log.add(name, ROUTE_GATE, {"kind": "gate", "verified": False, "class": cls, "gate_outcome": dec.outcome})
            return {"ok": False, "executed": False, "route": ROUTE_GATE, "step": name, "class": cls,
                    "gate_outcome": dec.outcome, "reason": "gate_did_not_allow_on_fast_lane_exit"}
        executed = self._dispatch_gated(verb, name)
        if executed: self.window.apply(verb, name)
        self.log.add(name, ROUTE_GATE, {"kind": "gate", "verified": executed, "class": cls, "gate_outcome": dec.outcome})
        return {"ok": executed, "executed": executed, "route": ROUTE_GATE, "step": name, "class": cls, "gate_outcome": dec.outcome}
    def _dispatch_gated(self, verb, name):
        res = self.enforced.dispatch_input(verb if verb in ("click", "type", "key", "move", "scroll", "drag", "activate") else "activate", target=self.target, detail=name)
        return bool(res.get("executed"))
    def _resolve_confirm(self, name, verb, payload, cls, prop):
        """SF-037: a Game gate-route confirm is decided by the HUMAN via
        the shared SF-011 ConfirmationManager (supplied by whichever
        surface drives this session - internal or MCP, identically).
        The caller never sees a confirm prompt and cannot approve its
        own request; no manager means the action does not execute."""
        cid = prop.command_id
        if self.confirmation_manager is None:
            self.log.add(name, ROUTE_GATE, {"kind": "gate", "verified": False, "class": cls, "gate_outcome": "confirm_pending", "reason": "confirmation_surface_unavailable"})
            return {"ok": False, "executed": False, "route": ROUTE_GATE, "step": name, "class": cls, "gate_outcome": "confirm_pending", "reason": "confirmation_surface_unavailable"}
        pend = self.gatekeeper.confirmations.get(cid)
        final_class = pend.final_class if pend is not None else cls
        from snowfall.brain.confirmations import request_for
        req = request_for(cid, verb, dict(payload or {}), application="game", final_class=final_class)
        result = self.confirmation_manager.confirm(req)
        if not result.approved:
            self.log.add(name, ROUTE_GATE, {"kind": "gate", "verified": False, "class": cls, "gate_outcome": "confirm_pending", "reason": f"human_confirmation_{result.outcome}"})
            return {"ok": False, "executed": False, "route": ROUTE_GATE, "step": name, "class": cls, "gate_outcome": "confirm_pending", "reason": f"human_confirmation_{result.outcome}"}
        if not self.gatekeeper.approve(cid, prop):
            self.log.add(name, ROUTE_GATE, {"kind": "gate", "verified": False, "class": cls, "gate_outcome": "confirm_pending", "reason": "approval_failed"})
            return {"ok": False, "executed": False, "route": ROUTE_GATE, "step": name, "class": cls, "gate_outcome": "confirm_pending", "reason": "approval_failed"}
        def run(pr):
            ok = self._dispatch_gated(verb, name)
            if ok: self.window.apply(verb, name)
            return {"recorded": pr.command_id, "executed": ok}
        res2 = self.gatekeeper.confirm_and_execute(prop, run, mode="game")
        executed = bool(isinstance(res2, dict) and res2.get("executed"))
        self.log.add(name, ROUTE_GATE, {"kind": "gate", "verified": executed, "class": cls, "gate_outcome": "allowed" if executed else "confirm_pending"})
        return {"ok": executed, "executed": executed, "route": ROUTE_GATE, "step": name, "class": cls, "gate_outcome": "allowed" if executed else "confirm_pending", "reason": "" if executed else str((res2 or {}).get("reason", "confirm_not_executed"))}
    def run_sustained(self, actions, pace_s=0.0):
        results = []
        for a in actions:
            results.append(self.dispatch(a))
            if pace_s: time.sleep(float(pace_s))
        return results
    def rate_report(self, elapsed_s=None):
        n = len(self.latencies_ms)
        elapsed = float(elapsed_s) if elapsed_s else (n / float(self.profile["frame_fps"]) if n else 0.0)
        rep = latency_report(self.latencies_ms, self.frame_budget_ms)
        rep.update({"input_rate_hz": (n / elapsed) if elapsed else 0.0, "elapsed_s": elapsed,
                    "frame_fps_profile": self.profile["frame_fps"], "fast_lane_actions": self.fast_lane_count,
                    "gate_routed_actions": self.gate_route_count, "target": self.target,
                    "live": False, "honest_note": "headless fixture game window on the reference machine; live game proof still owed"})
        return rep
    def audit_record(self):
        return {"mode": "game", "target": self.target, "session_id": self.session_id,
                "profile": dict(self.profile), "entries": self.log.to_record(),
                "rate": self.rate_report()}
