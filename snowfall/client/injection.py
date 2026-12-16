"""Input injection: seat actuator, transports, topology (SF-021).
Clean-room, original code.

PROVEN HERE (headless, on the build machine): the full gated injection
path - gate verdict, binding, expiry, SF-016 re-resolution, payload
hash, mode token, temporal freshness, spatial topology, semantic
predicate, predicate requirements and the SF-018 stop_epoch gate -
through OS-boundary doubles (FixtureApplication), verified by the
fixture application's OWN read-back, never by the client's log. The
portal, libei and XTest transports share one event/tagging/gating
path; only their backends and expected paths differ.
NOT proven here: a live portal / libei / XTest session against a real
compositor seat. The production DBusRemoteDesktopBackend below calls
the real org.freedesktop.portal.RemoteDesktop Notify* methods when it
holds a real session handle and bus, and raises TransportUnavailable
honestly when it does not - but no live session was attached to the
headless build run. That live-session proof is still owed; the SF-020
live-portal gap carries into this slice and is NOT claimed closed.

Design notes:
- Coordinates: actions carry GLOBAL logical (point) coordinates.
  DisplayInfo.to_physical converts a global logical point to
  display-local physical pixels: (point - origin) * scale.
- Events delivered to a backend are plain dicts carrying kind,
  display_id and display-local physical coordinates, plus the
  SF-021 tags: synthetic=True, source='snowfall', ts_mono,
  expected_path, stop_epoch, seq, command_id.
- SeatActuator takes explicit constructor parameters only; it reads
  no config file and needs no new [injection] config section.
"""
from __future__ import annotations
import hashlib, json, time
from dataclasses import dataclass, field
from pathlib import Path

SENSITIVE_CLASSES = ("send", "delete", "purchase", "credentials")

def predicate_requirements_from_config(config, action_class):
    """Derive a SeatActuator predicate_requirements list from the session's
    locked Config table (audit-fix wave, defect 2) instead of hand-passing
    an uncoupled list. Validates via the canonical requirements module."""
    from snowfall.protocol.requirements import validate_predicate_requirements
    return list(validate_predicate_requirements(getattr(config, "predicate_requirements", None))[action_class])
PASS, FAIL, UNKNOWN, ABSENT = "PASS", "FAIL", "UNKNOWN", "ABSENT"

# ---------------------------------------------------------------- displays
@dataclass
class DisplayInfo:
    id: str; origin_x: float = 0.0; origin_y: float = 0.0
    width_pt: float = 0.0; height_pt: float = 0.0; scale: float = 1.0
    def contains(self, x, y):
        return (self.origin_x <= float(x) < self.origin_x + self.width_pt
                and self.origin_y <= float(y) < self.origin_y + self.height_pt)
    def to_physical(self, x, y):
        """Global logical point -> display-local physical pixels."""
        return ((float(x) - self.origin_x) * self.scale,
                (float(y) - self.origin_y) * self.scale)
    def parts(self):
        return (str(self.id), self.origin_x, self.origin_y, self.width_pt, self.height_pt, self.scale)

def topology_fingerprint(displays) -> str:
    parts = sorted((d.parts() for d in (displays or [])), key=lambda p: p[0])
    blob = json.dumps(parts, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()

def find_display(displays, x, y):
    for d in (displays or []):
        if d.contains(x, y): return d
    return None

# ---------------------------------------------------------------- fixture app
class FixtureApplication:
    """OS-boundary fixture: receives ONLY physical display-local events.
    elements: {(display_id, name): (x, y, w, h)} in physical pixels.
    read_back() is the proof surface - the application's own record."""
    def __init__(self, elements=None):
        self.elements = {}
        self._text = {}; self._clicked = []; self._scrolls = []; self._keys = []
        self._drags = []; self._focused = None; self._count = 0
        self._pointer = None; self._press = None; self.received = []
        for (disp, name), rect in dict(elements or {}).items():
            self.add_element(disp, name, rect)
    def add_element(self, display_id, name, rect):
        self.elements[(str(display_id), str(name))] = tuple(float(v) for v in rect)
        self._text.setdefault(str(name), "")
        return self
    def element_at(self, display_id, x, y):
        for (disp, name), (rx, ry, rw, rh) in self.elements.items():
            if disp == str(display_id) and rx <= float(x) < rx + rw and ry <= float(y) < ry + rh:
                return name
        return None
    def receive(self, event):
        self._count += 1; self.received.append(dict(event))
        kind = event.get("kind"); disp = event.get("display_id")
        x, y = event.get("x"), event.get("y")
        if kind == "motion":
            self._pointer = (disp, x, y)
            if self._press is not None: self._press["path"].append((x, y))
        elif kind == "button":
            if event.get("pressed"):
                el = self.element_at(disp, x, y) if x is not None else None
                self._press = {"pos": (x, y), "element": el, "path": [(x, y)], "display_id": disp}
                if el is not None: self._focused = el
            else:
                if self._press is not None:
                    press, self._press = self._press, None
                    el_rel = self.element_at(disp, x, y) if x is not None else None
                    moved = any(p != press["pos"] for p in press["path"]) or (x, y) != press["pos"]
                    if not moved:
                        el = press["element"] if press["element"] is not None else el_rel
                        if el is not None:
                            self._clicked.append(el); self._focused = el
                    else:
                        el = press["element"] if press["element"] is not None else el_rel
                        self._drags.append({"element": el, "from": press["pos"], "to": (x, y), "path": list(press["path"]) + [(x, y)]})
                        if el is not None: self._focused = el
                elif x is not None:
                    el = self.element_at(disp, x, y)
                    if el is not None: self._clicked.append(el); self._focused = el
        elif kind == "key":
            if event.get("pressed"):
                key = str(event.get("key", ""))
                self._keys.append(key)
                if self._focused is not None:
                    if len(key) == 1: self._text[self._focused] = self._text.get(self._focused, "") + key
                    elif key == "space": self._text[self._focused] = self._text.get(self._focused, "") + " "
                    elif key == "BackSpace": self._text[self._focused] = self._text.get(self._focused, "")[:-1]
        elif kind == "axis":
            el = self._focused
            if self._pointer is not None and self._pointer[1] is not None:
                el = self.element_at(self._pointer[0], self._pointer[1], self._pointer[2]) or el
            self._scrolls.append({"dx": event.get("dx", 0), "dy": event.get("dy", 0), "display_id": disp, "element": el})
        return event
    def read_back(self):
        return {"clicked": list(self._clicked), "text": dict(self._text), "texts": dict(self._text),
                "scrolls": [dict(s) for s in self._scrolls], "keys": list(self._keys),
                "drags": [dict(d) for d in self._drags], "focused": self._focused,
                "events": self._count, "count": self._count, "received": self._count}

# ---------------------------------------------------------------- transports
class TransportUnavailable(Exception):
    """No backend / no live session: injection is impossible, honestly."""

class FixtureBackend:
    """Backend forwarding send() into a FixtureApplication.receive()."""
    def __init__(self, app): self.app = app
    def send(self, event): return self.app.receive(event)

class DBusRemoteDesktopBackend:
    """Production portal backend: real RemoteDesktop Notify* calls via
    dbus-python when constructed with a live session handle and bus.
    Without them every send raises TransportUnavailable - never faked."""
    def __init__(self, session_handle=None, bus=None, session_path=None):
        self.session_handle = session_handle; self.bus = bus; self.session_path = session_path
    def _interface(self):
        if not self.session_handle or self.bus is None:
            raise TransportUnavailable("portal_remote_desktop_unavailable: no session handle/bus")
        try:
            import dbus
            obj = self.bus.get_object("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop")
            return dbus.Interface(obj, "org.freedesktop.portal.RemoteDesktop")
        except TransportUnavailable: raise
        except Exception as exc: raise TransportUnavailable(f"portal_remote_desktop_unavailable: {exc}") from exc
    def send(self, event):
        iface = self._interface(); kind = event.get("kind"); handle = self.session_handle
        try:
            if kind == "motion":
                iface.NotifyPointerMotionAbsolute(handle, {}, event.get("display_id", ""), float(event.get("x", 0)), float(event.get("y", 0)))
            elif kind == "button":
                code = 272 if str(event.get("button", "left")) == "left" else 273
                iface.NotifyPointerButton(handle, {}, code, 1 if event.get("pressed") else 0)
            elif kind == "key":
                key = str(event.get("key", ""))
                code = ord(key) if len(key) == 1 else 0
                iface.NotifyKeyboardKeycode(handle, {}, code, 1 if event.get("pressed") else 0)
            elif kind == "axis":
                iface.NotifyPointerAxisDiscrete(handle, {}, 0, int(event.get("dy", 0)))
                if event.get("dx"): iface.NotifyPointerAxisDiscrete(handle, {}, 1, int(event.get("dx", 0)))
            else: raise TransportUnavailable(f"portal_remote_desktop: unknown event kind {kind!r}")
        except TransportUnavailable: raise
        except Exception as exc: raise TransportUnavailable(f"portal_remote_desktop_send_failed: {exc}") from exc
        return event

class BaseTransport:
    EXPECTED_PATH = ""
    def __init__(self, backend=None, on_event=None):
        self.backend = backend; self.on_event = on_event; self.sent = []
    @property
    def expected_path(self): return self.EXPECTED_PATH
    def deliver(self, event):
        if self.backend is None:
            raise TransportUnavailable(f"transport_unavailable: no backend for {self.EXPECTED_PATH or type(self).__name__}")
        self.backend.send(event); self.sent.append(event)
        if self.on_event is not None: self.on_event(event)
        return event

class PortalRemoteDesktopTransport(BaseTransport):
    EXPECTED_PATH = "portal:org.freedesktop.portal.RemoteDesktop"
class LibeiTransport(BaseTransport):
    EXPECTED_PATH = "libei:ei_device"
class XTestTransport(BaseTransport):
    EXPECTED_PATH = "x11:XTestFakeInput"

# ---------------------------------------------------------------- audit
class InjectionAudit:
    """Two-phase (intent -> outcome), digest-chained audit.
    Each record's digest covers the previous digest + record body, so
    tampering or reordering breaks the chain. Optional file sink:
    JSON lines appended and flushed per record."""
    def __init__(self, path=None, fail_intent=False):
        self.path = Path(path) if path else None; self.fail_intent = bool(fail_intent)
        self.records = []; self._prev = "genesis"
        if self.path: self.path.parent.mkdir(parents=True, exist_ok=True)
    def _append(self, record):
        body = {k: v for k, v in record.items() if k != "digest"}
        digest = hashlib.sha256((self._prev + json.dumps(body, sort_keys=True, default=str)).encode()).hexdigest()
        record = dict(body); record["prev_digest"] = self._prev; record["digest"] = digest
        if self.path:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, sort_keys=True, default=str) + "\n"); fh.flush()
        self.records.append(record); self._prev = digest; return record
    def write_intent(self, command_id, payload_fp="", **extra):
        if self.fail_intent: raise OSError("audit sink failure (fail_intent test hook)")
        rec = {"phase": "intent", "command_id": str(command_id), "payload_fingerprint": str(payload_fp or ""), "ts_mono": time.monotonic()}
        rec.update(extra); return self._append(rec)
    def write_outcome(self, command_id, outcome, **extra):
        rec = {"phase": "outcome", "command_id": str(command_id), "outcome": str(outcome), "ts_mono": time.monotonic()}
        rec.update(extra); return self._append(rec)
    def phases_for(self, command_id):
        return [r["phase"] for r in self.records if r.get("command_id") == str(command_id)]

# ---------------------------------------------------------------- actions
def payload_fingerprint(command_id, actions) -> str:
    blob = json.dumps({"command_id": str(command_id), "actions": list(actions or [])}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()

def _num(v):
    f = float(v); return int(f) if f == int(f) else f

def _point(action, *keys):
    for k in keys:
        if k in action and action[k] is not None:
            v = action[k]
            if isinstance(v, (list, tuple)) and len(v) >= 2: return float(v[0]), float(v[1])
            if isinstance(v, dict): return float(v.get("x", 0)), float(v.get("y", 0))
    if "x" in action and "y" in action: return float(action["x"]), float(action["y"])
    raise ValueError(f"action carries no point: {action!r}")

def _phys(displays, x, y):
    d = find_display(displays, x, y)
    if d is None: raise ValueError(f"point_outside_all_displays: ({x},{y})")
    px, py = d.to_physical(x, y); return d, _num(px), _num(py)

def expand_actions(actions, displays):
    """High-level actions -> low-level physical events. ValueError on
    a point outside all displays or an unknown verb."""
    displays = list(displays or []); events = []
    for action in (actions or []):
        if not isinstance(action, dict): raise ValueError(f"action is not a mapping: {action!r}")
        verb = str(action.get("verb", "") or "").strip().lower()
        button = str(action.get("button", "left") or "left")
        if verb == "move":
            x, y = _point(action); d, px, py = _phys(displays, x, y)
            events.append({"kind": "motion", "display_id": d.id, "x": px, "y": py})
        elif verb == "click":
            x, y = _point(action); d, px, py = _phys(displays, x, y)
            events.append({"kind": "motion", "display_id": d.id, "x": px, "y": py})
            events.append({"kind": "button", "display_id": d.id, "x": px, "y": py, "button": button, "pressed": True})
            events.append({"kind": "button", "display_id": d.id, "x": px, "y": py, "button": button, "pressed": False})
        elif verb == "drag":
            x1, y1 = _point(action, "from", "start", "from_xy") if any(k in action for k in ("from", "start", "from_xy")) else (float(action["x1"]), float(action["y1"]))
            x2, y2 = _point(action, "to", "end", "to_xy") if any(k in action for k in ("to", "end", "to_xy")) else (float(action["x2"]), float(action["y2"]))
            d1, px1, py1 = _phys(displays, x1, y1); d2, px2, py2 = _phys(displays, x2, y2)
            if d1.id != d2.id: raise ValueError("drag_crosses_displays: drag must stay on one display")
            steps = int(action.get("steps", 4) or 4)
            events.append({"kind": "motion", "display_id": d1.id, "x": px1, "y": py1})
            events.append({"kind": "button", "display_id": d1.id, "x": px1, "y": py1, "button": button, "pressed": True})
            for i in range(1, steps + 1):
                t = i / (steps + 1)
                events.append({"kind": "motion", "display_id": d1.id, "x": _num(px1 + (px2 - px1) * t), "y": _num(py1 + (py2 - py1) * t)})
            events.append({"kind": "motion", "display_id": d1.id, "x": px2, "y": py2})
            events.append({"kind": "button", "display_id": d1.id, "x": px2, "y": py2, "button": button, "pressed": False})
        elif verb == "type":
            for ch in str(action.get("text", "")):
                events.append({"kind": "key", "key": ch, "pressed": True})
                events.append({"kind": "key", "key": ch, "pressed": False})
        elif verb == "key":
            key = str(action.get("key", "") or "")
            if not key: raise ValueError("key action carries no key name")
            events.append({"kind": "key", "key": key, "pressed": True})
            events.append({"kind": "key", "key": key, "pressed": False})
        elif verb == "scroll":
            ev = {"kind": "axis", "dx": _num(float(action.get("dx", 0) or 0)), "dy": _num(float(action.get("dy", 0) or 0))}
            if "x" in action and "y" in action:
                d, px, py = _phys(displays, float(action["x"]), float(action["y"]))
                ev.update({"display_id": d.id, "x": px, "y": py})
            elif displays: ev["display_id"] = displays[0].id
            events.append(ev)
        else: raise ValueError(f"unknown_verb: {verb!r}")
    return events

# ---------------------------------------------------------------- actuator
@dataclass
class InjectionResult:
    outcome: str; command_id: str; delivered: int = 0; reason: str = ""
    released: list = field(default_factory=list); residual_ms: object = None
    read_back: object = None; gates_passed: list = field(default_factory=list)
    def to_record(self):
        return {"outcome": self.outcome, "command_id": self.command_id, "delivered": self.delivered, "reason": self.reason, "released": list(self.released), "residual_ms": self.residual_ms, "gates_passed": list(self.gates_passed)}

def _verdict_fields(verdict):
    """Normalise gate verdict shapes (dict / Verdict / GateDecision /
    approved PendingConfirmation) to one field set."""
    if verdict is None: return None
    v = verdict
    inner = getattr(v, "verdict", None)
    if inner is not None and not isinstance(inner, str): v = inner  # GateDecision.verdict is a Verdict
    def g(obj, name, default=None):
        if isinstance(obj, dict): return obj.get(name, default)
        return getattr(obj, name, default)
    word = g(v, "verdict", None)
    if word is None: word = g(verdict, "outcome", None)
    if word is None and g(v, "approved", False): word = "confirm"
    expires = g(v, "expires_mono", None)
    if expires is None:
        issued, span = g(v, "issued_mono", None), g(v, "expires_in_s", None)
        if issued and span: expires = float(issued) + float(span)
    return {"word": str(word or "").strip().lower(), "command_id": g(v, "command_id", "") or g(verdict, "command_id", ""),
            "session_id": g(v, "session_id", "") or g(verdict, "session_id", ""), "expires_mono": expires,
            "payload_fingerprint": g(v, "payload_fingerprint", "") or "", "final_class": g(v, "final_class", "") or "",
            "approved": bool(g(v, "approved", False)), "is_expired": getattr(v, "is_expired", None)}

def _predicate_state(result):
    if result is None: return ABSENT, ""
    if isinstance(result, bool): return (PASS if result else FAIL), ""
    if isinstance(result, str): return result.strip().upper(), ""
    if isinstance(result, (tuple, list)) and result: return str(result[0]).strip().upper(), str(result[1]) if len(result) > 1 else ""
    state = getattr(result, "state", None)
    if state is not None: return str(state).strip().upper(), str(getattr(result, "detail", "") or "")
    return ABSENT, ""

class SeatActuator:
    """Gate-checked seat injection. Gates run in GATES order, exactly;
    the SF-016 resolver runs at injection time, after expiry and BEFORE
    the payload hash, so a re-resolved (fresh) payload is what is hashed
    and delivered. stop_epoch is the LAST gate and is re-sampled before
    every single event during delivery."""
    GATES = ("verdict", "binding", "approval_expiry", "payload_hash", "mode_token", "temporal", "spatial", "semantic", "predicate_requirements", "stop_epoch")
    def __init__(self, transport, token, controller=None, audit=None, displays=None, journal=None, clock=None, freshness_window_ms=None, resolver=None, predicate=None, predicate_requirements=None):
        self.transport = transport; self.token = token; self.controller = controller
        self.audit = audit; self.journal = journal
        self.displays = list(displays) if displays is not None else [DisplayInfo("main", 0, 0, 1920, 1080, 1.0)]
        self._clock = clock or time.monotonic
        self.freshness_window_ms = freshness_window_ms
        self.resolver = resolver; self.predicate = predicate
        self.predicate_requirements = list(predicate_requirements) if predicate_requirements else []
        self._expected_fingerprint = topology_fingerprint(self.displays)
        self.paused = False; self.needs_user = False; self.pause_reason = ""
        self.held = []; self.log = []; self._seq = 0
    # -- topology --
    def pause(self, reason="topology"):
        self.paused = True; self.needs_user = True; self.pause_reason = str(reason)
        rec = {"kind": "paused_and_asks", "reason": self.pause_reason}
        self.log.append(rec)
        if self.journal is not None: self.journal.log("paused_and_asks", self.pause_reason, "")
        return rec
    def check_topology(self, current=None):
        cur = list(current) if current is not None else list(self.displays)
        if topology_fingerprint(cur) != self._expected_fingerprint:
            self.pause("topology_mismatch"); return False
        return True
    def on_display_removed(self, display_id):
        self.displays = [d for d in self.displays if str(d.id) != str(display_id)]
        return self.pause(f"display_removed:{display_id}")
    def resume_with_topology(self, displays):
        self.displays = list(displays); self._expected_fingerprint = topology_fingerprint(self.displays)
        self.paused = False; self.needs_user = False; self.pause_reason = ""
        self.log.append({"kind": "resumed_with_topology", "fingerprint": self._expected_fingerprint})
        return True
    # -- held tracking / release --
    @staticmethod
    def hold_name(event):
        if event.get("kind") == "button" and event.get("pressed"): return f"mouse-{event.get('button', 'left')}"
        if event.get("kind") == "key" and event.get("pressed"): return f"key-{event.get('key', '')}"
        return None
    @staticmethod
    def release_of(event):
        rel = dict(event); rel["pressed"] = False; return rel
    def _track(self, event):
        name = self.hold_name(event)
        if name: self.held.append((name, self.release_of(event))); return
        if event.get("kind") in ("button", "key") and not event.get("pressed"):
            want = f"mouse-{event.get('button', 'left')}" if event.get("kind") == "button" else f"key-{event.get('key', '')}"
            for i in range(len(self.held) - 1, -1, -1):
                if self.held[i][0] == want: del self.held[i]; break
    def _release_held(self, command_id, epoch):
        released = []
        while self.held:
            name, rel = self.held.pop()  # reverse order: pop from the end
            rel = self._tag(rel, command_id, epoch)
            try: self.transport.deliver(rel); self._delivered_extra += 1
            except Exception: pass
            released.append(name)
        return released
    # -- tagging --
    def _tag(self, event, command_id, epoch):
        ev = dict(event)
        ev.update({"synthetic": True, "source": "snowfall", "ts_mono": float(self._clock()),
                   "expected_path": getattr(self.transport, "EXPECTED_PATH", "") or getattr(self.transport, "expected_path", ""),
                   "stop_epoch": epoch, "seq": self._seq, "command_id": str(command_id)})
        self._seq += 1; return ev
    def _stopped_now(self, epoch_sample):
        c = self.controller
        if c is None: return False
        return bool(getattr(c, "stopped", False)) or getattr(c, "stop_epoch", epoch_sample) != epoch_sample
    # -- refusal / audit helpers --
    def _refuse(self, command_id, reason, gates, audit_ready):
        self.log.append({"kind": "injection_refused", "command_id": str(command_id), "reason": reason, "outcome": "cancelled"})
        if self.journal is not None: self.journal.log("injection_refused", f"{command_id} {reason}", "")
        if audit_ready and self.audit is not None:
            try: self.audit.write_outcome(command_id, "cancelled", reason=reason)
            except Exception: pass
        return InjectionResult("cancelled", str(command_id), 0, reason, [], None, None, list(gates))
    def _call_resolver(self, actions, command_id, target_app):
        r = self.resolver
        try:
            try: out = r(actions=list(actions), command_id=str(command_id), target_app=target_app)
            except TypeError:
                try: out = r(list(actions))
                except TypeError: out = r(actions=list(actions))
        except Exception: return None
        if out is None or out is False: return None
        if isinstance(out, (list, tuple)): return list(out)
        if isinstance(out, dict):
            if "actions" in out: return list(out["actions"])
            return [out]
        if out is True: return list(actions)
        status = getattr(out, "status", None)
        if status is not None:
            if not getattr(out, "ok", status in ("exact", "moved", "acted")): return None
            centre = getattr(out, "centre", None)
            if centre is not None: return [{"verb": "click", "x": centre[0], "y": centre[1]}]
            return list(actions)
        return list(actions)
    def _call_predicate(self, actions, target_app, action_class):
        p = self.predicate
        if p is None: return ABSENT, ""
        if isinstance(p, dict):
            for req in self.predicate_requirements:
                if req in p: return _predicate_state(p[req])
            return ABSENT, ""
        try:
            try: out = p(actions=list(actions), target_app=target_app, action_class=action_class)
            except TypeError:
                try: out = p(list(actions))
                except TypeError: out = p()
        except Exception as exc: return UNKNOWN, str(exc)
        return _predicate_state(out)
    # -- main entry --
    def execute(self, command_id, actions, verdict=None, session_id="", base_ts=None, target_app="", action_class=""):
        command_id = str(command_id); gates = []; self._delivered_extra = 0
        actions = [dict(a) if isinstance(a, dict) else a for a in (actions or [])]
        # two-phase audit: intent BEFORE gates and BEFORE the first event,
        # so a pre-start refusal still carries intent+outcome phases.
        audit_ready = False
        if self.audit is not None:
            try: self.audit.write_intent(command_id, payload_fingerprint(command_id, actions)); audit_ready = True
            except Exception:
                self.log.append({"kind": "injection_refused", "command_id": command_id, "reason": "aborted_audit", "outcome": "cancelled"})
                if self.journal is not None: self.journal.log("injection_refused", f"{command_id} aborted_audit", "")
                return InjectionResult("cancelled", command_id, 0, "aborted_audit", [], None, None, [])
        vf = _verdict_fields(verdict)
        # 1 verdict
        if vf is None: return self._refuse(command_id, "verdict_missing", gates, audit_ready)
        if vf["word"] == "confirm" and vf["approved"]: pass
        elif vf["word"] not in ("allow", "allowed"): return self._refuse(command_id, f"verdict_not_allow:{vf['word'] or 'missing'}", gates, audit_ready)
        gates.append("verdict")
        # 2 binding
        if vf["command_id"] and str(vf["command_id"]) != command_id:
            return self._refuse(command_id, "binding_command_mismatch", gates, audit_ready)
        if session_id:
            if vf["session_id"] and str(vf["session_id"]) != str(session_id):
                return self._refuse(command_id, "binding_session_mismatch", gates, audit_ready)
            if self.token is not None and getattr(self.token, "session_id", "") and str(self.token.session_id) != str(session_id):
                return self._refuse(command_id, "binding_session_mismatch", gates, audit_ready)
        gates.append("binding")
        # 3 approval_expiry
        now = float(self._clock())
        expired = False
        if vf["expires_mono"] is not None: expired = now > float(vf["expires_mono"])
        elif callable(vf["is_expired"]):
            try: expired = bool(vf["is_expired"](now))
            except Exception: expired = False
        if expired: return self._refuse(command_id, "approval_expired", gates, audit_ready)
        gates.append("approval_expiry")
        # SF-016 resolver at injection, BEFORE payload hash
        if self.resolver is not None:
            resolved = self._call_resolver(actions, command_id, target_app)
            if resolved is None: return self._refuse(command_id, "target_stale_at_injection", gates, audit_ready)
            actions = resolved
        # 4 payload_hash
        expected_fp = vf["payload_fingerprint"]
        if expected_fp and str(expected_fp) != payload_fingerprint(command_id, actions):
            return self._refuse(command_id, "payload_hash_mismatch", gates, audit_ready)
        gates.append("payload_hash")
        # 5 mode_token
        tok = self.token
        if tok is None or not getattr(tok, "has_input_capability", False) or getattr(tok, "actuator_kind", "") != "seat":
            return self._refuse(command_id, "mode_token_holds_no_seat_actuator", gates, audit_ready)
        if target_app and hasattr(tok, "check_target"):
            ok, why = tok.check_target(target_app)
            if not ok: return self._refuse(command_id, f"mode_token_holds_no_seat_actuator:{why}", gates, audit_ready)
        gates.append("mode_token")
        # 6 temporal
        if self.freshness_window_ms is not None and base_ts is not None:
            age_ms = (float(self._clock()) - float(base_ts)) * 1000.0
            if age_ms > float(self.freshness_window_ms):
                return self._refuse(command_id, "temporal_freshness_expired", gates, audit_ready)
        gates.append("temporal")
        # 7 spatial
        if self.paused: return self._refuse(command_id, f"paused:{self.pause_reason or 'topology'}", gates, audit_ready)
        if not self.check_topology(): return self._refuse(command_id, "paused:topology_mismatch", gates, audit_ready)
        try: events = expand_actions(actions, self.displays)
        except ValueError as exc: return self._refuse(command_id, f"spatial:{exc}", gates, audit_ready)
        gates.append("spatial")
        # 8 semantic
        aclass = str(action_class or vf["final_class"] or "").strip().lower()
        if not aclass:
            for a in actions:
                if isinstance(a, dict) and a.get("action_class"): aclass = str(a["action_class"]).strip().lower(); break
        state, _detail = self._call_predicate(actions, target_app, aclass)
        if state == FAIL: return self._refuse(command_id, "semantic_predicate_fail", gates, audit_ready)
        if state == UNKNOWN and aclass in SENSITIVE_CLASSES:
            return self._refuse(command_id, "semantic_predicate_unknown_sensitive", gates, audit_ready)
        gates.append("semantic")
        # 9 predicate_requirements
        if self.predicate_requirements:
            if self.predicate is None: return self._refuse(command_id, "predicate_requirements_unmet:no_predicate", gates, audit_ready)
            if isinstance(self.predicate, dict):
                missing = [r for r in self.predicate_requirements if r not in self.predicate]
                if missing: return self._refuse(command_id, f"predicate_requirements_unmet:{','.join(missing)}", gates, audit_ready)
        gates.append("predicate_requirements")
        # 10 stop_epoch - LAST gate
        epoch_sample = int(getattr(self.controller, "stop_epoch", 0)) if self.controller is not None else 0
        if self.controller is not None and getattr(self.controller, "stopped", False):
            return self._refuse(command_id, "stopped_at_gate", gates, audit_ready)
        gates.append("stop_epoch")
        # -- delivery, re-sampling stop_epoch before EVERY event --
        delivered = 0; outcome = "executed"; reason = ""; released = []; residual = None
        for raw in events:
            if self._stopped_now(epoch_sample) or self.paused:
                outcome, reason = "neutralised", "stopped_during_injection"; break
            ev = self._tag(raw, command_id, epoch_sample)
            try: self.transport.deliver(ev)
            except TransportUnavailable as exc:
                outcome, reason = "cancelled", f"transport_unavailable:{exc}"; break
            delivered += 1; self._track(ev)
            if self._stopped_now(epoch_sample):
                # stop fired DURING this delivery: the event counts.
                outcome, reason, residual = "injected_after_stop", "stop_during_delivery", 0.0; break
        else:
            outcome = "executed"
        if self.held and outcome != "executed":
            extra_before = self._delivered_extra
            released = self._release_held(command_id, epoch_sample)
            delivered += self._delivered_extra - extra_before
        total_delivered = delivered
        if self.audit is not None and audit_ready:
            try: self.audit.write_outcome(command_id, outcome, delivered=total_delivered, reason=reason)
            except Exception: pass
        self.log.append({"kind": "injection_outcome", "command_id": command_id, "outcome": outcome, "delivered": total_delivered, "reason": reason})
        if self.journal is not None: self.journal.log("injection_outcome", f"{command_id} {outcome} delivered={total_delivered} {reason}", "")
        return InjectionResult(outcome, command_id, total_delivered, reason, released, residual, None, list(gates))
    def execute_and_see(self, command_id, actions, verdict=None, session_id="", base_ts=None, target_app="", action_class="", app=None):
        res = self.execute(command_id, actions, verdict=verdict, session_id=session_id, base_ts=base_ts, target_app=target_app, action_class=action_class)
        if app is not None:
            res.read_back = app.read_back()
            if self.audit is not None:
                try: self.audit.write_outcome(command_id, "read_back_attached", delivered=res.delivered)
                except Exception: pass
        return res
