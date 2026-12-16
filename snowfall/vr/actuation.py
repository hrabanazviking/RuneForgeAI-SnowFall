"""VR actuation for the SnowFall VR pack (SF-052).

Head/controller pose and controller button/axis input are driven
through the SAME ten-gate discipline as desktop seat injection
(SF-021): verdict, binding, approval expiry, payload hash, mode
token, temporal, spatial, semantic, predicate requirements, and the
SF-018 stop_epoch gate sampled LAST and re-sampled before EVERY
event. The gates, audit and verdict normalisation are the SF-021
machinery itself (snowfall.client.injection), not a parallel
invention; what is VR-specific here is the event expansion (poses +
OpenVR input paths), the transport (the driver's control channel,
SF-050/SF-051), and the verification surface.

Commanded is NOT observed (Veyrunn distinction 3): an executed
command is verified by reading the served state back through the
SF-051 path - PoseClient.get_pose for poses, PoseClient.get_input
for inputs - and a mismatch is reported as verification_failed,
never silently claimed as success. Quaternion read-back compares
up to sign (q and -q are the same rotation).

Stop in VR (VR-DESIGN): freeze the pose at the last SERVED pose and
release every controller input. freeze_and_release() measures the
stop latency against the budget fixed in config BEFORE measurement
(vr_actuation_stop_budget_ms, default 100 ms - the SPEC 5.4 chord
class); the measurement never moves the budget.

Gate posture (Ruling 1 + distinction 5): possessing a virtual body
grants no permission. Every actuation needs a Hugr Gate verdict
bound to this command; confirm-class verdicts need their approval;
no verdict = no motion. SF-053 adds the VR Gate profile/classes;
this slice rides the existing verdict shapes exactly as SF-021 does.

HONESTY: live_proven is claimed only for what the battery actually
drives against a real vrserver (see tests/test_sf052.py): pose +
input state read back through the driver's own control channel.
No VR application has consumed these inputs yet (SF-054); the
OpenVR input components are updated by the driver every RunFrame,
but application-side consumption is not claimed here.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from snowfall.client.injection import (InjectionAudit, InjectionResult,
                                       SENSITIVE_CLASSES, _predicate_state,
                                       _verdict_fields, payload_fingerprint)
from snowfall.vr.pose import BOOL_INPUTS, HANDS, SCALAR_INPUTS, Pose, PoseError

GATES = ("verdict", "binding", "approval_expiry", "payload_hash", "mode_token",
         "temporal", "spatial", "semantic", "predicate_requirements", "stop_epoch")


def _pose_from(action):
    if "pose" in action and action["pose"] is not None:
        p = action["pose"]
        if isinstance(p, Pose):
            return p
        return Pose(position=tuple(p[0]), rotation=tuple(p[1]))
    return Pose(position=tuple(action["position"]), rotation=tuple(action["rotation"]))


def expand_vr_actions(actions):
    """VR actions -> low-level driver events. ValueError on anything
    malformed: unknown verb/device/path, wrong-typed or out-of-range
    input value (refused, never clamped), non-finite pose."""
    events = []
    for action in (actions or []):
        if not isinstance(action, dict):
            raise ValueError(f"action is not a mapping: {action!r}")
        verb = str(action.get("verb", "") or "").strip().lower()
        device = str(action.get("device", "") or "").strip().lower()
        if verb == "pose":
            if device not in ("hmd", "left", "right"):
                raise ValueError(f"pose device must be hmd/left/right, not {device!r}")
            events.append({"kind": "pose", "device": device, "pose": _pose_from(action)})
        elif verb == "button":
            if device not in HANDS:
                raise ValueError(f"button device must be a hand, not {device!r}")
            path = str(action.get("path", "") or "")
            if path not in BOOL_INPUTS:
                raise ValueError(f"unknown boolean input path {path!r}")
            if not isinstance(action.get("pressed"), bool):
                raise ValueError("button action needs a boolean 'pressed'")
            events.append({"kind": "input", "device": device, "path": path, "value": bool(action["pressed"])})
        elif verb == "axis":
            if device not in HANDS:
                raise ValueError(f"axis device must be a hand, not {device!r}")
            path = str(action.get("path", "") or "")
            if path not in SCALAR_INPUTS:
                raise ValueError(f"unknown scalar input path {path!r}")
            value = action.get("value")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"axis value for {path} must be a number")
            lo, hi = SCALAR_INPUTS[path]
            v = float(value)
            if not math.isfinite(v) or v < lo or v > hi:
                raise ValueError(f"axis value {v} for {path} outside [{lo}, {hi}] - refused, not clamped")
            events.append({"kind": "input", "device": device, "path": path, "value": v})
        else:
            raise ValueError(f"unknown_verb: {verb!r}")
    return events


@dataclass
class VRStopReport:
    latency_ms: float
    budget_ms: float
    within_budget: bool
    frozen_poses: dict = field(default_factory=dict)
    released: list = field(default_factory=list)
    verified_released: bool = False
    verified_frozen: bool = False

    def to_record(self):
        return {"latency_ms": self.latency_ms, "budget_ms": self.budget_ms,
                "within_budget": self.within_budget, "released": list(self.released),
                "verified_released": self.verified_released, "verified_frozen": self.verified_frozen}


class VRActuator:
    """Gate-checked VR actuation over a PoseClient transport."""
    GATES = GATES
    live_proven = False  # flipped only by the live battery's evidence, recorded in PMM

    def __init__(self, pose_client, token, controller=None, audit=None, journal=None,
                 clock=None, freshness_window_ms=None, predicate=None,
                 predicate_requirements=None, stop_budget_ms=100.0, enabled=True):
        self.client = pose_client
        self.token = token
        self.controller = controller
        self.audit = audit
        self.journal = journal
        self._clock = clock or time.monotonic
        self.freshness_window_ms = freshness_window_ms
        self.predicate = predicate
        self.predicate_requirements = list(predicate_requirements) if predicate_requirements else []
        self.stop_budget_ms = float(stop_budget_ms)
        self.enabled = bool(enabled)
        self.held = []  # (name, release event) in press order
        self.log = []
        self.frozen = False
        self.frozen_poses = {}
        self._seq = 0

    @classmethod
    def from_config(cls, config, pose_client, token, **kw):
        window = float(getattr(config, "vr_actuation_freshness_window_ms", 0.0) or 0.0)
        kw.setdefault("freshness_window_ms", window if window > 0 else None)
        kw.setdefault("stop_budget_ms", float(getattr(config, "vr_actuation_stop_budget_ms", 100.0)))
        kw.setdefault("enabled", bool(getattr(config, "vr_actuation_enabled", False)))
        return cls(pose_client, token, **kw)

    # -- stop state ---------------------------------------------------
    def _stopped_now(self, epoch_sample):
        c = self.controller
        if c is None:
            return False
        return bool(getattr(c, "stopped", False)) or getattr(c, "stop_epoch", epoch_sample) != epoch_sample

    # -- held tracking --------------------------------------------------
    @staticmethod
    def _hold_name(event):
        if event["kind"] != "input":
            return None
        path = event["path"]
        if path in BOOL_INPUTS and event["value"]:
            return f"{event['device']}:{path}"
        if path in SCALAR_INPUTS and float(event["value"]) != 0.0:
            return f"{event['device']}:{path}"
        return None

    @staticmethod
    def _release_event(event):
        return {"kind": "input", "device": event["device"], "path": event["path"],
                "value": False if event["path"] in BOOL_INPUTS else 0.0}

    def _track(self, event):
        name = self._hold_name(event)
        if name:
            self.held.append((name, self._release_event(event)))
            return
        if event["kind"] == "input":
            want = f"{event['device']}:{event['path']}"
            for i in range(len(self.held) - 1, -1, -1):
                if self.held[i][0] == want:
                    del self.held[i]
                    break

    def _deliver(self, event):
        if event["kind"] == "pose":
            self.client.set_pose(event["device"], event["pose"])
        else:
            self.client.set_input(event["device"], event["path"], event["value"])
        self._seq += 1

    def _release_held(self):
        released = []
        while self.held:
            name, rel = self.held.pop()  # reverse order
            try:
                self._deliver(rel)
            except Exception:
                pass
            released.append(name)
        return released

    # -- refusal --------------------------------------------------------
    def _refuse(self, command_id, reason, gates, audit_ready):
        self.log.append({"kind": "vr_injection_refused", "command_id": str(command_id),
                         "reason": reason, "outcome": "cancelled"})
        if self.journal is not None:
            self.journal.log("vr_injection_refused", f"{command_id} {reason}", "")
        if audit_ready and self.audit is not None:
            try:
                self.audit.write_outcome(command_id, "cancelled", reason=reason)
            except Exception:
                pass
        return InjectionResult("cancelled", str(command_id), 0, reason, [], None, None, list(gates))

    def _call_predicate(self, actions, target_app, action_class):
        p = self.predicate
        if p is None:
            return "ABSENT", ""
        if isinstance(p, dict):
            for req in self.predicate_requirements:
                if req in p:
                    return _predicate_state(p[req])
            return "ABSENT", ""
        try:
            try:
                out = p(actions=list(actions), target_app=target_app, action_class=action_class)
            except TypeError:
                try:
                    out = p(list(actions))
                except TypeError:
                    out = p()
        except Exception as exc:
            return "UNKNOWN", str(exc)
        return _predicate_state(out)

    # -- verification: commanded vs observed ---------------------------
    def verify(self, events):
        """Read the served state back (SF-051 path) and compare with
        the final commanded value per device/path. Returns
        (ok, read_back dict). Poses compare exactly in position and
        up to quaternion sign in rotation."""
        read_back = {"poses": {}, "inputs": {}}
        ok = True
        want_pose = {}
        want_input = {}
        for ev in events:
            if ev["kind"] == "pose":
                want_pose[ev["device"]] = ev["pose"]
            else:
                want_input[(ev["device"], ev["path"])] = ev["value"]
        for device, pose in want_pose.items():
            got = self.client.get_pose(device)
            read_back["poses"][device] = {"valid": got["valid"],
                                          "position": list(got["pose"].position),
                                          "rotation": list(got["pose"].rotation)}
            if not got["valid"]:
                ok = False
                continue
            if any(abs(a - b) > 1e-9 for a, b in zip(got["pose"].position, pose.position)):
                ok = False
                continue
            dot = sum(a * b for a, b in zip(got["pose"].rotation, pose.rotation))
            if abs(abs(dot) - 1.0) > 1e-6:
                ok = False
        for device in {d for (d, _) in want_input}:
            got = self.client.get_input(device)
            read_back["inputs"][device] = got
        for (device, path), value in want_input.items():
            got = read_back["inputs"].get(device) or {}
            table = got.get("bools") if path in BOOL_INPUTS else got.get("scalars")
            if table is None or path not in table:
                ok = False
                continue
            observed = table[path]
            if path in BOOL_INPUTS:
                if bool(observed) != bool(value):
                    ok = False
            elif abs(float(observed) - float(value)) > 1e-9:
                ok = False
        return ok, read_back

    # -- main entry: the ten gates, in order ----------------------------
    def execute(self, command_id, actions, verdict=None, session_id="", base_ts=None,
                target_app="", action_class=""):
        command_id = str(command_id)
        gates = []
        actions = [dict(a) if isinstance(a, dict) else a for a in (actions or [])]
        audit_ready = False
        if self.audit is not None:
            try:
                self.audit.write_intent(command_id, payload_fingerprint(command_id, actions))
                audit_ready = True
            except Exception:
                self.log.append({"kind": "vr_injection_refused", "command_id": command_id,
                                 "reason": "aborted_audit", "outcome": "cancelled"})
                if self.journal is not None:
                    self.journal.log("vr_injection_refused", f"{command_id} aborted_audit", "")
                return InjectionResult("cancelled", command_id, 0, "aborted_audit", [], None, None, [])
        if not self.enabled:
            return self._refuse(command_id, "vr_actuation_disabled", gates, audit_ready)
        if self.frozen:
            return self._refuse(command_id, "frozen:vr_stop", gates, audit_ready)
        vf = _verdict_fields(verdict)
        # 1 verdict
        if vf is None:
            return self._refuse(command_id, "verdict_missing", gates, audit_ready)
        if vf["word"] == "confirm" and vf["approved"]:
            pass
        elif vf["word"] not in ("allow", "allowed"):
            return self._refuse(command_id, f"verdict_not_allow:{vf['word'] or 'missing'}", gates, audit_ready)
        gates.append("verdict")
        # 2 binding
        if vf["command_id"] and str(vf["command_id"]) != command_id:
            return self._refuse(command_id, "binding_command_mismatch", gates, audit_ready)
        if session_id and vf["session_id"] and str(vf["session_id"]) != str(session_id):
            return self._refuse(command_id, "binding_session_mismatch", gates, audit_ready)
        if session_id and self.token is not None and getattr(self.token, "session_id", "") \
                and str(self.token.session_id) != str(session_id):
            return self._refuse(command_id, "binding_session_mismatch", gates, audit_ready)
        gates.append("binding")
        # 3 approval_expiry
        now = float(self._clock())
        expired = False
        if vf["expires_mono"] is not None:
            expired = now > float(vf["expires_mono"])
        elif callable(vf["is_expired"]):
            try:
                expired = bool(vf["is_expired"](now))
            except Exception:
                expired = False
        if expired:
            return self._refuse(command_id, "approval_expired", gates, audit_ready)
        gates.append("approval_expiry")
        # 4 payload_hash (VR has no SF-016 element resolver; the payload
        # is hashed as proposed - a changed payload voids the verdict)
        expected_fp = vf["payload_fingerprint"]
        if expected_fp and str(expected_fp) != payload_fingerprint(command_id, actions):
            return self._refuse(command_id, "payload_hash_mismatch", gates, audit_ready)
        gates.append("payload_hash")
        # 5 mode_token: a seat actuator token (Drive semantics) - the
        # virtual body rides the same mode discipline as the seat.
        tok = self.token
        if tok is None or not getattr(tok, "has_input_capability", False) \
                or getattr(tok, "actuator_kind", "") != "seat":
            return self._refuse(command_id, "mode_token_holds_no_seat_actuator", gates, audit_ready)
        if target_app and hasattr(tok, "check_target"):
            ok_t, why = tok.check_target(target_app)
            if not ok_t:
                return self._refuse(command_id, f"mode_token_holds_no_seat_actuator:{why}", gates, audit_ready)
        gates.append("mode_token")
        # 6 temporal
        if self.freshness_window_ms is not None and base_ts is not None:
            age_ms = (float(self._clock()) - float(base_ts)) * 1000.0
            if age_ms > float(self.freshness_window_ms):
                return self._refuse(command_id, "temporal_freshness_expired", gates, audit_ready)
        gates.append("temporal")
        # 7 spatial: every pose/input must be well-formed and in range
        try:
            events = expand_vr_actions(actions)
        except ValueError as exc:
            return self._refuse(command_id, f"spatial:{exc}", gates, audit_ready)
        gates.append("spatial")
        # 8 semantic
        aclass = str(action_class or vf["final_class"] or "").strip().lower()
        if not aclass:
            for a in actions:
                if isinstance(a, dict) and a.get("action_class"):
                    aclass = str(a["action_class"]).strip().lower()
                    break
        state, _detail = self._call_predicate(actions, target_app, aclass)
        if state == "FAIL":
            return self._refuse(command_id, "semantic_predicate_fail", gates, audit_ready)
        if state == "UNKNOWN" and aclass in SENSITIVE_CLASSES:
            return self._refuse(command_id, "semantic_predicate_unknown_sensitive", gates, audit_ready)
        gates.append("semantic")
        # 9 predicate_requirements
        if self.predicate_requirements:
            if self.predicate is None:
                return self._refuse(command_id, "predicate_requirements_unmet:no_predicate", gates, audit_ready)
            if isinstance(self.predicate, dict):
                missing = [r for r in self.predicate_requirements if r not in self.predicate]
                if missing:
                    return self._refuse(command_id, f"predicate_requirements_unmet:{','.join(missing)}", gates, audit_ready)
        gates.append("predicate_requirements")
        # 10 stop_epoch - LAST gate
        epoch_sample = int(getattr(self.controller, "stop_epoch", 0)) if self.controller is not None else 0
        if self.controller is not None and getattr(self.controller, "stopped", False):
            return self._refuse(command_id, "stopped_at_gate", gates, audit_ready)
        gates.append("stop_epoch")
        # -- delivery, re-sampling stop_epoch before EVERY event --
        delivered = 0
        outcome, reason, released = "executed", "", []
        for ev in events:
            if self._stopped_now(epoch_sample):
                outcome, reason = "neutralised", "stopped_during_injection"
                break
            try:
                self._deliver(ev)
            except (PoseError, OSError) as exc:
                outcome, reason = "cancelled", f"transport_unavailable:{exc}"
                break
            delivered += 1
            self._track(ev)
            if self._stopped_now(epoch_sample):
                outcome, reason = "neutralised", "stop_during_delivery"
                break
        else:
            outcome = "executed"
        if self.held and outcome != "executed":
            released = self._release_held()
        read_back = None
        if outcome == "executed":
            try:
                verified, read_back = self.verify(events)
            except (PoseError, OSError) as exc:
                verified, read_back = False, {"error": str(exc)}
            if not verified:
                outcome, reason = "verification_failed", "commanded_ne_observed"
        if self.audit is not None and audit_ready:
            try:
                self.audit.write_outcome(command_id, outcome, delivered=delivered, reason=reason)
            except Exception:
                pass
        self.log.append({"kind": "vr_injection_outcome", "command_id": command_id,
                         "outcome": outcome, "delivered": delivered, "reason": reason})
        if self.journal is not None:
            self.journal.log("vr_injection_outcome", f"{command_id} {outcome} delivered={delivered} {reason}", "")
        return InjectionResult(outcome, command_id, delivered, reason, released, None, read_back, list(gates))

    # -- VR stop: freeze pose + release controllers, measured -----------
    def freeze_and_release(self):
        """The VR form of letting go: freeze every device at its last
        SERVED pose (read back, not commanded) and release every
        controller input, verified by read-back. Latency is measured
        against self.stop_budget_ms, fixed before measurement."""
        t0 = time.perf_counter()
        frozen = {}
        for device in ("hmd", "left", "right"):
            try:
                got = self.client.get_pose(device)
            except (PoseError, OSError):
                continue
            if got["valid"]:
                frozen[device] = got["pose"]
                # Re-serve the observed pose as the frozen pose: the
                # freeze holds what was actually served, so a later
                # commanded-but-unserved pose cannot leak through.
                self.client.set_pose(device, got["pose"])
        released = []
        try:
            reply = self.client.release_inputs("all")
            released = list(reply.get("released") or [])
        except (PoseError, OSError):
            pass
        released += self._release_held()
        self.frozen = True
        self.frozen_poses = frozen
        # verify: inputs neutral, poses still the frozen ones
        verified_released = True
        for hand in HANDS:
            try:
                state = self.client.get_input(hand)
            except (PoseError, OSError):
                verified_released = False
                break
            if any(state["bools"].values()) or any(v != 0.0 for v in state["scalars"].values()):
                verified_released = False
        verified_frozen = True
        for device, pose in frozen.items():
            try:
                got = self.client.get_pose(device)
            except (PoseError, OSError):
                verified_frozen = False
                break
            if not got["valid"] or any(abs(a - b) > 1e-9 for a, b in zip(got["pose"].position, pose.position)):
                verified_frozen = False
                continue
            dot = sum(a * b for a, b in zip(got["pose"].rotation, pose.rotation))
            if abs(abs(dot) - 1.0) > 1e-6:
                verified_frozen = False
        latency_ms = (time.perf_counter() - t0) * 1000.0
        report = VRStopReport(latency_ms=latency_ms, budget_ms=self.stop_budget_ms,
                              within_budget=latency_ms <= self.stop_budget_ms,
                              frozen_poses={d: p for d, p in frozen.items()},
                              released=released, verified_released=verified_released,
                              verified_frozen=verified_frozen)
        self.log.append({"kind": "vr_stop", **report.to_record()})
        if self.journal is not None:
            self.journal.log("vr_stop", f"latency_ms={latency_ms:.3f} budget_ms={self.stop_budget_ms} released={len(released)}", "")
        return report

    def resume(self):
        """Explicit resume from a VR freeze - the frozen flag clears
        only here, never implicitly."""
        self.frozen = False
        self.frozen_poses = {}
        self.log.append({"kind": "vr_resumed"})
        return True
