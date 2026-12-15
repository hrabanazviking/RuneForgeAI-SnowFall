"""Desktop portal transport for the SnowFall client (SF-020).

The real transport talks to org.freedesktop.portal.Desktop on the
session bus (ScreenCast + GlobalShortcuts interfaces) using dbus-python
when it is importable. The portal protocol is request/response shaped:
every call returns a Request object path and the portal answers with a
Response signal carrying (response_code, results_dict); response 0 =
success, 1 = user cancelled, 2 = denied/failed. This module models
that shape exactly, so the FakePortalTransport used in headless tests
speaks the SAME interface (same method names, same result keys, same
response codes) - it is a double at the portal boundary only, never a
fake of the SnowFall protocol or brain.

No address of any SnowFall service lives here; the portal is reached
through the session bus, which is not an IP endpoint.
"""
from __future__ import annotations
import itertools, threading, time, uuid

PORTAL_BUS = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
SCREENCAST_IFACE = "org.freedesktop.portal.ScreenCast"
SHORTCUTS_IFACE = "org.freedesktop.portal.GlobalShortcuts"
REQUEST_IFACE = "org.freedesktop.portal.Request"

SOURCE_MONITOR = 1; SOURCE_WINDOW = 2; SOURCE_VIRTUAL = 4
CURSOR_EMBEDDED = 1; CURSOR_METADATA = 2; CURSOR_HIDDEN = 4

RESP_OK = 0; RESP_CANCELLED = 1; RESP_DENIED = 2

class PortalError(Exception):
    def __init__(self, code, message):
        super().__init__(message); self.code = code; self.message = message

class PortalDenied(PortalError):
    def __init__(self, message="portal grant denied"):
        super().__init__("portal_denied", message)

class PortalUnavailable(PortalError):
    def __init__(self, message="desktop portal unavailable"):
        super().__init__("portal_unavailable", message)

def _token(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:12]}"

class DBusPortalTransport:
    """Real portal transport over the session D-Bus (dbus-python).
    Blocking request/response: registers a signal match for the Request
    Response signal and pumps a GLib main context until the answer or
    the configured timeout. Raises PortalUnavailable when there is no
    session bus / no portal / no dbus bindings - the caller degrades
    honestly instead of capturing anything silently."""
    name = "dbus-portal"
    def __init__(self, timeout_s: float = 10.0):
        self.timeout_s = float(timeout_s)
        try:
            import dbus
            from dbus.mainloop.glib import DBusGMainLoop
            DBusGMainLoop(set_as_default=True)
            self._dbus = dbus
            self.bus = dbus.SessionBus()
            self.obj = self.bus.get_object(PORTAL_BUS, PORTAL_PATH)
        except Exception as exc:
            raise PortalUnavailable(f"session bus/portal unreachable: {exc!r}")
        self._sender = self.bus.get_unique_name().replace(".", "_").replace(":", "")
    def _request_path(self, token):
        return f"/org/freedesktop/portal/desktop/request/{self._sender}/{token}"
    def _call(self, iface_name, method, *args):
        token = _token("snowfall")
        path = self._request_path(token)
        result = {}
        done = threading.Event()
        def on_response(response, results):
            result["response"] = int(response); result["results"] = dict(results); done.set()
        match = self.bus.add_signal_receiver(on_response, signal_name="Response",
                                             dbus_interface=REQUEST_IFACE, path=path)
        try:
            iface = self._dbus.Interface(self.obj, dbus_interface=iface_name)
            # Portal methods take ONE trailing options dict: merge the
            # handle_token into the caller's options dict (never append
            # a second dict - that was a live-path defect caught in review).
            if args and isinstance(args[-1], dict):
                merged = dict(args[-1]); merged["handle_token"] = self._dbus.String(token)
                args = args[:-1] + (merged,)
            else:
                args = args + ({"handle_token": self._dbus.String(token)},)
            getattr(iface, method)(*args, timeout=int(self.timeout_s * 1000))
            deadline = time.monotonic() + self.timeout_s
            try:
                from gi.repository import GLib
                ctx = GLib.MainContext.default()
                while not done.is_set() and time.monotonic() < deadline:
                    ctx.iteration(False); time.sleep(0.005)
            except Exception:
                done.wait(timeout=max(0.0, deadline - time.monotonic()))
        finally:
            match.remove()
        if not done.is_set():
            raise PortalError("portal_timeout", f"{iface_name}.{method} timed out after {self.timeout_s}s")
        if result["response"] == RESP_CANCELLED:
            raise PortalDenied(f"{method}: user cancelled the portal request")
        if result["response"] != RESP_OK:
            raise PortalDenied(f"{method}: portal response {result['response']}")
        return result["results"]
    def screencast_version(self) -> int:
        try:
            props = self._dbus.Interface(self.obj, dbus_interface="org.freedesktop.DBus.Properties")
            return int(props.Get(SCREENCAST_IFACE, "version"))
        except Exception:
            return 0
    def available_source_types(self) -> int:
        try:
            props = self._dbus.Interface(self.obj, dbus_interface="org.freedesktop.DBus.Properties")
            return int(props.Get(SCREENCAST_IFACE, "AvailableSourceTypes"))
        except Exception:
            return 0
    def create_session(self) -> str:
        token = _token("session")
        res = self._call(SCREENCAST_IFACE, "CreateSession", {"session_handle_token": self._dbus.String(token)})
        handle = str(res.get("session_handle", ""))
        if not handle: raise PortalError("portal_protocol", "CreateSession returned no session_handle")
        return handle
    def select_sources(self, session_handle, types, cursor_mode, multiple=False, persist_mode=0):
        self._call(SCREENCAST_IFACE, "SelectSources", self._dbus.ObjectPath(session_handle),
                   {"types": self._dbus.UInt32(types), "multiple": self._dbus.Boolean(multiple),
                    "cursor_mode": self._dbus.UInt32(cursor_mode), "persist_mode": self._dbus.UInt32(persist_mode)})
        return True
    def start(self, session_handle, parent_window="") -> list:
        res = self._call(SCREENCAST_IFACE, "Start", self._dbus.ObjectPath(session_handle), str(parent_window))
        streams = []
        for node_id, props in res.get("streams", []):
            p = dict(props); size = p.get("size")
            streams.append({"node_id": int(node_id), "id": str(p.get("id", "")),
                            "source_type": int(p.get("source_type", 0)),
                            "size": (int(size[0]), int(size[1])) if size else None,
                            "position": tuple(int(v) for v in p["position"]) if p.get("position") else None})
        return streams
    def open_pipewire_remote(self, session_handle) -> int:
        iface = self._dbus.Interface(self.obj, dbus_interface=SCREENCAST_IFACE)
        fd = iface.OpenPipeWireRemote(self._dbus.ObjectPath(session_handle), {}, timeout=int(self.timeout_s * 1000))
        return int(fd.take()) if hasattr(fd, "take") else int(fd)
    def close_session(self, session_handle):
        # Close() lives on the SESSION object (at session_handle), not
        # on the Desktop portal object - review-caught live-path defect.
        try:
            sess_obj = self.bus.get_object(PORTAL_BUS, session_handle)
            iface = self._dbus.Interface(sess_obj, dbus_interface="org.freedesktop.portal.Session")
            iface.Close(timeout=2000)
        except Exception:
            pass
        return True
    def bind_shortcuts(self, session_handle, shortcuts, parent_window=""):
        dbus = self._dbus
        arr = dbus.Array([dbus.Struct((dbus.String(sid), dbus.Dictionary({"description": dbus.String(desc)}, signature="sv"))) for sid, desc in shortcuts], signature="(sa{sv})")
        self._call(SHORTCUTS_IFACE, "BindShortcuts", dbus.ObjectPath(session_handle), arr, str(parent_window))
        return True
    def create_shortcuts_session(self) -> str:
        res = self._call(SHORTCUTS_IFACE, "CreateSession", {"session_handle_token": self._dbus.String(_token("session"))})
        handle = str(res.get("session_handle", ""))
        if not handle: raise PortalError("portal_protocol", "GlobalShortcuts CreateSession returned no session_handle")
        return handle

class FakePortalTransport:
    """Headless double at the portal boundary ONLY. Same method names,
    same result shapes and response-code semantics as the real portal:
    a deny flag makes Start answer like a user refusal (PortalDenied),
    streams describe a picked window at a PipeWire-format size, and
    OpenPipeWireRemote returns a real OS fd (one end of an os.pipe)
    exactly as the real call does. Test-only: production code never
    constructs this class (config inspection test proves it)."""
    name = "fake-portal-double"
    def __init__(self, deny: bool = False, window_size=(64, 48), source_type: int = SOURCE_WINDOW):
        self.deny = deny; self.window_size = tuple(window_size); self.source_type = source_type
        self.calls = []; self.closed = []; self.bound_shortcuts = []
        self._counter = itertools.count(1); self._fd = None
    def screencast_version(self): return 7
    def available_source_types(self): return SOURCE_MONITOR | SOURCE_WINDOW | SOURCE_VIRTUAL
    def create_session(self):
        self.calls.append("create_session"); return f"/org/freedesktop/portal/desktop/session/fake/{next(self._counter)}"
    def select_sources(self, session_handle, types, cursor_mode, multiple=False, persist_mode=0):
        self.calls.append(("select_sources", types, cursor_mode)); return True
    def start(self, session_handle, parent_window=""):
        self.calls.append("start")
        if self.deny: raise PortalDenied("user denied the screencast grant in the portal picker")
        return [{"node_id": 42, "id": "picked-window", "source_type": self.source_type,
                 "size": self.window_size, "position": (0, 0)}]
    def open_pipewire_remote(self, session_handle):
        import os
        self.calls.append("open_pipewire_remote")
        r, w = os.pipe(); self._fd = w; return r
    def close_session(self, session_handle):
        self.closed.append(session_handle); return True
    def create_shortcuts_session(self):
        self.calls.append("create_shortcuts_session"); return f"/org/freedesktop/portal/desktop/session/fake/gs{next(self._counter)}"
    def bind_shortcuts(self, session_handle, shortcuts, parent_window=""):
        self.calls.append("bind_shortcuts"); self.bound_shortcuts = list(shortcuts); return True
